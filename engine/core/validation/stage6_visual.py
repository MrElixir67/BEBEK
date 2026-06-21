"""Stage 6 — Visual Analysis using local ML classifier.

Takes a headless screenshot, extracts visual features
(color histogram, brightness, edge density), then classifies
with a local Logistic Regression model — zero API calls.

Screenshot is automatically saved as training data for future retraining.
"""

import hashlib
import json
import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from engine.config import settings
from engine.core.validation.browser import BrowserManager
from engine.core.validation.models import StageOutput, StageResult
from engine.core.validation.visual_classifier import classify_visual, get_visual_classifier

logger = logging.getLogger(__name__)
D = settings.DATA_DIR
SCREENSHOT_DIR = D / "screenshots" / "pending"
TRAINING_SCREENSHOTS = D / "training" / "screenshots"


def _check_playwright() -> str | None:
    try:
        import playwright  # noqa: F401
    except ImportError:
        return "Playwright tidak terinstall. Jalankan: pip install playwright && playwright install chromium"
    try:
        import playwright.async_api  # noqa: F401
    except Exception as e:
        return f"Playwright error: {e}"
    return None


def _save_training_pending(src_path: Path) -> None:
    """Copy screenshot to training pending folder — auto_label decides final label."""
    pending_dir = TRAINING_SCREENSHOTS / "pending"
    pending_dir.mkdir(parents=True, exist_ok=True)
    dest = pending_dir / src_path.name
    if not dest.exists():
        shutil.copy2(src_path, dest)
        logger.debug("Saved pending training screenshot to %s", dest)


async def run_stage6(url: str, client=None) -> StageOutput:
    pw_error = _check_playwright()
    if pw_error:
        return StageOutput(
            stage=6,
            name="Visual Analysis",
            result=StageResult.SKIP,
            score=0.50,
            details=f"Screenshot failed - Playwright/Chromium tidak tersedia: {pw_error}",
        )

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    day_dir = SCREENSHOT_DIR / today
    day_dir.mkdir(parents=True, exist_ok=True)

    browser = BrowserManager()
    jpeg_bytes = await browser.screenshot(url)

    if jpeg_bytes is None:
        return StageOutput(
            stage=6,
            name="Visual Analysis",
            result=StageResult.SKIP,
            score=0.50,
            details="Screenshot gagal — halaman tidak bisa di-load (timeout / down)",
        )

    sha256 = hashlib.sha256(jpeg_bytes).hexdigest()
    domain_name = urlparse(url).hostname or url
    safe_domain = "".join(c if c.isalnum() or c in ".-_" else "_" for c in domain_name).lower().strip(".")
    timestamp = datetime.now(UTC).strftime("%H%M%S")
    evidence_path = day_dir / f"{safe_domain}_{timestamp}.jpg"
    evidence_path.write_bytes(jpeg_bytes)

    # Try local visual classifier
    clf = get_visual_classifier()
    if not clf.loaded and not clf.load():
        # No model trained yet — save screenshot for future training, return neutral
        _save_training_pending(evidence_path)
        return StageOutput(
            stage=6,
            name="Visual Analysis",
            result=StageResult.SKIP,
            score=0.50,
            details=json.dumps({
                "label": "NO_MODEL",
                "evidence_path": str(evidence_path),
                "evidence_sha256": sha256,
                "captured_at": datetime.now(UTC).isoformat(),
                "note": "Belum ada model visual. Screenshot disimpan untuk training.",
            }),
        )

    result = await classify_visual(evidence_path)
    label = result["result"]

    # Save to training pending folder — auto_label decides final label
    _save_training_pending(evidence_path)

    details = json.dumps({
        "label": label,
        "score": round(result["score"], 4),
        "evidence_path": str(evidence_path),
        "evidence_sha256": sha256,
        "captured_at": datetime.now(UTC).isoformat(),
    })

    if label == "GAMBLING":
        return StageOutput(
            stage=6,
            name="Visual Analysis",
            result=StageResult.PASS,
            score=result["score"],
            details=details,
        )

    return StageOutput(
        stage=6,
        name="Visual Analysis",
        result=StageResult.FAIL,
        score=result["score"],
        details=details,
    )
