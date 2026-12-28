from typing import Type

from llm.providers.anthropic import AnthropicProvider
from llm.providers.base import BaseLLMProvider
from llm.providers.gemini import GeminiProvider
from llm.providers.groq import GroqProvider
from llm.providers.huggingface import HuggingFaceProvider
from llm.providers.openai_compat import OpenAICompatibleProvider

DEFAULT_PROVIDER_REGISTRY: dict[str, Type[BaseLLMProvider]] = {
    GeminiProvider.adapter_name: GeminiProvider,
    OpenAICompatibleProvider.adapter_name: OpenAICompatibleProvider,
    AnthropicProvider.adapter_name: AnthropicProvider,
    GroqProvider.adapter_name: GroqProvider,
    HuggingFaceProvider.adapter_name: HuggingFaceProvider,
}

__all__ = [
    "AnthropicProvider",
    "BaseLLMProvider",
    "DEFAULT_PROVIDER_REGISTRY",
    "GeminiProvider",
    "GroqProvider",
    "HuggingFaceProvider",
    "OpenAICompatibleProvider",
]
