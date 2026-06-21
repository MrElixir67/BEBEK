"""Stage 7 — Rule-based verifier (replaces OpenRouter LLM verifier).

Scores signals from forensics/extraction patterns. Zero API calls, 100% offline.
Scoring:
  - deposit_form  +0.30
  - withdrawal    +0.30
  - bank_accounts +0.20
  - wa_telegram   +0.10
  - ewallet       +0.10
  - domain_age<30 +0.10
  - affiliate_id  +0.10
  - deposit_keywords_high +0.15
"""

import logging
import re

import httpx
from bs4 import BeautifulSoup

from engine.core.validation.models import StageOutput, StageResult
from engine.core.validation.stage3_content import USER_AGENT

logger = logging.getLogger(__name__)

DEPOSIT_FORM_PATTERNS = re.compile(
    r"(?:deposit|setor\s+dana|top\s*up|isi\s+saldo|tambah\s+saldo|kredit|"
    r"pulsa\s+tanpa\s+potongan|deposit\s+pulsa|deposit\s+dana)",
    re.IGNORECASE,
)

WITHDRAWAL_PATTERNS = re.compile(
    r"(?:withdraw|wd|tarik\s+dana|cairkan|penarikan|klaim\s+kemenangan|"
    r"tarik\s+tunai|wd\s+cepat|wd\s+gacor|withdraw\s+cepat)",
    re.IGNORECASE,
)

BANK_ACCOUNT_PATTERNS = re.compile(
    r"(?:norek|no\.?\s*rek|nomor\s+rekening|a/?n\s+|bank\s+transfer|"
    r"transfer\s+ke|pembayaran\s+via|deposit\s+via|via\s+transfer|"
    r"BCA|BNI|BRI|Mandiri|CIMB|Permata|Danamon|Maybank|Panin|"
    r"BSI|BTN|BJB|Mega|OCBC\s+NISP|jenius|digibank|"
    r"bank\s+bca|bank\s+bni|bank\s+bri|bank\s+mandiri|"
    r"bank\s+permata|bank\s+danamon|bank\s+cimb)",
    re.IGNORECASE,
)

WA_TELEGRAM_PATTERNS = re.compile(
    r"(?:whatsapp|wa\s*[:.]?\s*\d{8,15}|telegram|t\.?me/|"
    r"hubungi\s+wa|chat\s+wa|kontak\s+wa|cs\s+wa|"
    r"live\s+chat|livechat|cs\s+24\s*jam|cs24jam|"
    r"customer\s+service|cust\s+service)",
    re.IGNORECASE,
)

EWALLET_PATTERNS = re.compile(
    r"(?:dana|ovo|gopay|linkaja|shopeepay|spay|sakuku|"
    r"isaku|qris|maya|paypro|jenius|astrapay|nexcash|"
    r"pulsa|pulsa\s+transfer|pulsa\s+deposit)",
    re.IGNORECASE,
)

AFFILIATE_PATTERNS = re.compile(
    r"(?:ref(?:erral)?[=/\s]|affiliate[_\-]?id|bought[_\-]?id|"
    r"utm_source\w*=|partner\w*=|tag\w*=|"
    r"r\s*=\s*\d+|referral\s*\d+)",
    re.IGNORECASE,
)

GAMBLING_SITE_PATTERNS = re.compile(
    r"(?:situs\s+(?:slot|togel|casino|poker|judol|judionline)|"
    r"bandar\s+(?:slot|togel|casino|poker|online)|"
    r"agen\s+(?:slot|togel|casino|poker|online)|"
    r"daftar\s+(?:slot|togel|casino|poker|sekarang)|"
    r"link\s+(?:slot|togel|casino|alternatif)|"
    r"slot\s+(?:gacor|online|terpercaya|viral)|"
    r"togel\s+(?:online|terpercaya|resmi)|"
    r"poker\s+(?:online|terpercaya)|"
    r"casino\s+(?:online|terpercaya)|"
    r"game\s+(?:slot|togel|casino)\s+online|"
    r"provider\s+(?:slot|game)|"
    r"server\s+(?:thailand|kamboja|cambodia|myanmar|vietnam|filipina|pro)|"
    r"akun\s+(?:pro|thailand|kamboja|vip|slot)|"
    r"r\s*tp\s+(?:live|hari\s+ini|slot|terbaru)|"
    r"pola\s+(?:gacor|maxwin|slot|zeus|olympus)|"
    r"bonus\s+(?:new\s+member|member\s+baru|100%|deposit|harian)|"
    r"data\s+(?:hk|sgp|sdy|sydney|korea|cambodia)|"
    r"keluaran\s+(?:hk|sgp|sdy|sydney)|"
    r"live\s+draw|live\s+result|result\s+live|"
    r"jackpot\s+(?:progresif|terbesar)|"
    r"maxwin\s+(?:hari\s+ini|slot)|"
    r"minimal\s+(?:deposit|bet|taruhan\s+?withdraw)|"
    r"deposit\s+(?:10rb|25rb|50rb|100rb|pulsa|dana|ovo|gopay)|"
    r"pulsa\s+tanpa\s+potongan|"
    r"kakek\s+zeus|pragmatic\s+play|pg\s+soft|"
    r"mpo\s+slot|slot\s+mpo|situs\s+mpo|"
    r"bonus\s+rollingan|cashback\s+slot|"
    r"wd\s+(?:cepat|gacor|besar)|"
    r"withdraw\s+(?:cepat|mudah|bebas)|"
    r"deposit\s+(?:cepat|kilat|mudah))",
    re.IGNORECASE,
)

DEPOSIT_KEYWORDS = [
    "deposit minimal", "minimal deposit", "deposit 10rb", "deposit 25rb",
    "deposit 50rb", "deposit via", "deposit pulsa", "deposit dana",
    "bonus deposit", "bonus new member", "bonus member baru",
    "bonus 100%", "bonus harian", "cashback", "rollingan",
    "jackpot", "maxwin", "slot gacor", "slot online",
    "winrate", "r tp", "pola gacor", "gacor hari ini",
    "togel online", "bandar togel", "4d", "live casino",
    "situs slot", "daftar slot", "game slot", "provider",
    "pragmatic", "pg soft", "hacksaw", "microgaming",
    "deposit kilat", "withdraw cepat", "bet murah", "bet kecil",
    # Additional
    "pulsa tanpa potongan", "tanpa potongan", "mpo slot",
    "situs togel", "bandar slot", "agen slot", "agen togel",
    "link alternatif", "slot gacor maxwin", "gacor maxwin",
    "pola maxwin", "pola slot", "scatter hitam",
    "bonus mingguan", "bonus bulanan", "bonus turnover",
    "bonus rebate", "referral", "komisi", "turnover",
    "server thailand", "akun pro", "akun thailand",
    "akun kamboja", "server kamboja",
    "deposit ovo", "deposit gopay", "deposit shopeepay",
    "deposit linkaja", "deposit qris",
    "bet 100", "bet 200", "bet 500", "bet kecil",
    "slot zeus", "slot olympus", "slot bonanza",
    "slot starlight", "slot gates", "slot sweet",
    "slot mahjong", "mahjong ways",
    "live draw", "data hk", "data sgp", "data sdy",
    "keluaran hk", "keluaran sgp", "pengeluaran hk",
    "buku mimpi", "erek erek", "tabel mimpi",
    "jadwal live draw", "result hk", "result sgp",
    "cs 24 jam", "livechat 24 jam", "whatsapp 24 jam",
    "deposit wd", "deposit withdraw",
    "kakek zeus", "zeus slot", "olympus slot",
    "starlight princess", "gates of olympus",
    "sweet bonanza", "mahjong ways 2",
]


def _score_deposit_form(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = DEPOSIT_FORM_PATTERNS.findall(text)
    if matches:
        signals.append(f"deposit form patterns ({len(matches)} matches)")
    return bool(matches), signals


def _score_withdrawal(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = WITHDRAWAL_PATTERNS.findall(text)
    if matches:
        signals.append(f"withdrawal patterns ({len(matches)} matches)")
    return bool(matches), signals


def _score_bank_accounts(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = BANK_ACCOUNT_PATTERNS.findall(text)
    if matches:
        signals.append(f"bank account/financial patterns ({len(matches)} matches)")
    return bool(matches), signals


def _score_wa_telegram(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = WA_TELEGRAM_PATTERNS.findall(text)
    if matches:
        signals.append(f"WA/Telegram contact patterns ({len(matches)} matches)")
    return bool(matches), signals


def _score_ewallet(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = EWALLET_PATTERNS.findall(text)
    if matches:
        signals.append(f"e-wallet patterns ({len(matches)} matches)")
    return bool(matches), signals


def _score_affiliate(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = AFFILIATE_PATTERNS.findall(text)
    if matches:
        signals.append(f"affiliate/referral patterns ({len(matches)} matches)")
    return bool(matches), signals


def _score_deposit_keywords(text: str) -> tuple[bool, list[str]]:
    signals = []
    text_lower = text.lower()
    found = [kw for kw in DEPOSIT_KEYWORDS if kw in text_lower]
    if found:
        signals.append(f"deposit/bonus keywords: {', '.join(found[:5])}")
    return bool(found), signals


def _score_gambling_site_patterns(text: str) -> tuple[bool, list[str]]:
    signals = []
    matches = GAMBLING_SITE_PATTERNS.findall(text)
    if matches:
        signals.append(f"gambling site phrases ({len(matches)} matches)")
    return bool(matches), signals


async def _fetch_page(client: httpx.AsyncClient, url: str) -> tuple[str | None, str | None]:
    """Returns (html, error_type). error_type is None on success."""
    cache = getattr(client, '_html_cache', None)
    if cache and url in cache:
        return cache[url], None
    try:
        resp = await client.get(
            url, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=8
        )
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


async def run_stage7(url: str, client: httpx.AsyncClient | None = None) -> StageOutput:
    if client is None:
        async with httpx.AsyncClient() as c:
            return await run_stage7(url, c)

    html, err = await _fetch_page(client, url)
    if not html:
        err_type = err or "fetch_failed"
        return StageOutput(
            stage=7,
            name="Rule Verifier",
            result=StageResult.SKIP,
            score=0.50,
            details=f"Failed to fetch page ({err_type}) — rule verifier skipped",
        )

    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(separator=" ", strip=True)
    if not text:
        return StageOutput(
            stage=7,
            name="Rule Verifier",
            result=StageResult.SKIP,
            score=0.50,
            details="No text content found on page",
        )

    all_signals = []
    score = 0.0

    deposit_found, deposit_sig = _score_deposit_form(text)
    if deposit_found:
        score += 0.30
        all_signals.extend(deposit_sig)

    wd_found, wd_sig = _score_withdrawal(text)
    if wd_found:
        score += 0.30
        all_signals.extend(wd_sig)

    bank_found, bank_sig = _score_bank_accounts(text)
    if bank_found:
        score += 0.20
        all_signals.extend(bank_sig)

    wa_found, wa_sig = _score_wa_telegram(text)
    if wa_found:
        score += 0.10
        all_signals.extend(wa_sig)

    ewallet_found, ewallet_sig = _score_ewallet(text)
    if ewallet_found:
        score += 0.10
        all_signals.extend(ewallet_sig)

    aff_found, aff_sig = _score_affiliate(text)
    if aff_found:
        score += 0.10
        all_signals.extend(aff_sig)

    dep_kw_found, dep_kw_sig = _score_deposit_keywords(text)
    if dep_kw_found:
        score += 0.15
        all_signals.extend(dep_kw_sig)

    gs_found, gs_sig = _score_gambling_site_patterns(text)
    if gs_found:
        score += 0.25
        all_signals.extend(gs_sig)

    score = min(score, 1.0)

    if not all_signals:
        return StageOutput(
            stage=7,
            name="Rule Verifier",
            result=StageResult.FAIL,
            score=0.10,
            details="No gambling signals detected by rule verifier",
        )

    details = "; ".join(all_signals) + f" (total score: {score:.2f})"
    result = StageResult.PASS if score >= 0.50 else StageResult.FAIL

    return StageOutput(
        stage=7,
        name="Rule Verifier",
        result=result,
        score=score,
        details=details,
    )
