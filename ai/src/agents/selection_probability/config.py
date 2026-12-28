from dataclasses import dataclass


@dataclass(frozen=True)
class SelectionProbabilityAgentConfig:
    """Default configuration for the Candidate Selection Probability Agent."""

    min_probability: float = 2.0
    max_probability: float = 88.0
    ineligible_cap: float = 30.0
