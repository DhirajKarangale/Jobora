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


class DefaultMatchRunnerAdapter:
    """Standalone adapter delegating resume-JD matching to `ResumeMatchingAgent`."""

    def __init__(self, *, llm_provider: Optional[LLMProviderProtocol] = None) -> None:
        self._llm_provider = llm_provider

    def __call__(
        self,
        request: MatchEvaluationRequest,
        context: Any = None,
    ) -> MatchEvaluationResult:
        from agents.resume_matching.agent import ResumeMatchingAgent

        return ResumeMatchingAgent(llm_provider=self._llm_provider).run(request, context=context)


class DefaultProbabilityRunnerAdapter:
    """Standalone adapter delegating selection probability calculation to `SelectionProbabilityAgent`."""

    def __call__(
        self,
        request: SelectionProbabilityRequest | MatchEvaluationResult,
        context: Any = None,
    ) -> SelectionProbabilityResult:
        from agents.selection_probability.agent import SelectionProbabilityAgent

        return SelectionProbabilityAgent().run(request, context=context)


class DefaultEvaluationCallableAdapter:
    """Standalone callable adapter delegating full evaluation to `ResumeEvaluationAgent`."""

    def __init__(self, *, llm_provider: Optional[LLMProviderProtocol] = None) -> None:
        self._llm_provider = llm_provider

    def __call__(
        self,
        profile_name: str,
        resume_text: str,
        job_info: Dict[str, Any],
        reference_date: Any = None,
    ) -> Any:
        from agents.resume_evaluation.agent import ResumeEvaluationAgent

        agent = ResumeEvaluationAgent(llm_provider=self._llm_provider)
        return agent.run(
            ResumeEvaluationRequest(
                profile_name=profile_name,
                resume_text=resume_text,
                job_info=job_info,
                reference_date=reference_date,
                is_eligible=True,
            )
        ).evaluation


class DefaultSelectionProbabilityCallableAdapter:
    """Standalone callable adapter delegating probability scoring to `SelectionProbabilityAgent`."""

    def __call__(
        self,
        matching_score: float,
        exp_fit: Dict[str, Any],
        domain_fit: Dict[str, Any],
        education_fit: Dict[str, Any],
        missing_mandatory: list[str],
        critical_blockers: list[str],
        effective_mand_ratio: Optional[float],
        llm_selection_prob: Optional[float] = None,
        is_eligible: bool = True,
        job_info: Optional[Dict[str, Any]] = None,
    ) -> float:
        from agents.selection_probability.agent import SelectionProbabilityAgent

        return SelectionProbabilityAgent().calculate_probability(
            matching_score=matching_score,
            exp_fit=exp_fit,
            domain_fit=domain_fit,
            education_fit=education_fit,
            missing_mandatory=missing_mandatory,
            critical_blockers=critical_blockers,
            effective_mand_ratio=effective_mand_ratio,
            llm_selection_prob=llm_selection_prob,
            is_eligible=is_eligible,
            job_info=job_info,
        )


class DefaultIterativeResumeRunnerAdapter:
    """
    Standalone adapter running the full multi-agent Evaluation <-> Optimization
    workflow through `AgentCoordinator` when `ResumeCreationAgent` is invoked outside a coordinator.
    """

    def __init__(
        self,
        *,
        llm_provider: Optional[LLMProviderProtocol] = None,
        match_evaluator: Optional[MatchEvaluatorFn] = None,
        selection_probability_fn: Optional[Callable[..., float]] = None,
    ) -> None:
        self._llm_provider = llm_provider
        self._match_evaluator = match_evaluator
        self._selection_probability_fn = selection_probability_fn

    def __call__(
        self,
        request: ResumeCreationRequest,
        context: Any = None,
    ) -> ResumeCreationPayload:
        from agents.coordinator.coordinator import AgentCoordinator
        from agents.core.messages import ResumeEvaluationFeedback
        from shared.resume_analysis import (
            extract_resume_text_for_matching,
            fetch_job_information,
            load_resume_latex,
        )

        coordinator = AgentCoordinator()
        if self._llm_provider is not None:
            for name in ("eligibility", "resume_selection", "resume_matching", "resume_evaluation", "resume_optimization"):
                ag = coordinator.get_agent(name)
                if ag is not None and hasattr(ag, "set_llm_provider"):
                    ag.set_llm_provider(self._llm_provider)

        if self._selection_probability_fn is not None:
            coordinator._selection_probability_callback = self._selection_probability_fn  # type: ignore[method-assign]

        if self._match_evaluator is not None:
            eval_fn = self._match_evaluator
            eval_agent = coordinator.get_agent("resume_evaluation")

            def _custom_eval_runner(
                eval_req: ResumeEvaluationRequest,
                context: Any = None,
            ) -> ResumeEvaluationResult:
                from profile_store import load_profile_bundle
                profile_name = eval_req.profile_name or load_profile_bundle().tracks.fallback_track
                latex_source = eval_req.latex_source or ""
                resume_text = eval_req.resume_text or ""
                if not resume_text:
                    if latex_source:
                        resume_text = extract_resume_text_for_matching(latex_source)
                    else:
                        latex_source = load_resume_latex(profile_name)
                        resume_text = extract_resume_text_for_matching(latex_source)
                job_info = (
                    dict(eval_req.job_info)
                    if eval_req.job_info is not None
                    else fetch_job_information(
                        eval_req.job or {},
                        structured_data=eval_req.structured_data,
                        cleaned_text=eval_req.cleaned_text,
                    )
                )
                ev = eval_fn(
                    profile_name=profile_name,
                    resume_text=resume_text,
                    job_info=job_info,
                    reference_date=eval_req.reference_date,
                )
                meets = eval_agent._meets_target(ev) if eval_agent is not None else ev.meets_target()
                fb = ResumeEvaluationFeedback.from_evaluation(ev, attempt_notes=eval_req.attempt_notes)
                fb.meets_target = meets
                res = ResumeEvaluationResult(
                    profile_name=profile_name,
                    matching_score=float(ev.matching_score),
                    selection_probability=float(ev.selection_probability or 0.0),
                    shortlisting_chances=ev.shortlisting_chances,
                    matched_role=ev.matched_role,
                    meets_target=meets,
                    feedback=fb,
                    evaluation=ev,
                    factor_breakdown={},
                    job_info=job_info,
                    latex_source=latex_source,
                    resume_text=resume_text,
                )
                if context is not None:
                    context.set_artifact("resume_evaluation", res)
                    context.set_artifact("resume_evaluation_feedback", fb)
                    context.set_artifact("resume_match_evaluation", ev)
                return res

            if eval_agent is not None:
                eval_agent.run = _custom_eval_runner  # type: ignore[method-assign]

        return coordinator.run_iterative_resume_workflow(request, context=context)
