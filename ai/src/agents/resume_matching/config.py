from dataclasses import dataclass, field
from typing import Dict, List

from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_analysis import DIMENSION_WEIGHTS


@dataclass(frozen=True)
class ResumeMatchingAgentConfig:
    """Default configuration for the Resume-JD Matching & Scoring Agent."""

    max_json_retries: int = 2
    models: List[str] = field(default_factory=lambda: list(ELIGIBILITY_MODELS))
    dimension_weights: Dict[str, float] = field(default_factory=lambda: dict(DIMENSION_WEIGHTS))
