from __future__ import annotations

from typing import Any, Callable, ClassVar, Dict, List, Optional, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import (
    AgentMessage,
    MatchEvaluationRequest,
    MatchEvaluationResult,
    ResumeEvaluationFeedback,
    ResumeEvaluationRequest,
    ResumeEvaluationResult,
    SelectionProbabilityRequest,
    SelectionProbabilityResult,
)
from agents.core.protocols import DefaultLLMInvokerAdapter, LLMProviderProtocol
from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_analysis import (
    compute_deterministic_keyword_overlap,
    extract_resume_text_for_matching,
    fetch_job_information,
    list_available_resumes,
    load_resume_latex,
)
from shared.resume_models import ResumeMatchEvaluation, TARGET_MATCH_SCORE

MatchRunnerFn = Callable[[MatchEvaluationRequest, Optional[SharedAgentContext]], MatchEvaluationResult]
ProbabilityRunnerFn = Callable[[SelectionProbabilityRequest | MatchEvaluationResult, Optional[SharedAgentContext]], SelectionProbabilityResult]


class ResumeEvaluationAgent(BaseAgent[ResumeEvaluationRequest, ResumeEvaluationResult]):
    """
    Independent specialized agent responsible for evaluating a resume against a job
    description: computing JD Match Score, Selection Probability, Shortlisting Chances,
    identifying weaknesses/blockers, and generating structured improvement feedback.
    """

    default_name: ClassVar[str] = "resume_evaluation"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "resume_evaluation",
        "jd_matching_and_scoring",
        "selection_probability_calculation",
        "improvement_feedback",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "evaluation.evaluate",
        "evaluation.reassess",
    )

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        llm_provider: Optional[LLMProviderProtocol] = None,
        match_runner: Optional[MatchRunnerFn] = None,
        probability_runner: Optional[ProbabilityRunnerFn] = None,
    ) -> None:
        super().__init__(config=config)
        self._llm_provider: LLMProviderProtocol = llm_provider or DefaultLLMInvokerAdapter()
        self._match_runner: Optional[MatchRunnerFn] = match_runner
        self._probability_runner: Optional[ProbabilityRunnerFn] = probability_runner

    def set_llm_provider(self, llm_provider: LLMProviderProtocol) -> None:
        self._llm_provider = llm_provider

    def set_collaborators(
        self,
        *,
        match_runner: Optional[MatchRunnerFn] = None,
        probability_runner: Optional[ProbabilityRunnerFn] = None,
    ) -> None:
        if match_runner is not None:
            self._match_runner = match_runner
        if probability_runner is not None:
            self._probability_runner = probability_runner

    def _llm_text_adapter(self, prompt: str, temperature: float) -> str:
        models = self.config.get("models", ELIGIBILITY_MODELS)
        return self._llm_provider.generate_text(
            prompt,
            temperature=temperature,
            model_names=models,
        )

    def _resolve_inputs(self, request: ResumeEvaluationRequest) -> Tuple[str, str, str, Dict[str, Any]]:
        available = list_available_resumes()
        valid_profile = request.profile_name if request.profile_name in available else (
            request.profile_name or "MERN"
        )
        latex_source = request.latex_source or ""
        resume_text = request.resume_text or ""

        if not resume_text:
            if latex_source:
                resume_text = extract_resume_text_for_matching(latex_source)
            else:
                target_profile = valid_profile if valid_profile in available else "MERN"
                try:
                    latex_source = load_resume_latex(target_profile)
                    resume_text = extract_resume_text_for_matching(latex_source)
                except Exception:
                    resume_text = ""

        if request.job_info is not None:
            job_info = dict(request.job_info)
        elif request.job is not None:
            job_info = fetch_job_information(
                request.job,
                structured_data=request.structured_data,
                cleaned_text=request.cleaned_text,
            )
        else:
            job_info = fetch_job_information(
                {},
                structured_data=request.structured_data,
                cleaned_text=request.cleaned_text,
            )

        return valid_profile, latex_source, resume_text, job_info

    def _meets_target(self, evaluation: ResumeMatchEvaluation) -> bool:
        target_score = float(self.config.get("target_match_score", TARGET_MATCH_SCORE))
        target_tier = str(self.config.get("target_shortlisting_chances", "VERY_HIGH")).strip().upper()
        return (
            round(float(evaluation.matching_score or 0.0), 1) >= target_score
            and evaluation.shortlisting_chances == target_tier
        )

    @staticmethod
    def build_feedback(
        evaluation: ResumeMatchEvaluation,
        *,
        attempt_notes: Optional[List[str]] = None,
    ) -> ResumeEvaluationFeedback:
        return ResumeEvaluationFeedback.from_evaluation(evaluation, attempt_notes=attempt_notes)

    def run(
        self,
        request: ResumeEvaluationRequest | Dict[str, Any],
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeEvaluationResult:
        req = ResumeEvaluationRequest(**request) if isinstance(request, dict) else request
        profile_name, latex_source, resume_text, job_info = self._resolve_inputs(req)
        factor_breakdown: Dict[str, Any] = {}

        if self._match_runner is not None and self._probability_runner is not None:
            match_req = MatchEvaluationRequest(
                profile_name=profile_name,
                job=req.job,
                job_info=job_info,
                structured_data=req.structured_data,
                cleaned_text=req.cleaned_text,
                resume_text=resume_text,
                latex_source=latex_source,
                deterministic_only=req.deterministic_only,
                is_eligible=req.is_eligible,
                extra_rejection_reasons=req.extra_rejection_reasons,
                reference_date=req.reference_date,
            )
            match_res = self._match_runner(match_req, context)
            prob_res = self._probability_runner(match_res, context)
            evaluation: ResumeMatchEvaluation = prob_res.evaluation
            factor_breakdown = dict(prob_res.factor_breakdown or {})
        else:
            telemetry = compute_deterministic_keyword_overlap(
                resume_text,
                job_info,
                reference_date=req.reference_date,
            )
            if req.deterministic_only:
                from resume_creation.matching import _build_deterministic_evaluation_from_telemetry

                evaluation = _build_deterministic_evaluation_from_telemetry(
                    profile_name,
                    job_info,
                    telemetry,
                    reason="deterministic_audit" if req.is_eligible else "eligibility_gate_deterministic",
                    extra_rejection_reasons=req.extra_rejection_reasons,
                    is_eligible=req.is_eligible,
                )
            else:
                from resume_creation.matching import evaluate_resume_match

                evaluation = evaluate_resume_match(
                    profile_name=profile_name,
                    resume_text=resume_text,
                    job_info=job_info,
                    reference_date=req.reference_date,
                    llm_text_fn=self._llm_text_adapter,
                )
            from resume_creation.matching import compute_selection_probability_breakdown

            factor_breakdown = dict(
                compute_selection_probability_breakdown(
                    matching_score=evaluation.matching_score,
                    exp_fit=evaluation.experience_fit or {},
                    domain_fit=telemetry.get("domain_fit") or {},
                    education_fit=telemetry.get("education_fit") or {},
                    missing_mandatory=evaluation.missing_mandatory or [],
                    critical_blockers=evaluation.critical_blockers or [],
                    effective_mand_ratio=telemetry.get("required_concrete_ratio"),
                    is_eligible=req.is_eligible,
                    job_info=job_info,
                )["factors"]
            )
            factor_breakdown["final_selection_probability"] = float(evaluation.selection_probability or 0.0)

        feedback = self.build_feedback(evaluation, attempt_notes=req.attempt_notes)
        meets_target = self._meets_target(evaluation)
        feedback.meets_target = meets_target

        result = ResumeEvaluationResult(
            profile_name=profile_name,
            matching_score=float(evaluation.matching_score),
            selection_probability=float(evaluation.selection_probability or 0.0),
            shortlisting_chances=evaluation.shortlisting_chances,
            matched_role=evaluation.matched_role,
            meets_target=meets_target,
            feedback=feedback,
            evaluation=evaluation,
            factor_breakdown=factor_breakdown,
            job_info=job_info,
            latex_source=latex_source,
            resume_text=resume_text,
        )
        if context is not None:
            context.set_artifact("resume_evaluation", result)
            context.set_artifact("resume_evaluation_feedback", feedback)
            context.set_artifact("resume_match_evaluation", evaluation)
        return result

    def handle_message(
        self,
        message: AgentMessage,
        context: Optional[SharedAgentContext] = None,
    ) -> AgentMessage:
        return super().handle_message(message, context=context)
