import logging
import re

import httpx
from bs4 import BeautifulSoup

from engine.core.validation.models import StageOutput, StageResult

logger = logging.getLogger(__name__)

GAMBLING_KEYWORDS_WEIGHTED = {
    "slot": 0.3, "togel": 0.3, "casino": 0.3, "poker": 0.2,
    "betting": 0.2, "sabung ayam": 0.3, "tembak ikan": 0.3,
    "fish game": 0.2, "mahjong": 0.2, "pragmatic": 0.3,
    "pg soft": 0.2, "hoki": 0.1, "gacor": 0.35, "maxwin": 0.35,
    "scatter": 0.35, "roulette": 0.3, "baccarat": 0.3,
    "blackjack": 0.3, "sicbo": 0.3, "slot online": 0.4,
    "daftar slot": 0.4, "deposit": 0.1, "withdraw": 0.1,
    "wd": 0.15, "bonus": 0.05, "jackpot": 0.4,
    "bandar": 0.2, "agen": 0.05, "taruhan": 0.2,
    "judionline": 0.3, "judi online": 0.3,
    "wild": 0.3, "freespin": 0.3, "free spin": 0.3,
    "zeus": 0.3, "sweet bonanza": 0.3,
    "gates of olympus": 0.3, "starlight princess": 0.3,
    "spadegaming": 0.3, "habanero": 0.3, "microgaming": 0.3,
    "rtp live": 0.35, "rtp slot": 0.35,
    # Additional providers
    "sbobet": 0.35, "sbotop": 0.30, "ibcbet": 0.30,
    "maxbet": 0.30, "wm casino": 0.30, "playtech": 0.30,
    "joker123": 0.30, "joker gaming": 0.30, "hacksaw": 0.30,
    "no limit city": 0.30, "red tiger": 0.30,
    "cq9": 0.25, "jdb": 0.25, "idn poker": 0.30,
    "idnplay": 0.30, "ion casino": 0.30, "evolution gaming": 0.30,
    # Additional game names
    "mpo": 0.25, "sultan": 0.20,
    "olympus": 0.30, "bonanza": 0.30, "starlight": 0.25,
    "gates": 0.25, "sweet": 0.20, "mahjong ways": 0.30,
    "kakek": 0.20, "kakek zeus": 0.30,
    # Indonesian gambling site terms
    "situs slot": 0.40, "situs togel": 0.40,
    "link slot": 0.35, "link alternatif": 0.30,
    "agen slot": 0.30, "bandar slot": 0.35,
    "bandar togel": 0.35, "bandar online": 0.25,
    "slot gacor": 0.40, "pola gacor": 0.35,
    "pola slot": 0.30, "pola maxwin": 0.35,
    "gacor hari ini": 0.30, "gacor maxwin": 0.35,
    "winrate": 0.25, "r tp": 0.30,
    # Transaction & bonus
    "bonus new member": 0.35, "bonus member baru": 0.35,
    "bonus 100%": 0.30, "bonus 100": 0.20,
    "bonus harian": 0.25, "bonus mingguan": 0.20,
    "bonus rollingan": 0.30, "rollingan": 0.25,
    "cashback": 0.20, "bonus cashback": 0.25,
    "deposit pulsa": 0.35, "deposit dana": 0.35,
    "deposit ovo": 0.35, "deposit gopay": 0.35,
    "pulsa tanpa potongan": 0.35, "pulsa tanpa potong": 0.30,
    "minimal deposit": 0.25, "deposit minimal": 0.25,
    "deposit 10rb": 0.30, "deposit 25rb": 0.30,
    "deposit 50rb": 0.30, "bet murah": 0.25,
    "bet 100": 0.20, "bet 200": 0.20,
    "withdraw cepat": 0.25, "wd cepat": 0.25,
    "wd gacor": 0.30, "wd besar": 0.20,
    # Contact & support
    "live chat": 0.10, "customer service": 0.10,
    "cs 24 jam": 0.20, "cs 24jam": 0.20,
    "whatsapp": 0.10, "telegram": 0.10,
    # Registration
    "daftar sekarang": 0.20, "register sekarang": 0.20,
    "daftar gratis": 0.15, "daftar akun": 0.15,
    "buat akun": 0.10, "data hk": 0.25,
    "data sgp": 0.25, "prediksi": 0.15,
    # Game mechanics
    "jackpot progresif": 0.35, "jackpot terbesar": 0.30,
    "maxwin slot": 0.35, "maxwin hari ini": 0.30,
    "auto spin": 0.20, "auto spins": 0.20,
    "turbo spin": 0.20, "buy spin": 0.25,
    "buy free spin": 0.30, "buy freespin": 0.30,
    "scatter hitam": 0.35, "scatter merah": 0.30,
    "scatter kuning": 0.25,
    # Server / VPN
    "server thailand": 0.30, "server kamboja": 0.30,
    "server myanmar": 0.25, "server vietnam": 0.25,
    "server filipina": 0.25, "server luar": 0.20,
    "server pro": 0.20, "vpn slot": 0.25,
    "akun thailand": 0.30, "akun pro": 0.25,
    "akun kamboja": 0.25, "akun vip": 0.20,
    # Common gambling infrastructure
    "nexus": 0.15, "nexus engine": 0.25,
    "engine slot": 0.25, "platform slot": 0.20,
}

STRUCTURAL_INDICATORS = [
    (r"(?:login|signin|masuk)", 0.15, "login form"),
    (r"(?:register|daftar|signup)", 0.15, "registration form"),
    (r"(?:deposit|setor|top.?up)", 0.2, "deposit form"),
    (r"(?:withdraw|penarikan|wd)", 0.2, "withdrawal form"),
    (r"(?:customer.?service|cs|live.?chat|bantuan)", 0.1, "customer service"),
    (r"(?:bank\s+(?:bca|bri|bni|mandiri|permata|danamon|cimb))", 0.25, "bank transfer"),
    (r"(?:dana|gopay|ovo|shopeepay|linkaja|qris)", 0.2, "e-wallet payment"),
    (r"(?:bonus\s+(?:member|deposit|new|first|slot))", 0.15, "bonus offer"),
    (r"(?:minimal\s+(?:deposit|tarik|withdraw))", 0.15, "min transaction"),
    (r"(?:situs|bandar|agen)\s+(?:slot|togel|casino|poker)", 0.25, "gambling site reference"),
    (r"(?:slot|togel|casino|poker)\s+(?:online|gacor|terpercaya)", 0.20, "gambling type + qualifier"),
    (r"(?:daftar|register|join)\s+(?:sekarang|gratis|free)", 0.15, "call to register"),
    (r"(?:member\s+|new\s+)?bonus\s+(?:\d{2,3}%|member|deposit|slot|new)", 0.20, "bonus percentage"),
    (r"(?:pulsa\s+(?:tanpa\s+)?potongan|deposit\s+pulsa)", 0.25, "pulsa deposit"),
    (r"(?:data\s+(?:hk|sgp|sydney|korea|china)\b|keluaran\s+\w+)", 0.25, "togel data output"),
    (r"(?:buku\s+mimpi|tabel\s+mimpi|erek\s+erek)", 0.20, "togel dream book"),
    (r"(?:jadwal\s+?live\s+draw|live\s+draw|result\s+live)", 0.20, "live draw schedule"),
]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)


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


async def _fetch_page_playwright(url: str) -> tuple[str | None, str | None]:
    """Fallback: fetch page content via Playwright (handles JS-rendered sites)."""
    try:
        from engine.core.validation.browser import BrowserManager
        browser = BrowserManager()
        content = await browser.get_content(url)
        return content, None
    except Exception:
        return None, "playwright_error"


async def run_stage3(url: str, client: httpx.AsyncClient | None = None) -> StageOutput:
    """Stage 3 — Content Analysis (async)."""
    if client is None:
        async with httpx.AsyncClient() as c:
            return await run_stage3(url, c)

    html, err = await _fetch_page(client, url)
    if not html or len(html) < 200:
        html, err = await _fetch_page_playwright(url)

    if not html:
        err_type = err or "fetch_failed"
        details = f"Content fetch failed: {err_type}"
        return StageOutput(
            stage=3,
            name="Content Analysis",
            result=StageResult.SKIP,
            score=0.50,
            details=details,
        )

    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(separator=" ", strip=True).lower()
    title = soup.title.string.lower() if soup.title and soup.title.string else ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    meta_desc = (meta_tag.get("content", "") or "").lower() if meta_tag else ""

    total_text = f"{title} {meta_desc} {text}"
    signals = []
    score = 0.0

    for keyword, weight in GAMBLING_KEYWORDS_WEIGHTED.items():
        if keyword in total_text:
            score += weight
            signals.append(f"keyword: {keyword}")

    for pattern, weight, label in STRUCTURAL_INDICATORS:
        if re.search(pattern, total_text, re.IGNORECASE):
            score += weight
            signals.append(label)

    if "login" in total_text and "register" in total_text:
        score += 0.1
        signals.append("has both login & register")

    if any(kw in title for kw in ("slot", "togel", "casino")):
        score += 0.15
        signals.append(f"gambling in title: {title[:50]}")

    score = min(score, 1.0)
    details = "; ".join(signals[:10]) if signals else "no gambling content detected"
    if len(signals) > 10:
        details += f" (+{len(signals)-10} more)"

    # Stage 3B — Rule fallback for ambiguous/low-but-suspicious scores
    has_structural = any(sig in details for sig in ["login", "register", "deposit", "bank", "e-wallet"])
    if (0.15 <= score < 0.40) or (score < 0.25 and has_structural):
        fallback_score = await _rule_fallback(content=total_text, title=title)
        if fallback_score > score:
            logger.info(
                f"Stage 3B rule fallback applied: keyword score {score:.2f} -> {fallback_score:.2f}"
            )
            score = fallback_score
            details += " [3B: LLM fallback confirms gambling signals]"

    result = StageResult.PASS if score >= 0.3 else StageResult.FAIL
    return StageOutput(stage=3, name="Content Analysis", result=result, score=score, details=details)



async def _rule_fallback(content: str, title: str) -> float:
    """Rule-based deep content analysis when keyword scan is ambiguous."""
    import re

    text_lower = (title + " " + content).lower()

    strong_patterns = [
        r"(?:deposit|setor\s+dana|top\s*up)\s*(?:minimal|10rb|25rb|50rb|100rb)",
        r"(?:wd|withdraw|tarik\s+dana|cairkan)\s*(?:minimal|cepat|bebas)",
        r"(?:norek|no\.?\s*rek|nomor\s+rekening)\s*[:\.]\s*\d{8,18}",
        r"a/?n\s+\w{3,}",
        r"(?:transfer\s+ke|pembayaran\s+via)\s*(?:BCA|BNI|BRI|Mandiri)",
        r"bonus\s*(?:new\s+member|member\s+baru|deposit|100%)",
        r"rtp\s*(?:live|hari\s+ini|up\s+date|terbaru|terkini)",
        r"(?:slot|togel|casino|poker)\s*(?:gacor|maxwin|terpercaya|online)",
        # New strong patterns
        r"situs\s+(?:slot|togel|casino|poker|judol|judionline)\s+terpercaya",
        r"bandar\s+(?:slot|togel|casino|poker)\s+(?:online|terpercaya|resmi)",
        r"(?:daftar|register)\s+(?:sekarang|gratis|free)\s+(?:dan\s+)?(?:dapatkan|klaim)",
        r"(?:jackpot|maxwin)\s*(?:progresif|terbesar|hari\s+ini|ratusan\s+juta)",
        r"(?:bonus\s+)?(?:new\s+member|member\s+baru)\s*(?:100%|50%|20%)",
        r"(?:deposit|withdraw)\s*(?:24\s*jam|24jam|cepat|kilat|mudah)",
        r"(?:data|keluaran|pengeluaran)\s+(?:hk|sgp|sdy|sydney|korea|cambodia)",
        r"(?:pulsa\s+)?(?:tanpa\s+)?potongan\s*(?:tanpa\s+)?(?:potongan\s+)?pulsa",
        r"server\s+(?:thailand|kamboja|cambodia|myanmar|vietnam|filipina|pro)",
        r"minimal\s+(?:deposit|bet|taruhan|withdraw)\s*(?:rp\.?\s*)?\d{1,3}k?",
        r"(?:cs|live\s+chat|whatsapp|wa)\s*(?:24\s*jam|24jam|online|aktif)",
        r"(?:mpo|pkv|qq\s*online|domino\s*qq|bandar\s*q)",
        r"(?:slot|game)\s*(?:gacor|viral|terbaru|hits)\s*(?:hari\s+ini|tahun)",
        r"akun\s+(?:pro|thailand|kamboja|vip|maxwin|gacor)",
        r"(?:prediksi|bocoran)\s+(?:slot|togel|hk|sgp|sdy)",
        r"pola\s+(?:gacor|maxwin|slot|zeus|olympus|bonanza)",
    ]

    score_boost = 0.0
    for pattern in strong_patterns:
        if re.search(pattern, text_lower):
            score_boost += 0.08

    return min(score_boost, 0.60)
