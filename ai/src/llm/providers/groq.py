import re
import time
from typing import Any, ClassVar, Iterable, Optional

from llm.errors import classify_llm_error, get_http_status_code, redact_secrets
from llm.models import ErrorCategory, LLMErrorInfo, LLMRequest, LLMResponse
from llm.providers.base import (
    BaseLLMProvider,
    build_langchain_input,
    extract_finish_reason,
    extract_message_text,
    extract_usage,
    is_module_installed,
)

_DEFAULT_PROMPT_TOKEN_OVERHEAD = 180
_DEFAULT_TPM_SAFETY_MARGIN = 1200
_DEFAULT_MIN_RESPONSE_TOKENS = 1100
_DEFAULT_MAX_RESPONSE_TOKENS = 2800
_DEFAULT_RESPONSE_TOKEN_BUFFER = 150
_TPM_LIMIT_RE = re.compile(r"limit\s+(\d+).*?requested\s+(\d+)", re.IGNORECASE)


class GroqProvider(BaseLLMProvider):
    """Groq provider backed by langchain_groq with TPM pre-flight and token-limit handling."""

    adapter_name: ClassVar[str] = "groq"

    def is_available(self) -> tuple[bool, str]:
        if not is_module_installed("langchain_groq"):
            return False, "langchain_groq is not installed"
        return True, ""

    def _estimate_prompt_tokens(self, request: LLMRequest) -> int:
        full_text = f"{request.system_prompt}\n{request.prompt}" if request.system_prompt else request.prompt
        overhead = int(self.config.extra.get("prompt_token_overhead", _DEFAULT_PROMPT_TOKEN_OVERHEAD))
        return max(1, len(full_text) // 3) + overhead

    def preflight_check(self, request: LLMRequest) -> Optional[str]:
        tpm_limit = self.config.extra.get("tpm_limit")
        if tpm_limit is None:
            return None
        tpm_limit_int = int(tpm_limit)
        safety_margin = int(self.config.extra.get("tpm_safety_margin", _DEFAULT_TPM_SAFETY_MARGIN))
        est_prompt_tokens = self._estimate_prompt_tokens(request)
        if est_prompt_tokens > tpm_limit_int - safety_margin:
            return (
                f"Prompt (~{est_prompt_tokens} est tokens) too close to Groq "
                f"{tpm_limit_int} TPM limit; skipping provider"
            )
        return None

    def _compute_max_tokens(self, request: LLMRequest) -> int:
        min_resp = int(self.config.extra.get("min_response_tokens", _DEFAULT_MIN_RESPONSE_TOKENS))
        max_resp = int(self.config.extra.get("max_response_tokens", _DEFAULT_MAX_RESPONSE_TOKENS))
        tpm_limit = self.config.extra.get("tpm_limit")
        if tpm_limit is not None:
            buf = int(self.config.extra.get("response_token_buffer", _DEFAULT_RESPONSE_TOKEN_BUFFER))
            est_prompt_tokens = self._estimate_prompt_tokens(request)
            computed = min(max_resp, max(min_resp, int(tpm_limit) - est_prompt_tokens - buf))
        else:
            computed = max_resp

        if request.max_tokens is not None:
            return min(computed, request.max_tokens)
        return computed

    def classify_error(self, err: Exception, known_secrets: Iterable[str] = ()) -> LLMErrorInfo:
        base_info = classify_llm_error(err, known_secrets=known_secrets)
        err_lower = str(err).lower()
        req_limit_match = _TPM_LIMIT_RE.search(err_lower)
        exceeds_tpm_limit = bool(
            req_limit_match and int(req_limit_match.group(2)) > int(req_limit_match.group(1))
        )
        if get_http_status_code(err) == 413 or "request too large" in err_lower or exceeds_tpm_limit:
            return LLMErrorInfo(
                category=ErrorCategory.TOKEN_LIMIT,
                safe_message=redact_secrets(f"{type(err).__name__}: {err}", known_secrets=known_secrets),
                status_code=get_http_status_code(err),
                skip_model=True,
                skip_provider=True,
            )
        return base_info

    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        from langchain_groq import ChatGroq

        model_name = self.model_display_name(model)
        kwargs: dict[str, Any] = {
            "model_name": model_name,
            "groq_api_key": api_key,
            "temperature": request.temperature,
            "max_tokens": self._compute_max_tokens(request),
            "max_retries": 0,
            "request_timeout": timeout,
        }
        reasoning_map = self.config.extra.get("reasoning_effort_models")
        if isinstance(reasoning_map, dict):
            for pattern, effort in reasoning_map.items():
                if pattern in model_name:
                    kwargs["reasoning_effort"] = effort
                    break

        payload = build_langchain_input(request)
        start = time.perf_counter()
        llm = ChatGroq(**kwargs)
        raw_response = llm.invoke(payload)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        text = extract_message_text(raw_response)
        if not text.strip():
            raise ValueError("Empty response returned by Groq.")

        return LLMResponse(
            text=text,
            provider=self.name,
            model=model_name,
            key_index=0,
            latency_ms=latency_ms,
            usage=extract_usage(raw_response),
            finish_reason=extract_finish_reason(raw_response),
        )
