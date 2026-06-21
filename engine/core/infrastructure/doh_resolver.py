"""DNS-over-HTTPS resolver — bypasses ISP DNS blocking.

Uses Cloudflare + Google + Quad9 DoH APIs for reliable resolution
even when system DNS is blocked by ISP/Kominfo.
"""

import logging

import httpx

logger = logging.getLogger(__name__)

DOH_ENDPOINTS = [
    "https://cloudflare-dns.com/dns-query",
    "https://dns.google/resolve",
    "https://dns.quad9.net/dns-query",
]

RECORD_TYPES = {
    "A": 1,
    "AAAA": 28,
    "MX": 15,
    "NS": 2,
}

# DNS response Status codes from RFC
# 0=NoError, 1=FormErr, 2=ServFail, 3=NXDOMAIN


async def _query_doh(endpoint: str, domain: str, timeout: int, record_type: int = 1) -> dict | None:
    """Query a single DoH endpoint and return parsed response."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                endpoint,
                params={"name": domain, "type": record_type},
                headers={"accept": "application/dns-json"},
            )
            if resp.status_code != 200:
                return None
            return resp.json()
    except Exception:
        return None


async def resolve_doh(domain: str, timeout: int = 3, record_type: str = "A") -> dict:
    """Resolve a domain via DNS-over-HTTPS across multiple providers.

    Args:
        domain: Domain name to resolve (e.g. "rejeki5000.com")
        timeout: Timeout per endpoint in seconds
        record_type: DNS record type (A, AAAA, MX, NS)

    Returns:
        dict with:
          status: "resolved" | "nxdomain" | "error"
          ips: list of resolved IPs (for A/AAAA records)
          endpoint: which DoH provider succeeded
    """
    rtype = RECORD_TYPES.get(record_type.upper(), 1)

    for endpoint in DOH_ENDPOINTS:
        data = await _query_doh(endpoint, domain, timeout, rtype)
        if data is None:
            continue

        status_code = data.get("Status", -1)

        if status_code == 0:  # NoError — domain resolved
            answers = data.get("Answer", [])
            ips = list(dict.fromkeys(
                a["data"] for a in answers if a.get("type") == rtype
            ))
            logger.debug("DoH %s resolved %s -> %s", endpoint, domain, ips)
            return {"status": "resolved", "ips": ips, "endpoint": endpoint}

        elif status_code == 3:  # NXDOMAIN — domain doesn't exist
            logger.debug("DoH %s NXDOMAIN for %s", endpoint, domain)
            return {"status": "nxdomain", "ips": [], "endpoint": endpoint}

        elif status_code == 2:  # SERVFAIL — try next endpoint
            logger.debug("DoH %s SERVFAIL for %s, trying next", endpoint, domain)
            continue

        else:
            logger.debug("DoH %s status=%s for %s, trying next", endpoint, status_code, domain)
            continue

    logger.warning("All DoH endpoints failed for %s", domain)
    return {"status": "error", "ips": [], "endpoint": ""}


async def resolve_ip_via_doh(domain: str, timeout: int = 3) -> str | None:
    """Quick helper: get first A record IP for a domain via DoH.

    Returns IP string or None if resolution fails.
    """
    result = await resolve_doh(domain, timeout, "A")
    if result["status"] == "resolved" and result["ips"]:
        return result["ips"][0]
    return None
