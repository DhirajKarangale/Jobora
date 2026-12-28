from dataclasses import dataclass, field
from typing import List

from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_models import TARGET_MATCH_SCORE


@dataclass(frozen=True)
class ResumeEvaluationAgentConfig:
    """Default configuration for the Resume Evaluation Agent."""

    target_match_score: float = TARGET_MATCH_SCORE
    target_shortlisting_chances: str = "VERY_HIGH"
    models: List[str] = field(default_factory=lambda: list(ELIGIBILITY_MODELS))
