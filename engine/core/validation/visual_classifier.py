import logging
from pathlib import Path

import joblib
import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from engine.config import settings

logger = logging.getLogger(__name__)

D = settings.DATA_DIR
MODEL_DIR = D / "models"
MODEL_PATH = MODEL_DIR / "visual_classifier.joblib"
SCALER_PATH = MODEL_DIR / "visual_scaler.joblib"

TRAINING_SCREENSHOTS = D / "training" / "screenshots"

GAMBLING_LABEL = 1
NOT_GAMBLING_LABEL = 0


def extract_features(image_path: str | Path) -> np.ndarray:
    """Extract ~130 visual features from a screenshot for gambling classification.

    Features: HSV histogram (96) + channel stats (6) + brightness stats (4)
    + saturation stats (4) + edge gradient stats (4) + region stats (12).
    No per-image k-means — fast and deterministic.
    """
    img = Image.open(image_path).convert("RGB")
    arr = np.asarray(img, dtype=np.float32) / 255.0

    features = []

    # 1. Color histogram — HSV (32 bins × 3 channels = 96 features)
    hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
    hsv[:, :, 0] = hsv[:, :, 0] / 360.0 * 255.0
    hsv = hsv / 255.0
    for c in range(3):
        hist, _ = np.histogram(hsv[:, :, c], bins=32, range=(0, 1), density=True)
        features.extend(hist)

    # 2. HSV channel statistics (6 features)
    for c in range(3):
        channel = hsv[:, :, c]
        features.append(float(channel.mean()))
        features.append(float(channel.std()))

    # 3. Grayscale brightness (4 features)
    gray = arr.mean(axis=2)
    features.append(float(gray.mean()))
    features.append(float(gray.std()))
    features.append(float((gray < 0.3).mean()))   # dark ratio
    features.append(float((gray > 0.9).mean()))   # bright ratio

    # 4. Saturation statistics (4 features)
    sat = hsv[:, :, 1]
    features.append(float(sat.mean()))
    features.append(float(sat.std()))
    features.append(float((sat > 0.7).mean()))    # high-sat ratio
    features.append(float((sat < 0.1).mean()))    # low-sat ratio

    # 5. Edge gradient (4 features)
    gx = np.abs(np.diff(gray, axis=1))
    gy = np.abs(np.diff(gray, axis=0))
    edge = (gx[:-1, :] + gy[:, :-1]) / 2.0
    features.append(float(edge.mean()))
    features.append(float(edge.std()))
    features.append(float((edge > 0.1).mean()))   # strong edge ratio
    features.append(float((edge < 0.01).mean()))  # flat region ratio

    # 6. Per-quadrant brightness (4 features)
    h, w = gray.shape
    qh, qw = h // 2, w // 2
    for dy, dx in [(0, 0), (0, qw), (qh, 0), (qh, qw)]:
        quad = gray[dy:dy+qh, dx:dx+qw]
        features.append(float(quad.mean()))

    return np.array(features, dtype=np.float64)


class VisualClassifier:
    """Local visual classifier for gambling site screenshots.

    Uses hand-crafted image features (color, brightness, edges) +
    Logistic Regression — fully offline, zero API calls.
    """

    def __init__(self):
        self._clf: LogisticRegression | None = None
        self._scaler: StandardScaler | None = None
        self._loaded = False

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> bool:
        if self._loaded:
            return True
        if not MODEL_PATH.exists() or not SCALER_PATH.exists():
            logger.warning("Visual model not found at %s — run 'ml train-visual' first", MODEL_PATH)
            return False
        try:
            self._clf = joblib.load(MODEL_PATH)
            self._scaler = joblib.load(SCALER_PATH)
            self._loaded = True
            logger.info("Visual classifier loaded from %s", MODEL_PATH)
            return True
        except Exception as e:
            logger.error("Failed to load visual model: %s", e)
            return False

    def train(self, gambling_dir: str | Path, not_gambling_dir: str | Path) -> dict:
        gambling_dir = Path(gambling_dir)
        not_gambling_dir = Path(not_gambling_dir)

        gambling_paths = sorted(gambling_dir.glob("*.jpg")) + sorted(gambling_dir.glob("*.jpeg")) + sorted(gambling_dir.glob("*.png"))
        not_gambling_paths = sorted(not_gambling_dir.glob("*.jpg")) + sorted(not_gambling_dir.glob("*.jpeg")) + sorted(not_gambling_dir.glob("*.png"))

        if len(gambling_paths) < 5 or len(not_gambling_paths) < 5:
            raise ValueError(
                f"Need at least 5 samples per class. Got: gambling={len(gambling_paths)}, not_gambling={len(not_gambling_paths)}"
            )

        logger.info("Training visual classifier on %d gambling + %d not_gambling screenshots",
                     len(gambling_paths), len(not_gambling_paths))

        X = []
        y = []
        errors = 0

        for path in gambling_paths:
            try:
                X.append(extract_features(path))
                y.append(GAMBLING_LABEL)
            except Exception as e:
                errors += 1
                logger.warning("Skipping %s: %s", path.name, e)

        for path in not_gambling_paths:
            try:
                X.append(extract_features(path))
                y.append(NOT_GAMBLING_LABEL)
            except Exception as e:
                errors += 1
                logger.warning("Skipping %s: %s", path.name, e)

        X = np.array(X)
        y = np.array(y)

        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)

        clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=42)
        clf.fit(X_scaled, y)

        self._clf = clf
        self._scaler = scaler
        self._loaded = True

        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        joblib.dump(clf, MODEL_PATH)
        joblib.dump(scaler, SCALER_PATH)

        accuracy = clf.score(X_scaled, y)
        logger.info("Visual model saved to %s (accuracy: %.1f%%)", MODEL_PATH, accuracy * 100)

        return {
            "gambling": len(gambling_paths),
            "not_gambling": len(not_gambling_paths),
            "errors": errors,
            "samples": len(X),
            "accuracy": accuracy,
        }

    @staticmethod
    def move_training_screenshot(src_path: str | Path, label: str) -> bool:
        src = Path(src_path)
        if not src.exists():
            return False
        if label == "gambling":
            dest_dir = TRAINING_SCREENSHOTS / "gambling"
        elif label == "not_gambling":
            dest_dir = TRAINING_SCREENSHOTS / "not_gambling"
        else:
            return False
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        if not dest.exists():
            import shutil
            shutil.move(str(src), str(dest))
        return True

    def predict(self, image_path: str | Path) -> tuple[int, float]:
        if not self._loaded and not self.load():
            return GAMBLING_LABEL, 0.50

        features = extract_features(image_path).reshape(1, -1)
        X_scaled = self._scaler.transform(features)
        proba = self._clf.predict_proba(X_scaled)[0]
        classes = self._clf.classes_
        gambling_idx = np.where(classes == GAMBLING_LABEL)[0]
        if len(gambling_idx) == 0:
            return GAMBLING_LABEL, 0.50
        gambling_prob = float(proba[gambling_idx[0]])
        label = GAMBLING_LABEL if gambling_prob >= 0.5 else NOT_GAMBLING_LABEL
        return label, gambling_prob


_classifier_instance: VisualClassifier | None = None


def get_visual_classifier() -> VisualClassifier:
    global _classifier_instance
    if _classifier_instance is None:
        _classifier_instance = VisualClassifier()
    return _classifier_instance


async def classify_visual(image_path: str | Path) -> dict:
    clf = get_visual_classifier()
    if not clf.loaded and not clf.load():
        return {
            "result": "UNCERTAIN",
            "score": 0.50,
            "status": "no_model",
        }
    label, prob = clf.predict(image_path)
    label_str = "GAMBLING" if label == GAMBLING_LABEL else "NOT_GAMBLING"
    return {
        "result": label_str,
        "score": prob,
        "status": "success",
    }
