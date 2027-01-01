from __future__ import annotations

import logging
from typing import Any, ClassVar, Dict, Optional, Set, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import (
    AgentMessage,
    ResumeEvaluationFeedback,
    ResumeOptimizationRequest,
    ResumeOptimizationResult,
)
from agents.core.protocols import DefaultLLMInvokerAdapter, LLMProviderProtocol
from agents.resume_optimization.evidence_library import build_outreach_pitch, select_evidence_blocks
from agents.resume_optimization.jd_tailoring import (
    analyze_jd_requirements,
    audit_generated_resume_quality,
    map_jd_to_verified_profile,
)
from agents.resume_optimization.latex_to_pdf import compile_latex_to_pdf, measure_pdf_vertical_fill
from agents.resume_optimization.optimizer import (
    _get_allowed_catalog_urls,
    condense_latex_for_one_page,
    optimize_resume_latex,
    repair_resume_latex_with_llm,
    tighten_resume_latex_with_llm,
)
from agents.resume_optimization.storage import save_generated_resume
from llm import AllTokensExhaustedException
from resume.grounding_verifier import verify_tailored_resume_grounding
from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_analysis import build_jd_evidence_map, extract_resume_text_for_matching
from shared.resume_models import ResumeMatchEvaluation

logger = logging.getLogger(__name__)


class ResumeOptimizationAgent(BaseAgent[ResumeOptimizationRequest, ResumeOptimizationResult]):
    """
    Independent specialized agent responsible for updating/tailoring a resume using
    structured evaluation feedback and the target JD, compiling it to a strict 1-page
    rule-compliant LuaLaTeX PDF, and persisting the final artifact.
    """

    default_name: ClassVar[str] = "resume_optimization"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "resume_creation",
        "resume_optimization",
        "latex_pdf_compilation",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "optimization.optimize",
        "optimization.compile_baseline",
        "optimization.save",
    )

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        llm_provider: Optional[LLMProviderProtocol] = None,
    ) -> None:
        super().__init__(config=config)
        self._llm_provider: LLMProviderProtocol = llm_provider or DefaultLLMInvokerAdapter()

    def set_llm_provider(self, llm_provider: LLMProviderProtocol) -> None:
        self._llm_provider = llm_provider

    def _llm_text_adapter(self, prompt: str, temperature: float) -> str:
        models = self.config.get("models", ELIGIBILITY_MODELS)
        return self._llm_provider.generate_text(
            prompt,
            temperature=temperature,
            model_names=models,
        )

    @staticmethod
    def _feedback_to_evaluation(
        feedback: Optional[ResumeEvaluationFeedback],
        evaluation: Optional[ResumeMatchEvaluation],
    ) -> ResumeMatchEvaluation:
        if isinstance(evaluation, ResumeMatchEvaluation):
            return evaluation
        if feedback is None:
            return ResumeMatchEvaluation(matching_score=0.0, shortlisting_chances="LOW")
        return ResumeMatchEvaluation(
            matching_score=feedback.matching_score,
            shortlisting_chances=feedback.shortlisting_chances,
            matched_role=feedback.matched_role,
            matched_keywords=list(feedback.matched_keywords),
            missing_keywords=list(feedback.missing_keywords),
            gaps=list(feedback.gaps),
            improvement_suggestions=list(feedback.improvement_suggestions),
            summary=feedback.summary,
            partial_matches=list(feedback.partial_matches),
            missing_mandatory=list(feedback.missing_mandatory),
            critical_blockers=list(feedback.critical_blockers),
            dimension_scores=dict(feedback.dimension_scores),
            experience_fit=dict(feedback.experience_fit),
            applied_caps=list(feedback.applied_caps),
            selection_probability=feedback.selection_probability,
            gap_analysis=dict(feedback.gap_analysis),
            rejection_reasons=list(feedback.rejection_reasons),
            resume_improvements=list(feedback.improvement_suggestions),
        )

    def _compile_pdf(
        self,
        latex_source: str,
        *,
        reference_latex: str,
        job_info: Dict[str, Any],
    ):
        allowed_urls = _get_allowed_catalog_urls()
        jd_analysis = analyze_jd_requirements(job_info) if job_info else {}
        job_kw_set: Set[str] = set(jd_analysis.get("all_keywords_lower") or [])
        if not job_kw_set:
            job_kw_set = {
                str(k).strip().lower()
                for field_name in ("required_core_skills", "preferred_skills", "secondary_skills")
                for k in (job_info.get(field_name) or [])
                if str(k).strip()
            }

        def _repair_fn(tex: str, violations: list) -> str:
            return repair_resume_latex_with_llm(
                tex,
                violations,
                reference_latex=reference_latex,
                llm_text_fn=self._llm_text_adapter,
                max_rounds=1,
            )

        def _tighten_fn(tex: str, page_count: int) -> str:
            return tighten_resume_latex_with_llm(
                tex,
                page_count,
                llm_text_fn=self._llm_text_adapter,
            )

        def _condense_fn(tex: str) -> Optional[str]:
            return condense_latex_for_one_page(tex, job_keywords=job_kw_set)

        return compile_latex_to_pdf(
            latex_source,
            llm_tighten_fn=_tighten_fn,
            allow_layout_override=True,
            reference_latex=reference_latex,
            verify_rules=True,
            llm_repair_fn=_repair_fn,
            allowed_urls=allowed_urls,
            deterministic_condense_fn=_condense_fn,
        )

    def compile_baseline(
        self,
        profile_name: str,
        latex_source: str,
        job_info: Dict[str, Any],
        *,
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeOptimizationResult:
        """Compile baseline LaTeX resume to a verified 1-page PDF without scoring it."""
        pdf_res = self._compile_pdf(
            latex_source,
            reference_latex=latex_source,
            job_info=job_info,
        )
        final_latex = pdf_res.latex_source or latex_source
        plain_text = extract_resume_text_for_matching(final_latex)
        is_valid = bool(pdf_res.success and pdf_res.page_count == 1 and pdf_res.pdf_bytes)
        res = ResumeOptimizationResult(
            attempt=0,
            profile_name=profile_name,
            latex_source=final_latex,
            plain_text=plain_text,
            pdf_result=pdf_res,
            is_valid_one_page_pdf=is_valid,
            page_count=pdf_res.page_count,
            success=bool(pdf_res.success),
            error=pdf_res.error,
        )
        if context is not None:
            context.set_artifact("baseline_compiled_resume", res)
        return res

    def save_resume(
        self,
        pdf_bytes: bytes,
        company: str,
        role: str,
        output_dir: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> str:
        """Atomically save the winning 1-page PDF resume."""
        return save_generated_resume(
            pdf_bytes=pdf_bytes,
            company=company,
            role=role,
            output_dir=output_dir,
            job_id=job_id,
        )

    def run(
        self,
        request: ResumeOptimizationRequest | Dict[str, Any],
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeOptimizationResult:
        req = ResumeOptimizationRequest(**request) if isinstance(request, dict) else request
        reference_latex = req.baseline_latex or req.latex_source
        eval_obj = self._feedback_to_evaluation(req.feedback, req.evaluation)
        notes = list(req.attempt_notes)
        if not notes and req.feedback and req.feedback.attempt_notes:
            notes = list(req.feedback.attempt_notes)

        try:
            opt_latex = optimize_resume_latex(
                profile_name=req.profile_name,
                latex_source=req.latex_source,
                job_info=req.job_info,
                evaluation=eval_obj,
                attempt=req.attempt,
                candidate_profile_truth=req.candidate_profile_truth,
                attempt_notes=notes,
                llm_text_fn=self._llm_text_adapter,
            )
        except AllTokensExhaustedException:
            raise
        except Exception as opt_err:
            logger.warning(
                "[ResumeOptimizationAgent] Attempt %d failed for '%s - %s': %s",
                req.attempt,
                req.job_info.get("company"),
                req.job_info.get("role"),
                opt_err,
            )
            res = ResumeOptimizationResult(
                attempt=req.attempt,
                profile_name=req.profile_name,
                latex_source=req.latex_source,
                plain_text="",
                pdf_result=None,
                is_valid_one_page_pdf=False,
                page_count=0,
                success=False,
                error=str(opt_err),
            )
            if context is not None:
                context.set_artifact("last_resume_optimization", res)
            return res

        if not req.compile_pdf:
            plain_text = extract_resume_text_for_matching(opt_latex)
            res = ResumeOptimizationResult(
                attempt=req.attempt,
                profile_name=req.profile_name,
                latex_source=opt_latex,
                plain_text=plain_text,
                pdf_result=None,
                is_valid_one_page_pdf=False,
                page_count=0,
                success=True,
            )
            if context is not None:
                context.set_artifact("last_resume_optimization", res)
            return res

        pdf_res = self._compile_pdf(
            opt_latex,
            reference_latex=reference_latex,
            job_info=req.job_info,
        )
        final_latex = pdf_res.latex_source or opt_latex
        plain_text = extract_resume_text_for_matching(final_latex)
        is_valid = bool(pdf_res.success and pdf_res.page_count == 1 and pdf_res.pdf_bytes)

        def _grounding_llm_fn(prompt: str, schema):
            from llm.manager import get_default_manager

            return get_default_manager().generate_structured(
                prompt,
                schema,
                temperature=0.0,
                tier="fast",
                metadata={"stage": "grounding_verify"},
            )

        ev_map = build_jd_evidence_map(req.job_info) if req.job_info else {}
        forbidden_gaps = list(ev_map.get("genuine_gaps_do_not_fabricate") or [])
        grounding = verify_tailored_resume_grounding(
            latex_source=final_latex,
            baseline_latex=reference_latex,
            plain_text=plain_text,
            forbidden_terms=forbidden_gaps,
            llm_json_fn=_grounding_llm_fn,
        )
        error_msg = pdf_res.error
        if grounding.hard_issues:
            is_valid = False
            error_msg = f"Grounding verification failed: {'; '.join(grounding.hard_issues[:3])}"
        elif grounding.warnings:
            logger.info(
                "[ResumeOptimizationAgent] Grounding notes (attempt %d): %s",
                req.attempt,
                "; ".join(grounding.warnings[:3]),
            )

        res = ResumeOptimizationResult(
            attempt=req.attempt,
            profile_name=req.profile_name,
            latex_source=final_latex,
            plain_text=plain_text,
            pdf_result=pdf_res,
            is_valid_one_page_pdf=is_valid,
            page_count=pdf_res.page_count,
            success=bool(pdf_res.success) and not grounding.hard_issues,
            error=error_msg,
        )
        if context is not None:
            if req.job_info:
                import tempfile as _tf
                ev_sel = select_evidence_blocks(req.job_info)
                jda = analyze_jd_requirements(req.job_info)
                mapped = map_jd_to_verified_profile(jda, req.job_info)
                fill_pct, bot_gap_in = None, None
                if pdf_res and pdf_res.pdf_bytes:
                    try:
                        with _tf.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                            tf.write(pdf_res.pdf_bytes)
                            tmp_pdf_path = tf.name
                        import os as _os
                        try:
                            fill_pct, bot_gap_in = measure_pdf_vertical_fill(tmp_pdf_path)
                        finally:
                            _os.unlink(tmp_pdf_path)
                    except Exception:
                        pass
                baseline_plain = extract_resume_text_for_matching(reference_latex) if reference_latex else ""
                tailoring_audit = audit_generated_resume_quality(
                    latex_source=final_latex,
                    plain_text=plain_text,
                    jd_analysis=jda,
                    mapped=mapped,
                    baseline_plain_text=baseline_plain,
                    page_fill_pct=fill_pct,
                    bottom_gap_in=bot_gap_in,
                )
                if tailoring_audit.get("warnings"):
                    logger.info(
                        "[ResumeOptimizationAgent] Tailoring quality notes (attempt %d): %s",
                        req.attempt,
                        "; ".join(tailoring_audit["warnings"][:4]),
                    )
                context.set_artifact("jd_tailoring_audit", tailoring_audit)
                context.set_artifact("pdf_fill_pct", fill_pct)
                context.set_artifact("bottom_gap_in", bot_gap_in)
                context.set_artifact("template_style", ev_sel.get("template_style", "focused_curated_v2"))
                context.set_artifact("proof_links", list(ev_sel.get("top_proof_links") or []))
                context.set_artifact(
                    "outreach_pitch",
                    build_outreach_pitch(req.job_info, evidence_selection=ev_sel),
                )
            context.set_artifact("last_resume_optimization", res)
        return res

    def handle_message(
        self,
        message: AgentMessage,
        context: Optional[SharedAgentContext] = None,
    ) -> AgentMessage:
        if message.message_type == "optimization.compile_baseline":
            p = message.payload if isinstance(message.payload, dict) else {}
            res = self.compile_baseline(
                profile_name=str(p.get("profile_name") or ""),
                latex_source=str(p.get("latex_source") or ""),
                job_info=dict(p.get("job_info") or {}),
                context=context,
            )
            reply = message.reply(sender=self.name, payload=res)
            if context is not None:
                context.record_message(reply)
            return reply
        if message.message_type == "optimization.save":
            p = message.payload if isinstance(message.payload, dict) else {}
            saved_path = self.save_resume(
                pdf_bytes=p["pdf_bytes"],
                company=str(p.get("company") or "company"),
                role=str(p.get("role") or "role"),
                output_dir=p.get("output_dir"),
                job_id=p.get("job_id"),
            )
            reply = message.reply(sender=self.name, payload=saved_path)
            if context is not None:
                context.record_message(reply)
            return reply
        return super().handle_message(message, context=context)
