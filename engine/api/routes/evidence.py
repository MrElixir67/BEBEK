"""Evidence archive API routes.

GET /evidence/{domain}  — Live DNS/WHOIS/Cloudflare for a domain
"""

from fastapi import APIRouter

from engine.core.infrastructure.cloudflare_detect import is_cloudflare
from engine.core.infrastructure.dns import resolve_dns
from engine.core.infrastructure.whois import lookup_whois

router = APIRouter(tags=["evidence"])


@router.get("/evidence/{domain:path}")
async def get_domain_evidence(domain: str):
    """Get evidence archive for a domain.

    Returns live DNS, WHOIS, Cloudflare status, and any
    stored evidence if available.
    """
    dns = resolve_dns(domain)
    whois = lookup_whois(domain)
    cf = is_cloudflare(domain)

    return {
        "domain": domain,
        "alive": len(dns.ips) > 0,
        "cloudflare": cf,
        "dns": {
            "ips": dns.ips,
            "nameservers": dns.ns_records,
            "mx": dns.mx_records,
        },
        "whois": {
            "registrar": whois.registrar,
            "age_days": whois.age_days,
            "name_servers": whois.name_servers[:5],
        },
    }
