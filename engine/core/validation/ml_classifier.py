import logging
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from engine.config import settings

logger = logging.getLogger(__name__)

D = settings.DATA_DIR
MODEL_DIR = D / "models"
MODEL_PATH = MODEL_DIR / "gambling_classifier.joblib"
VECTORIZER_PATH = MODEL_DIR / "gambling_vectorizer.joblib"

TRAINING_DATA_PATH = D / "training" / "gambling_samples.csv"

GAMBLING_LABEL = 1
NOT_GAMBLING_LABEL = 0


class GamblingClassifier:
    """Local ML classifier for detecting gambling sites.

    Uses TF-IDF + Logistic Regression — zero API calls, runs fully offline.
    """

    def __init__(self):
        self._pipeline: Pipeline | None = None
        self._loaded = False

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> bool:
        if self._loaded and self._pipeline is not None:
            return True
        if not MODEL_PATH.exists():
            logger.warning("Model file not found at %s — run 'bebek ml train' first", MODEL_PATH)
            return False
        try:
            self._pipeline = joblib.load(MODEL_PATH)
            self._loaded = True
            logger.info("ML classifier model loaded from %s", MODEL_PATH)
            return True
        except Exception as e:
            logger.error("Failed to load model: %s", e)
            return False

    def train(self, csv_path: str | Path | None = None) -> dict:
        from csv import DictReader

        path = Path(csv_path) if csv_path else TRAINING_DATA_PATH
        if not path.exists():
            raise FileNotFoundError(f"Training data not found at {path}")

        texts: list[str] = []
        labels: list[int] = []
        with open(path, encoding="utf-8") as f:
            reader = DictReader(f)
            for row in reader:
                texts.append(row["text"])
                labels.append(int(row["label"]))

        counts = {GAMBLING_LABEL: labels.count(GAMBLING_LABEL), NOT_GAMBLING_LABEL: labels.count(NOT_GAMBLING_LABEL)}
        logger.info("Training ML classifier on %d samples (%d gambling, %d not)", len(texts), counts[1], counts[0])

        pipeline = Pipeline([
            ("tfidf", TfidfVectorizer(
                max_features=5000,
                ngram_range=(1, 3),
                sublinear_tf=True,
                stop_words=["dan", "di", "ke", "dari", "yang", "ini", "itu", "dengan", "untuk", "pada", "adalah", "akan", "telah", "sudah", "bisa", "tidak", "ada", "juga", "saya", "kami", "kita", "mereka", "atau", "tetapi", "namun", "karena", "sehingga", "sangat", "lebih", "dapat", "telah", "oleh", "sebagai", "antara", "tentang", "setelah", "seperti", "saat", "tanpa", "serta", "agar", "hanya", "masih", "selalu", "sering", "baru", "semua", "satu", "lain", "besar", "kecil", "baik", "buruk", "lama", "baru"],
            )),
            ("clf", LogisticRegression(
                C=1.0,
                class_weight="balanced",
                max_iter=1000,
                random_state=42,
            )),
        ])

        pipeline.fit(texts, labels)
        self._pipeline = pipeline
        self._loaded = True

        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        joblib.dump(pipeline, MODEL_PATH)
        logger.info("Model saved to %s", MODEL_PATH)

        accuracy = pipeline.score(texts, labels)
        return {"samples": len(texts), "gambling": counts[1], "not_gambling": counts[0], "accuracy": accuracy}

    @staticmethod
    def append_training_csv(text: str, label: int, source: str = "auto", confidence: float = 0.0, url: str = "") -> bool:
        if not text or not text.strip():
            return False
        from csv import writer as csv_writer
        TRAINING_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
        new_file = not TRAINING_DATA_PATH.exists()
        with TRAINING_DATA_PATH.open("a", newline="", encoding="utf-8") as f:
            w = csv_writer(f)
            if new_file:
                w.writerow(["text", "label", "source", "confidence", "url", "scanned_at"])
            from datetime import UTC, datetime
            w.writerow([text[:5000].strip(), label, source, round(confidence, 4), url, datetime.now(UTC).isoformat()])
        return True

    @staticmethod
    def count_new_samples_since(timestamp_iso: str) -> int:
        from csv import DictReader
        if not TRAINING_DATA_PATH.exists():
            return 0
        count = 0
        with TRAINING_DATA_PATH.open(encoding="utf-8") as f:
            for row in DictReader(f):
                scanned = row.get("scanned_at", "")
                if scanned and scanned > timestamp_iso:
                    count += 1
        return count

    def predict(self, text: str) -> tuple[int, float]:
        if not self._loaded and not self.load():
            return GAMBLING_LABEL, 0.50

        proba = self._pipeline.predict_proba([text])[0]
        classes = self._pipeline.classes_
        gambling_idx = np.where(classes == GAMBLING_LABEL)[0]
        if len(gambling_idx) == 0:
            return GAMBLING_LABEL, 0.50
        gambling_prob = float(proba[gambling_idx[0]])
        label = GAMBLING_LABEL if gambling_prob >= 0.5 else NOT_GAMBLING_LABEL
        return label, gambling_prob

    def predict_label(self, text: str) -> str:
        label, _ = self.predict(text)
        return "GAMBLING" if label == GAMBLING_LABEL else "NOT_GAMBLING"

    def predict_confidence(self, text: str) -> float:
        _, prob = self.predict(text)
        return prob


_classifier_instance: GamblingClassifier | None = None


def get_classifier() -> GamblingClassifier:
    global _classifier_instance
    if _classifier_instance is None:
        _classifier_instance = GamblingClassifier()
    return _classifier_instance


async def classify_local(text: str) -> dict:
    clf = get_classifier()
    if not clf.loaded and not clf.load():
        return {
            "result": "UNCERTAIN",
            "score": 0.50,
            "model_used": "local-tfidf",
            "status": "no_model",
        }

    label, prob = clf.predict(text)
    label_str = "GAMBLING" if label == GAMBLING_LABEL else "NOT_GAMBLING"
    return {
        "result": label_str,
        "score": prob,
        "model_used": "local-tfidf",
        "status": "success",
    }
