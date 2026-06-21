from engine.core.ingest.normalizer import normalize_url
from engine.core.validation.models import StageOutput, StageResult


def run_stage0(raw_url: str) -> StageOutput:
    """Stage 0 — Normalize URL to canonical form.

    Removes www, trailing slash, sorts query params, etc.
    """
    normalized = normalize_url(raw_url)
    return StageOutput(
        stage=0,
        name="Normalisasi",
        result=StageResult.PASS,
        score=1.0,
        details=normalized,
    )
