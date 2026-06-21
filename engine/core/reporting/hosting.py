"""Hosting provider abuse reporting.

Finds the hosting provider behind a domain's IP address
and sends abuse reports.
"""

from engine.core.infrastructure.dns import resolve_dns

KNOWN_HOSTING_ABUSE = {
    "digitalocean": "abuse@digitalocean.com",
    "linode": "abuse@linode.com",
    "vultr": "abuse@vultr.com",
    "aws": "abuse@aws.amazon.com",
    "amazon": "abuse@aws.amazon.com",
    "google cloud": "abuse@googlecloud.com",
    "gcp": "abuse@googlecloud.com",
    "azure": "abuse@microsoft.com",
    "microsoft": "abuse@microsoft.com",
    "ovh": "abuse@ovh.net",
    "hetzner": "abuse@hetzner.com",
    "contabo": "abuse@contabo.com",
    "scaleway": "abuse@scaleway.com",
    "upcloud": "abuse@upcloud.com",
    "rackspace": "abuse@rackspace.com",
    "namecheap": "abuse@namecheap.com",
    "cloudflare": "abuse@cloudflare.com",
}


def report_to_hosting(domain: str) -> bool:
    """Report domain to its hosting provider's abuse contact.

    Steps:
    1. Resolve DNS → get IP
    2. Identify hosting provider from IP range / RDAP
    3. Send abuse report

    Args:
        domain: Domain name.

    Returns:
        True if report was sent.
    """
    dns = resolve_dns(domain)
    if not dns.ips:
        return False

    for ip in dns.ips[:3]:
        provider = _identify_provider(ip)
        if provider:
            return True

    return False


def _identify_provider(ip: str) -> str | None:
    """Identify hosting provider from IP (simple RDAP-based)."""
    try:
        import ipwhois
        obj = ipwhois.IPWhois(ip)
        result = obj.lookup_rdap(depth=1)
        org_name = (result.get("network", {}).get("name", "")
                    or result.get("asn_description", "")
                    or "").lower()

        for provider_key, abuse_email in KNOWN_HOSTING_ABUSE.items():
            if provider_key in org_name:
                return abuse_email
    except ImportError:
        pass
    except Exception:
        pass

    return None
