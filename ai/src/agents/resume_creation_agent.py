from __future__ import annotations

from typing import Callable, ClassVar, Optional, Tuple

from agents.base import AgentConfig, BaseAgent
from agents.context import SharedAgentContext
from agents.messages import ResumeCreationPayload, ResumeCreationRequest
from agents.protocols import DefaultLLMInvokerAdapter, LLMProviderProtocol, MatchEvaluatorFn
from graphs.constants import ELIGIBILITY_MODELS
from resume_creation.models import MAX_OPTIMIZATION_ATTEMPTS, ResumeCreationResult
from resume_creation.pipeline import run_resume_creation_pipeline


class ResumeCreationAgent(BaseAgent[ResumeCreationRequest, ResumeCreationPayload]):
    """
    Specialized agent for resume tailoring/optimization, 1-page LuaLaTeX PDF compilation,
    existing resume reuse checks, and atomic PDF persistence.

    Depends only on abstract collaborator interfaces (`LLMProviderProtocol` and `evaluate_fn`),
    never on concrete sibling agent classes.
    """

    default_name: ClassVar[str] = "resume_creation"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "resume_optimization",
        "latex_pdf_compilation",
        "existing_resume_reuse",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "resume.create",
        "resume.optimize",
    )

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        llm_provider: Optional[LLMProviderProtocol] = None,
        match_evaluator: Optional[MatchEvaluatorFn] = None,
        selection_probability_fn: Optional[Callable[..., float]] = None,
    ) -> None:
        super().__init__(config=config)
        self._llm_provider: LLMProviderProtocol = llm_provider or DefaultLLMInvokerAdapter()
        self._match_evaluator: Optional[MatchEvaluatorFn] = match_evaluator
        self._selection_probability_fn: Optional[Callable[..., float]] = selection_probability_fn

    def set_llm_provider(self, llm_provider: LLMProviderProtocol) -> None:
        self._llm_provider = llm_provider

    def set_match_evaluator(
        self,
        match_evaluator: MatchEvaluatorFn,
        selection_probability_fn: Optional[Callable[..., float]] = None,
    ) -> None:
        self._match_evaluator = match_evaluator
        if selection_probability_fn is not None:
            self._selection_probability_fn = selection_probability_fn

    def _llm_text_adapter(self, prompt: str, temperature: float) -> str:
        models = self.config.get("models", ELIGIBILITY_MODELS)
        return self._llm_provider.generate_text(
            prompt,
            temperature=temperature,
            model_names=models,
        )

    def run(
        self,
        request: ResumeCreationRequest,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeCreationPayload:
        max_attempts = (
            request.max_attempts
            if request.max_attempts is not None
            else int(self.config.get("max_attempts", MAX_OPTIMIZATION_ATTEMPTS))
        )
        result: ResumeCreationResult = run_resume_creation_pipeline(
            job=request.job,
            profile_name=request.profile_name,
            structured_data=request.structured_data,
            cleaned_text=request.cleaned_text,
            output_dir=request.output_dir,
            max_attempts=max_attempts,
            conn=request.conn,
            persist_path=request.persist_path,
            require_direct_link=request.require_direct_link,
            reuse_existing=request.reuse_existing,
            force_optimize=request.force_optimize,
            evaluate_fn=self._match_evaluator,
            llm_text_fn=self._llm_text_adapter,
            selection_probability_fn=self._selection_probability_fn,
        )
        payload = ResumeCreationPayload(
            result=result,
            skipped=bool(result.skipped),
            skip_reason=str(result.error or "") if result.skipped else "",
        )
        if context is not None:
            context.set_artifact("resume_creation", payload)
        return payload
