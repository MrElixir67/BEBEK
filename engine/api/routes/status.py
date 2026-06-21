"""Status tracking API routes.

GET /status/{token}  — Track submission status
"""

from fastapi import APIRouter, HTTPException

from engine.api.submission_store import store
from engine.core.validation.stage_explainer import explain_all_stages

router = APIRouter(tags=["status"])


@router.get("/status/{token}")
async def get_status(token: str):
    """Get submission status by token."""
    sub = await store.get(token)
    if not sub:
        raise HTTPException(404, "Submission not found")
    stages_data = (sub.get("result") or {}).get("stages", [])
    if stages_data:
        sub["explanation"] = explain_all_stages(stages_data)
    return sub
