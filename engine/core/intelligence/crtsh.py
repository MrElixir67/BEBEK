import httpx


def query_crtsh(domain: str) -> list[dict]:
    """Query certificate transparency logs via crt.sh API.

    Returns all certificates issued for the domain and its subdomains.

    Args:
        domain: Domain name (e.g., example.com).

    Returns:
        List of certificate entries with common_name, name_value, issued_at.
    """
    url = f"https://crt.sh/?q=%25.{domain}&output=json"
    try:
        resp = httpx.get(url, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return []


def find_related_domains(domain: str) -> set[str]:
    """Find all domains sharing a certificate with the given domain.

    Uses crt.sh to find related domains via certificate transparency.

    Args:
        domain: Domain name.

    Returns:
        Set of related domain names.
    """
    certs = query_crtsh(domain)
    related: set[str] = set()

    for cert in certs:
        name_value = cert.get("name_value", "")
        for name in name_value.split("\n"):
            name = name.strip().lower()
            if name and not name.startswith("*."):
                related.add(name)

    related.discard(domain)
    return related


def find_subdomains(domain: str) -> set[str]:
    """Find subdomains from crt.sh.

    Args:
        domain: Domain name.

    Returns:
        Set of subdomain names.
    """
    certs = query_crtsh(domain)
    subdomains: set[str] = set()
    domain_lower = domain.lower()

    for cert in certs:
        name_value = cert.get("name_value", "")
        for name in name_value.split("\n"):
            name = name.strip().lower()
            if name.endswith(f".{domain_lower}") and name != domain_lower:
                subdomains.add(name)

    return subdomains
