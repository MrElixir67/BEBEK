from engine.core.ingest.normalizer import extract_domain, normalize_url


def test_remove_www():
    assert normalize_url("https://www.example.com") == "https://example.com/"


def test_remove_trailing_slash():
    assert normalize_url("https://example.com/") == "https://example.com/"


def test_lowercase():
    assert normalize_url("HTTPS://EXAMPLE.COM") == "https://example.com/"


def test_add_https():
    assert normalize_url("example.com") == "https://example.com/"


def test_extract_domain():
    assert extract_domain("https://www.sub.example.com/path") == "www.sub.example.com"
