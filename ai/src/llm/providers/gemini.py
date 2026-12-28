"""Native Google Gemini provider powered by `google-genai` SDK with client caching & JSON Schema."""

from __future__ import annotations

import time
from typing import Any, ClassVar

from llm.models import LLMRequest, LLMResponse
from llm.providers.base import (
    BaseLLMProvider,
    extract_finish_reason,
    extract_usage,
    fingerprint_secret,
    get_cached_client,
    is_module_installed,
)


class GeminiProvider(BaseLLMProvider):
    adapter_name: ClassVar[str] = "gemini"

    def is_available(self) -> tuple[bool, str]:
        if not is_module_installed("google.genai"):
            return False, "google-genai is not installed"
        return True, ""

    def _get_client(self, api_key: str, timeout: float):
        from google import genai
        from google.genai import types

        timeout_ms = max(1000, int(timeout * 1000))
        key = ("gemini", fingerprint_secret(api_key), str(timeout_ms))
        return get_cached_client(
            key,
            lambda: genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            ),
        )

    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        from google.genai import types

        model_name = self.model_display_name(model)
        cfg_kwargs: dict[str, Any] = {
            "temperature": request.temperature,
        }
        if request.system_prompt:
            cfg_kwargs["system_instruction"] = request.system_prompt
        if request.max_tokens is not None:
            cfg_kwargs["max_output_tokens"] = request.max_tokens
        if request.response_schema is not None:
            cfg_kwargs["response_mime_type"] = "application/json"
            cfg_kwargs["response_schema"] = request.response_schema

        client = self._get_client(api_key, timeout)
        start = time.perf_counter()
        raw_response = client.models.generate_content(
            model=model_name,
            contents=request.prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        text = str(getattr(raw_response, "text", None) or "")
        if not text.strip():
            raise ValueError("Empty response returned by Gemini.")

        return LLMResponse(
            text=text,
            provider=self.name,
            model=model_name,
            key_index=0,
            latency_ms=latency_ms,
            usage=extract_usage(raw_response),
            finish_reason=extract_finish_reason(raw_response),
        )
