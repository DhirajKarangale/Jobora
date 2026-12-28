from dataclasses import dataclass, field
from typing import List

from shared.job_parsing import ELIGIBILITY_MODELS


@dataclass(frozen=True)
class ResumeSelectionAgentConfig:
    """Default configuration for the Resume Selection Agent."""

    allow_llm: bool = True
    fallback_profile: str = "MERN"
    models: List[str] = field(default_factory=lambda: list(ELIGIBILITY_MODELS))
