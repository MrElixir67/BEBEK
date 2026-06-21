"""Auto-discovery engine for finding new gambling domains."""

import logging
import re
from urllib.parse import urlparse

import httpx

from engine.core.intelligence.crtsh import find_related_domains

logger = logging.getLogger(__name__)

TLD_MUTATIONS = [
    ".com", ".net", ".org", ".xyz", ".site", ".top", ".club",
    ".online", ".live", ".info", ".io", ".co", ".id", ".asia",
]

GAMBLING_KEYWORDS = [
    "gacor", "slot", "togel", "casino", "poker", "mpo", "maxwin",
    "rtp", "judol", "scatter", "bonus", "deposit", "pulsa",
]

SEARXNG_SEARCH_KEYWORDS = [
    "situs slot gacor", "bandar togel online", "judi online terpercaya",
    "bonus new member 100", "slot deposit pulsa", "agen slot terpercaya",
    "rtp slot gacor hari ini", "link alternatif judi", "daftar slot online",
    "maxwin hari ini", "togel hongkong", "togel singapore",
    "judi bola online", "poker online uang asli", "casino online indonesia",
    "deposit 10 bonus 15", "bonus new member slot", "situs judi terbaik",
]

COMMON_PREFIXES = [
    "", "www", "m", "login", "daftar", "register", "link",
    "rtp", "gacor", "slot", "togel",
]

COMMON_SUFFIXES = [
    "", "online", "gacor", "maxwin", "4d", "88", "777", "138",
    "168", "5000", "100", "vip", "official",
]


def _extract_keywords(domain: str) -> list[str]:
    """Extract potential gambling keywords from a domain name."""
    name = domain.replace("www.", "").split(".")[0]
    parts = re.split(r"[-0-9]", name)
    keywords = [p for p in parts if len(p) > 2]
    return keywords


def _generate_variations(base_keywords: list[str], known_tld: str) -> set[str]:
    """Generate domain variations from base keywords."""
    variations: set[str] = set()

    for kw in base_keywords:
        for prefix in COMMON_PREFIXES:
            for suffix in COMMON_SUFFIXES:
                base = prefix + kw + suffix
                if base:
                    for tld in TLD_MUTATIONS[:5]:
                        variations.add(f"{base}{tld}")
                base2 = kw + prefix + suffix
                if base2 and base2 != base:
                    for tld in TLD_MUTATIONS[:5]:
                        variations.add(f"{base2}{tld}")

    return variations


async def discover_from_searxng() -> set[str]:
    """Search for gambling domains via SearXNG JSON API."""
    from engine.config import settings
    searxng = settings.searxng_url
    if not searxng:
        return set()

    found: set[str] = set()
    timeout = httpx.Timeout(10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        for keyword in SEARXNG_SEARCH_KEYWORDS:
            try:
                params = {"q": keyword, "format": "json", "language": "id", "categories": "general"}
                resp = await client.get(f"{searxng}/search", params=params)
                if resp.status_code != 200:
                    logger.debug("SearXNG returned %d for %s", resp.status_code, keyword)
                    continue
                data = resp.json()
                for result in data.get("results", []):
                    url = result.get("url", "")
                    if url and "." in url:
                        parsed = urlparse(url)
                        domain = parsed.hostname or parsed.netloc
                        if domain and domain not in found:
                            found.add(f"https://{domain}")
                logger.debug("SearXNG %s: %d results", keyword, len(data.get("results", [])))
            except Exception as e:
                logger.debug("SearXNG error for %s: %s", keyword, e)

    logger.info("SearXNG discovery: found %d unique domains", len(found))
    return found


async def discover_from_crtsh(domain: str) -> set[str]:
    """Find related domains via crt.sh certificate transparency."""
    try:
        related = find_related_domains(domain)
        logger.info("crt.sh found %d related domains for %s", len(related), domain)
        return related
    except Exception as e:
        logger.debug("crt.sh discovery failed for %s: %s", domain, e)
        return set()


async def discover_from_keywords(known_domains: set[str]) -> set[str]:
    """Generate domain variations from known gambling domain keywords."""
    keywords: set[str] = set()
    tlds: set[str] = set()

    for d in known_domains:
        parsed = urlparse(d if d.startswith("http") else f"https://{d}")
        hostname = parsed.hostname or d
        tld_match = re.search(r"\.[a-z]{2,}$", hostname)
        if tld_match:
            tlds.add(tld_match.group())
        keywords.update(_extract_keywords(hostname))

    if not keywords:
        keywords.update(GAMBLING_KEYWORDS)

    if not tlds:
        tlds.add(".com")

    known_tld = next(iter(tlds))
    return _generate_variations(list(keywords), known_tld)


async def discover_from_dns_neighbor(domain: str) -> set[str]:
    """Resolve domain IP via DoH, then search for domains on same IP.

    Simple implementation — just resolves IP for now.
    Full reverse DNS would need additional data sources.
    """
    try:
        from engine.core.infrastructure.doh_resolver import resolve_ip_via_doh
        ip = await resolve_ip_via_doh(domain)
        if ip:
            logger.info("DNS neighbor: %s → %s", domain, ip)
            return set()
        return set()
    except Exception as e:
        logger.debug("DNS neighbor discovery failed: %s", e)
        return set()


async def discover_urls(
    known_gambling: set[str],
    max_discover: int = 50,
) -> set[str]:
    """Run all discovery methods to find new URLs.

    Args:
        known_gambling: Set of known gambling domains/URLs.
        max_discover: Maximum URLs to discover per cycle.

    Returns:
        Set of discovered URLs.
    """
    discovered: set[str] = set()

    # 1. crt.sh from known domains
    for domain in list(known_gambling)[:5]:
        parsed = urlparse(domain if domain.startswith("http") else f"https://{domain}")
        related = await discover_from_crtsh(parsed.hostname or domain)
        discovered.update(related)
        if len(discovered) >= max_discover:
            break

    # 2. Keyword generation
    if len(discovered) < max_discover:
        keywords = await discover_from_keywords(known_gambling)
        discovered.update(keywords)

    # 3. SearXNG search
    if len(discovered) < max_discover:
        searxng = await discover_from_searxng()
        discovered.update(searxng)

    # 4. DNS neighbor
    if len(discovered) < max_discover:
        for domain in list(known_gambling)[:3]:
            parsed = urlparse(domain if domain.startswith("http") else f"https://{domain}")
            neighbor = await discover_from_dns_neighbor(parsed.hostname or domain)
            discovered.update(neighbor)
            if len(discovered) >= max_discover:
                break

    discovered.difference_update(known_gambling)

    result = set()
    for d in discovered:
        clean = d.strip().lower()
        if not clean or clean.startswith("*."):
            continue
        if not clean.startswith("http"):
            clean = f"https://{clean}"
        result.add(clean)

    logger.info("Discovery: found %d new URLs from %d known domains", len(result), len(known_gambling))
    return result
