import csv
import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from engine.config import settings

logger = logging.getLogger(__name__)

D = settings.DATA_DIR
URL_JUDOL = D / "urls" / "gambling.txt"
URL_SAFE = D / "urls" / "safe.txt"
TRAINING_CSV = D / "training" / "gambling_samples.csv"
SCREENSHOTS_PENDING = D / "training" / "screenshots" / "pending"
SCREENSHOTS_GAMBLING = D / "training" / "screenshots" / "gambling"
SCREENSHOTS_NOT_GAMBLING = D / "training" / "screenshots" / "not_gambling"

FETCH_TIMEOUT = 8

_pending_retrain_count = 0
RETRAIN_THRESHOLD = 10


def check_and_retrain() -> None:
    """Auto-retrain ML models if enough new samples accumulated."""
    global _pending_retrain_count
    if _pending_retrain_count < RETRAIN_THRESHOLD:
        return

    logger.info("Auto-retrain triggered (%d new samples)", _pending_retrain_count)
    try:
        from engine.core.validation.ml_classifier import GamblingClassifier
        clf = GamblingClassifier()
        result = clf.train()
        logger.info("ML retrained: %d samples, accuracy %.1f%%", result["samples"], result["accuracy"] * 100)

        from engine.core.validation.visual_classifier import VisualClassifier
        vclf = VisualClassifier()
        vclf.train(SCREENSHOTS_GAMBLING, SCREENSHOTS_NOT_GAMBLING)
        logger.info("Visual classifier retrained")
    except Exception as e:
        logger.warning("Auto-retrain failed: %s", e)
    _pending_retrain_count = 0
    logger.info("Auto-retrain complete")
FETCH_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)


def _is_dup_in_file(filepath: Path, url: str) -> bool:
    if not filepath.exists():
        return False
    url_lower = url.lower().rstrip("/")
    for line in filepath.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line.lower().rstrip("/") == url_lower:
            return True
    return False


def _append_to_file(filepath: Path, url: str) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    if not filepath.exists():
        filepath.write_text("# BEBEK — auto-generated URL list\n", encoding="utf-8")
    if not _is_dup_in_file(filepath, url):
        with filepath.open("a", encoding="utf-8") as f:
            f.write(url + "\n")


def _fetch_visible_text(url: str) -> str:
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": FETCH_UA},
            follow_redirects=True,
            timeout=FETCH_TIMEOUT,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        for tag in soup(["script", "style", "meta", "head", "noscript"]):
            tag.decompose()
        return soup.get_text(separator=" ", strip=True)
    except Exception as e:
        logger.debug("Failed to fetch visible text for %s: %s", url, e)
        return ""


def _append_csv(text: str, label: int, source: str, confidence: float, url: str) -> None:
    if not text:
        return
    TRAINING_CSV.parent.mkdir(parents=True, exist_ok=True)
    new_file = not TRAINING_CSV.exists()
    with TRAINING_CSV.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["text", "label", "source", "confidence", "url", "scanned_at"])
        writer.writerow([
            text[:5000].strip(),
            label,
            source,
            round(confidence, 4),
            url,
            datetime.now(UTC).isoformat(),
        ])


def _is_blank_screenshot(src_path: Path) -> bool:
    """Check if screenshot is blank/white/black/error/parked page.

    Returns True if the image should NOT be used for training.
    """
    try:
        import numpy as np
        from PIL import Image
        img = Image.open(src_path).convert("L")
        arr = np.asarray(img, dtype=np.float32) / 255.0
        mean_brightness = float(arr.mean())
        if mean_brightness > 0.93 or mean_brightness < 0.07:
            return True
        unique_ratio = len(np.unique(arr)) / 255.0
        if unique_ratio < 0.05:
            return True
        # Check for parked domain pages via OCR-like text extraction
        img_rgb = Image.open(src_path).convert("RGB")
        # Sample pixels to detect common parking page colors (bright white bg with colored links)
        # Parked pages typically have very uniform background
        arr_rgb = np.asarray(img_rgb, dtype=np.float32) / 255.0
        bg_uniformity = float(np.std(arr_rgb[:, :, 0]) + np.std(arr_rgb[:, :, 1]) + np.std(arr_rgb[:, :, 2]))
        if bg_uniformity < 15:
            # Very uniform background — likely parked/blank page
            return True
    except Exception:
        pass
    return False


def _is_parked_page(html: str) -> bool:
    """Check if HTML content is a parked domain page.

    Returns True if the page is parked/for-sale/coming-soon.
    """
    if not html:
        return False
    html_lower = html.lower()
    parked_indicators = [
        "domain is for sale", "domain for sale", "buy this domain",
        "website coming soon", "coming soon", "under construction",
        "this domain", "parked page", "domain parked",
        "dynadot", "sedo", "afternic", "godaddy",
        "free credit report", "mp3 music downloads", "breaking news",
        "domain has expired", "expired domain",
    ]
    hits = sum(1 for indicator in parked_indicators if indicator in html_lower)
    if hits >= 2:
        return True
    return False


def _move_screenshot(src_path: str | None, label: str) -> None:
    """Move screenshot from pending/ to training folder.

    Always moves from pending/ (never from evidence/) to preserve
    evidence screenshots for chain of custody.
    """
    if not src_path:
        return
    src_name = Path(src_path).name
    src = SCREENSHOTS_PENDING / src_name
    if not src.exists():
        logger.debug("No pending screenshot for %s — skipping", src_name)
        return
    if _is_blank_screenshot(src):
        logger.debug("Skipping blank screenshot: %s", src_name)
        src.unlink(missing_ok=True)
        return
    dest_dir = SCREENSHOTS_GAMBLING if label == "gambling" else SCREENSHOTS_NOT_GAMBLING
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src_name
    if not dest.exists():
        shutil.move(str(src), str(dest))
        logger.debug("Moved screenshot %s -> %s", src_name, dest_dir.name)


def _record_gambling(url: str, evidence_path: str | None, confidence: float) -> None:
    global _pending_retrain_count
    _append_to_file(URL_JUDOL, url)
    text = _fetch_visible_text(url)
    _append_csv(text, label=1, source="auto", confidence=confidence, url=url)
    _move_screenshot(evidence_path, "gambling")
    _pending_retrain_count += 1
    logger.info("Auto-labeled GAMBLING: %s (conf=%.2f) — %d pending retrain", url, confidence, _pending_retrain_count)
    check_and_retrain()


def _verify_with_visual_classifier(evidence_path: str | None) -> bool:
    """Verify screenshot is truly NOT gambling before moving to training.

    Returns True if safe to label as NOT_GAMBLING.
    """
    if not evidence_path:
        return True
    src = Path(evidence_path)
    if not src.exists():
        pending_copy = SCREENSHOTS_PENDING / src.name
        if pending_copy.exists():
            src = pending_copy
        else:
            return True
    try:
        from engine.core.validation.visual_classifier import classify_visual
        result = classify_visual(str(src))
        if result["result"] == "GAMBLING" and result["score"] >= 0.80:
            logger.warning("Visual classifier thinks screenshot is GAMBLING (%.2f) — skipping not_gambling label for %s",
                          result["score"], evidence_path)
            return False
    except Exception as e:
        logger.debug("Visual classifier check failed: %s", e)
    return True


def _record_not_gambling(url: str, evidence_path: str | None) -> None:
    _append_to_file(URL_SAFE, url)
    text = _fetch_visible_text(url)
    _append_csv(text, label=0, source="whitelist", confidence=1.0, url=url)
    if _verify_with_visual_classifier(evidence_path):
        _move_screenshot(evidence_path, "not_gambling")
    logger.info("Auto-labeled NOT_GAMBLING: %s (whitelist)", url)


def on_scan_complete(
    url: str,
    status: str,
    confidence: float,
    stages: list,
    evidence_path: str | None = None,
    whitelist_override: bool = False,
    force_label: bool = False,
) -> dict | None:
    if not settings.auto_label_enabled and not force_label:
        return None

    if status == "gambling":
        if force_label or (confidence >= settings.auto_label_confidence_threshold
                           and next((s.score for s in stages if s.stage == 7), 0.0) >= settings.auto_label_stage7_threshold):
            _record_gambling(url, evidence_path, confidence)
            return {"label": "gambling", "source": "auto" if not force_label else "force", "url": url, "confidence": confidence}

    if status == "not_gambling" and whitelist_override:
        _record_not_gambling(url, evidence_path)
        return {"label": "not_gambling", "source": "whitelist", "url": url, "confidence": 1.0}

    return None
