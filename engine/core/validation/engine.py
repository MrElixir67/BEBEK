import asyncio
import logging
import socket
import sys

import httpx

from engine.config import settings
from engine.core.validation.models import (
    StageOutput,
    StageResult,
    ValidationResult,
    ValidationStatus,
)
from engine.core.validation.stage0_normalize import run_stage0
from engine.core.validation.stage1_quick import run_stage1
from engine.core.validation.stage2_cloaking import run_stage2
from engine.core.validation.stage3_content import run_stage3
from engine.core.validation.stage4_linkgraph import run_stage4
from engine.core.validation.stage5_ml import run_stage5
from engine.core.validation.stage6_visual import run_stage6
from engine.core.validation.stage7_rule_verifier import run_stage7

logger = logging.getLogger(__name__)

# ── Cross-platform DNS error classification ──────────────────────────
_DNS_ERRNO_MAP: dict[str, dict[int, str]] = {
    # Windows: WSA error codes from socket.getaddrinfo
    "win32": {
        11001: "nxdomain",   # WSAHOST_NOT_FOUND — authoritative NXDOMAIN
        11002: "timeout",    # WSATRY_AGAIN — temporary / non-authoritative failure
        11003: "blocked",    # WSANO_RECOVERY — server refused (Kominfo block pattern)
        11004: "nxdomain",   # WSANO_DATA — host exists but no A record
    },
    # Linux / macOS
    "linux": {
        8: "nxdomain",       # EAI_NONAME
        -2: "blocked",       # Temporary failure / SERVFAIL
        -3: "timeout",       # Try again
        -4: "blocked",       # No recovery
    },
    "darwin": {
        8: "nxdomain",
        -2: "blocked",
        -3: "timeout",
    },
}


def _classify_dns_error(e: socket.gaierror) -> str:
    """Classify a DNS error into: resolved, nxdomain, blocked, timeout, unknown."""
    errno_val = e.errno if hasattr(e, "errno") else 0
    platform = "win32" if sys.platform == "win32" else (
        "darwin" if sys.platform == "darwin" else "linux"
    )
    return _DNS_ERRNO_MAP.get(platform, {}).get(errno_val, "unknown")


class ValidationEngine:
    """Multi-stage validation engine with async concurrent batch + AI Stage 5."""

    def __init__(self):
        self.stages = [
            (0, "Normalisasi", run_stage0, False),
            (1, "Quick Filter", run_stage1, False),
            (2, "Cloaking Detection", run_stage2, True),
            (3, "Content Analysis", run_stage3, True),
            (4, "Link Graph", run_stage4, False),
            (5, "ML Classifier", run_stage5, True),
            (6, "Visual Analysis", run_stage6, True),
            (7, "Rule Verifier", run_stage7, True),
        ]

    # ── DNS pre-check with dual resolver ──────────────────────────────
    async def _check_dns(self, domain: str) -> dict:
        """Resolve domain with system DNS, fallback to Cloudflare on NXDOMAIN.

        Returns dict with keys:
          status   — resolved | blocked | nxdomain | timeout | error
          signal   — float contribution to Stage 1 score
          error    — human-readable reason
        """
        loop = asyncio.get_event_loop()

        def _resolve_system() -> tuple[str, float, str]:
            try:
                socket.getaddrinfo(domain, 80, socket.AF_INET)
                return "resolved", 0.0, ""
            except socket.gaierror as e:
                err_class = _classify_dns_error(e)
                if err_class == "blocked":
                    return "blocked", 0.15, "DNS blocked by ISP (SERVFAIL/WSANO_RECOVERY)"
                elif err_class == "timeout":
                    return "timeout", 0.05, "DNS timeout"
                elif err_class == "nxdomain":
                    return "nxdomain", 0.0, "Domain not found (NXDOMAIN)"
                return "error", 0.0, str(e)
            except Exception as e:
                return "error", 0.0, str(e)

        status, signal, err_msg = await loop.run_in_executor(
            None, lambda: _resolve_system()
        )

        # Dual-resolver: if NXDOMAIN, try Cloudflare to confirm
        if status == "nxdomain":
            fb_status = await self._resolve_fallback(domain)
            if fb_status == "resolved":
                logger.info(
                    "Dual DNS: system=NXDOMAIN, fallback=resolved — domain IS blocked"
                )
                return {"status": "blocked", "signal": 0.15,
                        "error": "Domain blocked (system=NXDOMAIN, fallback resolves)"}
            elif fb_status == "nxdomain":
                logger.info("Dual DNS: both system+fallback=NXDOMAIN — domain does not exist")
            else:
                logger.info("Dual DNS: system=NXDOMAIN, fallback=%s — inconclusive", fb_status)

        return {"status": status, "signal": signal, "error": err_msg}

    async def _resolve_fallback(self, domain: str) -> str:
        """Try resolving via DNS-over-HTTPS (bypasses ISP DNS blocking).

        Uses Cloudflare + Google + Quad9 DoH APIs as fallback resolvers.
        """
        if not settings.doh_enabled:
            return "doh_disabled"

        from engine.core.infrastructure.doh_resolver import resolve_doh
        result = await resolve_doh(domain, timeout=max(settings.dns_check_timeout, 2))
        return result["status"]

    async def _resolve_doh_ip(self, domain: str) -> str | None:
        """Get the real IP of a domain via DoH (for blocked DNS fallback)."""
        if not settings.doh_enabled:
            return None
        from engine.core.infrastructure.doh_resolver import resolve_ip_via_doh
        return await resolve_ip_via_doh(domain, timeout=max(settings.dns_check_timeout, 2))

    def _create_doh_client(self, domain: str, ip: str) -> httpx.AsyncClient:
        """Create httpx client that routes domain -> IP, bypassing system DNS.

        This lets us fetch content even when ISP DNS is blocking the domain.
        """
        transport = httpx.AsyncHTTPTransport(verify=False)
        original_handle = transport.handle_async_request

        async def _patched_handle(request):
            if request.url.host == domain:
                raw = str(request.url)
                new_raw = raw.replace(f"://{domain}", f"://{ip}", 1)
                request.url = httpx.URL(new_raw)
                request.headers["Host"] = domain
            return await original_handle(request)

        transport.handle_async_request = _patched_handle
        return httpx.AsyncClient(transport=transport, timeout=10, follow_redirects=True)

    # ── Core pipeline ─────────────────────────────────────────────────
    async def run_async(
        self, url: str, client: httpx.AsyncClient | None = None,
        quick: bool = False
    ) -> ValidationResult:
        stage_outputs: list[StageOutput] = []

        # ── Stage 0 — Normalize (always first, no network) ────────────
        try:
            stage0_out = self.stages[0][2](url)
        except Exception as e:
            stage0_out = StageOutput(
                stage=0, name="Normalisasi",
                result=StageResult.SKIP, score=0.5,
                details=f"Error: {e}",
            )
        stage_outputs.append(stage0_out)

        # ── DNS pre-check (after normalization, before any I/O) ───────
        from urllib.parse import urlparse
        parsed = urlparse(url)
        domain = parsed.hostname or ""
        dns_result = await self._check_dns(domain)
        dns_status = dns_result["status"]
        logger.info("DNS check for %s: status=%s signal=%.2f", domain, dns_status, dns_result["signal"])

        # ── DoH bypass client: when DNS is blocked, use DoH IP to fetch ─
        doh_client = None
        if dns_status in ("blocked", "timeout") and settings.doh_enabled and settings.doh_fetch_enabled:
            doh_ip = await self._resolve_doh_ip(domain)
            if doh_ip:
                logger.info("DoH bypass: %s → %s — creating IP-routed client", domain, doh_ip)
                doh_client = self._create_doh_client(domain, doh_ip)
                dns_result["doh_ip"] = doh_ip

        # ── HTML cache: avoid duplicate fetches across stages ─────────
        active_client = doh_client if doh_client else client
        if active_client:
            active_client._html_cache = {}

        # ── Stages 1-7 ────────────────────────────────────────────────
        for stage_num, stage_name, stage_fn, needs_network in self.stages[1:]:
            # Fast-track: if Stage 3+4 overwhelming, skip AI entirely
            if stage_num in (5, 6, 7) and not quick:
                s3 = next((s for s in stage_outputs if s.stage == 3), None)
                s4 = next((s for s in stage_outputs if s.stage == 4), None)
                if s3 and s4 and s3.score > 0.95 and s4.score > 0.90:
                    bypass_msgs = {5: "AI bypassed", 6: "visual bypassed", 7: "verifier bypassed"}
                    stage_outputs.append(StageOutput(
                        stage=stage_num, name=stage_name,
                        result=StageResult.SKIP, score=0.85,
                        details=f"Fast-track: Stage 3+4 overwhelming, {bypass_msgs.get(stage_num, 'AI bypassed')}",
                    ))
                    continue

            if quick and needs_network:
                continue

            # NXDOMAIN: skip all network stages (domain truly doesn't exist)
            if dns_status == "nxdomain" and needs_network:
                stage_outputs.append(StageOutput(
                    stage=stage_num, name=stage_name,
                    result=StageResult.SKIP, score=0.50,
                    details=f"DNS NXDOMAIN — domain does not exist, skipping {stage_name}",
                ))
                continue

            try:
                if needs_network:
                    active_client = doh_client if doh_client else client
                    output = await stage_fn(url, active_client)
                else:
                    # Pass DNS status to Stage 1
                    kwargs = {"dns_status": dns_status} if stage_num == 1 else {}
                    output = stage_fn(url, **kwargs)
            except Exception as e:
                output = StageOutput(
                    stage=stage_num, name=stage_name,
                    result=StageResult.SKIP, score=0.5,
                    details=f"Error: {e}",
                )
            stage_outputs.append(output)

            if output.result == StageResult.FAIL and stage_num >= 1:
                continue

        # ── Compute base confidence ───────────────────────────────────
        confidence = self._compute_confidence(stage_outputs)

        # ── Existing floors (unchanged) ───────────────────────────────
        s3 = next((s for s in stage_outputs if s.stage == 3), None)
        s4 = next((s for s in stage_outputs if s.stage == 4), None)
        s1 = next((s for s in stage_outputs if s.stage == 1), None)
        s5 = next((s for s in stage_outputs if s.stage == 5), None)
        s6 = next((s for s in stage_outputs if s.stage == 6), None)
        s7 = next((s for s in stage_outputs if s.stage == 7), None)

        # Fast-track floor
        if s3 and s4 and s3.score > 0.95 and s4.score > 0.90:
            confidence = max(confidence, 0.85)

        # AI GAMBLING floor
        if (s5 and s5.score >= 0.85) or (s6 and s6.score >= 0.85):
            confidence = max(confidence, 0.60)

        # Rule Verifier floor
        if s7 and s7.score >= 0.80:
            logger.info("Rule Verifier floor applied (Stage 7=%.2f)", s7.score)
            confidence = max(confidence, 0.65)

        # Content bridge floor
        if s3 and s3.score >= 0.65:
            s5_unavail = s5 and s5.result == StageResult.SKIP and "dns" not in (s5.details or "")
            s6_unavail = s6 and s6.result == StageResult.SKIP and "dns" not in (s6.details or "")
            if s5_unavail and s6_unavail:
                logger.info("Content bridge floor applied (Stage 3=%.2f)", s3.score)
                confidence = max(confidence, 0.65)

        # Visual timeout floor
        if s3 and s3.score >= 0.80 and s5 and s5.score >= 0.50:
            s6_skip = s6 and s6.result == StageResult.SKIP
            if s6_skip:
                logger.info("Visual timeout floor applied (Stage 3=%.2f, Stage 5=%.2f)", s3.score, s5.score)
                confidence = max(confidence, 0.50)

        # Content + Rule Verifier floor
        if s3 and s3.score >= 0.80 and s7 and s7.score >= 0.50:
            logger.info("Content+RuleVerifier floor applied (Stage 3=%.2f, Stage 7=%.2f)", s3.score, s7.score)
            confidence = max(confidence, 0.65)

        # Multi-stage convergence floor
        if s1 and s1.score >= 0.30 and s3 and s3.score >= 0.40 and s7 and s7.score >= 0.40:
            logger.info("Multi-stage convergence floor applied (Stage 1=%.2f, 3=%.2f, 7=%.2f)", s1.score, s3.score, s7.score)
            confidence = max(confidence, 0.65)

        # Stage 3 + Stage 7 moderate convergence
        if s3 and s3.score >= 0.60 and s7 and s7.score >= 0.50:
            logger.info("Stage3+Stage7 moderate convergence floor applied")
            confidence = max(confidence, 0.60)

        # Stage 7 strong alone
        if s7 and s7.score >= 0.70:
            logger.info("Stage 7 strong alone floor applied")
            confidence = max(confidence, 0.60)

        # ── NEW: DNS blocked floor ────────────────────────────────────
        if dns_status == "blocked" or dns_result.get("signal", 0) >= 0.15:
            # If DNS is blocked AND Stage 1 found any signal → GAMBLING
            if s1 and s1.score >= 0.10:
                logger.info(
                    "DNS blocked floor applied (dns_status=%s, Stage 1=%.2f)",
                    dns_status, s1.score,
                )
                confidence = max(confidence, 0.55)

        # ── NEW: NXDOMAIN floor ────────────────────────────────────────
        # Domain doesn't exist but URL has gambling indicators
        # Likely a taken-down/expired gambling domain
        if dns_status == "nxdomain" and s1 and s1.score >= 0.10:
            logger.info(
                "NXDOMAIN floor applied (Stage 1=%.2f)",
                s1.score,
            )
            confidence = max(confidence, 0.50)

        status = self._classify(confidence)
        normalized_url = stage_outputs[0].details if stage_outputs else url
        return ValidationResult(
            url=url, normalized_url=normalized_url or url,
            status=status, confidence=confidence, stages=stage_outputs,
        )

    # ── Batch / sync helpers ──────────────────────────────────────────
    async def run_batch(
        self, urls: list[str], quick: bool = False,
        max_concurrent: int = 10
    ) -> list[ValidationResult]:
        sem = asyncio.Semaphore(max_concurrent)

        async def _run_one(url: str) -> ValidationResult:
            async with sem:
                async with httpx.AsyncClient() as client:
                    return await self.run_async(url, client, quick=quick)

        tasks = [_run_one(url) for url in urls]
        return await asyncio.gather(*tasks)

    def run(self, url: str) -> ValidationResult:
        return asyncio.run(self._run_sync(url))

    async def _run_sync(self, url: str) -> ValidationResult:
        async with httpx.AsyncClient() as client:
            return await self.run_async(url, client)

    def _compute_confidence(self, stages: list[StageOutput]) -> float:
        weights = {1: 0.12, 2: 0.08, 3: 0.20, 4: 0.14, 5: 0.20, 6: 0.20, 7: 0.15}
        total, weight_sum = 0.0, 0.0
        for s in stages:
            w = weights.get(s.stage, 0.1)
            if s.stage == 0:
                continue
            if s.result == StageResult.SKIP:
                continue
            total += s.score * w
            weight_sum += w
        return total / weight_sum if weight_sum > 0 else 0.0

    def _classify(self, confidence: float) -> ValidationStatus:
        if confidence >= 0.5:
            return ValidationStatus.GAMBLING
        return ValidationStatus.NOT_GAMBLING
