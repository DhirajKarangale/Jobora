from __future__ import annotations

from typing import Any, ClassVar, Dict, Optional, Tuple, Type

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import AgentMessage, LLMCallRequest, LLMCallResponse
from llm.config import load_llm_manager_config
from llm.key_manager import KeyManager
from llm.manager import LLMManager, get_default_manager
from llm.models import LLMManagerConfig, LLMRequest
from llm.providers import BaseLLMProvider
from utils.parser import clean_text, extract_json


class LLMProviderAgent(BaseAgent[LLMCallRequest, LLMCallResponse]):
    """
    Specialized agent managing LLM provider routing, priority order, API key rotation,
    failover, and response parsing.
    """

    default_name: ClassVar[str] = "llm_provider"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "llm_completion",
        "llm_json_generation",
        "llm_provider_management",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "llm.complete",
        "llm.generate_text",
        "llm.generate_json",
        "llm.status",
    )

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        manager: Optional[LLMManager] = None,
        llm_config: Optional[LLMManagerConfig] = None,
        provider_priority: Optional[list[str]] = None,
        key_manager: Optional[KeyManager] = None,
    ) -> None:
        super().__init__(config=config)
        if manager is not None:
            self._manager = manager
        elif llm_config is not None or provider_priority is not None or key_manager is not None:
            self._manager = LLMManager(
                config=llm_config,
                provider_priority=provider_priority,
                key_manager=key_manager,
            )
        else:
            cfg_path = self.config.get("config_path")
            prio_opt = self.config.get("provider_priority")
            if cfg_path or prio_opt:
                loaded_cfg = load_llm_manager_config(cfg_path) if cfg_path else None
                self._manager = LLMManager(config=loaded_cfg, provider_priority=prio_opt)
            else:
                self._manager = get_default_manager()

    @property
    def manager(self) -> LLMManager:
        return self._manager

    def register_provider(self, adapter_name: str, provider_cls: Type[BaseLLMProvider]) -> None:
        """Dynamically register a new LLM provider adapter."""
        self._manager.register_provider(adapter_name, provider_cls)

    def get_provider_priority(self, override: Optional[list[str]] = None) -> list[str]:
        return self._manager.get_provider_priority(override=override)

    def get_status(self) -> Dict[str, Any]:
        """Return non-secret configuration and priority diagnostics for active LLM providers."""
        cfg = self._manager._get_config()
        return {
            "provider_priority": self.get_provider_priority(),
            "timeout_seconds": cfg.timeout_seconds,
            "max_timeouts_per_provider": cfg.max_timeouts_per_provider,
            "providers": {
                name: {
                    "adapter": p.adapter,
                    "enabled": p.enabled,
                    "models_count": len(p.models),
                }
                for name, p in cfg.providers.items()
            },
        }

    def run(
        self,
        request: LLMCallRequest,
        context: Optional[SharedAgentContext] = None,
    ) -> LLMCallResponse:
        if isinstance(request, str):
            req = LLMCallRequest(prompt=request)
        elif isinstance(request, dict):
            req = LLMCallRequest(**request)
        else:
            req = request

        llm_req = LLMRequest(
            prompt=req.prompt,
            temperature=req.temperature,
            model_names=req.model_names,
            system_prompt=req.system_prompt,
            max_tokens=req.max_tokens,
            timeout=req.timeout,
            metadata=dict(req.metadata or {}),
        )
        resp = self._manager.complete(llm_req, provider_priority=req.provider_priority)
        parsed_json = extract_json(resp.text) if req.parse_as_json else None
        text = clean_text(resp.text) if (req.clean_output and not req.parse_as_json) else resp.text

        result = LLMCallResponse(
            text=text,
            provider=resp.provider,
            model=resp.model,
            key_index=resp.key_index,
            latency_ms=resp.latency_ms,
            usage=dict(resp.usage or {}),
            finish_reason=resp.finish_reason,
            parsed_json=parsed_json,
        )
        if context is not None:
            context.set_artifact(
                "last_llm_response_meta",
                {
                    "provider": result.provider,
                    "model": result.model,
                    "key_index": result.key_index,
                    "latency_ms": result.latency_ms,
                },
            )
        return result

    def handle_message(
        self,
        message: AgentMessage,
        context: Optional[SharedAgentContext] = None,
    ) -> AgentMessage:
        if message.message_type == "llm.status":
            reply = message.reply(sender=self.name, payload=self.get_status())
            if context is not None:
                context.record_message(reply)
            return reply
        if message.message_type == "llm.generate_json" and isinstance(message.payload, dict):
            payload = dict(message.payload)
            payload.setdefault("parse_as_json", True)
            req = LLMCallRequest(**payload)
            reply = message.reply(sender=self.name, payload=self.run(req, context=context))
            if context is not None:
                context.record_message(reply)
            return reply
        return super().handle_message(message, context=context)

    def complete(self, request: LLMCallRequest) -> LLMCallResponse:
        return self.run(request)

    def generate_text(
        self,
        prompt: str,
        *,
        temperature: float = 0.0,
        model_names: Optional[list[str]] = None,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[float] = None,
        provider_priority: Optional[list[str]] = None,
    ) -> str:
        return self.run(
            LLMCallRequest(
                prompt=prompt,
                temperature=temperature,
                model_names=model_names,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                timeout=timeout,
                provider_priority=provider_priority,
            )
        ).text

    def generate_json(
        self,
        prompt: str,
        *,
        temperature: float = 0.0,
        model_names: Optional[list[str]] = None,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[float] = None,
        provider_priority: Optional[list[str]] = None,
    ) -> Dict[str, Any]:
        resp = self.run(
            LLMCallRequest(
                prompt=prompt,
                temperature=temperature,
                model_names=model_names,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                timeout=timeout,
                provider_priority=provider_priority,
                parse_as_json=True,
            )
        )
        return resp.parsed_json if isinstance(resp.parsed_json, dict) else {}
