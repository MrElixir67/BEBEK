"""Cloudflare Abuse reporter.

Sends abuse reports to Cloudflare for domains that violate
their Terms of Service (illegal gambling).
"""

import httpx

CF_ABUSE_URL = "https://abuse.cloudflare.com/api/v2/report"


def report_to_cloudflare(domain: str) -> bool:
    """Submit an abuse report to Cloudflare.

    Reports the domain for hosting illegal gambling content
    targeting Indonesian citizens.

    Args:
        domain: Domain behind Cloudflare.

    Returns:
        True if report was submitted.
    """
    payload = {
        "reporter": "BEBEK OSINT Platform",
        "domain": domain,
        "category": "Illegal Gambling",
        "jurisdiction": "Indonesia",
        "description": (
            f"This domain ({domain}) is hosting illegal online gambling "
            f"content targeting Indonesian citizens in violation of "
            f"Indonesian UU ITE and Cloudflare's Acceptable Use Policy."
        ),
        "evidence": {
            "type": "osint_report",
            "confidence": "verified",
        },
    }

    try:
        resp = httpx.post(CF_ABUSE_URL, json=payload, timeout=15)
        return resp.status_code in (200, 201, 202)
    except Exception:
        return False
