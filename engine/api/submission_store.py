"""Persistent submission store backed by PostgreSQL.

Replaces the original in-memory store. All operations are async.
Uses the Domain model directly for storage.
"""

import asyncio
import json
import logging
import secrets
from datetime import UTC, datetime
from pathlib import Path

from engine.core.ingest.normalizer import extract_domain, normalize_url
from engine.core.queue import enqueue_scan
from engine.core.validation.engine import ValidationEngine
from engine.storage.database import async_session
from engine.storage.models import Domain, ForensicEvidence

logger = logging.getLogger(__name__)


class RateLimiter:
    """In-memory rate limiter per IP (kept in-memory for speed)."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 3600):
        self.max_requests = max_requests
        self.window = window_seconds
        self._entries: dict[str, list[float]] = {}

    def is_allowed(self, ip: str) -> tuple[bool, int]:
        import time
        now = time.time()
        cutoff = now - self.window
        if ip not in self._entries:
            self._entries[ip] = []
        self._entries[ip] = [t for t in self._entries[ip] if t > cutoff]
        remaining = self.max_requests - len(self._entries[ip])
        if remaining <= 0:
            return False, 0
        return True, remaining

    def record(self, ip: str) -> None:
        import time
        if ip not in self._entries:
            self._entries[ip] = []
        self._entries[ip].append(time.time())


class SubmissionStore:
    """Persistent submission store using PostgreSQL."""

    def __init__(self):
        self.rate_limiter = RateLimiter()

    async def create(self, url: str, ip: str, email: str = "") -> tuple[dict | None, str | None]:
        """Create a new submission. Returns (domain_dict, error_message)."""
        allowed, remaining = self.rate_limiter.is_allowed(ip)
        if not allowed:
            return None, "Rate limit exceeded. Try again later."

        normalized = normalize_url(url)
        token = secrets.token_hex(16)

        async with async_session() as session:
            from sqlalchemy import select
            try:
                existing = await session.execute(
                    select(Domain).where(Domain.url == normalized)
                )
                domain = existing.scalar_one_or_none()
            except Exception:
                from engine.storage.database import init_db
                await init_db()
                existing = await session.execute(
                    select(Domain).where(Domain.url == normalized)
                )
                domain = existing.scalar_one_or_none()
            if domain:
                token = domain.token or token
                if not domain.token:
                    domain.token = token
                    await session.commit()
            else:
                domain = Domain(
                    url=normalized,
                    token=token,
                    status="pending",
                    submission_email=email,
                    submission_ip=ip,
                )
                session.add(domain)
                await session.commit()
                await session.refresh(domain)

        self.rate_limiter.record(ip)

        # Enqueue scan via Redis queue (non-blocking)
        job_id = None
        try:
            job_id = enqueue_scan(domain.id, normalized)
        except Exception:
            job_id = None

        if job_id:
            return {
                "token": token,
                "url": normalized,
                "status": "pending",
                "domain_id": domain.id,
            }, None
        else:
            # Queue unavailable — run scan synchronously
            logger.info("Queue unavailable, running sync scan for %s", normalized)
            try:
                result = await self.process(token)
                if result:
                    result["domain_id"] = domain.id
                    return result, None
                logger.warning("Sync scan returned no result for %s", normalized)
                return {
                    "token": token,
                    "url": normalized,
                    "status": "pending",
                    "domain_id": domain.id,
                }, None
            except Exception as e:
                logger.error("Sync scan failed for %s: %s", normalized, e)
                return {
                    "token": token,
                    "url": normalized,
                    "status": "pending",
                    "domain_id": domain.id,
                }, None

    async def get(self, token: str) -> dict | None:
        async with async_session() as session:
            from sqlalchemy import select
            stmt = select(Domain).where(Domain.token == token)
            result = await session.execute(stmt)
            domain = result.scalar_one_or_none()
            if not domain:
                return None
            return self._domain_to_dict(domain)

    async def get_by_url(self, url: str) -> dict | None:
        normalized = normalize_url(url)
        async with async_session() as session:
            from sqlalchemy import select
            stmt = select(Domain).where(Domain.url == normalized)
            result = await session.execute(stmt)
            domain = result.scalar_one_or_none()
            if not domain:
                return None
            return self._domain_to_dict(domain)

    async def process(self, token: str, force_rescan: bool = False) -> dict | None:
        async with async_session() as session:
            from sqlalchemy import select
            stmt = select(Domain).where(Domain.token == token)
            result = await session.execute(stmt)
            domain = result.scalar_one_or_none()
            if not domain:
                logger.warning("process() called for unknown token %s", token[:16])
                return None
            if not force_rescan and domain.status in ("gambling", "not_gambling"):
                logger.info("process() skipping already-scanned domain %s", token[:16])
                return await self.get(token)
            domain.status = "processing"
            await session.commit()

        engine = ValidationEngine()
        validation_result = await engine.run_async(domain.url, quick=False)

        confidence = validation_result.confidence
        status = "gambling" if validation_result.status.value == "GAMBLING" else "not_gambling"

        stages_data = [
            {
                "stage": s.stage, "name": s.name, "score": s.score,
                "details": s.details, "result": s.result.value,
            }
            for s in validation_result.stages
        ]

        # Safeguard: whitelist override
        if status == "gambling":
            try:
                from engine.core.safeguard.whitelist import whitelist
                domain_name = extract_domain(domain.url)
                if whitelist.is_legitimate(domain_name):
                    status = "not_gambling"
                    confidence = 0.0
            except Exception as e:
                logger.warning("Whitelist check failed for %s: %s", domain.url, e)

        # Auto-label for training data
        try:
            from engine.core.training.auto_label import on_scan_complete as auto_label
            evidence_path = ""
            stage6 = next((s for s in validation_result.stages if s.stage == 6), None)
            if stage6:
                try:
                    det = json.loads(stage6.details)
                    evidence_path = det.get("evidence_path", "")
                except Exception as e:
                    logger.debug("Failed to parse stage6 details: %s", e)
            auto_label(
                url=domain.url,
                status=status,
                confidence=confidence,
                stages=validation_result.stages,
                evidence_path=evidence_path or None,
                whitelist_override=(status == "not_gambling" and confidence == 0.0),
            )
        except Exception as e:
            logger.warning("Auto-label failed for %s: %s", domain.url, e)

        # Report template
        ai_report_text = None
        try:
            from engine.core.reporting.report_template import generate_report as gen_report
            domain_name = extract_domain(domain.url)
            ai_report_text = gen_report(domain.url, domain_name, confidence, stages_data)
        except Exception as e:
            logger.warning("Report generation failed for %s: %s", domain.url, e)

        # Forensics extraction — reuse stage 6 html if available to avoid double fetch
        forensics_data = None
        if status == "gambling":
            stage6_html = None
            if stage6:
                try:
                    det = json.loads(stage6.details)
                    stage6_html = det.get("html")
                except Exception:
                    pass
            try:
                from engine.core.evidence.extractor import extract_all
                if stage6_html:
                    forensics_data = extract_all(stage6_html)
                else:
                    from engine.core.evidence.forensic_fetch import fetch_rendered_html
                    html = await fetch_rendered_html(domain.url)
                    if html:
                        forensics_data = extract_all(html)
            except Exception as e:
                logger.warning("Forensics extraction failed for %s: %s", domain.url, e)

        async with async_session() as session:
            from sqlalchemy import select
            stmt = select(Domain).where(Domain.token == token)
            result = await session.execute(stmt)
            domain = result.scalar_one_or_none()
            if not domain:
                logger.error("Domain not found during process update for token %s", token[:16])
                return None

            domain.status = status
            domain.confidence_score = confidence
            domain.processed_at = datetime.now(UTC)
            domain.stages_result = json.dumps(stages_data, default=str)
            if ai_report_text:
                domain.ai_report = ai_report_text
            if forensics_data:
                domain.forensics = json.dumps(forensics_data, default=str)
            await session.commit()

            # Save screenshot evidence from Stage 6
            stage6 = next((s for s in validation_result.stages if s.stage == 6), None)
            if stage6 and stage6.score >= 0.5:
                try:
                    det = json.loads(stage6.details)
                    path = det.get("evidence_path", "")
                    sha = det.get("evidence_sha256", "")
                    if path and sha:
                        from engine.storage.repositories import EvidenceRepo
                        await EvidenceRepo.create(
                            session,
                            domain_id=domain.id,
                            type_="screenshot",
                            path=path,
                            sha256=sha,
                        )
                except (json.JSONDecodeError, KeyError, Exception) as e:
                    logger.debug("Failed to save screenshot evidence: %s", e)

            # Persist forensic evidence to DB
            if forensics_data:
                try:
                    from engine.storage.repositories import ForensicEvidenceRepo
                    fe_items = []
                    for bank in forensics_data.get("bank_accounts", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id, evidence_type="bank_account",
                            label=bank.get("bank", "UNKNOWN"), value=bank["number"],
                            confidence=bank.get("confidence", 0.7), source="extractor",
                        ))
                    for phone in forensics_data.get("phones", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id, evidence_type="whatsapp",
                            label=phone.get("type", "phone"), value=phone["value"],
                            confidence=phone.get("confidence", 0.7), source="extractor",
                        ))
                    for tg in forensics_data.get("telegram", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id, evidence_type="telegram",
                            label="telegram", value=tg["value"],
                            confidence=tg.get("confidence", 0.9), source="extractor",
                        ))
                    for em in forensics_data.get("emails", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id, evidence_type="email",
                            label=em.get("label", "general"), value=em["value"],
                            confidence=em.get("confidence", 0.9), source="extractor",
                        ))
                    for ew in forensics_data.get("ewallets", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id, evidence_type="ewallet",
                            label=ew.get("provider", "UNKNOWN"), value=ew["number"],
                            confidence=ew.get("confidence", 0.8), source="extractor",
                        ))
                    if fe_items:
                        await ForensicEvidenceRepo.bulk_create(session, fe_items)
                except Exception as e:
                    logger.warning("Failed to persist forensic evidence: %s", e)

            # Chain of custody — write to file first, then record hash
            if forensics_data:
                try:
                    from engine.core.evidence.custody import add_entry as custody_add, sanitize_domain
                    from engine.config import settings
                    domain_slug = sanitize_domain(domain.url)
                    fe_path = f"forensics_{domain_slug}.json"
                    ev_dir = settings.DATA_DIR / "evidence" / domain_slug
                    ev_dir.mkdir(parents=True, exist_ok=True)
                    fe_filepath = ev_dir / fe_path
                    json_str = json.dumps(forensics_data, indent=2, default=str)
                    with open(fe_filepath, "w", encoding="utf-8") as f:
                        f.write(json_str)
                    custody_add(domain_slug, fe_path, "forensics_extraction")
                except Exception as e:
                    logger.warning("Chain of custody failed: %s", e)

            # Operator clustering (async, non-blocking)
            try:
                clustering_task = asyncio.create_task(_run_clustering(domain.id))
                asyncio.shield(clustering_task)
            except Exception as e:
                logger.debug("Failed to schedule clustering: %s", e)

        return await self.get(token)

    async def get_recent(self, limit: int = 20) -> list[dict]:
        async with async_session() as session:
            from sqlalchemy import desc, select
            stmt = select(Domain).order_by(desc(Domain.first_seen)).limit(limit)
            result = await session.execute(stmt)
            domains = result.scalars().all()
            return [self._domain_to_dict(d) for d in domains]

    async def get_stats(self) -> dict[str, int]:
        async with async_session() as session:
            from sqlalchemy import func, select
            total = await session.scalar(select(func.count(Domain.id)))
            gambling = await session.scalar(
                select(func.count(Domain.id)).where(Domain.status == "gambling")
            )
            not_gambling = await session.scalar(
                select(func.count(Domain.id)).where(Domain.status == "not_gambling")
            )
            pending = await session.scalar(
                select(func.count(Domain.id)).where(Domain.status.in_(["pending", "processing"]))
            )
        return {
            "total": total or 0,
            "gambling": gambling or 0,
            "not_gambling": not_gambling or 0,
            "pending": pending or 0,
        }

    async def search(self, q: str, limit: int = 50) -> list[dict]:
        async with async_session() as session:
            from sqlalchemy import select
            stmt = select(Domain).where(Domain.url.ilike(f"%{q}%")).limit(limit)
            result = await session.execute(stmt)
            domains = result.scalars().all()
            return [self._domain_to_dict(d) for d in domains]

    async def get_shame(self, limit: int = 100) -> list[dict]:
        async with async_session() as session:
            from sqlalchemy import desc, select
            stmt = (
                select(Domain)
                .where(Domain.status == "gambling")
                .order_by(desc(Domain.last_active).nullslast())
                .limit(limit)
            )
            result = await session.execute(stmt)
            domains = result.scalars().all()
            result_list = []
            for d in domains:
                first_seen = d.first_seen
                if first_seen and first_seen.tzinfo is None:
                    first_seen = first_seen.replace(tzinfo=UTC)
                result_list.append({
                    "domain": d.url,
                    "reported_at": first_seen.isoformat() if first_seen else "",
                    "days_active": (datetime.now(UTC) - first_seen).days if first_seen else 0,
                    "confidence": d.confidence_score,
                })
            return result_list

    def _domain_to_dict(self, domain: Domain) -> dict:
        stages = []
        if domain.stages_result:
            try:
                stages = json.loads(domain.stages_result)
            except (json.JSONDecodeError, TypeError):
                pass

        first_seen = domain.first_seen
        if first_seen and first_seen.tzinfo is None:
            first_seen = first_seen.replace(tzinfo=UTC)
        processed_at = domain.processed_at
        if processed_at and processed_at.tzinfo is None:
            processed_at = processed_at.replace(tzinfo=UTC)

        forensics = None
        if domain.forensics:
            try:
                forensics = json.loads(domain.forensics)
            except (json.JSONDecodeError, TypeError):
                pass

        return {
            "url": domain.url,
            "token": domain.token,
            "status": domain.status,
            "confidence": domain.confidence_score,
            "created_at": first_seen.isoformat() if first_seen else "",
            "processed_at": processed_at.isoformat() if processed_at else "",
            "ai_report": getattr(domain, "ai_report", None),
            "forensics": forensics,
            "result": {
                "status": domain.status,
                "confidence": domain.confidence_score,
                "stages": stages,
            },
        }


async def _run_clustering(domain_id: int):
    try:
        from engine.core.intelligence.operator_cluster import cluster_domain
        await cluster_domain(domain_id)
    except Exception:
        pass


store = SubmissionStore()
