from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Protocol, runtime_checkable

from agents.core.messages import (
    AgentMessage,
    EligibilityAssessment,
    EligibilityRequest,
    LLMCallRequest,
    LLMCallResponse,
    MatchEvaluationRequest,
    MatchEvaluationResult,
    ResumeCreationPayload,
    ResumeCreationRequest,
    ResumeEvaluationRequest,
    ResumeEvaluationResult,
    ResumeOptimizationRequest,
    ResumeOptimizationResult,
    ResumeSelectionRequest,
    ResumeSelectionResult,
    SelectionProbabilityRequest,
    SelectionProbabilityResult,
)


@runtime_checkable
class LLMProviderProtocol(Protocol):
    """Abstract interface for LLM operations so domain agents never depend on provider internals."""

    def complete(self, request: LLMCallRequest) -> LLMCallResponse: ...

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
    ) -> str: ...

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
    ) -> Dict[str, Any]: ...


@runtime_checkable
class EligibilityCheckerProtocol(Protocol):
    def run(self, request: EligibilityRequest, context: Any = None) -> EligibilityAssessment: ...


@runtime_checkable
class ResumeSelectorProtocol(Protocol):
    def run(self, request: ResumeSelectionRequest, context: Any = None) -> ResumeSelectionResult: ...


@runtime_checkable
class ResumeMatcherProtocol(Protocol):
    def run(self, request: MatchEvaluationRequest, context: Any = None) -> MatchEvaluationResult: ...


@runtime_checkable
class SelectionProbabilityProtocol(Protocol):
    def run(self, request: SelectionProbabilityRequest, context: Any = None) -> SelectionProbabilityResult: ...


@runtime_checkable
class ResumeCreatorProtocol(Protocol):
    def run(self, request: ResumeCreationRequest, context: Any = None) -> ResumeCreationPayload: ...


@runtime_checkable
class ResumeEvaluationProtocol(Protocol):
    def run(self, request: ResumeEvaluationRequest, context: Any = None) -> ResumeEvaluationResult: ...


@runtime_checkable
class ResumeOptimizationProtocol(Protocol):
    def run(self, request: ResumeOptimizationRequest, context: Any = None) -> ResumeOptimizationResult: ...


@runtime_checkable
class MessageBusProtocol(Protocol):
    def send(
        self,
        sender: str,
        recipient: str,
        message_type: str,
        payload: Any,
        context: Any = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AgentMessage: ...


class DefaultLLMInvokerAdapter:
    """
    Standalone fallback adapter implementing `LLMProviderProtocol` over `llm.manager`
    so specialized agents remain decoupled from `LLMProviderAgent` when invoked standalone.
    """

    def complete(self, request: LLMCallRequest) -> LLMCallResponse:
        from llm.manager import get_default_manager
        from llm.models import LLMRequest
        from utils.parser import clean_text, extract_json

        manager = get_default_manager()
        llm_req = LLMRequest(
            prompt=request.prompt,
            temperature=request.temperature,
            model_names=request.model_names,
            system_prompt=request.system_prompt,
            max_tokens=request.max_tokens,
            timeout=request.timeout,
            metadata=dict(request.metadata or {}),
        )
        resp = manager.complete(llm_req, provider_priority=request.provider_priority)
        parsed = extract_json(resp.text) if request.parse_as_json else None
        text = clean_text(resp.text) if (request.clean_output and not request.parse_as_json) else resp.text
        return LLMCallResponse(
            text=text,
            provider=resp.provider,
            model=resp.model,
            key_index=resp.key_index,
            latency_ms=resp.latency_ms,
            usage=dict(resp.usage or {}),
            finish_reason=resp.finish_reason,
            parsed_json=parsed,
        )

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
        return self.complete(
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
        resp = self.complete(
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


MatchEvaluatorFn = Callable[..., Any]
ProbabilityCalculatorFn = Callable[..., Any]
