"""Base interface and shared helpers for native LLM provider adapters (zero LangChain deps)."""

from __future__ import annotations

from abc import ABC, abstractmethod
import hashlib
import importlib.util
import threading
from typing import Any, ClassVar, Iterable, Optional

from llm.errors import classify_llm_error
from llm.models import LLMErrorInfo, LLMRequest, LLMResponse, ProviderConfig

_CLIENT_CACHE_LOCK = threading.Lock()
_CLIENT_CACHE: dict[tuple[str, ...], Any] = {}


def get_cached_client(cache_key: tuple[str, ...], factory):
    """Thread-safe SDK client cache for HTTP keep-alive and connection reuse."""
    with _CLIENT_CACHE_LOCK:
        client = _CLIENT_CACHE.get(cache_key)
        if client is None:
            client = factory()
            _CLIENT_CACHE[cache_key] = client
        return client


def fingerprint_secret(api_key: str) -> str:
    return hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]


def is_module_installed(module_name: str) -> bool:
    """Checks whether a Python package/module is importable without importing it."""
    return importlib.util.find_spec(module_name) is not None


def schema_to_json_schema(response_schema: Any) -> Optional[dict[str, Any]]:
    """Convert a Pydantic v2 BaseModel subclass into a JSON Schema dict if applicable."""
    if response_schema is None:
        return None
    if hasattr(response_schema, "model_json_schema"):
        return response_schema.model_json_schema()
    if isinstance(response_schema, dict):
        return response_schema
    return None


def _to_int_if_valid(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def extract_usage(response: Any) -> dict[str, int]:
    """Normalize token usage across google-genai, openai, and anthropic responses."""
    usage: dict[str, int] = {}

    # google-genai usage_metadata
    g_meta = getattr(response, "usage_metadata", None)
    if g_meta is not None and not isinstance(g_meta, dict):
        for src, dst in (
            ("prompt_token_count", "input_tokens"),
            ("candidates_token_count", "output_tokens"),
            ("total_token_count", "total_tokens"),
            ("cached_content_token_count", "cached_tokens"),
        ):
            val = _to_int_if_valid(getattr(g_meta, src, None))
            if val is not None:
                usage[dst] = val
        if usage:
            return usage

    raw_usage = getattr(response, "usage", None)
    if raw_usage is not None:
        getter = raw_usage.get if isinstance(raw_usage, dict) else (lambda k: getattr(raw_usage, k, None))
        for src, dst in (
            ("prompt_tokens", "input_tokens"),
            ("input_tokens", "input_tokens"),
            ("completion_tokens", "output_tokens"),
            ("output_tokens", "output_tokens"),
            ("total_tokens", "total_tokens"),
            ("cache_read_input_tokens", "cached_tokens"),
        ):
            val = _to_int_if_valid(getter(src))
            if val is not None and dst not in usage:
                usage[dst] = val
        # OpenAI prompt_tokens_details.cached_tokens
        details = getter("prompt_tokens_details")
        if details is not None and "cached_tokens" not in usage:
            d_get = details.get if isinstance(details, dict) else (lambda k: getattr(details, k, None))
            c_val = _to_int_if_valid(d_get("cached_tokens"))
            if c_val is not None:
                usage["cached_tokens"] = c_val

    if "total_tokens" not in usage and ("input_tokens" in usage or "output_tokens" in usage):
        usage["total_tokens"] = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    return usage


def extract_finish_reason(response: Any) -> Optional[str]:
    """Extract normalized finish/stop reason from native SDK responses."""
    stop_reason = getattr(response, "stop_reason", None)
    if stop_reason:
        return str(stop_reason)
    choices = getattr(response, "choices", None)
    if isinstance(choices, list) and choices:
        reason = getattr(choices[0], "finish_reason", None)
        if reason:
            return str(reason)
    candidates = getattr(response, "candidates", None)
    if isinstance(candidates, list) and candidates:
        reason = getattr(candidates[0], "finish_reason", None)
        if reason is not None:
            return str(getattr(reason, "value", reason))
    return None


class BaseLLMProvider(ABC):
    """Abstract base class implemented by native LLM provider adapters."""

    adapter_name: ClassVar[str] = ""

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @property
    def name(self) -> str:
        return self.config.name

    def is_available(self) -> tuple[bool, str]:
        return True, ""

    def resolve_models(self, requested_models: Optional[list[str]] = None) -> list[Any]:
        configured = list(self.config.models)
        if not requested_models:
            return configured

        configured_map: dict[str, Any] = {}
        for model in configured:
            display = self.model_display_name(model)
            if display and display not in configured_map:
                configured_map[display] = model

        prioritized: list[Any] = []
        seen: set[str] = set()

        for req in requested_models:
            req_name = str(req).strip()
            if req_name in configured_map and req_name not in seen:
                seen.add(req_name)
                prioritized.append(configured_map[req_name])

        for model in configured:
            display = self.model_display_name(model)
            if display not in seen:
                seen.add(display)
                prioritized.append(model)
        return prioritized

    def model_display_name(self, model: Any) -> str:
        if isinstance(model, dict):
            return str(model.get("model_id") or model.get("name") or "")
        return str(model)

    def preflight_check(self, request: LLMRequest) -> Optional[str]:
        return None

    def model_preflight_check(self, request: LLMRequest, model: Any) -> Optional[str]:
        return None

    def classify_error(self, err: Exception, known_secrets: Iterable[str] = ()) -> LLMErrorInfo:
        return classify_llm_error(err, known_secrets=known_secrets)

    @abstractmethod
    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        """Execute a single request against one model using one API key."""
