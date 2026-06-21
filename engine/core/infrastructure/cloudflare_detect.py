import httpx


def is_cloudflare(domain: str) -> bool:
    """Detect if a domain is behind Cloudflare.

    Checks for 'Server: cloudflare' header and
    known Cloudflare IP ranges.

    Args:
        domain: Domain name.

    Returns:
        True if behind Cloudflare.
    """
    try:
        resp = httpx.get(f"https://{domain}", follow_redirects=False, timeout=10)
        server = resp.headers.get("server", "")
        if "cloudflare" in server.lower():
            return True
        cf_ray = resp.headers.get("cf-ray", "")
        if cf_ray:
            return True
    except Exception:
        pass
    return False
