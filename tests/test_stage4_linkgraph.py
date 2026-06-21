from engine.core.validation.stage4_linkgraph import (
    AFFILIATE_PARAMS,
    KNOWN_AFFILIATE_DOMAINS,
    run_stage4,
)


def test_affiliate_param_detected():
    result = run_stage4("https://example.com/?ref=abc123&utm_source=google")
    assert result.score >= 0.15


def test_known_affiliate_domain():
    result = run_stage4("https://login.kiryuu.vip/register")
    assert result.score >= 0.3


def test_clean_url():
    result = run_stage4("https://google.com")
    assert result.score < 0.3


def test_deep_path():
    result = run_stage4("https://example.com/a/b/c/d/e")
    assert result.score >= 0.1


def test_affiliate_models():
    assert "ref" in AFFILIATE_PARAMS
    assert "utm_source" in AFFILIATE_PARAMS
    assert "kiryuu" in KNOWN_AFFILIATE_DOMAINS
