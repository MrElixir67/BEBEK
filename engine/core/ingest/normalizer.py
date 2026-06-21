import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


def normalize_url(raw_url: str) -> str:
    """Normalize a URL to a canonical form.

    Steps:
    - Lowercase scheme and netloc
    - Remove www. prefix
    - Remove trailing slash
    - Sort query parameters
    - Remove fragment
    - Strip default ports (80, 443)

    Args:
        raw_url: The raw URL string.

    Returns:
        Normalized canonical URL.
    """
    raw_url = raw_url.strip().lower()

    if not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"

    parsed = urlparse(raw_url)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()

    netloc = re.sub(r"^www\.", "", netloc)

    port_mapping = {"80": "http", "443": "https"}
    if parsed.port and port_mapping.get(str(parsed.port)) == scheme:
        netloc = netloc.rsplit(":", 1)[0]

    path = parsed.path.rstrip("/") or "/"

    query = ""
    if parsed.query:
        params = parse_qsl(parsed.query, keep_blank_values=True)
        params.sort(key=lambda x: x[0])
        query = urlencode(params)

    normalized = urlunparse((scheme, netloc, path, parsed.params, query, ""))

    return normalized


def extract_domain(url: str) -> str:
    """Extract the domain (hostname) from a URL."""
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    return urlparse(url).hostname or ""
