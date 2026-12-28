from __future__ import annotations

from typing import Any, Callable, ClassVar, Dict, Optional, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import ResumeCreationPayload, ResumeCreationRequest
from agents.core.protocols import (
    DefaultIterativeResumeRunnerAdapter,
    DefaultLLMInvokerAdapter,
    LLMProviderProtocol,
    MatchEvaluatorFn,
)
from shared.job_parsing import ELIGIBILITY_MODELS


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
        iterative_runner: Optional[Callable[[ResumeCreationRequest, Optional[SharedAgentContext]], ResumeCreationPayload]] = None,
    ) -> None:
        super().__init__(config=config)
        self._llm_provider: LLMProviderProtocol = llm_provider or DefaultLLMInvokerAdapter()
        self._match_evaluator: Optional[MatchEvaluatorFn] = match_evaluator
        self._selection_probability_fn: Optional[Callable[..., float]] = selection_probability_fn
        self._iterative_runner = iterative_runner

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
        request: ResumeCreationRequest | Dict[str, Any],
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeCreationPayload:
        req = ResumeCreationRequest(**request) if isinstance(request, dict) else request
        runner = self._iterative_runner or DefaultIterativeResumeRunnerAdapter(
            llm_provider=self._llm_provider,
            match_evaluator=self._match_evaluator,
            selection_probability_fn=self._selection_probability_fn,
        )
        return runner(req, context)
