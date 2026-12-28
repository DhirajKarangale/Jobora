from dataclasses import dataclass, field
from typing import List

from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_models import MAX_OPTIMIZATION_ATTEMPTS


@dataclass(frozen=True)
class ResumeOptimizationAgentConfig:
    """Default configuration for the Resume Optimization Agent."""

    max_attempts: int = MAX_OPTIMIZATION_ATTEMPTS
    models: List[str] = field(default_factory=lambda: list(ELIGIBILITY_MODELS))
