from typing import Type

from llm.providers.base import BaseLLMProvider
from llm.providers.free_llm_api import FreeLLMAPIProvider
from llm.providers.gemini import GeminiProvider
from llm.providers.groq import GroqProvider
from llm.providers.huggingface import HuggingFaceProvider

DEFAULT_PROVIDER_REGISTRY: dict[str, Type[BaseLLMProvider]] = {
    FreeLLMAPIProvider.adapter_name: FreeLLMAPIProvider,
    GeminiProvider.adapter_name: GeminiProvider,
    GroqProvider.adapter_name: GroqProvider,
    HuggingFaceProvider.adapter_name: HuggingFaceProvider,
}

__all__ = [
    "BaseLLMProvider",
    "FreeLLMAPIProvider",
    "GeminiProvider",
    "GroqProvider",
    "HuggingFaceProvider",
    "DEFAULT_PROVIDER_REGISTRY",
]
