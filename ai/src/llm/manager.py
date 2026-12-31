import logging
import os
import sys
import threading
from typing import Callable, Optional, Type

# Ensure ai/src is importable when running manager.py directly as a script.
_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from llm.config import load_llm_manager_config, parse_api_keys
from llm.errors import redact_secrets
from llm.key_manager import KeyManager
from llm.models import (
    AllTokensExhaustedException,
    ErrorCategory,
    LLMManagerConfig,
    LLMRequest,
    LLMResponse,
    ProviderConfig,
)
from llm.providers import DEFAULT_PROVIDER_REGISTRY, BaseLLMProvider
from llm.usage_logger import record_llm_usage
from utils.parser import clean_text, extract_json

logger = logging.getLogger(__name__)


class LLMManager:
    """
    Central router responsible for provider selection, priority ordering,
    API key rotation, error handling, failover, and consistent responses.
    """

    def __init__(
        self,
        config: Optional[LLMManagerConfig] = None,
        config_loader: Optional[Callable[[], LLMManagerConfig]] = None,
        provider_priority: Optional[list[str]] = None,
        provider_registry: Optional[dict[str, Type[BaseLLMProvider]]] = None,
        key_manager: Optional[KeyManager] = None,
        key_resolver: Optional[Callable[[ProviderConfig], list[str]]] = None,
    ) -> None:
        self._static_config = config
        self._config_loader = config_loader or load_llm_manager_config
        self._priority_override = (
            [p.strip().lower() for p in provider_priority if p and p.strip()]
            if provider_priority is not None
            else None
        )
        self._registry: dict[str, Type[BaseLLMProvider]] = dict(
            provider_registry if provider_registry is not None else DEFAULT_PROVIDER_REGISTRY
        )
        self._key_manager = key_manager or KeyManager()
        self._key_resolver = key_resolver or self._default_key_resolver
        self._lock = threading.Lock()

    @staticmethod
    def _default_key_resolver(provider_config: ProviderConfig) -> list[str]:
        if provider_config.api_keys is not None:
            return [k.strip() for k in provider_config.api_keys if k and k.strip()]
        return parse_api_keys(provider_config.api_key_env)

    def register_provider(self, adapter_name: str, provider_cls: Type[BaseLLMProvider]) -> None:
        """Registers or replaces a provider adapter class without altering routing logic."""
        normalized = adapter_name.strip().lower()
        if not normalized:
            raise ValueError("adapter_name must be non-empty.")
        with self._lock:
            self._registry[normalized] = provider_cls

    def _get_config(self) -> LLMManagerConfig:
        return self._static_config if self._static_config is not None else self._config_loader()

    def get_provider_priority(self, override: Optional[list[str]] = None) -> list[str]:
        """Returns the effective ordered list of provider names."""
        if override is not None:
            return [p.strip().lower() for p in override if p and p.strip()]
        if self._priority_override is not None:
            return list(self._priority_override)
        return list(self._get_config().provider_priority)

    def _build_provider(self, provider_config: ProviderConfig) -> Optional[BaseLLMProvider]:
        with self._lock:
            provider_cls = self._registry.get(provider_config.adapter)
        if provider_cls is None:
            logger.warning(
                "No adapter registered for provider '%s' (adapter='%s'); skipping.",
                provider_config.name,
                provider_config.adapter,
            )
            return None
        return provider_cls(provider_config)

    def _run_provider(
        self,
        provider: BaseLLMProvider,
        provider_config: ProviderConfig,
        request: LLMRequest,
        manager_config: LLMManagerConfig,
    ) -> tuple[Optional[LLMResponse], str]:
        available, reason = provider.is_available()
        if not available:
            logger.warning("Skipping provider '%s': %s.", provider.name, reason)
            return None, f"{provider.name}: unavailable ({reason})"

        api_keys = self._key_resolver(provider_config)
        total_keys = len(api_keys)
        if total_keys == 0:
            logger.info("Skipping provider '%s': no API keys configured.", provider.name)
            return None, f"{provider.name}: no API keys configured"

        skip_reason = provider.preflight_check(request)
        if skip_reason:
            logger.info("Skipping provider '%s': %s.", provider.name, skip_reason)
            return None, f"{provider.name}: skipped ({skip_reason})"

        active_preview = self._key_manager.get_active_keys(provider.name, api_keys)
        if not active_preview:
            logger.info("Skipping provider '%s': all %d API key(s) exhausted.", provider.name, total_keys)
            return None, f"{provider.name}: all {total_keys} key(s) exhausted"

        requested_models = request.model_names
        if not requested_models and request.tier:
            tier_key = request.tier.strip().lower()
            requested_models = manager_config.task_tier_models.get(tier_key, {}).get(provider.name)
        models = provider.resolve_models(requested_models)
        if not models:
            logger.warning("Skipping provider '%s': no models configured.", provider.name)
            return None, f"{provider.name}: no models configured"

        timeout = float(request.timeout or provider_config.timeout_seconds or manager_config.timeout_seconds)
        max_timeouts = int(provider_config.max_timeouts or manager_config.max_timeouts_per_provider)
        timeout_count = 0
        last_category = "unknown"

        logger.info("Trying provider '%s' (%d key(s), %d model(s)).", provider.name, total_keys, len(models))

        for model_idx, model in enumerate(models):
            model_label = provider.model_display_name(model)
            model_skip_reason = provider.model_preflight_check(request, model)
            if model_skip_reason:
                logger.info(
                    "Skipping model '%s' on provider '%s': %s.",
                    model_label,
                    provider.name,
                    model_skip_reason,
                )
                last_category = "token_limit"
                continue

            # Reuse the first round-robin snapshot so we don't advance the cursor twice before attempt 1.
            active_keys = (
                active_preview
                if model_idx == 0
                else self._key_manager.get_active_keys(provider.name, api_keys)
            )
            if not active_keys:
                last_category = "all keys exhausted"
                break

            skip_provider = False

            for key_index, api_key in active_keys:
                logger.info(
                    "Trying %s key %d/%d (model='%s')",
                    provider.name,
                    key_index,
                    total_keys,
                    model_label,
                )
                try:
                    response = provider.invoke(request, model, api_key, timeout)
                    self._key_manager.record_outcome(
                        provider.name,
                        key_index=key_index,
                        api_key=api_key,
                        total_keys=total_keys,
                        permanent_fail=False,
                    )
                    normalized = LLMResponse(
                        text=response.text,
                        provider=provider.name,
                        model=response.model or model_label,
                        key_index=key_index,
                        latency_ms=response.latency_ms,
                        usage=dict(response.usage or {}),
                        finish_reason=response.finish_reason,
                    )
                    record_llm_usage(
                        provider=normalized.provider,
                        model=normalized.model,
                        key_index=normalized.key_index,
                        success=True,
                        latency_ms=normalized.latency_ms,
                        usage=normalized.usage,
                        finish_reason=normalized.finish_reason,
                        metadata=request.metadata,
                    )
                    logger.info(
                        "LLM request succeeded via %s key %d/%d (model='%s', latency=%.0fms).",
                        normalized.provider,
                        normalized.key_index,
                        total_keys,
                        normalized.model,
                        normalized.latency_ms,
                    )
                    return normalized, ""
                except Exception as err:
                    error_info = provider.classify_error(err, known_secrets=api_keys)
                    last_category = error_info.category.value
                    record_llm_usage(
                        provider=provider.name,
                        model=model_label,
                        key_index=key_index,
                        success=False,
                        error_category=error_info.category.value,
                        metadata=request.metadata,
                    )
                    cooldown_s = (
                        self._key_manager.default_rate_limit_cooldown(error_info.retry_after_seconds)
                        if error_info.category == ErrorCategory.RATE_LIMIT
                        else None
                    )
                    self._key_manager.record_outcome(
                        provider.name,
                        key_index=key_index,
                        api_key=api_key,
                        total_keys=total_keys,
                        permanent_fail=error_info.permanent_key_failure,
                        cooldown_seconds=cooldown_s,
                    )
                    status_part = f", status={error_info.status_code}" if error_info.status_code is not None else ""
                    retry_part = (
                        f", retry_after={error_info.retry_after_seconds}s"
                        if error_info.retry_after_seconds is not None
                        else ""
                    )
                    perm_part = " [key marked exhausted]" if error_info.permanent_key_failure else ""
                    logger.warning(
                        "Error with %s key %d/%d (model='%s', category=%s%s%s)%s: %s",
                        provider.name,
                        key_index,
                        total_keys,
                        model_label,
                        error_info.category.value,
                        status_part,
                        retry_part,
                        perm_part,
                        error_info.safe_message,
                    )

                    if error_info.category == ErrorCategory.TIMEOUT:
                        timeout_count += 1
                        if timeout_count >= max_timeouts:
                            logger.warning(
                                "Provider '%s' reached %d timeout(s); failing over to next provider.",
                                provider.name,
                                timeout_count,
                            )
                            skip_provider = True
                            break

                    if error_info.skip_provider:
                        logger.info(
                            "Provider '%s' cannot fulfill request on model '%s' (%s); failing over to next provider.",
                            provider.name,
                            model_label,
                            error_info.category.value,
                        )
                        skip_provider = True
                        break

                    if error_info.skip_model:
                        logger.info(
                            "Skipping model '%s' on provider '%s' (%s); trying next model.",
                            model_label,
                            provider.name,
                            error_info.category.value,
                        )
                        break

            if skip_provider:
                break

        return None, f"{provider.name}: failed ({last_category})"

    def complete(
        self,
        request: LLMRequest,
        provider_priority: Optional[list[str]] = None,
    ) -> LLMResponse:
        """Routes a structured LLMRequest across configured providers in priority order."""
        manager_config = self._get_config()
        tier_priority = None
        if provider_priority is None and request.tier:
            tier_priority = manager_config.task_tiers.get(request.tier.strip().lower())
        priority = self.get_provider_priority(
            override=provider_priority if provider_priority is not None else tier_priority
        )
        summaries: list[str] = []

        for provider_name in priority:
            provider_config = manager_config.providers.get(provider_name)
            if provider_config is None:
                logger.warning("Provider '%s' in priority list is not configured; skipping.", provider_name)
                summaries.append(f"{provider_name}: not configured")
                continue
            if not provider_config.enabled:
                logger.info("Skipping disabled provider '%s'.", provider_name)
                summaries.append(f"{provider_name}: disabled")
                continue

            provider = self._build_provider(provider_config)
            if provider is None:
                summaries.append(f"{provider_name}: adapter missing")
                continue

            response, summary = self._run_provider(provider, provider_config, request, manager_config)
            if response is not None:
                return response
            if summary:
                summaries.append(summary)

        safe_summary = redact_secrets("; ".join(summaries) if summaries else "no providers configured")
        raise AllTokensExhaustedException(
            f"All LLM providers and keys exhausted ({safe_summary}). Could not get a response."
        )

    def generate(
        self,
        query: str,
        temperature: float = 0.0,
        model_names: Optional[list[str]] = None,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[float] = None,
        provider_priority: Optional[list[str]] = None,
    ) -> str:
        """Convenience wrapper returning only the text content from complete()."""
        request = LLMRequest(
            prompt=query,
            temperature=temperature,
            model_names=model_names,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        return self.complete(request, provider_priority=provider_priority).text

    def generate_structured(
        self,
        prompt: str,
        schema,
        *,
        temperature: float = 0.0,
        model_names: Optional[list[str]] = None,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[float] = None,
        provider_priority: Optional[list[str]] = None,
        tier: Optional[str] = None,
        metadata: Optional[dict] = None,
        max_validation_retries: int = 1,
    ):
        """Invoke LLM with native JSON Schema / Pydantic v2 validation and bounded error-feedback retry."""
        last_err: Optional[Exception] = None
        active_prompt = prompt
        for attempt in range(max_validation_retries + 1):
            req = LLMRequest(
                prompt=active_prompt,
                temperature=temperature,
                model_names=model_names,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                timeout=timeout,
                response_schema=schema,
                tier=tier,
                metadata=dict(metadata or {}),
            )
            resp = self.complete(req, provider_priority=provider_priority)
            try:
                parsed = extract_json(resp.text)
                return schema.model_validate(parsed)
            except Exception as err:
                last_err = err
                if attempt >= max_validation_retries:
                    break
                logger.warning(
                    "Structured output validation failed for %s (attempt %d/%d): %s",
                    getattr(schema, "__name__", schema),
                    attempt + 1,
                    max_validation_retries + 1,
                    err,
                )
                active_prompt = (
                    f"{prompt}\n\nVALIDATION ERROR FROM PREVIOUS OUTPUT:\n{err}\n"
                    "Return strictly valid JSON conforming to the required schema."
                )
        raise ValueError(
            f"Failed to produce valid {getattr(schema, '__name__', 'structured')} output: {last_err}"
        )

    def invoke_parsed(
        self,
        model_names: list[str],
        prompt: str,
        parse_as_json: bool = False,
        temperature: float = 0.0,
    ):
        """Invokes the manager and parses/cleans the output according to parse_as_json."""
        response = self.generate(prompt, temperature=temperature, model_names=model_names)
        if parse_as_json:
            return extract_json(response)
        return clean_text(response)


_DEFAULT_MANAGER = LLMManager()


def get_default_manager() -> LLMManager:
    """Returns the process-wide default LLMManager singleton."""
    return _DEFAULT_MANAGER


def complete_llm(request: LLMRequest, provider_priority: Optional[list[str]] = None) -> LLMResponse:
    """Sends a structured LLMRequest through the default LLMManager."""
    return _DEFAULT_MANAGER.complete(request, provider_priority=provider_priority)


def get_llm_response(
    query: str,
    temperature: float = 0.0,
    model_names: Optional[list[str]] = None,
    system_prompt: Optional[str] = None,
    max_tokens: Optional[int] = None,
    timeout: Optional[float] = None,
    provider_priority: Optional[list[str]] = None,
) -> str:
    """Returns plain text completion from the default LLMManager cascade."""
    return _DEFAULT_MANAGER.generate(
        query=query,
        temperature=temperature,
        model_names=model_names,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        timeout=timeout,
        provider_priority=provider_priority,
    )


def invoke_llm(model_names: list[str], prompt: str, parse_as_json: bool = False):
    """Invokes the default LLMManager and parses/cleans the output according to parse_as_json."""
    return _DEFAULT_MANAGER.invoke_parsed(model_names=model_names, prompt=prompt, parse_as_json=parse_as_json)


if __name__ == "__main__":
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
    user_query = (
        " ".join(sys.argv[1:])
        if len(sys.argv) > 1
        else "Hi, who are you and what model are you based on?"
    )
    print(f"--- Sending Query --- \n{user_query}\n")
    try:
        llm_resp = complete_llm(LLMRequest(prompt=user_query))
        print(f"\n--- LLM Response ({llm_resp.provider} / {llm_resp.model}) ---")
        try:
            print(llm_resp.text)
        except UnicodeEncodeError:
            print(llm_resp.text.encode("ascii", "replace").decode("ascii"))
    except Exception as err:
        print(f"\n--- Error --- \n{err}")
