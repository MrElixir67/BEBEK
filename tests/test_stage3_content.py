import pytest

from engine.core.validation.stage3_content import (
    GAMBLING_KEYWORDS_WEIGHTED,
    STRUCTURAL_INDICATORS,
)


def test_gambling_keywords_not_empty():
    assert len(GAMBLING_KEYWORDS_WEIGHTED) > 20


def test_structural_indicators_not_empty():
    assert len(STRUCTURAL_INDICATORS) > 5


def test_keyword_weights_positive():
    for kw, weight in GAMBLING_KEYWORDS_WEIGHTED.items():
        assert weight > 0, f"{kw} has zero weight"


@pytest.mark.parametrize("pattern,weight,label", STRUCTURAL_INDICATORS)
def test_indicator_patterns(pattern, weight, label):
    assert weight > 0
    assert label
