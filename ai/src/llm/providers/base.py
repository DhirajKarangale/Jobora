from abc import ABC, abstractmethod
import importlib.util
from typing import Any, ClassVar, Iterable, Optional

from llm.errors import classify_llm_error
from llm.models import LLMErrorInfo, LLMRequest, LLMResponse, ProviderConfig


def extract_message_text(response: Any) -> str:
    """Extracts plain string text from a LangChain message or raw provider response."""
    content = response.content if hasattr(response, "content") else response
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and "text" in part:
                parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return "" if content is None else str(content)


def _to_int_if_valid(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def extract_usage(response: Any) -> dict[str, int]:
    """Normalizes token usage metadata from LangChain or InferenceClient responses."""
    usage: dict[str, int] = {}
    usage_meta = getattr(response, "usage_metadata", None)
    if isinstance(usage_meta, dict):
        for src_key, dst_key in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("total_tokens", "total_tokens"),
        ):
            val = _to_int_if_valid(usage_meta.get(src_key))
            if val is not None:
                usage[dst_key] = val
        if usage:
            return usage

    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        token_usage = resp_meta.get("token_usage") or resp_meta.get("usage")
        if isinstance(token_usage, dict):
            for src_key, dst_key in (
                ("prompt_tokens", "input_tokens"),
                ("input_tokens", "input_tokens"),
                ("completion_tokens", "output_tokens"),
                ("output_tokens", "output_tokens"),
                ("total_tokens", "total_tokens"),
            ):
                val = _to_int_if_valid(token_usage.get(src_key))
                if val is not None and dst_key not in usage:
                    usage[dst_key] = val
            if usage:
                return usage

    raw_usage = getattr(response, "usage", None)
    if raw_usage is not None:
        if isinstance(raw_usage, dict):
            getter = raw_usage.get
        else:
            getter = lambda k: getattr(raw_usage, k, None)
        for src_key, dst_key in (
            ("prompt_tokens", "input_tokens"),
            ("input_tokens", "input_tokens"),
            ("completion_tokens", "output_tokens"),
            ("output_tokens", "output_tokens"),
            ("total_tokens", "total_tokens"),
        ):
            val = _to_int_if_valid(getter(src_key))
            if val is not None and dst_key not in usage:
                usage[dst_key] = val

    return usage


def extract_finish_reason(response: Any) -> Optional[str]:
    """Extracts normalized finish reason from LangChain or provider response objects."""
    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        reason = resp_meta.get("finish_reason") or resp_meta.get("stop_reason")
        if reason:
            return str(reason)
    choices = getattr(response, "choices", None)
    if isinstance(choices, list) and choices:
        reason = getattr(choices[0], "finish_reason", None)
        if reason:
            return str(reason)
    return None


def build_langchain_input(request: LLMRequest) -> Any:
    """Returns a raw prompt string or [SystemMessage, HumanMessage] when system_prompt is set."""
    if not request.system_prompt:
        return request.prompt
    from langchain_core.messages import HumanMessage, SystemMessage

    return [
        SystemMessage(content=request.system_prompt),
        HumanMessage(content=request.prompt),
    ]


def is_module_installed(module_name: str) -> bool:
    """Checks whether a Python package/module is importable without importing it."""
    return importlib.util.find_spec(module_name) is not None


class BaseLLMProvider(ABC):
    """Abstract base class implemented by every LLM provider integration."""

    adapter_name: ClassVar[str] = ""

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @property
    def name(self) -> str:
        return self.config.name

    def is_available(self) -> tuple[bool, str]:
        """Returns (True, '') when provider dependencies are available, else (False, reason)."""
        return True, ""

    def resolve_models(self, requested_models: Optional[list[str]] = None) -> list[Any]:
        """
        Resolves the ordered list of models to try for a request.
        If requested_models contains names matching configured models, prioritize them first
        while preserving configured models as fallback.
        """
        configured = list(self.config.models)
        if not requested_models:
            return configured

        configured_set = {self.model_display_name(m) for m in configured}
        prioritized: list[Any] = []
        seen: set[str] = set()

        for req in requested_models:
            req_name = str(req).strip()
            if req_name in configured_set and req_name not in seen:
                seen.add(req_name)
                prioritized.append(req_name)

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
        """Returns a skip reason if the provider cannot handle this request at all."""
        return None

    def classify_error(self, err: Exception, known_secrets: Iterable[str] = ()) -> LLMErrorInfo:
        """Classifies a provider exception into a secret-safe LLMErrorInfo."""
        return classify_llm_error(err, known_secrets=known_secrets)

    @abstractmethod
    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        """Executes a single request against one model using one API key."""
