from dataclasses import dataclass, field
from typing import List

from shared.job_parsing import ELIGIBILITY_MODELS, STRUCTURING_MODELS


@dataclass(frozen=True)
class EligibilityAgentConfig:
    """Default configuration for the Job Eligibility Checking Agent."""

    max_reasoning_chars: int = 1200
    structuring_models: List[str] = field(default_factory=lambda: list(STRUCTURING_MODELS))
    eligibility_models: List[str] = field(default_factory=lambda: list(ELIGIBILITY_MODELS))
