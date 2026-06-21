import httpx

from engine.core.validation.models import StageOutput, StageResult

NORMAL_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
GOOGLEBOT_UA = (
    "Mozilla/5.0 (compatible; Googlebot/2.1; "
    "+http://www.google.com/bot.html)"
)
INDONESIAN_UA = (
    "Mozilla/5.0 (Linux; Android 13; SM-A146U) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.6099.144 Mobile Safari/537.36"
)


async def _fetch_with_ua(client: httpx.AsyncClient, url: str, user_agent: str) -> str | None:
    try:
        resp = await client.get(
            url,
            headers={"User-Agent": user_agent},
            follow_redirects=True,
            timeout=8,
        )
        return resp.text
    except Exception:
        return None


def _compare_pages(a: str | None, b: str | None) -> tuple[float, list[str]]:
    if a is None or b is None:
        return 0.5, ["one or both pages unreachable"]
    signals = []
    a_len, b_len = len(a), len(b)
    if a_len == 0 and b_len == 0:
        return 0.5, ["both pages empty"]
    if a_len == 0 or b_len == 0:
        return 0.8, ["one page empty — suspicious"]
    ratio = min(a_len, b_len) / max(a_len, b_len)
    if ratio < 0.3:
        signals.append(f"very different page size ({ratio:.0%})")
        return 0.9, signals
    elif ratio < 0.7:
        signals.append(f"moderately different page size ({ratio:.0%})")
        return 0.6, signals
    else:
        signals.append(f"similar page size ({ratio:.0%})")
        return 0.5, signals


async def run_stage2(url: str, client: httpx.AsyncClient | None = None) -> StageOutput:
    """Stage 2 — Cloaking Detection (async)."""
    if client is None:
        async with httpx.AsyncClient() as c:
            return await run_stage2(url, c)

    normal_page = await _fetch_with_ua(client, url, NORMAL_UA)
    googlebot_page = await _fetch_with_ua(client, url, GOOGLEBOT_UA)

    score = 0.0
    all_signals = []

    ua_score, ua_signals = _compare_pages(normal_page, googlebot_page)
    score += ua_score
    all_signals.extend(ua_signals)

    if normal_page is not None:
        id_page = await _fetch_with_ua(client, url, INDONESIAN_UA)
        if id_page is not None:
            geo_score, geo_signals = _compare_pages(normal_page, id_page)
            score += geo_score
            all_signals.extend(geo_signals)
        else:
            score += 0.3
            all_signals.append("Indonesian UA blocked — suspicious")
    else:
        score += 0.5
        all_signals.append("page unreachable with normal UA")

    score = min(score / 2.0, 1.0)
    result = StageResult.PASS if score >= 0.3 else StageResult.FAIL
    details = "; ".join(all_signals) if all_signals else "no cloaking detected"

    return StageOutput(stage=2, name="Cloaking Detection", result=result, score=score, details=details)
