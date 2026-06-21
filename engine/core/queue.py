"""Redis + RQ queue for async scan processing."""

import logging
import threading
from datetime import UTC, datetime

from engine.config import settings

logger = logging.getLogger(__name__)

_redis = None
_queue = None
_lock = threading.Lock()


def get_redis():
    global _redis
    if _redis is None:
        with _lock:
            if _redis is None:
                import redis as _redis_mod
                _redis = _redis_mod.from_url(settings.redis_url, decode_responses=False)
    return _redis


def get_queue():
    global _queue
    if _queue is None:
        with _lock:
            if _queue is None:
                from rq import Queue
                _queue = Queue(settings.rq_queue_name, connection=get_redis())
    return _queue


def enqueue_scan(domain_id: int, url: str) -> str | None:
    """Enqueue a domain scan job. Returns job ID or None."""
    try:
        q = get_queue()
        job = q.enqueue(
            "engine.core.queue.run_scan",
            domain_id,
            url,
            job_timeout=300,
            result_ttl=86400,
        )
        logger.info("Enqueued scan job %s for domain %d (%s)", job.id, domain_id, url)
        return job.id
    except Exception as e:
        logger.error("Failed to enqueue scan: %s", e)
        return None


def run_scan(domain_id: int, url: str) -> dict:
    """Run full validation pipeline (called by RQ worker)."""
    import asyncio
    import json

    from sqlalchemy import select

    from engine.storage.database import async_session
    from engine.storage.models import Domain

    logger.info("Worker processing domain %d: %s", domain_id, url)

    async def _run():
        engine = None
        try:
            from engine.core.validation.engine import ValidationEngine
            engine = ValidationEngine()
            result = await engine.run_async(url)
        except Exception as e:
            logger.error("Validation failed for %s: %s", url, e)
            return {"error": str(e)}

        confidence = result.confidence
        status = "gambling" if result.status.value == "GAMBLING" else "not_gambling"

        stages_data = [
            {
                "stage": s.stage, "name": s.name, "score": s.score,
                "details": s.details, "result": s.result.value,
            }
            for s in result.stages
        ]

        # Safeguard: whitelist override
        if status == "gambling":
            try:
                from engine.core.ingest.normalizer import extract_domain
                from engine.core.safeguard.whitelist import whitelist
                domain_name = extract_domain(url)
                if whitelist.is_legitimate(domain_name):
                    status = "not_gambling"
                    confidence = 0.0
            except Exception:
                pass

        # Auto-label for training data (after final status decision)
        try:
            from engine.core.training.auto_label import on_scan_complete as auto_label
            evidence_path = ""
            stage6 = next((s for s in result.stages if s.stage == 6), None)
            if stage6:
                try:
                    det = json.loads(stage6.details)
                    evidence_path = det.get("evidence_path", "")
                except Exception:
                    pass
            auto_label(
                url=url,
                status=status,
                confidence=confidence,
                stages=result.stages,
                evidence_path=evidence_path or None,
                whitelist_override=(status == "not_gambling" and confidence == 0.0),
            )
        except Exception as e:
            logger.warning("Auto-label failed: %s", e)

        # Report template (no AI)
        report_text = None
        try:
            from engine.core.ingest.normalizer import extract_domain
            from engine.core.reporting.report_template import generate_report
            domain_name = extract_domain(url)
            report_text = generate_report(url, domain_name, confidence, stages_data)
        except Exception as e:
            logger.warning("Report generation failed: %s", e)

        # Forensics extraction
        forensics_data = None
        if status == "gambling":
            try:
                from engine.core.evidence.extractor import extract_all
                from engine.core.evidence.forensic_fetch import fetch_rendered_html
                html = await fetch_rendered_html(url)
                if html:
                    forensics_data = extract_all(html)
            except Exception as e:
                logger.warning("Forensics extraction failed: %s", e)

        # Persist to DB
        async with async_session() as session:
            stmt = select(Domain).where(Domain.id == domain_id)
            result = await session.execute(stmt)
            domain = result.scalar_one_or_none()
            if not domain:
                return {"error": "Domain not found"}

            domain.status = status
            domain.confidence_score = confidence
            domain.processed_at = datetime.now(UTC)
            domain.stages_result = json.dumps(stages_data, default=str)
            if report_text:
                domain.ai_report = report_text
            if forensics_data:
                domain.forensics = json.dumps(forensics_data, default=str)
            await session.commit()

            # Save screenshot evidence
            stage6 = next((s for s in result.stages if s.stage == 6), None)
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
                except Exception:
                    pass

            # Persist forensic evidence
            if forensics_data:
                try:
                    from engine.storage.models import ForensicEvidence
                    from engine.storage.repositories import ForensicEvidenceRepo
                    fe_items = []
                    for bank in forensics_data.get("bank_accounts", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id,
                            evidence_type="bank_account",
                            label=bank.get("bank", "UNKNOWN"),
                            value=bank["number"],
                            confidence=bank.get("confidence", 0.7),
                            source="extractor",
                        ))
                    for phone in forensics_data.get("phones", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id,
                            evidence_type="whatsapp",
                            label=phone.get("type", "phone"),
                            value=phone["value"],
                            confidence=phone.get("confidence", 0.7),
                            source="extractor",
                        ))
                    for tg in forensics_data.get("telegram", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id,
                            evidence_type="telegram",
                            label="telegram",
                            value=tg["value"],
                            confidence=tg.get("confidence", 0.9),
                            source="extractor",
                        ))
                    for em in forensics_data.get("emails", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id,
                            evidence_type="email",
                            label=em.get("label", "general"),
                            value=em["value"],
                            confidence=em.get("confidence", 0.9),
                            source="extractor",
                        ))
                    for ew in forensics_data.get("ewallets", []):
                        fe_items.append(ForensicEvidence(
                            domain_id=domain.id,
                            evidence_type="ewallet",
                            label=ew.get("provider", "UNKNOWN"),
                            value=ew["number"],
                            confidence=ew.get("confidence", 0.8),
                            source="extractor",
                        ))
                    if fe_items:
                        await ForensicEvidenceRepo.bulk_create(session, fe_items)

                    # Chain of custody
                    from engine.core.evidence.custody import add_entry as custody_add, sanitize_domain
                    from engine.config import settings
                    from pathlib import Path
                    domain_slug = sanitize_domain(url)
                    fe_path = f"forensics_{domain_slug}.json"
                    ev_dir = settings.DATA_DIR / "evidence" / domain_slug
                    ev_dir.mkdir(parents=True, exist_ok=True)
                    fe_filepath = ev_dir / fe_path
                    with open(fe_filepath, "w", encoding="utf-8") as f:
                        json.dump(forensics_data, f, indent=2, default=str)
                    custody_add(domain_slug, fe_path, "forensics_extraction")
                except Exception:
                    pass

        # Operator clustering — run inline since asyncio.run destroys event loop
        try:
            await _run_clustering(domain_id)
        except Exception:
            pass

        return {"status": status, "confidence": confidence}

    return asyncio.run(_run())


async def _run_clustering(domain_id: int):
    try:
        from engine.core.intelligence.operator_cluster import cluster_domain
        await cluster_domain(domain_id)
    except Exception:
        pass


def get_queue_stats() -> dict:
    """Get queue statistics for health endpoint."""
    try:
        q = get_queue()
        return {
            "pending": len(q),
            "failed": q.failed_job_registry.count,
            "started": q.started_job_registry.count,
        }
    except Exception as e:
        return {"pending": 0, "failed": 0, "started": 0, "error": str(e)}


def check_redis_health() -> dict:
    """Check Redis connection health."""
    try:
        r = get_redis()
        r.ping()
        info = r.info()
        return {
            "connected": True,
            "used_memory": info.get("used_memory_human", "unknown"),
            "uptime_days": info.get("uptime_in_days", 0),
        }
    except Exception as e:
        return {"connected": False, "error": str(e)}


def start_worker(burst: bool = False):
    """Start RQ worker (blocking — for CLI)."""
    from rq import Connection, Worker
    with Connection(get_redis()):
        w = Worker([get_queue()])
        w.work(burst=burst)
