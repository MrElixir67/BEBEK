from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class WhoisResult:
    domain: str
    registrar: str = ""
    creation_date: datetime | None = None
    expiration_date: datetime | None = None
    name_servers: list[str] = field(default_factory=list)
    organization: str = ""
    country: str = ""
    error: str = ""

    @property
    def age_days(self) -> int:
        if self.creation_date:
            delta = datetime.now(UTC) - self.creation_date
            return delta.days
        return 0


def lookup_whois(domain: str) -> WhoisResult:
    """Lookup WHOIS information for a domain.

    Args:
        domain: Domain name.

    Returns:
        WhoisResult with registrar, dates, nameservers.
    """
    result = WhoisResult(domain=domain)

    try:
        import whois as whois_lib

        w = whois_lib.whois(domain)

        creation = w.creation_date
        if isinstance(creation, list):
            creation = creation[0] if creation else None
        if creation and isinstance(creation, datetime):
            if creation.tzinfo is None:
                creation = creation.replace(tzinfo=UTC)
            result.creation_date = creation

        expiration = w.expiration_date
        if isinstance(expiration, list):
            expiration = expiration[0] if expiration else None
        if expiration and isinstance(expiration, datetime):
            if expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=UTC)
            result.expiration_date = expiration

        result.registrar = str(w.registrar or "")

        ns = w.name_servers
        if isinstance(ns, list):
            result.name_servers = [str(n) for n in ns]
        elif isinstance(ns, str):
            result.name_servers = [ns]

        result.organization = str(w.org or "")
        result.country = str(w.country or "")

    except ImportError:
        result.error = "python-whois not installed"
    except Exception as e:
        result.error = str(e)

    return result
