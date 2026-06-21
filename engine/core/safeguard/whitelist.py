"""Safeguard whitelist — prevent false positive auto-publish on legitimate domains.

Layers:
1. Static whitelist — TLD (.go.id, .gov, .edu) + known news/edu domains
2. Dynamic whitelist — Tranco Top 1K Indonesia (auto-fetched daily)
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

WHITELIST_FILE = Path(__file__).resolve().parent.parent.parent.parent.parent / "data" / "whitelist.txt"

# TLD yang gak mungkin jadi situs judi
LEGIT_TLDS = {
    ".go.id", ".ac.id", ".sch.id", ".or.id", ".web.id",
    ".gov", ".edu", ".mil",
    ".ne.jp", ".go.jp", ".ac.jp",
    ".gov.au", ".edu.au",
    ".gov.sg", ".edu.sg",
    ".gov.my", ".edu.my",
}

# Domain berita & institusi besar Indonesia (tidak termuat oleh TLD check)
NEWS_DOMAINS = {
    "kompas.com", "detik.com", "tribunnews.com",
    "liputan6.com", "cnnindonesia.com", "republika.co.id",
    "tempo.co", "bola.net", "okezone.com", "viva.co.id",
    "merdeka.com", "sindo.com", "idntimes.com", "kumparan.com",
    "suara.com", "beritasatu.com", "jawapos.com", "pikiran-rakyat.com",
    "kontan.co.id", "bisnis.com", "investor.id", "mediaindonesia.com",
    "koran.tempo.co", "thejakartapost.com", "jakartaglobe.id",
    "antaranews.com", "rri.co.id", "tvri.go.id", "voaindonesia.com",
    "bbc.com", "cnbcindonesia.com", "cnn.com",
}

# Top 1K Indonesia dari Tranco (sumber alternatif: SimilarWeb, Alexa)
# Ini di-fetch otomatis, tapi fallback static untuk bootstrap
FALLBACK_TOP_SITES = {
    "google.com", "youtube.com", "facebook.com", "twitter.com", "x.com",
    "instagram.com", "tiktok.com", "whatsapp.com", "telegram.org",
    "linkedin.com", "github.com", "stackoverflow.com", "medium.com",
    "wikipedia.org", "amazon.com", "shopee.co.id", "tokopedia.com",
    "bukalapak.com", "lazada.co.id", "blibli.com", "gojek.com",
    "grab.com", "traveloka.com", "tiket.com", "jagatplay.com",
}

# CSS at-rules yang false positive sebagai Telegram
CSS_RULE_NAMES = {
    "keyframes", "media", "import", "font-face", "supports",
    "charset", "page", "document", "namespace", "layer",
    "property", "counter-style", "font-feature-values",
}


class Whitelist:
    _instance: "Whitelist | None" = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._top_sites: set[str] = set(FALLBACK_TOP_SITES)
        self._load_static()

    def _load_static(self):
        """Load static whitelist from file."""
        if WHITELIST_FILE.exists():
            for line in WHITELIST_FILE.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    self._top_sites.add(line.lower())

    async def refresh_top_sites(self):
        """Fetch Tranco Top 1M Indonesia list."""
        try:
            import httpx
            url = "https://tranco-list.eu/api/ranks/country/ID?limit=1000"
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    self._top_sites.update(d["domain"].lower() for d in data.get("domains", []))
                    logger.info(f"Loaded {len(data.get('domains', []))} top sites")
        except Exception as e:
            logger.warning(f"Tranco fetch failed, using fallback: {e}")

    def is_legitimate(self, domain: str) -> bool:
        """Check if domain is a legitimate (non-gambling) site.

        Returns True if domain should be SAFEGUARDED from auto-publish.
        """
        domain = domain.lower()

        # Static TLD whitelist
        for tld in LEGIT_TLDS:
            if domain.endswith(tld):
                return True

        # Known news domains (exact or subdomain)
        for news in NEWS_DOMAINS:
            if domain == news or domain.endswith(f".{news}"):
                return True

        # Top sites list
        if domain in self._top_sites:
            return True

        return False

    def is_css_rule(self, word: str) -> bool:
        """Check if a word is a CSS at-rule name (false positive prevention)."""
        return word.lower() in CSS_RULE_NAMES


whitelist = Whitelist()
