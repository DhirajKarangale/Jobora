from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class LLMProviderAgentConfig:
    """Default configuration for the LLM Provider Management Agent."""

    config_path: Optional[str] = None
    provider_priority: Optional[list[str]] = None
