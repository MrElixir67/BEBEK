"""Google Safe Browsing reporter.

Submits URLs to Google Safe Browsing for phishing/social engineering
classification. Uses the Update API (not lookup API).
"""

import httpx

GSB_UPDATE_URL = "https://safebrowsing.googleapis.com/v4/threatListUpdates:fetch"
GSB_SUBMIT_URL = "https://safebrowsing.googleapis.com/v4/threatHits:create"


def report_to_gsb(domain: str, api_key: str | None = None) -> bool:
    """Submit a URL to Google Safe Browsing.

    Uses the ThreatHits API to report a URL as containing
    social engineering / malicious content.

    Args:
        domain: Domain to report.
        api_key: Google Safe Browsing API key.

    Returns:
        True if submission succeeded.
    """
    from engine.config import Settings
    settings = Settings()
    key = api_key or settings.google_safe_browsing_api_key

    if not key:
        return False

    url = f"https://example.com/{domain}"

    payload = {
        "threatType": "SOCIAL_ENGINEERING",
        "platformType": "ANY_PLATFORM",
        "threatEntry": {"url": url},
        "client": {
            "clientId": "bebek-osint",
            "clientVersion": "0.1.0",
        },
    }

    try:
        resp = httpx.post(
            f"{GSB_SUBMIT_URL}?key={key}",
            json=payload,
            timeout=15,
        )
        return resp.status_code == 200
    except Exception:
        return False
