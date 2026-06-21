import socket
from dataclasses import dataclass, field


@dataclass
class DNSResult:
    domain: str
    a_records: list[str] = field(default_factory=list)
    aaaa_records: list[str] = field(default_factory=list)
    ns_records: list[str] = field(default_factory=list)
    mx_records: list[str] = field(default_factory=list)
    cname: str = ""
    error: str = ""

    @property
    def ips(self) -> list[str]:
        return self.a_records + self.aaaa_records


def resolve_dns(domain: str) -> DNSResult:
    """Resolve DNS records for a domain using native socket + dnspython.

    Args:
        domain: Domain name (without protocol).

    Returns:
        DNSResult with A, AAAA, NS, MX records.
    """
    result = DNSResult(domain=domain)

    try:
        result.a_records = list(dict.fromkeys(
            addr[4][0] for addr in socket.getaddrinfo(domain, 80, socket.AF_INET)
        ))
    except socket.gaierror:
        pass
    except Exception as e:
        result.error = str(e)

    try:
        result.aaaa_records = list(dict.fromkeys(
            addr[4][0] for addr in socket.getaddrinfo(domain, 80, socket.AF_INET6)
        ))
    except (socket.gaierror, OSError):
        pass

    try:
        import dns.resolver
        try:
            ns_answers = dns.resolver.resolve(domain, "NS", lifetime=5)
            result.ns_records = [str(r) for r in ns_answers]
        except Exception:
            pass
        try:
            mx_answers = dns.resolver.resolve(domain, "MX", lifetime=5)
            result.mx_records = [str(r.exchange) for r in mx_answers]
        except Exception:
            pass
    except ImportError:
        pass

    return result
