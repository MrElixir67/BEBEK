from engine.core.infrastructure.cloudflare_detect import is_cloudflare
from engine.core.infrastructure.dns import resolve_dns


def test_dns_resolve_google():
    result = resolve_dns("google.com")
    assert len(result.a_records) > 0


def test_dns_resolve_nonexistent():
    result = resolve_dns("thisshouldnotexist99999xyz.com")
    assert len(result.a_records) == 0


def test_dns_result_ips_property():
    result = resolve_dns("google.com")
    assert len(result.ips) > 0


def test_cloudflare_not_google():
    assert is_cloudflare("google.com") is False
