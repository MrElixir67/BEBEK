"""Stage 5 — Local ML Classifier using TF-IDF + Logistic Regression.

Fully offline, zero API calls. Falls back to neutral score if model not trained.
"""

import httpx
from bs4 import BeautifulSoup

from engine.core.validation.ml_classifier import classify_local
from engine.core.validation.models import StageOutput, StageResult
from engine.core.validation.stage3_content import USER_AGENT


async def _fetch_page(client: httpx.AsyncClient, url: str) -> tuple[str | None, str | None]:
    """Returns (html, error_type). error_type is None on success."""
    cache = getattr(client, '_html_cache', None)
    if cache and url in cache:
        return cache[url], None
    try:
        resp = await client.get(url, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=8)
        html = resp.text
        if cache is not None:
            cache[url] = html
        return html, None
    except httpx.ConnectError as e:
        err_str = str(e).lower()
        if "resolve" in err_str or "dns" in err_str or "nodename" in err_str:
            return None, "dns_failure"
        return None, "connection_error"
    except httpx.TimeoutException:
        return None, "timeout"
    except httpx.HTTPStatusError:
        return None, "http_error"
    except Exception:
        return None, "unknown"


async def run_stage5(url: str, client: httpx.AsyncClient | None = None) -> StageOutput:
    if client is None:
        async with httpx.AsyncClient() as c:
            return await run_stage5(url, c)

    html, err = await _fetch_page(client, url)
    if not html:
        err_type = err or "fetch_failed"
        return StageOutput(
            stage=5,
            name="ML Classifier",
            result=StageResult.SKIP,
            score=0.50,
            details=f"Failed to fetch page ({err_type}) — ML classification skipped",
        )

    soup = BeautifulSoup(html, "lxml")
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    meta_desc = (meta_tag.get("content", "") or "").strip() if meta_tag else ""
    visible_text = soup.get_text(separator=" ", strip=True)

    words = visible_text.split()
    if len(words) > 500:
        visible_text = " ".join(words[:500])

    combined = f"{title} {meta_desc} {visible_text}".strip()
    if not combined:
        return StageOutput(
            stage=5,
            name="ML Classifier",
            result=StageResult.SKIP,
            score=0.50,
            details="No text content found on page",
        )

    result = await classify_local(combined)
    status = result["status"]

    if status == "no_model":
        return StageOutput(
            stage=5,
            name="ML Classifier",
            result=StageResult.SKIP,
            score=0.50,
            details="Model belum di-training. Jalankan: python -m engine ml train",
        )

    if result["result"] == "GAMBLING":
        return StageOutput(
            stage=5,
            name="ML Classifier",
            result=StageResult.PASS,
            score=result["score"],
            details=f"Local ML classified as GAMBLING (confidence: {result['score']:.0%})",
        )

    return StageOutput(
        stage=5,
        name="ML Classifier",
        result=StageResult.FAIL,
        score=result["score"],
        details=f"Local ML classified as NOT_GAMBLING (confidence: {1.0 - result['score']:.0%})",
    )
