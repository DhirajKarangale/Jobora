"""Native Anthropic Messages provider backed by `anthropic` SDK with client caching."""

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


class AnthropicProvider(BaseLLMProvider):
    adapter_name: ClassVar[str] = "anthropic"

    def is_available(self) -> tuple[bool, str]:
        if not is_module_installed("anthropic"):
            return False, "anthropic SDK is not installed"
        return True, ""

    def _get_client(self, api_key: str, timeout: float):
        import anthropic

        key = ("anthropic", fingerprint_secret(api_key), str(int(timeout)))
        return get_cached_client(
            key,
            lambda: anthropic.Anthropic(
                api_key=api_key,
                timeout=timeout,
                max_retries=0,
            ),
        )

    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        model_name = self.model_display_name(model)
        kwargs: dict[str, Any] = {
            "model": model_name,
            "max_tokens": int(request.max_tokens or self.config.extra.get("max_response_tokens", 2800)),
            "temperature": request.temperature,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.system_prompt:
            kwargs["system"] = request.system_prompt

        client = self._get_client(api_key, timeout)
        start = time.perf_counter()
        response = client.messages.create(**kwargs)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        parts: list[str] = []
        for block in getattr(response, "content", []) or []:
            txt = getattr(block, "text", None)
            if txt:
                parts.append(str(txt))
        text = "".join(parts)
        if not text.strip():
            raise ValueError("Empty response returned by Anthropic.")

        return LLMResponse(
            text=text,
            provider=self.name,
            model=model_name,
            key_index=0,
            latency_ms=latency_ms,
            usage=extract_usage(response),
            finish_reason=extract_finish_reason(response),
        )
