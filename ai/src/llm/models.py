from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class AllTokensExhaustedException(Exception):
    """Raised when all configured LLM providers and API keys are exhausted."""


class ErrorCategory(str, Enum):
    """Normalized error categories used by the central LLM manager."""

    AUTHENTICATION = "authentication"
    BILLING_EXHAUSTED = "billing_exhausted"
    RATE_LIMIT = "rate_limit"
    TOKEN_LIMIT = "token_limit"
    MODEL_UNAVAILABLE = "model_unavailable"
    TIMEOUT = "timeout"
    EMPTY_RESPONSE = "empty_response"
    DEPENDENCY_MISSING = "dependency_missing"
    PROVIDER_ERROR = "provider_error"


@dataclass(frozen=True)
class LLMErrorInfo:
    """Classified, secret-safe error metadata returned by error classifiers."""

    category: ErrorCategory
    safe_message: str
    status_code: Optional[int] = None
    permanent_key_failure: bool = False
    skip_model: bool = False
    skip_provider: bool = False
    retry_after_seconds: Optional[float] = None


@dataclass(frozen=True)
class LLMRequest:
    """Consistent request structure accepted by all LLM providers."""

    prompt: str
    temperature: float = 0.0
    model_names: Optional[list[str]] = None
    system_prompt: Optional[str] = None
    max_tokens: Optional[int] = None
    timeout: Optional[float] = None
    response_schema: Optional[Any] = None
    tier: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResponse:
    """Consistent, secret-safe response structure returned by all LLM providers."""

    text: str
    provider: str
    model: str
    key_index: int
    latency_ms: float
    usage: dict[str, int] = field(default_factory=dict)
    finish_reason: Optional[str] = None


@dataclass
class ProviderConfig:
    """Configuration for a single LLM provider instance."""

    name: str
    adapter: str
    api_key_env: str = ""
    enabled: bool = True
    models: list[Any] = field(default_factory=list)
    timeout_seconds: Optional[float] = None
    max_timeouts: Optional[int] = None
    api_keys: Optional[list[str]] = None
    model_catalog: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMManagerConfig:
    """Top-level configuration controlling provider priority, task tiers, defaults, and providers."""

    provider_priority: list[str]
    timeout_seconds: float = 60.0
    max_timeouts_per_provider: int = 2
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    task_tiers: dict[str, list[str]] = field(default_factory=dict)
    task_tier_models: dict[str, dict[str, list[str]]] = field(default_factory=dict)
