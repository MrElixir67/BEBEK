from engine.core.validation.stage1_quick import run_stage1


def test_slot_domain():
    result = run_stage1("https://slotgacor88.site")
    assert result.score >= 0.3


def test_affiliate_pattern():
    result = run_stage1("https://example.com/?ref=abc123")
    assert result.score >= 0.15


def test_clean_site():
    result = run_stage1("https://google.com")
    assert result.score < 0.15


def test_suspicious_tld():
    result = run_stage1("https://something.bet")
    assert result.score >= 0.2


def test_togel_path():
    result = run_stage1("https://example.com/togel-online")
    assert result.score >= 0.15
