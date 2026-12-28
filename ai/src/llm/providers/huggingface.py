"""Hugging Face Router provider alias powered by the unified OpenAI-compatible adapter."""

from typing import ClassVar

from llm.providers.openai_compat import OpenAICompatibleProvider


class HuggingFaceProvider(OpenAICompatibleProvider):
    adapter_name: ClassVar[str] = "huggingface"
    default_base_url: ClassVar[str] = "https://router.huggingface.co/v1"
