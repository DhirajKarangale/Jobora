"""Unified OpenAI-compatible provider covering Groq, HF Router, OVHcloud, OpenRouter, and custom proxies."""

from __future__ import annotations

import re
import time
from typing import Any, ClassVar, Iterable, Optional

from llm.errors import classify_llm_error, get_http_status_code, redact_secrets
from llm.models import ErrorCategory, LLMErrorInfo, LLMRequest, LLMResponse
from llm.providers.base import (
    BaseLLMProvider,
    extract_finish_reason,
    extract_usage,
    fingerprint_secret,
    get_cached_client,
    is_module_installed,
    schema_to_json_schema,
)

_DEFAULT_PROMPT_TOKEN_OVERHEAD = 180
_DEFAULT_TPM_SAFETY_MARGIN = 1200
_DEFAULT_MIN_RESPONSE_TOKENS = 1100
_DEFAULT_MAX_RESPONSE_TOKENS = 2800
_DEFAULT_RESPONSE_TOKEN_BUFFER = 150
_TPM_LIMIT_RE = re.compile(r"limit\s+(\d+).*?requested\s+(\d+)", re.IGNORECASE)


class OpenAICompatibleProvider(BaseLLMProvider):
    """Native `openai` SDK adapter targeting any OpenAI Chat Completions compatible `base_url`."""

    adapter_name: ClassVar[str] = "openai_compat"
    default_base_url: ClassVar[str] = ""

    def is_available(self) -> tuple[bool, str]:
        if not is_module_installed("openai"):
            return False, "openai SDK is not installed"
        if not self._resolve_base_url():
            return False, f"no base_url configured for provider '{self.name}'"
        return True, ""

    def _resolve_base_url(self) -> str:
        raw = str(self.config.extra.get("base_url") or self.default_base_url or "").strip()
        return raw.rstrip("/")

    def _estimate_prompt_tokens(self, request: LLMRequest) -> int:
        full_text = f"{request.system_prompt}\n{request.prompt}" if request.system_prompt else request.prompt
        overhead = int(self.config.extra.get("prompt_token_overhead", _DEFAULT_PROMPT_TOKEN_OVERHEAD))
        return max(1, len(full_text) // 4) + overhead

    def preflight_check(self, request: LLMRequest) -> Optional[str]:
        tpm_limit = self.config.extra.get("tpm_limit")
        if tpm_limit is None:
            return None
        tpm_limit_int = int(tpm_limit)
        safety_margin = int(self.config.extra.get("tpm_safety_margin", _DEFAULT_TPM_SAFETY_MARGIN))
        est_prompt_tokens = self._estimate_prompt_tokens(request)
        if est_prompt_tokens > tpm_limit_int - safety_margin:
            return (
                f"Prompt (~{est_prompt_tokens} est tokens) too close to {self.name} "
                f"{tpm_limit_int} TPM limit; skipping provider"
            )
        return None

    def _compute_max_tokens(self, request: LLMRequest) -> Optional[int]:
        tpm_limit = self.config.extra.get("tpm_limit")
        min_resp = self.config.extra.get("min_response_tokens")
        max_resp = self.config.extra.get("max_response_tokens")
        if tpm_limit is not None:
            buf = int(self.config.extra.get("response_token_buffer", _DEFAULT_RESPONSE_TOKEN_BUFFER))
            lo = int(min_resp if min_resp is not None else _DEFAULT_MIN_RESPONSE_TOKENS)
            hi = int(max_resp if max_resp is not None else _DEFAULT_MAX_RESPONSE_TOKENS)
            est_prompt_tokens = self._estimate_prompt_tokens(request)
            computed = min(hi, max(lo, int(tpm_limit) - est_prompt_tokens - buf))
            return min(computed, request.max_tokens) if request.max_tokens is not None else computed
        if request.max_tokens is not None:
            return request.max_tokens
        if max_resp is not None:
            return int(max_resp)
        return None

    def _get_client(self, api_key: str, base_url: str, timeout: float):
        from openai import OpenAI

        cache_key = ("openai_compat", self.name, base_url, fingerprint_secret(api_key), str(int(timeout)))
        return get_cached_client(
            cache_key,
            lambda: OpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout,
                max_retries=0,
            ),
        )

    def resolve_models(self, requested_models: Optional[list[str]] = None) -> list[Any]:
        """Support optional `model_catalog` alias resolution (e.g., `qwen2_5` -> HF repo ID)."""
        catalog = self.config.model_catalog
        if not catalog:
            return super().resolve_models(requested_models)

        defaults = self.config.extra.get("default_models")
        base_list = defaults if (isinstance(defaults, list) and defaults) else list(self.config.models)
        primaries = requested_models if requested_models else base_list
        resolved: list[Any] = []
        seen: set[str] = set()

        for item in (*primaries, *base_list, *self.config.models):
            if isinstance(item, dict) and item.get("model_id"):
                mid = str(item["model_id"]).strip()
            elif isinstance(item, str):
                name = item.strip()
                if not name:
                    continue
                if name in catalog and catalog[name].get("model_id"):
                    mid = str(catalog[name]["model_id"]).strip()
                elif "/" in name or len(name) >= 2:
                    mid = name
                else:
                    continue
            else:
                continue
            if mid and mid not in seen:
                seen.add(mid)
                resolved.append(mid)
        return resolved

    def classify_error(self, err: Exception, known_secrets: Iterable[str] = ()) -> LLMErrorInfo:
        base_info = classify_llm_error(
            err,
            known_secrets=known_secrets,
            extra_model_unavailable_markers=("not supported by any provider",),
        )
        if self.config.extra.get("tpm_limit") is not None:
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
        base_url = self._resolve_base_url()
        client = self._get_client(api_key, base_url, timeout)
        model_name = self.model_display_name(model)

        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})

        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": request.temperature,
        }
        max_tokens = self._compute_max_tokens(request)
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens

        reasoning_map = self.config.extra.get("reasoning_effort_models")
        if isinstance(reasoning_map, dict):
            for pattern, effort in reasoning_map.items():
                if pattern in model_name:
                    kwargs["reasoning_effort"] = effort
                    break

        schema_dict = schema_to_json_schema(request.response_schema)
        if schema_dict is not None and bool(self.config.extra.get("supports_json_schema", False)):
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": getattr(request.response_schema, "__name__", "Response"),
                    "schema": schema_dict,
                },
            }
        elif schema_dict is not None and bool(self.config.extra.get("supports_json_object", True)):
            kwargs["response_format"] = {"type": "json_object"}

        start = time.perf_counter()
        try:
            completion = client.chat.completions.create(**kwargs)
        except Exception as err:
            # If the provider rejected `response_format`, retry once cleanly without it.
            err_low = str(err).lower()
            if "response_format" in kwargs and ("response_format" in err_low or "json_schema" in err_low):
                kwargs.pop("response_format", None)
                completion = client.chat.completions.create(**kwargs)
            else:
                raise
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        text = ""
        if getattr(completion, "choices", None):
            text = str(getattr(completion.choices[0].message, "content", None) or "")
        if not text.strip():
            raise ValueError(f"Empty response returned by {self.name}.")

        return LLMResponse(
            text=text,
            provider=self.name,
            model=model_name,
            key_index=0,
            latency_ms=latency_ms,
            usage=extract_usage(completion),
            finish_reason=extract_finish_reason(completion),
        )
