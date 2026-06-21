from dataclasses import dataclass, field
from enum import Enum


class StageResult(Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"


class ValidationStatus(Enum):
    GAMBLING = "GAMBLING"
    NOT_GAMBLING = "NOT_GAMBLING"


@dataclass
class StageOutput:
    stage: int
    name: str
    result: StageResult
    score: float = 0.0
    details: str = ""


@dataclass
class ValidationResult:
    url: str
    normalized_url: str
    status: ValidationStatus
    confidence: float
    stages: list[StageOutput] = field(default_factory=list)
    error: str = ""
