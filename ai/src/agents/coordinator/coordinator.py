from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from agents.core.base import BaseAgent
from agents.core.config import CoordinatorConfig, load_coordinator_config
from agents.core.context import SharedAgentContext
from agents.core.messages import (
    AgentMessage,
    EligibilityAssessment,
    EligibilityRequest,
    JobWorkflowResult,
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
from agents.core.protocols import LLMProviderProtocol
from agents.core.registry import AgentRegistry
from agents.eligibility.agent import JobEligibilityAgent
from agents.llm_provider.agent import LLMProviderAgent
from agents.resume_creation.agent import ResumeCreationAgent
from agents.resume_evaluation.agent import ResumeEvaluationAgent
from agents.resume_matching.agent import ResumeMatchingAgent
from agents.resume_optimization.agent import ResumeOptimizationAgent
from agents.resume_optimization.old_resume_checker import find_matching_existing_resume
from agents.resume_optimization.reevaluation import is_better_candidate
from agents.resume_optimization.storage import persist_resume_metadata
from agents.resume_selection.agent import ResumeSelectionAgent
from agents.selection_probability.agent import SelectionProbabilityAgent
from llm import AllTokensExhaustedException
from llm.usage_logger import llm_usage_scope
from shared.job_parsing import (
    get_role_category_priority,
    get_valid_resumes,
    get_valid_role_categories,
)
from shared.resume_analysis import (
    extract_resume_text_for_matching,
    fetch_job_information,
    load_resume_latex,
)
from shared.resume_filters import (
    check_direct_company_apply_link,
    check_ignored_resume_apply_link,
)
from shared.resume_models import (
    MAX_OPTIMIZATION_ATTEMPTS,
    ResumeCandidate,
    ResumeCreationResult,
    ResumeMatchEvaluation,
    TARGET_MATCH_SCORE,
    evaluation_result_kwargs as _evaluation_result_kwargs,
)
from profile_store import load_profile_bundle
from shared.scoring_config import get_auto_accept_match_score


def _resolve_workflow_flag(env_key: str, policy_attr: str) -> bool:
    raw = os.getenv(env_key)
    if raw is not None and raw.strip() != "":
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return bool(getattr(load_profile_bundle().workflow_policies.resume_creation, policy_attr))

logger = logging.getLogger(__name__)


class _CoordinatorLLMBridge(LLMProviderProtocol):
    """Routes LLM calls through the coordinator's message bus to the registered LLM agent."""

    def __init__(self, coordinator: "AgentCoordinator", target_agent_name: str = "llm_provider") -> None:
        self._coordinator = coordinator
        self._target = target_agent_name

    def complete(self, request: LLMCallRequest) -> LLMCallResponse:
        reply = self._coordinator.send(
            sender="coordinator",
            recipient=self._target,
            message_type="llm.complete",
            payload=request,
        )
        return reply.payload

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


class AgentCoordinator:
    """
    Central coordinator managing agent registration, structured message routing,
    shared context, and configurable multi-agent workflows.
    """

    def __init__(
        self,
        *,
        config: Optional[CoordinatorConfig] = None,
        registry: Optional[AgentRegistry] = None,
        register_defaults: bool = True,
    ) -> None:
        self.config: CoordinatorConfig = config or load_coordinator_config()
        self.registry: AgentRegistry = registry or AgentRegistry()
        self._llm_bridge = _CoordinatorLLMBridge(self)
        self._lock = threading.RLock()

        if register_defaults:
            self._register_default_agents()

    def _register_default_agents(self) -> None:
        llm_agent = LLMProviderAgent(config=self.config.get_agent_config("llm_provider"))
        eligibility_agent = JobEligibilityAgent(
            config=self.config.get_agent_config("eligibility"),
            llm_provider=self._llm_bridge,
        )
        selection_agent = ResumeSelectionAgent(
            config=self.config.get_agent_config("resume_selection"),
            llm_provider=self._llm_bridge,
        )
        matching_agent = ResumeMatchingAgent(
            config=self.config.get_agent_config("resume_matching"),
            llm_provider=self._llm_bridge,
        )
        probability_agent = SelectionProbabilityAgent(
            config=self.config.get_agent_config("selection_probability"),
        )
        evaluation_agent = ResumeEvaluationAgent(
            config=self.config.get_agent_config("resume_evaluation"),
            llm_provider=self._llm_bridge,
            match_runner=self._eval_match_runner,
            probability_runner=self._eval_probability_runner,
        )
        optimization_agent = ResumeOptimizationAgent(
            config=self.config.get_agent_config("resume_optimization"),
            llm_provider=self._llm_bridge,
        )
        creation_agent = ResumeCreationAgent(
            config=self.config.get_agent_config("resume_creation"),
            llm_provider=self._llm_bridge,
            match_evaluator=self.evaluate_resume_match_and_probability,
            selection_probability_fn=self._selection_probability_callback,
            iterative_runner=lambda req, ctx: self.run_iterative_resume_workflow(req, context=ctx),
        )

        for agent in (
            llm_agent,
            eligibility_agent,
            selection_agent,
            matching_agent,
            probability_agent,
            evaluation_agent,
            optimization_agent,
            creation_agent,
        ):
            self.register_agent(agent)

    def register_agent(self, agent: BaseAgent, *, replace: bool = True) -> None:
        """Register an agent and attach this coordinator as its message bus."""
        agent.attach_message_bus(self)
        self.registry.register(agent, replace=replace)

    def get_agent(self, name: str) -> Optional[BaseAgent]:
        return self.registry.get(name)

    def list_agents(self) -> List[str]:
        return self.registry.list_names()

    def create_context(
        self,
        *,
        job_id: str = "",
        initial_artifacts: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> SharedAgentContext:
        return SharedAgentContext(
            job_id=job_id,
            initial_artifacts=initial_artifacts,
            metadata=metadata,
            on_event=on_event,
        )

    def send(
        self,
        sender: str,
        recipient: str,
        message_type: str,
        payload: Any,
        context: Optional[SharedAgentContext] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AgentMessage:
        """Route a structured `AgentMessage` to a registered recipient agent."""
        msg = AgentMessage(
            sender=sender,
            recipient=recipient,
            message_type=message_type,
            payload=payload,
            correlation_id=context.correlation_id if context else "",
            metadata=dict(metadata or {}),
        )
        if context is not None and self.config.record_messages:
            context.record_message(msg)
        if context is not None and message_type != "llm.complete":
            context.emit_event({
                "type": "agent_message",
                "sender": sender,
                "recipient": recipient,
                "message_type": message_type,
            })

        target = self.registry.require(recipient)
        if not target.enabled:
            raise RuntimeError(f"Agent '{recipient}' is disabled by configuration.")
        if message_type == "llm.complete":
            return target.handle_message(msg, context=context)
        with llm_usage_scope(
            job_id=context.job_id if (context is not None and context.job_id) else None,
            stage=message_type,
        ):
            return target.handle_message(msg, context=context)

    def dispatch_by_capability(
        self,
        capability: str,
        message_type: str,
        payload: Any,
        *,
        sender: str = "coordinator",
        context: Optional[SharedAgentContext] = None,
    ) -> AgentMessage:
        candidates = [a for a in self.registry.find_by_capability(capability) if a.enabled]
        if not candidates:
            raise KeyError(f"No enabled agent registered with capability '{capability}'.")
        return self.send(
            sender=sender,
            recipient=candidates[0].name,
            message_type=message_type,
            payload=payload,
            context=context,
        )

    # ------------------------------------------------------------------
    # Coordinated Agent Operations (reusable across workers & services)
    # ------------------------------------------------------------------

    def evaluate_eligibility(
        self,
        job_input: Any,
        *,
        job_id: str = "",
        source_job_id: str = "",
        structured_data: Optional[Dict[str, Any]] = None,
        skip_structuring: bool = False,
        context: Optional[SharedAgentContext] = None,
    ) -> EligibilityAssessment:
        req = EligibilityRequest(
            job=job_input,
            job_id=job_id,
            source_job_id=source_job_id,
            structured_data=structured_data,
            skip_structuring=skip_structuring,
        )
        reply = self.send("coordinator", "eligibility", "eligibility.check", req, context=context)
        return reply.payload

    def select_resume(
        self,
        structured_data: Dict[str, Any],
        *,
        job_role: str = "",
        raw_text: str = "",
        role_category: Optional[str] = None,
        is_eligible: bool = True,
        allow_llm: bool = True,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeSelectionResult:
        req = ResumeSelectionRequest(
            structured_data=structured_data,
            job_role=job_role,
            raw_text=raw_text,
            role_category=role_category,
            is_eligible=is_eligible,
            allow_llm=allow_llm,
        )
        reply = self.send("coordinator", "resume_selection", "resume.select", req, context=context)
        return reply.payload

    def select_fallback_resume(
        self,
        structured_data: Dict[str, Any],
        *,
        job_role: str = "",
        raw_text: str = "",
        role_category: Optional[str] = None,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeSelectionResult:
        req = ResumeSelectionRequest(
            structured_data=structured_data,
            job_role=job_role,
            raw_text=raw_text,
            role_category=role_category,
            is_eligible=False,
            allow_llm=False,
        )
        reply = self.send("coordinator", "resume_selection", "resume.select_fallback", req, context=context)
        return reply.payload

    def _selection_probability_callback(
        self,
        matching_score: float,
        exp_fit: Dict[str, Any],
        domain_fit: Dict[str, Any],
        education_fit: Dict[str, Any],
        missing_mandatory: List[str],
        critical_blockers: List[str],
        effective_mand_ratio: Optional[float],
        llm_selection_prob: Optional[float] = None,
        is_eligible: bool = True,
        job_info: Optional[Dict[str, Any]] = None,
        dimension_scores: Optional[Dict[str, float]] = None,
        preferred_applicable: bool = True,
    ) -> float:
        prob_agent = self.get_agent("selection_probability")
        if prob_agent is not None and hasattr(prob_agent, "calculate_probability"):
            return float(
                prob_agent.calculate_probability(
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
                    dimension_scores=dimension_scores,
                    preferred_applicable=preferred_applicable,
                )
            )
        req = SelectionProbabilityRequest(
            matching_score=matching_score,
            experience_fit=exp_fit,
            domain_fit=domain_fit,
            education_fit=education_fit,
            missing_mandatory=missing_mandatory,
            critical_blockers=critical_blockers,
            effective_mand_ratio=effective_mand_ratio,
            llm_selection_probability=llm_selection_prob,
            is_eligible=is_eligible,
            job_info=job_info,
        )
        reply = self.send("coordinator", "selection_probability", "probability.calculate", req)
        return float(reply.payload.selection_probability)

    def _eval_match_runner(
        self,
        match_req: MatchEvaluationRequest,
        context: Optional[SharedAgentContext] = None,
    ) -> MatchEvaluationResult:
        reply = self.send(
            "resume_evaluation",
            "resume_matching",
            "matching.evaluate",
            match_req,
            context=context,
        )
        return reply.payload

    def _eval_probability_runner(
        self,
        prob_input: SelectionProbabilityRequest | MatchEvaluationResult,
        context: Optional[SharedAgentContext] = None,
    ) -> SelectionProbabilityResult:
        reply = self.send(
            "resume_evaluation",
            "selection_probability",
            "probability.calculate",
            prob_input,
            context=context,
        )
        return reply.payload

    def evaluate_resume(
        self,
        request: ResumeEvaluationRequest,
        *,
        reassess: bool = False,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeEvaluationResult:
        """Invoke the independent Resume Evaluation Agent (initial evaluate or post-optimization reassess)."""
        msg_type = "evaluation.reassess" if reassess else "evaluation.evaluate"
        sender = "resume_optimization" if reassess else "coordinator"
        reply = self.send(sender, "resume_evaluation", msg_type, request, context=context)
        return reply.payload

    def optimize_resume(
        self,
        request: ResumeOptimizationRequest,
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeOptimizationResult:
        """Invoke the independent Resume Optimization Agent using feedback from Resume Evaluation Agent."""
        reply = self.send("resume_evaluation", "resume_optimization", "optimization.optimize", request, context=context)
        return reply.payload

    def evaluate_resume_match_and_probability(
        self,
        profile_name: str,
        resume_text: str = "",
        job_info: Optional[Dict[str, Any]] = None,
        reference_date: Optional[Any] = None,
        *,
        job: Optional[Dict[str, Any]] = None,
        structured_data: Optional[Dict[str, Any]] = None,
        cleaned_text: str = "",
        deterministic_only: bool = False,
        is_eligible: bool = True,
        extra_rejection_reasons: Optional[List[str]] = None,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeMatchEvaluation:
        """Coordinate ResumeEvaluationAgent (matching + selection probability + feedback) and return `ResumeMatchEvaluation`."""
        eval_res = self.evaluate_resume(
            ResumeEvaluationRequest(
                profile_name=profile_name,
                job=job,
                job_info=job_info,
                structured_data=structured_data,
                cleaned_text=cleaned_text,
                resume_text=resume_text or None,
                deterministic_only=deterministic_only,
                is_eligible=is_eligible,
                extra_rejection_reasons=extra_rejection_reasons,
                reference_date=reference_date,
            ),
            context=context,
        )
        return eval_res.evaluation

    def run_iterative_resume_workflow(
        self,
        request: ResumeCreationRequest,
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeCreationPayload:
        """
        Execute the decoupled iterative workflow between ResumeEvaluationAgent and ResumeOptimizationAgent:
        1. Evaluation Agent evaluates the current resume and produces scores + structured feedback.
        2. Optimization Agent updates the resume using the JD + Evaluation Agent feedback.
        3. Updated resume is sent back to Evaluation Agent for reassessment.
        4. Repeat until target scores (>=97% & VERY_HIGH, 1-page) are met or max 3 attempts reached.
        5. Save the best-performing resume and return it with its corresponding scores.
        """
        job = request.job
        profile_name = request.profile_name
        valid_resumes = get_valid_resumes()
        if profile_name not in valid_resumes:
            raise ValueError(
                f"Resume creation requires a valid shortlisted profile ({', '.join(valid_resumes)}), got '{profile_name}'."
            )

        company = str(job.get("company") or "company").strip()
        role = str(job.get("role") or (request.structured_data or {}).get("role") or "role").strip()
        job_id = str(job.get("id") or "")
        ctx = context or self.create_context(job_id=job_id)

        is_ignored_link, ignored_reason = check_ignored_resume_apply_link(job)
        if is_ignored_link:
            logger.info("[IterativeResume] Skipping job %s (%s - %s): %s", job_id, company, role, ignored_reason)
            return ResumeCreationPayload(
                result=ResumeCreationResult(
                    success=False,
                    profile_name=profile_name,
                    resume_path=None,
                    skipped=True,
                    error=ignored_reason,
                ),
                skipped=True,
                skip_reason=ignored_reason,
            )

        enforce_direct = (
            request.require_direct_link
            if request.require_direct_link is not None
            else _resolve_workflow_flag("REQUIRE_DIRECT_APPLY_LINK", "require_direct_apply_link")
        )
        if enforce_direct:
            is_direct_link, link_reason = check_direct_company_apply_link(job)
            if not is_direct_link:
                logger.info("[IterativeResume] Skipping job %s (%s - %s): %s", job_id, company, role, link_reason)
                return ResumeCreationPayload(
                    result=ResumeCreationResult(
                        success=False,
                        profile_name=profile_name,
                        resume_path=None,
                        skipped=True,
                        error=link_reason,
                    ),
                    skipped=True,
                    skip_reason=link_reason,
                )

        allow_reuse = (
            request.reuse_existing
            if request.reuse_existing is not None
            else _resolve_workflow_flag("REUSE_EXISTING_RESUMES", "reuse_existing_resumes")
        )
        raw_max_attempts = (
            request.max_attempts
            if request.max_attempts is not None
            else int(self.config.get_agent_config("resume_optimization").get("max_attempts", MAX_OPTIMIZATION_ATTEMPTS))
        )
        max_attempts = max(0, min(MAX_OPTIMIZATION_ATTEMPTS, int(raw_max_attempts)))

        try:
            baseline_latex = load_resume_latex(profile_name)
            baseline_text = extract_resume_text_for_matching(baseline_latex)
            job_info = fetch_job_information(
                job,
                structured_data=request.structured_data,
                cleaned_text=request.cleaned_text,
            )

            # Step 1: Evaluation Agent evaluates the current (baseline) resume
            ctx.emit_event({
                "type": "stage",
                "stage": "baseline_evaluation",
                "agent": "resume_evaluation",
                "message": f"Evaluating baseline {profile_name} resume against JD...",
                "progress_percent": 42,
            })
            baseline_eval_res = self.evaluate_resume(
                ResumeEvaluationRequest(
                    profile_name=profile_name,
                    job=job,
                    job_info=job_info,
                    structured_data=request.structured_data,
                    cleaned_text=request.cleaned_text,
                    resume_text=baseline_text,
                    latex_source=baseline_latex,
                    is_eligible=True,
                ),
                reassess=False,
                context=ctx,
            )
            baseline_eval = baseline_eval_res.evaluation
            attempt_history: List[Dict[str, Any]] = [
                {
                    "attempt": 0,
                    "label": "Baseline",
                    "matching_score": round(float(baseline_eval.matching_score or 0.0), 1),
                    "selection_probability": round(float(baseline_eval.selection_probability or 0.0), 1),
                    "shortlisting_chances": baseline_eval.shortlisting_chances,
                    "matched_role": baseline_eval.matched_role,
                    "page_count": 1,
                    "is_valid_one_page_pdf": True,
                    "meets_target": bool(baseline_eval_res.meets_target),
                    "weak_dimensions": list(baseline_eval_res.feedback.weak_dimensions[:5]),
                    "missing_mandatory": list(baseline_eval_res.feedback.missing_mandatory[:5]),
                    "is_best": True,
                }
            ]
            ctx.set_artifact("attempt_history", attempt_history)
            ctx.emit_event({
                "type": "stage",
                "stage": "baseline_evaluated",
                "agent": "resume_evaluation",
                "message": (
                    f"Initial evaluation complete: {baseline_eval.matching_score:.1f}% JD match, "
                    f"{float(baseline_eval.selection_probability or 0.0):.1f}% selection ({baseline_eval.shortlisting_chances})."
                ),
                "progress_percent": 50,
                "data": {
                    "baseline_match_score": round(float(baseline_eval.matching_score or 0.0), 1),
                    "baseline_selection_probability": round(float(baseline_eval.selection_probability or 0.0), 1),
                    "shortlisting_chances": baseline_eval.shortlisting_chances,
                    "matched_role": baseline_eval.matched_role,
                    "attempt_history": list(attempt_history),
                },
            })

            def _finalize_and_save(
                candidate: ResumeCandidate,
                attempts_run: int,
            ) -> ResumeCreationPayload:
                diag_kwargs = _evaluation_result_kwargs(
                    candidate.evaluation,
                    baseline_eval=baseline_eval,
                )
                if not candidate.is_valid_one_page_pdf:
                    err_msg = (
                        candidate.pdf_result.error
                        if candidate.pdf_result
                        else "PDF generation did not produce a valid one-page resume."
                    )
                    res_obj = ResumeCreationResult(
                        success=False,
                        profile_name=profile_name,
                        resume_path=None,
                        best_attempt=candidate.attempt,
                        optimization_attempts=attempts_run,
                        page_count=candidate.pdf_result.page_count if candidate.pdf_result else 0,
                        error=err_msg,
                        **diag_kwargs,
                    )
                    return ResumeCreationPayload(result=res_obj)

                ctx.emit_event({
                    "type": "stage",
                    "stage": "saving_resume",
                    "agent": "resume_optimization",
                    "message": (
                        f"Saving best-performing resume (Attempt {candidate.attempt}: "
                        f"{candidate.evaluation.matching_score:.1f}% match, "
                        f"{float(candidate.evaluation.selection_probability or 0.0):.1f}% selection)..."
                    ),
                    "progress_percent": 95,
                    "data": {
                        "best_attempt": candidate.attempt,
                        "final_match_score": round(float(candidate.evaluation.matching_score or 0.0), 1),
                        "final_selection_probability": round(float(candidate.evaluation.selection_probability or 0.0), 1),
                        "shortlisting_chances": candidate.evaluation.shortlisting_chances,
                        "attempt_history": list(attempt_history),
                    },
                })
                save_reply = self.send(
                    "coordinator",
                    "resume_optimization",
                    "optimization.save",
                    {
                        "pdf_bytes": candidate.pdf_result.pdf_bytes,
                        "company": job_info["company"],
                        "role": job_info["role"],
                        "output_dir": request.output_dir,
                        "job_id": job_id or None,
                    },
                    context=ctx,
                )
                saved_path = save_reply.payload
                ctx.emit_event({
                    "type": "stage",
                    "stage": "indexing_resume",
                    "agent": "vector_index",
                    "message": "Queueing resume for vector embedding...",
                    "progress_percent": 97,
                })
                index_started = time.monotonic()
                try:
                    from utils.embedding_redis import enqueue_resume_embedding

                    msg_id = enqueue_resume_embedding(
                        saved_path,
                        profile_name=profile_name,
                        headline=candidate.evaluation.matched_role,
                        page_count=candidate.pdf_result.page_count,
                        job_id=job_id or None,
                    )
                    index_ms = int((time.monotonic() - index_started) * 1000)
                    if msg_id:
                        ctx.emit_event({
                            "type": "stage",
                            "stage": "indexing_resume",
                            "agent": "vector_index",
                            "message": f"Queued resume for vector embedding (stream id: {msg_id}).",
                            "progress_percent": 99,
                            "data": {
                                "vector_indexed": False,
                                "vector_queued": True,
                                "embedding_message_id": msg_id,
                                "indexing_duration_ms": index_ms,
                            },
                        })
                    else:
                        logger.warning("[Coordinator] Vector embedding enqueue skipped for '%s' (non-fatal).", saved_path)
                        ctx.emit_event({
                            "type": "stage",
                            "stage": "indexing_resume",
                            "agent": "vector_index",
                            "message": "Vector embedding queue skipped for this resume (non-fatal).",
                            "progress_percent": 99,
                            "data": {
                                "vector_indexed": False,
                                "vector_queued": False,
                                "indexing_duration_ms": index_ms,
                            },
                        })
                except Exception as emb_err:
                    index_ms = int((time.monotonic() - index_started) * 1000)
                    logger.warning("[Coordinator] Vector embedding enqueue failed for '%s' (non-fatal): %s", saved_path, emb_err)
                    ctx.emit_event({
                        "type": "stage",
                        "stage": "indexing_resume",
                        "agent": "vector_index",
                        "message": f"Vector embedding enqueue failed (non-fatal): {emb_err}",
                        "progress_percent": 99,
                        "data": {
                            "vector_indexed": False,
                            "vector_queued": False,
                            "indexing_duration_ms": index_ms,
                            "indexing_error": str(emb_err)[:240],
                        },
                    })
                if request.persist_path and request.conn is not None and job_id:
                    enriched_expl = dict(candidate.evaluation.score_explanation or {})
                    enriched_expl.setdefault("template_style", ctx.get_artifact("template_style") or "focused_curated_v2")
                    outreach_pitch = ctx.get_artifact("outreach_pitch")
                    proof_links = ctx.get_artifact("proof_links")
                    if outreach_pitch:
                        enriched_expl["outreach_pitch"] = outreach_pitch
                    if proof_links:
                        enriched_expl["proof_links"] = proof_links
                    candidate.evaluation.score_explanation = enriched_expl
                    diag_kwargs["score_explanation"] = enriched_expl
                    persist_resume_metadata(
                        request.conn,
                        job_id,
                        resume_path=saved_path,
                        matched_role=candidate.evaluation.matched_role,
                        resume_match_score=candidate.evaluation.matching_score,
                        shortlisting_chances=candidate.evaluation.shortlisting_chances,
                        selection_probability=candidate.evaluation.selection_probability,
                        dimension_scores=candidate.evaluation.dimension_scores,
                        score_explanation=enriched_expl,
                    )
                res_obj = ResumeCreationResult(
                    success=True,
                    profile_name=profile_name,
                    resume_path=saved_path,
                    best_attempt=candidate.attempt,
                    optimization_attempts=attempts_run,
                    page_count=candidate.pdf_result.page_count,
                    **diag_kwargs,
                )
                ctx.set_artifact("resume_creation", ResumeCreationPayload(result=res_obj))
                return ResumeCreationPayload(result=res_obj)

            # Compile baseline if it already meets target (or as baseline candidate for comparison)
            compiled_baseline_opt: Optional[ResumeOptimizationResult] = None
            current_eval_res = baseline_eval_res

            def _compile_baseline() -> ResumeCandidate:
                nonlocal compiled_baseline_opt, current_eval_res
                compile_reply = self.send(
                    "coordinator",
                    "resume_optimization",
                    "optimization.compile_baseline",
                    {
                        "profile_name": profile_name,
                        "latex_source": baseline_latex,
                        "job_info": job_info,
                    },
                    context=ctx,
                )
                compiled_baseline_opt = compile_reply.payload
                latex_changed = compiled_baseline_opt.latex_source != baseline_latex
                norm_compiled = " ".join((compiled_baseline_opt.plain_text or "").split())
                norm_baseline = " ".join((baseline_text or "").split())
                # Skip redundant LLM re-evaluation when LaTeX is unchanged or changed in layout only.
                if latex_changed and norm_compiled and norm_compiled != norm_baseline:
                    current_eval_res = self.evaluate_resume(
                        ResumeEvaluationRequest(
                            profile_name=profile_name,
                            job=job,
                            job_info=job_info,
                            resume_text=compiled_baseline_opt.plain_text,
                            latex_source=compiled_baseline_opt.latex_source,
                            is_eligible=True,
                        ),
                        reassess=True,
                        context=ctx,
                    )
                return ResumeCandidate(
                    attempt=0,
                    profile_name=profile_name,
                    latex_source=compiled_baseline_opt.latex_source,
                    plain_text=compiled_baseline_opt.plain_text,
                    evaluation=current_eval_res.evaluation,
                    pdf_result=compiled_baseline_opt.pdf_result,
                )

            precompiled_baseline: Optional[ResumeCandidate] = None
            auto_accept_score = get_auto_accept_match_score()
            baseline_score = round(float(baseline_eval_res.matching_score or 0.0), 1)
            baseline_auto_accept = baseline_score >= auto_accept_score
            baseline_at_ceiling = (
                not request.force_optimize
                and bool(baseline_eval_res.feedback.is_at_achievable_ceiling)
            )
            if (not request.force_optimize and (baseline_eval_res.meets_target or baseline_at_ceiling)) or baseline_auto_accept:
                logger.info(
                    "[IterativeResume] Baseline '%s' meets stop condition "
                    "(score=%.1f%%, auto_accept=%s, headroom=%.1f, %s) for job %s.",
                    profile_name,
                    baseline_eval_res.matching_score,
                    baseline_auto_accept,
                    baseline_eval_res.feedback.fixable_headroom,
                    baseline_eval_res.shortlisting_chances,
                    job_id,
                )
                precompiled_baseline = _compile_baseline()
                cur_score = round(float(current_eval_res.matching_score or 0.0), 1)
                if precompiled_baseline.is_valid_one_page_pdf and (
                    cur_score >= auto_accept_score
                    or current_eval_res.meets_target
                    or (not request.force_optimize and current_eval_res.feedback.is_at_achievable_ceiling)
                ):
                    return _finalize_and_save(precompiled_baseline, attempts_run=0)

            # Optional Old Resume Reuse check (LLM verification routed through ResumeEvaluationAgent)
            if allow_reuse:
                def _reuse_eval_fn(
                    profile_name: str,
                    resume_text: str,
                    job_info: Dict[str, Any],
                    reference_date: Optional[Any] = None,
                ) -> ResumeMatchEvaluation:
                    return self.evaluate_resume(
                        ResumeEvaluationRequest(
                            profile_name=profile_name,
                            job=job,
                            job_info=job_info,
                            resume_text=resume_text,
                            reference_date=reference_date,
                        ),
                        reassess=False,
                        context=ctx,
                    ).evaluation

                old_resume_result = find_matching_existing_resume(
                    job_info=job_info,
                    profile_name=profile_name,
                    resumes_dir=request.output_dir,
                    evaluate_fn=_reuse_eval_fn,
                    selection_probability_fn=self._selection_probability_callback,
                )
                if old_resume_result.found and old_resume_result.selected_resume_path and old_resume_result.evaluation:
                    eval_obj = old_resume_result.evaluation
                    reused_path = old_resume_result.selected_resume_path
                    if request.persist_path and request.conn is not None and job_id:
                        persist_resume_metadata(
                            request.conn,
                            job_id,
                            resume_path=reused_path,
                            matched_role=eval_obj.matched_role,
                            resume_match_score=eval_obj.matching_score,
                            shortlisting_chances=eval_obj.shortlisting_chances,
                            selection_probability=eval_obj.selection_probability,
                            dimension_scores=eval_obj.dimension_scores,
                            score_explanation=eval_obj.score_explanation,
                        )
                    diag_kwargs = _evaluation_result_kwargs(eval_obj, baseline_eval=baseline_eval)
                    reused_res = ResumeCreationResult(
                        success=True,
                        profile_name=profile_name,
                        resume_path=reused_path,
                        best_attempt=0,
                        optimization_attempts=0,
                        page_count=1,
                        reused_existing=True,
                        reuse_mode=old_resume_result.selection_mode,
                        **diag_kwargs,
                    )
                    payload = ResumeCreationPayload(result=reused_res)
                    ctx.set_artifact("resume_creation", payload)
                    return payload

            best_candidate = precompiled_baseline or _compile_baseline()
            best_eval_res = current_eval_res
            attempts_run = 0
            attempt_notes: List[str] = []

            if not (best_eval_res.meets_target and best_candidate.is_valid_one_page_pdf):
                # Always run autonomous optimization when baseline hasn't met target (even if YOE is
                # slightly below JD min — strong tailoring still lifts match & shortlisting significantly).
                # Stop early on target hit or true score plateau (< 1.0 pt gain).
                min_gain_to_continue = 1.0
                for attempt in range(1, max_attempts + 1):
                    attempts_run = attempt
                    prior_best_score = float(best_eval_res.matching_score or 0.0)
                    attempt_base_pct = 50 + int(((attempt - 1) / max(1, max_attempts)) * 40)
                    logger.info(
                        "[IterativeResume] Optimization attempt %d/%d (best: %.1f%%, sel=%.1f%%, %s, 1-page=%s)",
                        attempt,
                        max_attempts,
                        best_eval_res.matching_score,
                        best_eval_res.selection_probability,
                        best_eval_res.shortlisting_chances,
                        best_candidate.is_valid_one_page_pdf,
                    )
                    ctx.emit_event({
                        "type": "stage",
                        "stage": f"optimization_attempt_{attempt}",
                        "agent": "resume_optimization",
                        "message": (
                            f"Optimization attempt {attempt}/{max_attempts}: tailoring resume using "
                            f"evaluation feedback (current best {best_eval_res.matching_score:.1f}%)..."
                        ),
                        "progress_percent": min(92, attempt_base_pct + 4),
                        "data": {"attempt": attempt, "max_attempts": max_attempts},
                    })

                    # Step 2: Optimization Agent updates resume using JD + Evaluation Agent feedback
                    opt_res = self.optimize_resume(
                        ResumeOptimizationRequest(
                            profile_name=profile_name,
                            latex_source=best_candidate.latex_source,
                            job_info=job_info,
                            feedback=best_eval_res.feedback,
                            evaluation=best_eval_res.evaluation,
                            baseline_latex=baseline_latex,
                            attempt=attempt,
                            attempt_notes=list(attempt_notes),
                            compile_pdf=True,
                        ),
                        context=ctx,
                    )

                    if not opt_res.success and not opt_res.plain_text:
                        attempt_notes.append(
                            f"Attempt {attempt} validation/generation failed ({str(opt_res.error or 'error')[:180]}). "
                            "Keep bullets 95-122 or 160-208 plain chars, strictly ASCII safe characters, "
                            "balanced braces, and 2 detailed projects (4-5 bullets each) or 3 focused projects (3-4 bullets each)."
                        )
                        attempt_history.append({
                            "attempt": attempt,
                            "label": f"Attempt {attempt}",
                            "matching_score": None,
                            "selection_probability": None,
                            "shortlisting_chances": "FAILED",
                            "page_count": 0,
                            "is_valid_one_page_pdf": False,
                            "meets_target": False,
                            "error": str(opt_res.error or "Generation failed")[:200],
                            "is_best": False,
                        })
                        ctx.set_artifact("attempt_history", attempt_history)
                        ctx.emit_event({
                            "type": "stage",
                            "stage": f"attempt_{attempt}_failed",
                            "agent": "resume_optimization",
                            "message": f"Optimization attempt {attempt}/{max_attempts} failed validation/generation; continuing...",
                            "progress_percent": min(92, attempt_base_pct + 10),
                            "data": {"attempt": attempt, "attempt_history": list(attempt_history)},
                        })
                        continue

                    is_grounded = not (
                        bool(opt_res.error) and "grounding verification failed" in str(opt_res.error).lower()
                    )
                    if not is_grounded:
                        attempt_notes.append(
                            f"Attempt {attempt} GROUNDING REJECTED ({str(opt_res.error or '')[:260]}). "
                            "Do NOT reuse any flagged unverified tool, cloud service, or metric. REMOVE or replace it ONLY with "
                            "verified skills/systems/metrics present in the candidate profile while preserving full 1-page density."
                        )
                        attempt_history.append({
                            "attempt": attempt,
                            "label": f"Attempt {attempt}",
                            "matching_score": None,
                            "selection_probability": None,
                            "shortlisting_chances": "REJECTED_GROUNDING",
                            "page_count": opt_res.page_count,
                            "is_valid_one_page_pdf": False,
                            "meets_target": False,
                            "error": str(opt_res.error or "Grounding verification failed")[:260],
                            "is_best": False,
                        })
                        ctx.set_artifact("attempt_history", attempt_history)
                        continue
                    if not opt_res.is_valid_one_page_pdf:
                        attempt_notes.append(
                            f"Attempt {attempt} PDF failed ({opt_res.page_count} page(s): {str(opt_res.error or 'overflow')[:220]}). "
                            "Tighten orphan-wrapped bullets (128-145 chars) down to crisp 1-line statements (95-120 chars) while retaining all verified JD keywords and quantified metrics."
                        )

                    ctx.emit_event({
                        "type": "stage",
                        "stage": f"reassessment_attempt_{attempt}",
                        "agent": "resume_evaluation",
                        "message": f"Re-evaluating optimized resume (attempt {attempt}/{max_attempts})...",
                        "progress_percent": min(92, attempt_base_pct + 8),
                        "data": {"attempt": attempt, "max_attempts": max_attempts},
                    })

                    # Step 3: Send updated resume back to Evaluation Agent for reassessment
                    reassessed_res = self.evaluate_resume(
                        ResumeEvaluationRequest(
                            profile_name=profile_name,
                            job=job,
                            job_info=job_info,
                            resume_text=opt_res.plain_text,
                            latex_source=opt_res.latex_source,
                            is_eligible=True,
                            attempt_notes=list(attempt_notes),
                        ),
                        reassess=True,
                        context=ctx,
                    )

                    candidate = ResumeCandidate(
                        attempt=attempt,
                        profile_name=profile_name,
                        latex_source=opt_res.latex_source,
                        plain_text=opt_res.plain_text,
                        evaluation=reassessed_res.evaluation,
                        pdf_result=opt_res.pdf_result,
                        is_grounded=is_grounded,
                    )

                    logger.info(
                        "[IterativeResume] Attempt %d reassessment: match=%.1f%%, sel=%.1f%%, chances=%s, pages=%d",
                        attempt,
                        reassessed_res.matching_score,
                        reassessed_res.selection_probability,
                        reassessed_res.shortlisting_chances,
                        opt_res.page_count,
                    )

                    is_new_best = is_better_candidate(candidate, best_candidate)
                    if is_new_best:
                        best_candidate = candidate
                        best_eval_res = reassessed_res
                        for prev in attempt_history:
                            prev["is_best"] = False

                    attempt_history.append({
                        "attempt": attempt,
                        "label": f"Attempt {attempt}",
                        "matching_score": round(float(reassessed_res.matching_score or 0.0), 1),
                        "selection_probability": round(float(reassessed_res.selection_probability or 0.0), 1),
                        "shortlisting_chances": reassessed_res.shortlisting_chances,
                        "matched_role": reassessed_res.matched_role,
                        "page_count": opt_res.page_count,
                        "is_valid_one_page_pdf": opt_res.is_valid_one_page_pdf,
                        "meets_target": bool(reassessed_res.meets_target),
                        "weak_dimensions": list(reassessed_res.feedback.weak_dimensions[:5]),
                        "missing_mandatory": list(reassessed_res.feedback.missing_mandatory[:5]),
                        "is_best": is_new_best,
                        "error": opt_res.error if not opt_res.is_valid_one_page_pdf else None,
                    })
                    ctx.set_artifact("attempt_history", attempt_history)
                    ctx.emit_event({
                        "type": "stage",
                        "stage": f"attempt_{attempt}_scored",
                        "agent": "resume_evaluation",
                        "message": (
                            f"Attempt {attempt}/{max_attempts} scored {reassessed_res.matching_score:.1f}% JD match, "
                            f"{reassessed_res.selection_probability:.1f}% selection ({reassessed_res.shortlisting_chances})"
                            + (" — new best candidate!" if is_new_best else ".")
                        ),
                        "progress_percent": min(93, attempt_base_pct + 13),
                        "data": {
                            "attempt": attempt,
                            "matching_score": round(float(reassessed_res.matching_score or 0.0), 1),
                            "selection_probability": round(float(reassessed_res.selection_probability or 0.0), 1),
                            "shortlisting_chances": reassessed_res.shortlisting_chances,
                            "is_best": is_new_best,
                            "attempt_history": list(attempt_history),
                        },
                    })

                    # Step 4: Immediately accept & stop at >= 95% match (valid, grounded, 1 page),
                    # or stop when target/achievable ceiling/plateau is reached.
                    best_score_rounded = round(float(best_eval_res.matching_score or 0.0), 1)
                    auto_accept_score = get_auto_accept_match_score()
                    if best_candidate.is_valid_one_page_pdf and best_score_rounded >= auto_accept_score:
                        logger.info(
                            "[IterativeResume] Auto-accept threshold achieved on attempt %d (%.1f%% >= %.0f%%, 1 page, grounded). Stopping immediately.",
                            attempt,
                            best_score_rounded,
                            auto_accept_score,
                        )
                        break

                    if best_eval_res.meets_target and best_candidate.is_valid_one_page_pdf:
                        logger.info(
                            "[IterativeResume] Target achieved on attempt %d (>=%.0f%% & VERY_HIGH, 1 page).",
                            attempt,
                            TARGET_MATCH_SCORE,
                        )
                        break

                    if (
                        best_candidate.is_valid_one_page_pdf
                        and best_eval_res.feedback.is_at_achievable_ceiling
                    ):
                        logger.info(
                            "[IterativeResume] Achievable ceiling reached on attempt %d (headroom=%.1f); remaining gaps are immutable.",
                            attempt,
                            best_eval_res.feedback.fixable_headroom,
                        )
                        break

                    score_gain = float(best_eval_res.matching_score or 0.0) - prior_best_score
                    if (
                        best_candidate.is_valid_one_page_pdf
                        and attempt < max_attempts
                        and attempt >= 2
                        and score_gain < min_gain_to_continue
                    ):
                        logger.info(
                            "[IterativeResume] Plateau detected on attempt %d (gain=%.1f < %.1f); stopping early.",
                            attempt,
                            score_gain,
                            min_gain_to_continue,
                        )
                        break

                    fb = reassessed_res.feedback
                    tailor_audit = ctx.get_artifact("jd_tailoring_audit") or {}
                    audit_hint = ""
                    if tailor_audit:
                        t_bits: List[str] = []
                        if tailor_audit.get("missing_supported_required"):
                            t_bits.append(f"omitted_verified_required={tailor_audit['missing_supported_required'][:6]}")
                        if tailor_audit.get("cross_entity_issues"):
                            t_bits.append(f"cross_entity_fix={tailor_audit['cross_entity_issues'][:3]}")
                        if tailor_audit.get("bottom_gap_in") is not None and tailor_audit["bottom_gap_in"] > 0.65:
                            t_bits.append(f"bottom_whitespace={tailor_audit['bottom_gap_in']:.2f}in_add_more_verified_detail")
                        if t_bits:
                            audit_hint = " " + "; ".join(t_bits) + "."
                    attempt_notes.append(
                        f"Attempt {attempt} scored {reassessed_res.matching_score:.1f}% ({reassessed_res.shortlisting_chances}, pages={opt_res.page_count}). "
                        f"Focus next attempt on: surface_from_profile={fb.skills_to_surface_from_profile[:6]}, "
                        f"weak_dims={fb.weak_dimensions[:4]}, unproven_in_bullets={fb.skills_without_bullet_proof[:5]}, missing_mandatory={fb.missing_mandatory[:5]}.{audit_hint}"
                    )

            # Step 5: Save the best-performing resume and return its scores
            return _finalize_and_save(best_candidate, attempts_run=attempts_run)

        except AllTokensExhaustedException:
            raise
        except Exception as err:
            logger.exception("[IterativeResume] Pipeline error for job %s (%s - %s): %s", job_id, company, role, err)
            return ResumeCreationPayload(
                result=ResumeCreationResult(
                    success=False,
                    profile_name=profile_name,
                    resume_path=None,
                    error=str(err),
                )
            )

    def create_or_optimize_resume(
        self,
        request: ResumeCreationRequest,
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeCreationPayload:
        return self.run_iterative_resume_workflow(request, context=context)

    def run_custom_workflow(
        self,
        steps: Sequence[Tuple[str, str]],
        initial_payload: Any,
        *,
        context: Optional[SharedAgentContext] = None,
        transform_fn: Optional[Callable[[str, Any, SharedAgentContext], Any]] = None,
    ) -> SharedAgentContext:
        """
        Extensible step-based workflow runner allowing future workers/services to compose
        arbitrary sequences of `(agent_name, message_type)` steps over a shared context.
        """
        ctx = context or self.create_context()
        current_payload = initial_payload
        prev_sender = "coordinator"
        for agent_name, msg_type in steps:
            if transform_fn is not None:
                current_payload = transform_fn(agent_name, current_payload, ctx)
            reply = self.send(
                sender=prev_sender,
                recipient=agent_name,
                message_type=msg_type,
                payload=current_payload,
                context=ctx,
            )
            current_payload = reply.payload
            prev_sender = agent_name
        ctx.set_artifact("final_output", current_payload)
        return ctx

    # ------------------------------------------------------------------
    # Legacy-Compatible Pipeline Orchestrations
    # ------------------------------------------------------------------

    def run_job_description_pipeline(
        self,
        job_input: Any,
        job_id: str = "",
        source_job_id: str = "",
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> Dict[str, Any]:
        """
        Replaces the monolithic LangGraph flow with coordinated `JobEligibilityAgent`
        -> `ResumeSelectionAgent` execution, preserving exact return shape.
        """
        ctx = context or self.create_context(job_id=str(job_id or ""))
        assessment = self.evaluate_eligibility(
            job_input,
            job_id=job_id,
            source_job_id=source_job_id,
            context=ctx,
        )

        fit_resume: Optional[str] = None
        secondary_resume: Optional[str] = None
        reasoning = assessment.reasoning

        if assessment.is_eligible:
            raw_text = (
                str(job_input.get("description") or "")
                if isinstance(job_input, dict)
                else str(job_input or "")
            )
            job_role = str(job_input.get("role") or "") if isinstance(job_input, dict) else ""
            sel = self.select_resume(
                assessment.structured_data,
                job_role=job_role,
                raw_text=assessment.cleaned_description or raw_text,
                role_category=assessment.role_category if assessment.role_category in get_valid_resumes() else None,
                is_eligible=True,
                context=ctx,
            )
            fit_resume = sel.fit_resume
            secondary_resume = sel.secondary_resume
            if sel.reasoning or fit_resume:
                reasoning = (
                    f"{reasoning} | Selected Resume: {fit_resume}"
                    + (f" (alt: {secondary_resume})" if secondary_resume else "")
                    + (f" - {sel.reasoning}" if sel.reasoning else "")
                ).strip(" |")

        return {
            "id": assessment.id,
            "source_job_id": assessment.source_job_id,
            "eligible": assessment.eligible,
            "match_tier": assessment.match_tier,
            "role_category": assessment.role_category,
            "role_priority": assessment.role_priority,
            "reasoning": reasoning,
            "cleaned_description": assessment.cleaned_description,
            "structured_data": assessment.structured_data,
            "fit_resume": fit_resume,
            "secondary_resume": secondary_resume,
        }

    def run_job_workflow(
        self,
        job: Dict[str, Any],
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> JobWorkflowResult:
        """
        Execute the full end-to-end job processing workflow across specialized agents,
        preserving all existing eligibility, resume selection, matching, probability,
        resume creation, and DB field semantics.
        """
        job_id = str(job.get("id") or "")
        ctx = context or self.create_context(job_id=job_id)

        # 1. Job Eligibility Agent
        assessment = self.evaluate_eligibility(job, job_id=job_id, context=ctx)
        is_eligible = assessment.is_eligible

        structured_data = dict(assessment.structured_data or {})
        if not structured_data:
            raise ValueError(f"Processing failed: structured_data is empty for job ID {job_id}")

        match_tier = str(assessment.match_tier or ("HIGH" if is_eligible else "NO")).strip().upper()
        if is_eligible and match_tier not in ("HIGH", "STRETCH"):
            match_tier = "HIGH"
        elif not is_eligible:
            match_tier = "NO"

        valid_resumes = get_valid_resumes()
        valid_cats = get_valid_role_categories()
        prios = get_role_category_priority()
        other_prio = prios.get("OTHER", len(valid_resumes) + 1)
        role_category = str(assessment.role_category or ("OTHER" if not is_eligible else "")).strip()
        if role_category not in valid_cats:
            role_category = "OTHER"
        role_priority = int(assessment.role_priority or prios.get(role_category, other_prio))

        structured_data["match_tier"] = match_tier
        structured_data["role_category"] = role_category
        structured_data["role_priority"] = role_priority

        # 2. Resume Selection Agent (when eligible)
        selection: Optional[ResumeSelectionResult] = None
        fit_resume: Optional[str] = None
        secondary_resume: Optional[str] = None
        reasoning = str(assessment.reasoning or "").strip()

        if is_eligible:
            selection = self.select_resume(
                structured_data,
                job_role=str(job.get("role") or ""),
                raw_text=assessment.cleaned_description or str(job.get("description") or ""),
                role_category=role_category if role_category in valid_resumes else None,
                is_eligible=True,
                context=ctx,
            )
            fit_resume = selection.fit_resume
            secondary_resume = selection.secondary_resume
            if selection.reasoning or fit_resume:
                reasoning = (
                    f"{reasoning} | Selected Resume: {fit_resume}"
                    + (f" (alt: {secondary_resume})" if secondary_resume else "")
                    + (f" - {selection.reasoning}" if selection.reasoning else "")
                ).strip(" |")

            if fit_resume not in valid_resumes:
                fb_sel = self.select_fallback_resume(
                    structured_data,
                    job_role=str(job.get("role") or ""),
                    raw_text=str(job.get("description") or ""),
                    role_category=role_category if role_category in valid_resumes else None,
                    context=ctx,
                )
                fit_resume = fb_sel.fit_resume
                if not secondary_resume and fb_sel.secondary_resume and fb_sel.secondary_resume != fit_resume:
                    secondary_resume = fb_sel.secondary_resume

            if secondary_resume in valid_resumes and secondary_resume != fit_resume:
                structured_data["secondary_resume"] = secondary_resume
            else:
                structured_data.pop("secondary_resume", None)
        else:
            fit_resume = None
            structured_data.pop("secondary_resume", None)

        if reasoning:
            structured_data["eligibility_reason"] = reasoning[:1200]

        resume_path: Optional[str] = None
        matched_role: Optional[str] = None
        resume_match_score: Optional[float] = None
        selection_probability: Optional[float] = None
        shortlisting_chances: Optional[str] = None
        resume_creation_payload: Optional[ResumeCreationPayload] = None
        diag_evaluation: Optional[ResumeMatchEvaluation] = None

        is_ignored_resume_link, ignored_link_reason = check_ignored_resume_apply_link(job)

        def _attach_deterministic_diagnostics(target_profile: str, eligible_flag: bool) -> None:
            nonlocal matched_role, resume_match_score, selection_probability, shortlisting_chances, diag_evaluation
            report = self.evaluate_resume_match_and_probability(
                profile_name=target_profile,
                job=job,
                structured_data=structured_data,
                cleaned_text=str(assessment.cleaned_description or ""),
                deterministic_only=True,
                is_eligible=eligible_flag,
                extra_rejection_reasons=[reasoning] if (not eligible_flag and reasoning) else None,
                context=ctx,
            )
            diag_evaluation = report
            diag_res = ResumeCreationResult(
                success=False,
                profile_name=target_profile,
                matched_role=report.matched_role,
                matching_score=report.matching_score,
                selection_probability=float(report.selection_probability or 0.0),
                baseline_match_score=report.matching_score,
                baseline_selection_probability=report.selection_probability,
                shortlisting_chances=report.shortlisting_chances,
                summary=report.summary,
                matched_keywords=report.matched_keywords,
                missing_keywords=report.missing_keywords,
                dimension_scores=report.dimension_scores,
                experience_fit=report.experience_fit,
                partial_matches=report.partial_matches,
                missing_mandatory=report.missing_mandatory,
                critical_blockers=report.critical_blockers,
                applied_caps=report.applied_caps,
                gap_analysis=report.gap_analysis,
                rejection_reasons=report.rejection_reasons,
                resume_improvements=report.resume_improvements,
                score_explanation=report.score_explanation,
                skipped=True,
            )
            structured_data.update(diag_res.to_metadata_dict())
            matched_role = report.matched_role or None
            resume_match_score = round(float(report.matching_score), 2)
            selection_probability = round(float(report.selection_probability or 0.0), 2)
            shortlisting_chances = report.shortlisting_chances or None

        # 3. Resume Creation / Matching & Selection Probability Diagnostics
        if is_ignored_resume_link:
            logger.info(
                "Skipping resume creation module for job %s (%s - %s): %s",
                job_id,
                job.get("company"),
                job.get("role"),
                ignored_link_reason,
            )
        elif is_eligible and fit_resume in valid_resumes:
            enable_resume_creation = _resolve_workflow_flag("ENABLE_RESUME_CREATION", "enable_resume_creation")
            require_direct_link = _resolve_workflow_flag("REQUIRE_DIRECT_APPLY_LINK", "require_direct_apply_link")
            reuse_existing = _resolve_workflow_flag("REUSE_EXISTING_RESUMES", "reuse_existing_resumes")
            ran_pipeline = False
            if enable_resume_creation:
                is_direct_link, link_reason = (
                    check_direct_company_apply_link(job)
                    if require_direct_link
                    else (True, "")
                )
                if not is_direct_link:
                    logger.info(
                        "Skipping resume creation for job %s (%s - %s): %s",
                        job_id,
                        job.get("company"),
                        job.get("role"),
                        link_reason,
                    )
                else:
                    resume_creation_payload = self.create_or_optimize_resume(
                        ResumeCreationRequest(
                            job=job,
                            profile_name=fit_resume,
                            structured_data=structured_data,
                            cleaned_text=str(assessment.cleaned_description or ""),
                            conn=None,
                            persist_path=False,
                            require_direct_link=require_direct_link,
                            reuse_existing=reuse_existing,
                        ),
                        context=ctx,
                    )
                    resume_result: ResumeCreationResult = resume_creation_payload.result
                    if not resume_result.skipped:
                        ran_pipeline = True
                        structured_data.update(resume_result.to_metadata_dict())
                        structured_data["profile_hash"] = load_profile_bundle().profile_hash
                        matched_role = resume_result.matched_role or None
                        resume_match_score = round(float(resume_result.matching_score), 2)
                        selection_probability = round(float(resume_result.selection_probability), 2)
                        shortlisting_chances = resume_result.shortlisting_chances or None
                        if resume_result.success and resume_result.resume_path:
                            resume_path = resume_result.resume_path
                            action_label = (
                                f"Reused existing resume ({resume_result.reuse_mode})"
                                if resume_result.reused_existing
                                else "Generated resume"
                            )
                            logger.info(
                                "%s for job %s: %s (matched_role=%s, score=%.1f%%, sel=%.1f%%, chances=%s, pages=%d, attempts=%d)",
                                action_label,
                                job_id,
                                resume_path,
                                matched_role,
                                resume_result.matching_score,
                                resume_result.selection_probability,
                                resume_result.shortlisting_chances,
                                resume_result.page_count,
                                resume_result.optimization_attempts,
                            )
                        else:
                            logger.warning(
                                "Resume creation did not produce a saved PDF for job %s: %s",
                                job_id,
                                resume_result.error,
                            )
            if not ran_pipeline:
                _attach_deterministic_diagnostics(fit_resume, eligible_flag=True)
        else:
            fb_sel = self.select_fallback_resume(
                structured_data,
                job_role=str(job.get("role") or ""),
                raw_text=str(job.get("description") or ""),
                role_category=role_category if role_category in valid_resumes else None,
                context=ctx,
            )
            chosen_fb = fb_sel.fit_resume or load_profile_bundle().tracks.fallback_track
            process_ineligible = _resolve_workflow_flag("PROCESS_INELIGIBLE_RESUMES", "process_ineligible_resumes")
            ran_inelig = False
            if process_ineligible and _resolve_workflow_flag("ENABLE_RESUME_CREATION", "enable_resume_creation"):
                resume_creation_payload = self.create_or_optimize_resume(
                    ResumeCreationRequest(
                        job=job,
                        profile_name=chosen_fb,
                        structured_data=structured_data,
                        cleaned_text=str(assessment.cleaned_description or ""),
                        conn=None,
                        persist_path=False,
                        require_direct_link=False,
                        reuse_existing=False,
                    ),
                    context=ctx,
                )
                resume_result = resume_creation_payload.result
                if not resume_result.skipped:
                    ran_inelig = True
                    structured_data.update(resume_result.to_metadata_dict())
                    matched_role = resume_result.matched_role or None
                    resume_match_score = round(float(resume_result.matching_score), 2)
                    selection_probability = round(float(resume_result.selection_probability), 2)
                    shortlisting_chances = resume_result.shortlisting_chances or None
                    if resume_result.success and resume_result.resume_path:
                        resume_path = resume_result.resume_path
            if not ran_inelig:
                _attach_deterministic_diagnostics(chosen_fb, eligible_flag=False)

        existing_status = str(job.get("status") or "").strip().lower()
        if existing_status in ("applied", "expired"):
            job_status = existing_status
        else:
            job_status = "open_to_apply" if is_eligible else "not_eligible"

        structured_json = json.dumps(structured_data, ensure_ascii=False)
        update_fields = {
            "description": structured_json,
            "fit_resume": fit_resume,
            "status": job_status,
            "resume_path": resume_path,
            "matched_role": matched_role,
            "resume_match_score": resume_match_score,
            "selection_probability": selection_probability,
            "shortlisting_chances": shortlisting_chances,
        }

        return JobWorkflowResult(
            job_id=job_id,
            is_eligible=is_eligible,
            fit_resume=fit_resume,
            secondary_resume=secondary_resume,
            status=job_status,
            structured_data=structured_data,
            update_fields=update_fields,
            eligibility=assessment,
            selection=selection,
            resume_creation=resume_creation_payload,
            diagnostics_evaluation=diag_evaluation,
            correlation_id=ctx.correlation_id,
        )


_DEFAULT_COORDINATOR_LOCK = threading.Lock()
_DEFAULT_COORDINATOR: Optional[AgentCoordinator] = None


def create_default_coordinator(
    *,
    config: Optional[CoordinatorConfig] = None,
) -> AgentCoordinator:
    """Factory creating a fresh configured `AgentCoordinator` with all default specialized agents."""
    return AgentCoordinator(config=config)


def get_default_coordinator() -> AgentCoordinator:
    """Return the process-wide default `AgentCoordinator` singleton."""
    global _DEFAULT_COORDINATOR
    with _DEFAULT_COORDINATOR_LOCK:
        if _DEFAULT_COORDINATOR is None:
            _DEFAULT_COORDINATOR = AgentCoordinator()
        return _DEFAULT_COORDINATOR
