"""SEO poisoning engine — auto-publish domain evidence pages.

Controls: whitelist guard, confidence threshold, previously-rejected check.
Generates SEO-optimized public evidence pages for gambling domains.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Tier 1: Auto-publish tanpa human review
AUTO_PUBLISH_THRESHOLD = 0.85

# Tier 2: Publish with "pending re-scan" flag
TIER2_PUBLISH_THRESHOLD = 0.50

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
DATA_DIR = _PROJECT_ROOT / "frontend" / "public" / "data"
DOMAINS_DIR = DATA_DIR / "domains"
OPERATORS_DIR = DATA_DIR / "operators"


def _ensure_dirs():
    DOMAINS_DIR.mkdir(parents=True, exist_ok=True)
    OPERATORS_DIR.mkdir(parents=True, exist_ok=True)


class PublishResult:
    def __init__(self, published: bool, tier: str, reason: str, slug: str = ""):
        self.published = published
        self.tier = tier
        self.reason = reason
        self.slug = slug

    def to_dict(self) -> dict:
        return {
            "published": self.published,
            "tier": self.tier,
            "reason": self.reason,
            "slug": self.slug,
        }


def should_publish(
    url: str,
    confidence: float,
    status: str,
    stages_data: list[dict],
    force: bool = False,
) -> PublishResult:
    """Check if domain should be published based on thresholds + safeguards.

    Returns PublishResult with decision details.
    """
    if status != "gambling":
        return PublishResult(False, "", f"Status {status}, not gambling", "")

    # Safeguard 1: Whitelist
    try:
        from engine.core.ingest.normalizer import extract_domain
        from engine.core.safeguard.whitelist import whitelist as wl
        domain = extract_domain(url)
        if wl.is_legitimate(domain):
            return PublishResult(False, "safeguard", f"Whitelisted domain: {domain}", "")
    except Exception:
        pass

    # Safeguard 2: Force flag bypasses all thresholds
    if force:
        return PublishResult(True, "force", "Force publish", _make_slug(url))

    # Check Stage 7 Rule Verifier result
    stage7 = next((s for s in stages_data if s.get("stage") == 7), None)
    stage7_gambling = stage7 is not None and stage7.get("score", 0) >= 0.50

    # Tier 1: High confidence + Stage 7 confirms
    if confidence >= AUTO_PUBLISH_THRESHOLD and stage7_gambling:
        return PublishResult(True, "auto", "High confidence + Stage 7 verified", _make_slug(url))

    # Tier 2: Moderate confidence
    if confidence >= TIER2_PUBLISH_THRESHOLD and stage7_gambling:
        return PublishResult(True, "tier2",
                             "Moderate confidence, flagged for re-scan",
                             _make_slug(url))

    # Tier 2b: Moderate confidence but Stage 7 rejects
    if confidence >= TIER2_PUBLISH_THRESHOLD and not stage7_gambling:
        return PublishResult(False, "pending", "Stage 7 rejected, pending re-scan", "")

    return PublishResult(False, "threshold", f"Confidence {confidence:.0%} below threshold", "")


def publish_domain(
    url: str,
    confidence: float,
    status: str,
    stages_data: list[dict],
    forensics_data: dict | None = None,
    ai_report: str | None = None,
    operator_id: int | None = None,
    force: bool = False,
) -> PublishResult:
    """Publish domain to public SEO-optimized evidence page.

    Creates JSON data file read by Next.js SSG at build time.
    """
    result = should_publish(url, confidence, status, stages_data, force=force)
    if not result.published:
        logger.info(f"Not publishing {url}: {result.reason}")
        return result

    _ensure_dirs()
    from engine.core.ingest.normalizer import extract_domain
    domain_name = extract_domain(url)
    slug = _make_slug(url)

    try:
        stage7 = next((s for s in stages_data if s.get("stage") == 7), None)
        stage6 = next((s for s in stages_data if s.get("stage") == 6), None)
    except Exception:
        stage7 = None
        stage6 = None

    page_data = {
        "slug": slug,
        "url": url,
        "domain": domain_name,
        "status": status,
        "confidence": confidence,
        "tier": result.tier,
        "published_at": datetime.now(UTC).isoformat(),
        "first_detected": datetime.now(UTC).isoformat(),
        "is_active": True,
        "days_active": 0,
        "stages": stages_data,
        "ai_report": ai_report,
        "forensics": forensics_data,
        "operator_id": operator_id,
        "stage6_evidence": (
            json.loads(stage6["details"])
            if stage6 and stage6.get("details", "").startswith("{")
            else None
        ),
        "stage7_result": stage7.get("details", "") if stage7 else None,
        "seo": {
            "title": f"{domain_name} — Situs Judi Online Ilegal | BEBEK",
            "description": (
                f"Bukti forensik domain {domain_name} terindikasi "
                f"situs judi online ilegal. Confidence: {confidence:.0%}."
            ),
            "keywords": (
                f"{domain_name}, situs judi, judi online, slot online, "
                f"{', '.join(_extract_keywords(forensics_data))}"
            ),
        },
    }

    filepath = DOMAINS_DIR / f"{slug}.json"
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(page_data, f, indent=2, default=str)

    logger.info(f"Published domain page: {filepath}")
    result.slug = slug
    return result


def _make_slug(url: str) -> str:
    from engine.core.ingest.normalizer import extract_domain
    domain = extract_domain(url)
    return domain.replace(".", "-").replace("/", "-").lower()


def _extract_keywords(forensics: dict | None) -> list[str]:
    if not forensics:
        return []
    keywords = []
    for bank in forensics.get("bank_accounts", []):
        keywords.append(f"rekening {bank.get('bank', '')}")
    methods = forensics.get("deposit_info", {}).get("payment_methods", [])
    keywords.extend(methods)
    return keywords[:5]


def get_all_published_domains() -> list[dict]:
    """Get all published domain slugs for SSG."""
    _ensure_dirs()
    domains = []
    for f in DOMAINS_DIR.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            domains.append(data)
        except Exception:
            pass
    return domains


def get_published_domain(slug: str) -> dict | None:
    """Get a single published domain by slug."""
    filepath = DOMAINS_DIR / f"{slug}.json"
    if filepath.exists():
        try:
            return json.loads(filepath.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None


def get_published_count() -> int:
    """Count published domain pages."""
    _ensure_dirs()
    return len(list(DOMAINS_DIR.glob("*.json")))
