"""Groq provider alias powered by the unified OpenAI-compatible adapter."""

from typing import ClassVar

from llm.providers.openai_compat import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    adapter_name: ClassVar[str] = "groq"
    default_base_url: ClassVar[str] = "https://api.groq.com/openai/v1"
