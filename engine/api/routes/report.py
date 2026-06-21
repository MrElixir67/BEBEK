"""AI Report API routes.

POST /api/v1/report/ai  — Generate AI-powered forensic report
"""

import logging

from fastapi import APIRouter, HTTPException, Query

from engine.api.submission_store import store
from engine.core.ingest.normalizer import extract_domain
from engine.core.reporting.report_template import generate_report as gen_report
from engine.core.validation.engine import ValidationEngine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["report"])


@router.post("/report/ai")
async def generate_ai_report(
    url: str = Query(..., description="URL to generate AI report for"),
):
    """Generate a complete AI-powered forensic report in Bahasa Indonesia."""
    domain = extract_domain(url)

    # Try to get existing scan result first
    sub = await store.get_by_url(url)
    stages_data = []
    confidence = 0.0

    if sub and sub.get("result", {}).get("stages"):
        # Use cached result
        result_data = sub["result"]
        stages_data = result_data.get("stages", [])
        confidence = result_data.get("confidence", 0.0)
        logger.info(f"Using cached scan result for {url}")
    else:
        # Run fresh scan
        engine = ValidationEngine()
        validation_result = await engine.run_async(url)
        confidence = validation_result.confidence
        stages_data = [
            {"stage": s.stage, "name": s.name, "score": s.score, "details": s.details}
            for s in validation_result.stages
        ]

    if not stages_data:
        raise HTTPException(400, "No scan data available for this URL")

    report_text = gen_report(url, domain, confidence, stages_data)

    return {
        "url": url,
        "domain": domain,
        "confidence": confidence,
        "status": "GAMBLING" if confidence >= 0.5 else "NOT_GAMBLING",
        "report": report_text,
    }
