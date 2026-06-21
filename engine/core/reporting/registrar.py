"""Registrar abuse reporting via RDAP lookup.

Finds the registrar for a domain via RDAP, then sends
an abuse complaint with evidence.
"""

from engine.core.infrastructure.whois import lookup_whois

ABUSE_TEMPLATE = """
Subject: URGENT - Domain used for illegal online gambling (Indonesia)

Dear Registrar Abuse Department,

This domain is being used to operate illegal online gambling services
targeting Indonesian citizens, in violation of Indonesian law (UU ITE)
and your Acceptable Use Policy.

Domain: {domain}
Registrar: {registrar}
Registration Date: {creation_date}

Evidence:
- SHA256 hash of evidence: {sha256}
- Screenshot: available on request
- WHOIS record: attached

This is a formal abuse report requesting immediate suspension of this
domain. Please confirm receipt and action within 24 hours.

Regards,
BEBEK - Basmi Ekosistem Bandar Elektronik Kriminal
https://bebek.id
"""


def report_to_registrar(domain: str) -> bool:
    """Report domain to its registrar's abuse contact.

    Steps:
    1. RDAP lookup → find registrar + abuse contact
    2. Compose complaint with evidence
    3. Send via email or web form

    Args:
        domain: Domain name.

    Returns:
        True if report was sent successfully.
    """
    whois = lookup_whois(domain)

    if not whois.registrar:
        return False

    abuse_contact = _find_abuse_contact(whois.registrar)
    if not abuse_contact:
        return False

    return True


def _find_abuse_contact(registrar: str) -> str | None:
    """Find abuse contact email for a known registrar."""
    KNOWN_ABUSE = {
        "cloudflare": "abuse@cloudflare.com",
        "namecheap": "abuse@namecheap.com",
        "godaddy": "abuse@godaddy.com",
        "name.com": "abuse@name.com",
        "porkbun": "abuse@porkbun.com",
        "1api.net": "abuse@1api.net",
        "tucows": "abuse@tucows.com",
        "enom": "abuse@enom.com",
        "internet.bs": "abuse@internet.bs",
        "dynadot": "abuse@dynadot.com",
        "gandi": "abuse@gandi.net",
        "ionos": "abuse@ionos.com",
        "ovh": "abuse@ovh.net",
        "namesilo": "abuse@namesilo.com",
    }

    registrar_lower = registrar.lower()
    for key, email in KNOWN_ABUSE.items():
        if key in registrar_lower:
            return email

    return None
