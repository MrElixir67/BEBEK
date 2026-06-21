import re
from urllib.parse import parse_qs, urlparse

from engine.core.validation.models import StageOutput, StageResult

GAMBLING_KEYWORDS = {
    "slot", "togel", "casino", "poker", "betting",
    "judol", "gacor", "maxwin", "toto", "4d",
    "pkv", "bandar", "hoki", "scatter", "bonus",
    "deposit", "withdraw", "cashback", "rollingan",
}

AFFILIATE_PARAMS = {
    "ref", "referral", "referral_code", "affiliate",
    "affiliate_id", "affid", "clickid", "click_id",
    "utm_source", "utm_medium", "utm_campaign",
    "utm_term", "utm_content", "sub_id", "subid",
    "source", "tag", "pid", "_pid", "prid", "_prid",
}

KNOWN_AFFILIATE_DOMAINS = {
    "pialadunia", "loginhk", "kiryuu", "k1ryuu",
    "googlevip", "gacorx1000", "rolwisnu",
    "kingoa", "j138k38k", "5yb0r3wr",
}

SUSPICIOUS_REDIRECT_PATTERNS = [
    re.compile(r"go(ing)?\.[a-z]{2,4}/", re.I),
    re.compile(r"shortlink\.", re.I),
    re.compile(r"redirect\.", re.I),
    re.compile(r"click\.", re.I),
    re.compile(r"tr(?:affic)?\.", re.I),
]


def run_stage4(url: str) -> StageOutput:
    """Stage 4 — Link Graph Analysis.

    Analyzes URL for:
    - Affiliate tracking parameters
    - Known affiliate domain patterns
    - Suspicious redirect chains
    - Deep linking structures common in gambling networks
    """
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)
    path = parsed.path.lower()
    domain = parsed.hostname or ""
    full_url = url.lower()

    signals = []
    score = 0.0

    affiliate_params_found = [p for p in query_params if p.lower() in AFFILIATE_PARAMS]
    if affiliate_params_found:
        score += 0.25 * min(len(affiliate_params_found), 3) / 3
        signals.append(f"affiliate params: {', '.join(affiliate_params_found[:4])}")

    known_affiliate_in_domain = [a for a in KNOWN_AFFILIATE_DOMAINS if a in domain.lower()]
    if known_affiliate_in_domain:
        score += 0.3
        signals.append(f"known affiliate domain: {known_affiliate_in_domain[0]}")

    for pattern in SUSPICIOUS_REDIRECT_PATTERNS:
        if pattern.search(full_url):
            score += 0.2
            signals.append("suspicious redirect pattern")
            break

    query_values = " ".join(v[0] for v in query_params.values() if v)
    known_in_params = [a for a in KNOWN_AFFILIATE_DOMAINS if a in query_values.lower()]
    if known_in_params:
        score += 0.25
        signals.append(f"known affiliate ID in params: {known_in_params[0]}")

    path_depth = len([p for p in path.split("/") if p and p != "/"])
    if path_depth >= 4:
        score += 0.1
        signals.append(f"deep path structure ({path_depth} levels)")

    subdomain_count = domain.count(".")
    if subdomain_count >= 3:
        score += 0.1
        signals.append(f"multi-level subdomain ({subdomain_count} levels)")

    # Domain contains gambling keywords
    domain_lower = domain.lower()
    domain_kws = [kw for kw in GAMBLING_KEYWORDS if kw in domain_lower]
    if domain_kws:
        score += 0.3
        signals.append(f"domain gambling keywords: {', '.join(domain_kws[:3])}")

    score = min(score, 1.0)

    result = StageResult.PASS if score >= 0.3 else StageResult.FAIL
    details = "; ".join(signals) if signals else "no affiliate link patterns detected"

    return StageOutput(
        stage=4,
        name="Link Graph",
        result=result,
        score=score,
        details=details,
    )
