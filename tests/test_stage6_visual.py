"""Tests for Stage 6 — Visual Analysis (local ML classifier)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from engine.core.validation.browser import BrowserManager
from engine.core.validation.stage6_visual import run_stage6


def _fake_jpeg() -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"


# ── run_stage6 tests ─────────────────────────────────────────


@patch("engine.core.validation.stage6_visual.classify_visual", new_callable=AsyncMock)
@patch("engine.core.validation.stage6_visual.BrowserManager")
async def test_stage6_gambling(mock_browser_cls, mock_visual):
    mock_browser = MagicMock()
    mock_browser.screenshot = AsyncMock(return_value=_fake_jpeg())
    mock_browser_cls.return_value = mock_browser
    mock_visual.return_value = {"result": "GAMBLING", "score": 0.85}
    output = await run_stage6("https://example.com")
    assert output.stage == 6
    assert output.score == 0.85
    assert output.result.value == "PASS"


@patch("engine.core.validation.stage6_visual.classify_visual", new_callable=AsyncMock)
@patch("engine.core.validation.stage6_visual.BrowserManager")
async def test_stage6_not_gambling(mock_browser_cls, mock_visual):
    mock_browser = MagicMock()
    mock_browser.screenshot = AsyncMock(return_value=_fake_jpeg())
    mock_browser_cls.return_value = mock_browser
    mock_visual.return_value = {"result": "NOT_GAMBLING", "score": 0.10}
    output = await run_stage6("https://example.com")
    assert output.stage == 6
    assert output.score == 0.10
    assert output.result.value == "FAIL"


@patch("engine.core.validation.stage6_visual.BrowserManager")
async def test_stage6_screenshot_fail(mock_browser_cls):
    mock_browser = MagicMock()
    mock_browser.screenshot = AsyncMock(return_value=None)
    mock_browser_cls.return_value = mock_browser
    output = await run_stage6("https://example.com")
    assert output.stage == 6
    assert output.score == 0.50
    assert output.result.value == "SKIP"
    assert "Screenshot gagal" in output.details


@patch("engine.core.validation.stage6_visual.classify_visual", new_callable=AsyncMock)
@patch("engine.core.validation.stage6_visual.BrowserManager")
async def test_stage6_evidence_saved(mock_browser_cls, mock_visual, tmp_path):
    import json
    from pathlib import Path

    from engine.core.validation import stage6_visual
    stage6_visual.EVIDENCE_DIR = tmp_path
    mock_browser = MagicMock()
    mock_browser.screenshot = AsyncMock(return_value=_fake_jpeg())
    mock_browser_cls.return_value = mock_browser
    mock_visual.return_value = {"result": "GAMBLING", "score": 0.85}
    output = await run_stage6("https://example.com")
    det = json.loads(output.details)
    assert "evidence_path" in det
    assert "evidence_sha256" in det
    evidence_file = Path(det["evidence_path"])
    assert evidence_file.exists()
    assert len(det["evidence_sha256"]) == 64


# ── BrowserManager tests ─────────────────────────────────────


def _fake_async_mock_page():
    page = AsyncMock()
    page.screenshot = AsyncMock(return_value=b"fake-screenshot")
    return page


@pytest.mark.skipif(not __import__("importlib").util.find_spec("playwright"), reason="playwright not installed")
@patch("engine.core.validation.browser.BrowserManager._ensure_browser", new_callable=AsyncMock)
async def test_browser_prewarm(mock_ensure):
    bm = BrowserManager()
    await bm.close()
    await bm.prewarm()
    assert bm._browser is None


@patch("engine.core.validation.browser.BrowserManager._ensure_browser", new_callable=AsyncMock)
async def test_browser_cache_hit(mock_ensure):
    from datetime import date
    bm = BrowserManager()
    bm._screenshot_cache["https://example.com"] = (date.today(), b"cached-data")
    result = await bm.screenshot("https://example.com")
    assert result == b"cached-data"
    mock_ensure.assert_not_called()


@patch("engine.core.validation.browser.BrowserManager._ensure_browser", new_callable=AsyncMock)
async def test_browser_semaphore(mock_ensure):
    bm = BrowserManager()
    assert bm._page_semaphore._value == 2


# ── Engine integration ───────────────────────────────────────


async def test_engine_includes_stage6():
    from engine.core.validation.engine import ValidationEngine
    from engine.core.validation.models import StageOutput, StageResult

    engine = ValidationEngine()
    mock_stages = [
        (2, "Cloaking Detection", AsyncMock(return_value=StageOutput(2, "Cloaking Detection", StageResult.PASS, 0.5)), True),
        (3, "Content Analysis", AsyncMock(return_value=StageOutput(3, "Content Analysis", StageResult.FAIL, 0.3)), True),
        (4, "Link Graph", MagicMock(return_value=StageOutput(4, "Link Graph", StageResult.PASS, 0.4)), False),
        (5, "ML Classifier", AsyncMock(return_value=StageOutput(5, "ML Classifier", StageResult.SKIP, 0.5)), True),
        (6, "Visual Analysis", AsyncMock(return_value=StageOutput(6, "Visual Analysis", StageResult.PASS, 0.85)), True),
    ]
    engine.stages = engine.stages[:2] + mock_stages
    result = await engine.run_async("https://example.com")
    stage_nums = [s.stage for s in result.stages]
    assert 6 in stage_nums
