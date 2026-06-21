from engine.core.intelligence.crtsh import find_related_domains, find_subdomains


def test_find_related_domains():
    related = find_related_domains("google.com")
    assert isinstance(related, set)


def test_find_subdomains():
    subs = find_subdomains("google.com")
    assert isinstance(subs, set)
