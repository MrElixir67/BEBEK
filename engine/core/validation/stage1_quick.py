import re
from urllib.parse import urlparse

from engine.core.validation.models import StageOutput, StageResult

GAMBLING_KEYWORDS = {
    # Core gambling types
    "slot", "togel", "casino", "poker", "betting",
    "judol", "judionline", "bolatangkas", "domino",
    "tembakikan", "fishgame", "mahjong",
    # Providers & games
    "pragmatic", "pgsoft", "pgsoft", "habanero",
    "spadegaming", "microgaming", "playtech", "joker",
    "joker123", "jokergaming", "hacksaw", "no limit",
    "redtiger", "reel kingdom", "cq9", "jdb",
    "ion", "evolution", "wm casino", "wmcasino",
    "sbobet", "sbotop", "ibcbet", "maxbet",
    "idnpoker", "idnplay", "idn",
    # Popular terms
    "hoki", "gacor", "maxwin", "scatter", "roulette",
    "blackjack", "baccarat", "sicbo", "dragontiger",
    "tangkas", "ceme", "capjikia", "kuda", "toto",
    "4d", "jackpot", "bet", "win", "deposit", "withdraw",
    "live", "bola", "mpo", "sultan", "bonus", "cashback",
    "rtp", "winrate", "gacor4d", "slotgacor", "slot88",
    "mpo slot", "slot mpo",
    # Game names
    "zeus", "olympus", "starlight", "bonanza",
    "gates", "sweet", "wild", "freespin", "free spin",
    # Platform
    "pkv", "qq", "bandarq", "aduq", "sakong",
    "dominoqq", "capsa", "super10",
    # Indonesian gambling context
    "situs", "link", "daftar", "agen", "taruhan",
    "sabungayam", "sabung ayam",
    # Indonesian gambling-themed words (fortune, luck, money)
    "rejeki", "rezeki", "hoki", "jp", "menang",
    "kaya", "kaya raya", "uang", "duit", "rupiah",
    # Transaction terms
    "pulsa", "dana", "gopay", "ovo", "qris",
    "shopeepay", "linkaja",
    # Server / hosting
    "server thailand", "server kamboja", "server myanmar",
    "server vietnam", "nexus", "nexusengine",
}

AFFILIATE_PATTERNS = [
    re.compile(r'ref(?:erral)?[=_]\w+', re.I),
    re.compile(r'utm_\w+', re.I),
    re.compile(r'clickid[=_]\w+', re.I),
    re.compile(r'affiliate[=_]\w+', re.I),
    re.compile(r'referral_code[=_]\w+', re.I),
    re.compile(r'_prid[=_]\d+', re.I),
]

SUSPICIOUS_TLDS = {
    "sbs", "live", "space", "site", "buzz", "club",
    "top", "win", "bet", "xyz", "lat", "bond",
    "fun", "vip", "guru", "loan", "click", "work",
    "asia", "pro", "me", "cc", "online", "store",
    "pw", "tk", "ml", "cf", "ga", "gq",
}


def run_stage1(url: str, dns_status: str = "resolved") -> StageOutput:
    """Stage 1 — Quick keyword + pattern + TLD filter.

    Scans URL path, domain, and TLD for gambling indicators.
    Accepts DNS status from engine for DNS-blocked signal.
    Returns PASS with a score between 0.0 and 1.0.
    """
    parsed = urlparse(url)
    domain = parsed.hostname or ""
    path = parsed.path
    full_url = url.lower()

    # Extract TLD from domain
    tld = domain.rsplit(".", 1)[-1] if "." in domain else ""

    score = 0.0
    signals = []

    # DNS blocked signal — SERVFAIL = Kominfo block = domain IS gambling
    if dns_status == "blocked":
        score += 0.15
        signals.append("DNS blocked by ISP (SERVFAIL)")

    # DNS timeout — inconclusive but slightly suspicious
    elif dns_status == "timeout":
        score += 0.05
        signals.append("DNS timeout (inconclusive)")

    # Check TLD
    if tld in SUSPICIOUS_TLDS:
        score += 0.2
        signals.append(f"suspicious TLD: .{tld}")

    # Check domain for gambling keywords
    domain_lower = domain.lower()
    domain_kws = [kw for kw in GAMBLING_KEYWORDS if kw in domain_lower]
    if domain_kws:
        score += 0.20 * min(len(domain_kws), 4)
        signals.append(f"domain keywords: {', '.join(domain_kws[:4])}")

    # Check path for gambling keywords
    path_lower = path.lower()
    path_kws = [kw for kw in GAMBLING_KEYWORDS if kw in path_lower]
    if path_kws:
        score += 0.20 * min(len(path_kws), 3)
        signals.append(f"path keywords: {', '.join(path_kws[:3])}")

    # Check full URL for affiliate patterns
    for pattern in AFFILIATE_PATTERNS:
        if pattern.search(full_url):
            score += 0.15
            signals.append("affiliate pattern detected")
            break

    # Multiple subdomains (typical for gambling redirect chains)
    subdomain_count = domain.count(".")
    if subdomain_count >= 3:
        score += 0.1
        signals.append("deep subdomain chain")

    score = min(score, 1.0)

    result = StageResult.PASS if score >= 0.10 else StageResult.FAIL
    details = "; ".join(signals) if signals else "no gambling signals detected"

    return StageOutput(
        stage=1,
        name="Quick Filter",
        result=result,
        score=score,
        details=details,
    )
