import time
from typing import Any, ClassVar, Iterable, Optional

from llm.errors import classify_llm_error
from llm.models import LLMErrorInfo, LLMRequest, LLMResponse
from llm.providers.base import (
    BaseLLMProvider,
    build_langchain_input,
    extract_finish_reason,
    extract_message_text,
    extract_usage,
    is_module_installed,
)

_HF_MODEL_ERROR_MARKERS = (
    "not supported by any provider",
    "stopiteration",
)
_DEFAULT_MIN_MAX_NEW_TOKENS = 2048


class HuggingFaceProvider(BaseLLMProvider):
    """Hugging Face Inference Providers backend (langchain_huggingface with InferenceClient fallback)."""

    adapter_name: ClassVar[str] = "huggingface"

    def is_available(self) -> tuple[bool, str]:
        if is_module_installed("langchain_huggingface") or is_module_installed("huggingface_hub"):
            return True, ""
        return False, "neither langchain_huggingface nor huggingface_hub is installed"

    def _entry_to_cfg(self, item: Any, catalog: dict[str, dict[str, Any]]) -> Optional[dict[str, Any]]:
        if isinstance(item, dict) and item.get("model_id"):
            return item
        if isinstance(item, str):
            name = item.strip()
            if not name:
                return None
            if name in catalog:
                return catalog[name]
            if "/" in name:
                return {"name": name, "model_id": name, "task": "conversational", "provider": "auto"}
        return None

    def resolve_models(self, requested_models: Optional[list[str]] = None) -> list[dict[str, Any]]:
        catalog = self.config.model_catalog
        default_models = self.config.extra.get("default_models")
        if not isinstance(default_models, list) or not default_models:
            default_models = list(self.config.models)

        primary_candidates = requested_models if requested_models else default_models
        resolved: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        for candidate in (*primary_candidates, *default_models, *self.config.models):
            cfg = self._entry_to_cfg(candidate, catalog)
            if not cfg:
                continue
            model_id = str(cfg.get("model_id") or "").strip()
            if model_id and model_id not in seen_ids:
                seen_ids.add(model_id)
                resolved.append(cfg)
        return resolved

    def classify_error(self, err: Exception, known_secrets: Iterable[str] = ()) -> LLMErrorInfo:
        return classify_llm_error(
            err,
            known_secrets=known_secrets,
            extra_model_unavailable_markers=_HF_MODEL_ERROR_MARKERS,
        )

    def _compute_max_new_tokens(self, cfg: dict[str, Any], request: LLMRequest) -> int:
        if request.max_tokens is not None:
            return request.max_tokens
        min_tokens = int(self.config.extra.get("min_max_new_tokens", _DEFAULT_MIN_MAX_NEW_TOKENS))
        return max(int(cfg.get("max_new_tokens", 512)), min_tokens)

    def _invoke_with_langchain(
        self, cfg: dict[str, Any], api_key: str, request: LLMRequest, timeout: float
    ) -> tuple[str, dict[str, int], Optional[str]]:
        from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint

        task = cfg.get("task", "conversational")
        provider = cfg.get("provider")
        endpoint_kwargs: dict[str, Any] = {
            "repo_id": cfg["model_id"],
            "huggingfacehub_api_token": api_key,
            "temperature": request.temperature,
            "max_new_tokens": self._compute_max_new_tokens(cfg, request),
            "task": task,
            "timeout": int(timeout),
        }
        if provider and provider not in ("auto", "huggingface"):
            endpoint_kwargs["provider"] = provider

        endpoint = HuggingFaceEndpoint(**endpoint_kwargs)
        if task == "conversational":
            # Conversational HF Inference Providers require ChatHuggingFace (chat_completion API);
            # omitting repetition_penalty prevents ChatHuggingFace from mapping it to frequency_penalty.
            llm = ChatHuggingFace(llm=endpoint, temperature=request.temperature)
            raw_response = llm.invoke(build_langchain_input(request))
        else:
            prompt_text = (
                f"{request.system_prompt}\n\n{request.prompt}" if request.system_prompt else request.prompt
            )
            raw_response = endpoint.invoke(prompt_text)

        return (
            extract_message_text(raw_response),
            extract_usage(raw_response),
            extract_finish_reason(raw_response),
        )

    def _invoke_with_hub_client(
        self, cfg: dict[str, Any], api_key: str, request: LLMRequest, timeout: float
    ) -> tuple[str, dict[str, int], Optional[str]]:
        from huggingface_hub import InferenceClient

        provider = cfg.get("provider") or "auto"
        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})

        client = InferenceClient(api_key=api_key, provider=provider, timeout=timeout)
        completion = client.chat_completion(
            model=cfg["model_id"],
            messages=messages,
            temperature=request.temperature,
            max_tokens=self._compute_max_new_tokens(cfg, request),
        )
        text = completion.choices[0].message.content or ""
        return text, extract_usage(completion), extract_finish_reason(completion)

    def invoke(self, request: LLMRequest, model: Any, api_key: str, timeout: float) -> LLMResponse:
        cfg = model if isinstance(model, dict) else {"name": str(model), "model_id": str(model), "task": "conversational", "provider": "auto"}
        model_id = str(cfg["model_id"])

        start = time.perf_counter()
        if is_module_installed("langchain_huggingface"):
            text, usage, finish_reason = self._invoke_with_langchain(cfg, api_key, request, timeout)
        else:
            text, usage, finish_reason = self._invoke_with_hub_client(cfg, api_key, request, timeout)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        if not text.strip():
            raise ValueError("Empty response returned by HuggingFace.")

        return LLMResponse(
            text=text,
            provider=self.name,
            model=model_id,
            key_index=0,
            latency_ms=latency_ms,
            usage=usage,
            finish_reason=finish_reason,
        )
