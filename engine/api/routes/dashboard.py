"""Dashboard API routes.

GET  /stats   — Aggregate stats
GET  /shame   — "Still Active" board data
GET  /status  — Recent submissions
GET  /search  — Search by URL
"""

from fastapi import APIRouter, Query

from engine.api.submission_store import store

router = APIRouter(tags=["dashboard"])


@router.get("/stats")
async def get_stats():
    sub_stats = await store.get_stats()
    return {
        "domains_blocked": sub_stats["total"],
        "total": sub_stats["total"],
        "gambling": sub_stats["gambling"],
        "not_gambling": sub_stats["not_gambling"],
        "pending": sub_stats["pending"],
        "status": "operational",
    }


@router.get("/shame")
async def get_shame_board():
    """Domains that have been reported but are still alive."""
    domains = await store.get_shame(100)
    return {
        "total_shame": len(domains),
        "domains": domains,
    }


@router.get("/status")
async def get_recent(limit: int = Query(20, le=100)):
    subs = await store.get_recent(limit)
    return {"results": subs}
