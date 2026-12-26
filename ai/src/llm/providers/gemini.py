import time
import warnings
from typing import Any, ClassVar

from llm.models import LLMRequest, LLMResponse
from llm.providers.base import (
    BaseLLMProvider,
    build_langchain_input,
    extract_finish_reason,
    extract_message_text,
    extract_usage,
    is_module_installed,
)


class GeminiProvider(BaseLLMProvider):
    """Google Gemini provider backed by langchain_google_genai."""

    adapter_name: ClassVar[str] = "gemini"

    def is_available(self) -> tuple[bool, str]:
        if not is_module_installed("langchain_google_genai"):
            return False, "langchain_google_genai is not installed"
        return True, ""

    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        from langchain_google_genai import ChatGoogleGenerativeAI

        model_name = self.model_display_name(model)
        kwargs: dict[str, Any] = {
            "model": model_name,
            "google_api_key": api_key,
            "temperature": request.temperature,
            "max_retries": 0,
            "timeout": timeout,
        }
        if request.max_tokens is not None:
            kwargs["max_output_tokens"] = request.max_tokens

        payload = build_langchain_input(request)
        start = time.perf_counter()
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r".*uses fixed sampling defaults.*",
                category=UserWarning,
            )
            llm = ChatGoogleGenerativeAI(**kwargs)
            raw_response = llm.invoke(payload)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        text = extract_message_text(raw_response)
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
