"""Domain detail API routes.

GET  /domain/{domain_id}  — Evidence archive for a specific domain
GET  /domain?url=         — Evidence archive (query param, preferred for URLs)
GET  /search?q=           — Search domains
"""

from fastapi import APIRouter, HTTPException, Query

from engine.api.submission_store import store
from engine.core.validation.stage_explainer import explain_all_stages

router = APIRouter(tags=["domain"])


async def _lookup_domain(domain_id: str) -> dict | None:
    """Look up a domain by URL, token, or partial match."""
    from urllib.parse import unquote
    decoded = unquote(unquote(domain_id)) if "%3A" in domain_id or "%2F" in domain_id else domain_id

    if "://" in decoded:
        sub = await store.get_by_url(decoded)
        if sub:
            return sub

    if len(domain_id) == 32 and all(c in "0123456789abcdef" for c in domain_id):
        sub = await store.get(domain_id)
        if sub:
            return sub

    recent = await store.get_recent(200)
    for r in recent:
        if decoded in r.get("url", ""):
            return r
    return None


async def _enrich_sub(sub: dict) -> dict:
    stages_data = (sub.get("result") or {}).get("stages", [])
    explanation = explain_all_stages(stages_data)
    sub["explanation"] = explanation
    return sub


@router.get("/domain/{domain_id:path}")
async def get_domain(domain_id: str):
    """Get evidence archive for a validated domain (by path param)."""
    sub = await _lookup_domain(domain_id)
    if not sub:
        raise HTTPException(404, "Domain not found")
    return await _enrich_sub(sub)


@router.get("/domain")
async def get_domain_by_url(url: str = Query(..., description="URL to fetch domain detail for")):
    """Get evidence archive for a validated domain (by query param)."""
    sub = await _lookup_domain(url)
    if not sub:
        raise HTTPException(404, "Domain not found")
    return await _enrich_sub(sub)


@router.get("/search")
async def search_domains(q: str = Query("", description="Search query")):
    """Search domains by URL, operator, or registrar."""
    if not q:
        return {"results": [], "total": 0}
    results = await store.search(q, 50)
    return {
        "query": q,
        "results": results,
        "total": len(results),
    }
