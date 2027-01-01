from __future__ import annotations

from typing import Any, ClassVar, Dict, List, Optional, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import (
    MatchEvaluationResult,
    SelectionProbabilityRequest,
    SelectionProbabilityResult,
)
from agents.selection_probability.calculator import (
    _reconcile_tier_with_score,
    compute_selection_probability_breakdown,
)
from shared.resume_analysis import (
    _build_structured_diagnostics,
    _clean_str_list,
)
from shared.resume_models import ResumeMatchEvaluation


class SelectionProbabilityAgent(BaseAgent[SelectionProbabilityRequest, SelectionProbabilityResult]):
    """
    Specialized agent for candidate selection probability calculation, shortlisting
    tier reconciliation (LOW/MEDIUM/HIGH/VERY_HIGH), and structured gap/risk diagnostics.
    """

    default_name: ClassVar[str] = "selection_probability"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "selection_probability_calculation",
        "shortlisting_tier_reconciliation",
        "diagnostics_synthesis",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "probability.calculate",
    )

    def __init__(self, config: Optional[AgentConfig] = None) -> None:
        super().__init__(config=config)

    def calculate_probability(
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
        """Direct calculation helper compatible with `selection_probability_fn` callbacks."""
        from shared.scoring_config import (
            INCOMPLETE_JD_PROBABILITY_CAP,
            INELIGIBLE_PROBABILITY_CAP,
            MAX_PROBABILITY,
            MIN_PROBABILITY,
        )

        min_p = float(self.config.get("min_probability", MIN_PROBABILITY))
        max_p = float(self.config.get("max_probability", MAX_PROBABILITY))
        inelig_cap = float(self.config.get("ineligible_cap", INELIGIBLE_PROBABILITY_CAP))
        return float(
            compute_selection_probability_breakdown(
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
                min_probability=min_p,
                max_probability=max_p,
                ineligible_cap=inelig_cap,
            )["selection_probability"]
        )

    def reconcile_tier(
        self,
        score: float,
        max_tier: str,
        llm_tier: str,
        *,
        selection_probability: Optional[float] = None,
        has_blockers_or_missing_mand: bool = False,
    ) -> str:
        return _reconcile_tier_with_score(
            score,
            max_tier,
            llm_tier,
            selection_probability=selection_probability,
            has_blockers_or_missing_mand=has_blockers_or_missing_mand,
        )

    def run(
        self,
        request: SelectionProbabilityRequest | MatchEvaluationResult | Dict[str, Any],
        context: Optional[SharedAgentContext] = None,
    ) -> SelectionProbabilityResult:
        if isinstance(request, dict):
            request = SelectionProbabilityRequest(**request)
        if isinstance(request, MatchEvaluationResult):
            mr = request
            req = SelectionProbabilityRequest(
                matching_score=mr.matching_score,
                experience_fit=mr.experience_fit,
                domain_fit=mr.domain_fit,
                education_fit=mr.education_fit,
                missing_mandatory=mr.missing_mandatory,
                critical_blockers=mr.critical_blockers,
                effective_mand_ratio=mr.effective_mand_ratio,
                llm_selection_probability=mr.llm_selection_probability,
                is_eligible=mr.is_eligible,
                job_info=mr.job_info,
                max_tier=mr.max_tier,
                llm_tier=mr.llm_tier,
                is_incomplete_jd=mr.is_incomplete_jd,
                match_result=mr,
            )
        else:
            req = request
            mr = req.match_result

        from shared.scoring_config import (
            INCOMPLETE_JD_PROBABILITY_CAP,
            INELIGIBLE_PROBABILITY_CAP,
            MAX_PROBABILITY,
            MIN_PROBABILITY,
            PROBABILITY_CALIBRATION_STATUS,
            PROBABILITY_ESTIMATE_LABEL,
            PROBABILITY_MODEL_VERSION,
            SCORING_VERSION,
        )

        min_p = float(self.config.get("min_probability", MIN_PROBABILITY))
        max_p = float(self.config.get("max_probability", MAX_PROBABILITY))
        inelig_cap = float(self.config.get("ineligible_cap", INELIGIBLE_PROBABILITY_CAP))

        dim_scores = mr.dimension_scores if (mr is not None and mr.dimension_scores) else None
        pref_applicable = (
            bool((mr.telemetry or {}).get("preferred_applicable", True))
            if mr is not None
            else True
        )
        res_completeness = (
            (mr.telemetry or {}).get("resume_completeness")
            if mr is not None
            else None
        )
        breakdown = compute_selection_probability_breakdown(
            matching_score=req.matching_score,
            exp_fit=req.experience_fit,
            domain_fit=req.domain_fit,
            education_fit=req.education_fit,
            missing_mandatory=req.missing_mandatory,
            critical_blockers=req.critical_blockers,
            effective_mand_ratio=req.effective_mand_ratio,
            llm_selection_prob=req.llm_selection_probability,
            is_eligible=req.is_eligible,
            job_info=req.job_info,
            dimension_scores=dim_scores,
            preferred_applicable=pref_applicable,
            resume_completeness=res_completeness,
            min_probability=min_p,
            max_probability=max_p,
            ineligible_cap=inelig_cap,
        )
        sel_prob = float(breakdown["selection_probability"])
        factors = dict(breakdown["factors"])
        if req.is_incomplete_jd:
            sel_prob = min(sel_prob, float(self.config.get("incomplete_jd_cap", INCOMPLETE_JD_PROBABILITY_CAP)))
            factors["incomplete_jd_capped"] = True
            factors["final_selection_probability"] = sel_prob

        chances = _reconcile_tier_with_score(
            req.matching_score,
            req.max_tier,
            req.llm_tier,
            selection_probability=sel_prob,
            has_blockers_or_missing_mand=bool(req.critical_blockers or req.missing_mandatory),
        )

        gap_analysis_dict: Dict[str, Any] = {}
        gap_bullets: List[str] = []
        rejection_reasons: List[str] = []
        resume_improvements: List[str] = []
        summary = ""
        evaluation: Optional[ResumeMatchEvaluation] = None

        if mr is not None:
            gap_analysis_dict, gap_bullets, rejection_reasons, resume_improvements = _build_structured_diagnostics(
                mr.telemetry,
                mr.matching_score,
                sel_prob,
                mr.missing_mandatory,
                mr.partial_matches,
                mr.critical_blockers,
                mr.applied_caps,
                llm_gaps=mr.llm_gaps or None,
                llm_rejection_reasons=mr.llm_rejection_reasons or None,
                llm_suggestions=mr.llm_improvement_suggestions or None,
                extra_rejection_reasons=mr.extra_rejection_reasons or None,
            )
            if mr.is_incomplete_jd and (mr.used_deterministic_fallback or mr.raw_llm_score is None):
                gap_bullets.insert(0, "[Incomplete JD] Missing clear technical skills, responsibilities, and experience criteria.")
                gap_analysis_dict["summary_items"] = gap_bullets[:10]
                resume_improvements.insert(0, "Obtain complete JD details (mandatory stack, responsibilities, YOE) before tailoring.")

            summary = mr.summary or (
                f"JD Match {round(mr.matching_score, 1)}% | Est. Selection Fit {sel_prob}% (uncalibrated, {chances}). "
                + (rejection_reasons[0] if rejection_reasons else "Reasonable alignment with minor adjustments needed.")
            )

            tel = mr.telemetry or {}
            score_explanation = {
                "jd_match_score": round(float(mr.matching_score), 1),
                "raw_weighted_score": tel.get("raw_weighted_score"),
                "dimension_weights": dict(tel.get("dimension_weights") or {}),
                "dimension_scores": dict(mr.dimension_scores or {}),
                "preferred_applicable": bool(tel.get("preferred_applicable", True)),
                "mandatory_cap_applied": tel.get("mandatory_cap_applied"),
                "applied_caps": list(mr.applied_caps or []),
                "effective_mand_ratio": round(float(mr.effective_mand_ratio), 3) if mr.effective_mand_ratio is not None else None,
                "content_fit_score": factors.get("content_fit_score"),
                "base_from_content_fit": factors.get("base_from_match"),
                "selection_probability": sel_prob,
                "shortlisting_chances": chances,
                "scoring_version": factors.get("scoring_version", SCORING_VERSION),
                "probability_model_version": factors.get("probability_model_version", PROBABILITY_MODEL_VERSION),
                "probability_calibration_status": factors.get("probability_calibration_status", PROBABILITY_CALIBRATION_STATUS),
                "is_calibrated": False,
                "calibrated_probability_available": False,
                "observed_outcome_count": 0,
                "display_probability": None,
                "estimate_type": factors.get("estimate_type", "heuristic_indicator"),
                "estimate_label": factors.get("estimate_label", PROBABILITY_ESTIMATE_LABEL),
                "limitations": list(factors.get("limitations") or []),
                "unknown_jd_fields": list(factors.get("unknown_jd_fields") or []),
                "resume_completeness": factors.get("resume_completeness"),
                "applied_factors": list(factors.get("applied_factors") or []),
                "immutable_multiplier": factors.get("immutable_multiplier", 1.0),
                "llm_subjective_prob": factors.get("llm_subjective_prob"),
            }
            factors["score_explanation"] = score_explanation

            evaluation = ResumeMatchEvaluation(
                matching_score=mr.matching_score,
                selection_probability=sel_prob,
                shortlisting_chances=chances,
                matched_role=mr.matched_role,
                keyword_coverage_ratio=mr.keyword_coverage_ratio,
                matched_keywords=mr.matched_keywords,
                missing_keywords=mr.missing_keywords,
                strengths=mr.strengths,
                gaps=gap_bullets,
                improvement_suggestions=resume_improvements,
                gap_analysis=gap_analysis_dict,
                rejection_reasons=rejection_reasons,
                resume_improvements=resume_improvements,
                summary=summary,
                partial_matches=mr.partial_matches,
                missing_mandatory=mr.missing_mandatory,
                critical_blockers=_clean_str_list(mr.critical_blockers),
                dimension_scores=mr.dimension_scores,
                experience_fit=mr.experience_fit,
                raw_llm_score=mr.raw_llm_score,
                applied_caps=mr.applied_caps,
                llm_missing_mandatory=mr.llm_missing_mandatory,
                score_explanation=score_explanation,
            )

        res = SelectionProbabilityResult(
            selection_probability=sel_prob,
            shortlisting_chances=chances,
            factor_breakdown=factors,
            gap_analysis=gap_analysis_dict,
            gaps=gap_bullets,
            rejection_reasons=rejection_reasons,
            resume_improvements=resume_improvements,
            summary=summary,
            evaluation=evaluation,
        )
        if context is not None:
            context.set_artifact("selection_probability", res)
            if evaluation is not None:
                context.set_artifact("resume_match_evaluation", evaluation)
        return res
