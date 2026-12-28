from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from agents.base import BaseAgent
from agents.config import CoordinatorConfig, load_coordinator_config
from agents.context import SharedAgentContext
from agents.eligibility_agent import JobEligibilityAgent
from agents.llm_provider_agent import LLMProviderAgent
from agents.matching_agent import ResumeMatchingAgent
from agents.messages import (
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
    ResumeSelectionRequest,
    ResumeSelectionResult,
    SelectionProbabilityRequest,
    SelectionProbabilityResult,
)
from agents.protocols import LLMProviderProtocol
from agents.registry import AgentRegistry
from agents.resume_creation_agent import ResumeCreationAgent
from agents.resume_selection_agent import ResumeSelectionAgent
from agents.selection_probability_agent import SelectionProbabilityAgent
from graphs.constants import ROLE_CATEGORY_PRIORITY, VALID_RESUMES, VALID_ROLE_CATEGORIES
from resume_creation.filters import (
    check_direct_company_apply_link,
    check_ignored_resume_apply_link,
)
from resume_creation.models import ResumeCreationResult, ResumeMatchEvaluation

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
        creation_agent = ResumeCreationAgent(
            config=self.config.get_agent_config("resume_creation"),
            llm_provider=self._llm_bridge,
            match_evaluator=self.evaluate_resume_match_and_probability,
            selection_probability_fn=self._selection_probability_callback,
        )

        for agent in (
            llm_agent,
            eligibility_agent,
            selection_agent,
            matching_agent,
            probability_agent,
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
    ) -> SharedAgentContext:
        return SharedAgentContext(
            job_id=job_id,
            initial_artifacts=initial_artifacts,
            metadata=metadata,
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

        target = self.registry.require(recipient)
        if not target.enabled:
            raise RuntimeError(f"Agent '{recipient}' is disabled by configuration.")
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
    ) -> float:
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
        """Coordinate ResumeMatchingAgent -> SelectionProbabilityAgent and return `ResumeMatchEvaluation`."""
        match_req = MatchEvaluationRequest(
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
        )
        match_reply = self.send(
            "coordinator",
            "resume_matching",
            "matching.evaluate",
            match_req,
            context=context,
        )
        match_result: MatchEvaluationResult = match_reply.payload
        prob_reply = self.send(
            "resume_matching",
            "selection_probability",
            "probability.calculate",
            match_result,
            context=context,
        )
        prob_result: SelectionProbabilityResult = prob_reply.payload
        return prob_result.evaluation

    def create_or_optimize_resume(
        self,
        request: ResumeCreationRequest,
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeCreationPayload:
        reply = self.send("coordinator", "resume_creation", "resume.create", request, context=context)
        return reply.payload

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
                role_category=assessment.role_category if assessment.role_category in VALID_RESUMES else None,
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

        role_category = str(assessment.role_category or ("OTHER" if not is_eligible else "")).strip()
        if role_category not in VALID_ROLE_CATEGORIES:
            role_category = "OTHER"
        role_priority = int(assessment.role_priority or ROLE_CATEGORY_PRIORITY.get(role_category, 4))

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
                role_category=role_category if role_category in VALID_RESUMES else None,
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

            if fit_resume not in VALID_RESUMES:
                fb_sel = self.select_fallback_resume(
                    structured_data,
                    job_role=str(job.get("role") or ""),
                    raw_text=str(job.get("description") or ""),
                    role_category=role_category if role_category in VALID_RESUMES else None,
                    context=ctx,
                )
                fit_resume = fb_sel.fit_resume
                if not secondary_resume and fb_sel.secondary_resume and fb_sel.secondary_resume != fit_resume:
                    secondary_resume = fb_sel.secondary_resume

            if secondary_resume in VALID_RESUMES and secondary_resume != fit_resume:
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
        elif is_eligible and fit_resume in VALID_RESUMES:
            enable_resume_creation = os.getenv("ENABLE_RESUME_CREATION", "true").strip().lower() not in (
                "0", "false", "no", "off"
            )
            require_direct_link = os.getenv("REQUIRE_DIRECT_APPLY_LINK", "false").strip().lower() in (
                "1", "true", "yes", "on"
            )
            reuse_existing = os.getenv("REUSE_EXISTING_RESUMES", "false").strip().lower() in (
                "1", "true", "yes", "on"
            )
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
                role_category=role_category if role_category in VALID_RESUMES else None,
                context=ctx,
            )
            chosen_fb = fb_sel.fit_resume or "MERN"
            process_ineligible = os.getenv("PROCESS_INELIGIBLE_RESUMES", "false").strip().lower() in (
                "1", "true", "yes", "on"
            )
            ran_inelig = False
            if process_ineligible and os.getenv("ENABLE_RESUME_CREATION", "true").strip().lower() not in (
                "0", "false", "no", "off"
            ):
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
