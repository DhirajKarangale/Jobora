from __future__ import annotations

import logging
import re
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import MatchEvaluationRequest, MatchEvaluationResult
from agents.core.protocols import DefaultLLMInvokerAdapter, LLMProviderProtocol
from agents.resume_matching.matcher import (
    _apply_experience_caps,
    _compute_weighted_score,
    _downgrade_tier,
    _parse_requirement_assessment,
)
from agents.resume_matching.prompts import get_resume_matching_prompt
from llm import AllTokensExhaustedException
from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_analysis import (
    DIMENSION_WEIGHTS,
    _clamp_score,
    _clean_str_list,
    _derive_default_matched_role,
    _is_concrete_tech_requirement,
    _parse_resume_sections,
    _score_skill_expression,
    check_term_against_profile_corpus,
    compute_deterministic_keyword_overlap,
    extract_resume_text_for_matching,
    fetch_job_information,
    list_available_resumes,
    load_resume_latex,
)
from shared.resume_models import normalize_shortlisting_chances
from shared.scoring_config import (
    DIMENSION_WEIGHTS,
    EVIDENCE_CREDIT,
    INCOMPLETE_JD_MATCH_CAP,
    INELIGIBLE_MATCH_CAP,
    MISSING_DEGREE_MATCH_CAP,
    interpolate_mandatory_cap,
)
from utils.parser import extract_json

logger = logging.getLogger(__name__)


class ResumeMatchingAgent(BaseAgent[MatchEvaluationRequest, MatchEvaluationResult]):
    """
    Specialized agent for Resume-JD matching, deterministic keyword/experience/domain/education
    overlap analysis, 7-dimension LLM evaluation, and weighted JD match score calculation.
    """

    default_name: ClassVar[str] = "resume_matching"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "resume_jd_matching",
        "match_score_calculation",
        "gap_telemetry",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "matching.evaluate",
        "matching.deterministic",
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

    def _invoke_json_with_retry(self, prompt: str, max_attempts: int = 2) -> Dict[str, Any]:
        models = self.config.get("models", ELIGIBILITY_MODELS)
        last_err: Optional[Exception] = None
        for attempt in range(1, max_attempts + 1):
            try:
                req_prompt = (
                    prompt
                    if attempt == 1
                    else prompt
                    + "\n\nCRITICAL: Your previous output had invalid JSON syntax. Return strictly valid JSON with properly escaped characters and commas."
                )
                raw = self._llm_provider.generate_text(
                    req_prompt,
                    temperature=0.0,
                    model_names=models,
                )
                parsed = extract_json(raw)
                if isinstance(parsed, dict) and parsed:
                    return parsed
                last_err = ValueError("LLM returned empty JSON object.")
            except AllTokensExhaustedException:
                raise
            except Exception as err:
                last_err = err
                logger.warning("Matching JSON parse attempt %d/%d failed: %s", attempt, max_attempts, err)
        raise last_err or ValueError("Failed to get valid JSON from LLM.")

    def _resolve_inputs(self, request: MatchEvaluationRequest) -> Tuple[str, str, str, Dict[str, Any]]:
        from profile_store import load_profile_bundle
        fb_track = load_profile_bundle().tracks.fallback_track
        available = list_available_resumes()
        valid_profile = request.profile_name if request.profile_name in available else (
            request.profile_name or fb_track
        )
        latex_source = request.latex_source or ""
        resume_text = request.resume_text or ""

        if not resume_text:
            if latex_source:
                resume_text = extract_resume_text_for_matching(latex_source)
            else:
                target_profile = valid_profile if valid_profile in available else fb_track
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

    def _build_deterministic_result(
        self,
        profile_name: str,
        latex_source: str,
        resume_text: str,
        job_info: Dict[str, Any],
        telemetry: Dict[str, Any],
        *,
        reason: str,
        is_eligible: bool,
        extra_rejection_reasons: Optional[List[str]] = None,
        used_fallback: bool = False,
    ) -> MatchEvaluationResult:
        default_role = _derive_default_matched_role(profile_name, job_info)
        exp_fit = telemetry["experience_fit"]
        domain_fit = telemetry.get("domain_fit") or {}
        edu_fit = telemetry.get("education_fit") or {}
        applied_caps: List[str] = [reason]

        raw_mand = round(
            (telemetry["required_strict_ratio"] if telemetry["required_strict_ratio"] is not None else telemetry["weighted_keyword_ratio"])
            * 100.0,
            1,
        )
        raw_exp = round(min(1.0, exp_fit["exp_ratio"]) * 100.0, 1) if exp_fit["exp_ratio"] is not None else 75.0
        raw_resp = round((0.55 * telemetry["responsibility_term_ratio"] + 0.45 * telemetry.get("semantic_similarity", 0.5)) * 100.0, 1)
        raw_proj = round(max(raw_mand * 0.85, raw_resp * 0.90), 1)
        raw_dom = round((domain_fit.get("domain_fit_ratio", 0.75)) * 100.0, 1)
        pref_ratio = telemetry.get("preferred_strict_ratio")
        preferred_applicable = (telemetry.get("preferred_concrete_total", 0) > 0) or any(
            _is_concrete_tech_requirement(s) for s in (job_info.get("secondary_skills") or [])
        )
        raw_pref = round((pref_ratio if pref_ratio is not None else 0.5) * 100.0, 1)
        raw_qual = 90.0 if edu_fit.get("meets_education", True) else 25.0

        dim_scores = {
            "mandatory_skills": raw_mand,
            "experience_years": raw_exp,
            "responsibilities_alignment": raw_resp,
            "projects_practical_depth": raw_proj,
            "domain_knowledge": raw_dom,
            "preferred_qualifications": raw_pref,
            "required_qualifications": raw_qual,
        }

        exp_cap, max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)
        raw_weighted_score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
        score = raw_weighted_score
        if exp_cap is not None:
            score = min(score, exp_cap)

        if not edu_fit.get("meets_education", True):
            score = min(score, MISSING_DEGREE_MATCH_CAP)
            max_tier = _downgrade_tier(max_tier, "MEDIUM")
            applied_caps.append("edu_cap(missing_degree)")

        conc_total = telemetry["required_concrete_total"]
        conc_ratio = telemetry["required_concrete_ratio"]
        eff_mand_ratio = conc_ratio if (conc_total >= 3 and conc_ratio is not None) else telemetry.get("required_strict_ratio")

        if eff_mand_ratio is not None and eff_mand_ratio < 0.35:
            rel_scale = max(0.05, eff_mand_ratio / 0.35)
            dim_scores["experience_years"] = round(dim_scores["experience_years"] * rel_scale, 1)
            dim_scores["domain_knowledge"] = round(dim_scores["domain_knowledge"] * rel_scale, 1)
            dim_scores["preferred_qualifications"] = round(dim_scores["preferred_qualifications"] * rel_scale, 1)
            dim_scores["required_qualifications"] = round(dim_scores["required_qualifications"] * max(0.15, rel_scale), 1)
            raw_weighted_score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
            score = raw_weighted_score

        mandatory_cap_applied: Optional[float] = None
        if eff_mand_ratio is not None and eff_mand_ratio < 1.0:
            mand_cap = interpolate_mandatory_cap(eff_mand_ratio)
            if score > mand_cap:
                score = mand_cap
                mandatory_cap_applied = mand_cap
            if eff_mand_ratio < 0.40:
                max_tier = _downgrade_tier(max_tier, "LOW")
                applied_caps.append(f"severe_mand_shortfall({eff_mand_ratio:.0%})")
            elif eff_mand_ratio < 0.65:
                max_tier = _downgrade_tier(max_tier, "MEDIUM")
                applied_caps.append(f"moderate_mand_shortfall({eff_mand_ratio:.0%})")

        if conc_total >= 3 and conc_ratio is not None and conc_ratio == 0.0:
            score = min(score, 12.0)
            max_tier = _downgrade_tier(max_tier, "LOW")
            applied_caps.append("zero_mandatory_overlap")

        is_incomplete_jd = bool(telemetry.get("is_incomplete_jd"))
        if is_incomplete_jd:
            score = min(score, INCOMPLETE_JD_MATCH_CAP)
            max_tier = _downgrade_tier(max_tier, "LOW")
            applied_caps.append("incomplete_jd")

        missing_mand = list(telemetry["required_missing"])
        partial_list = list(telemetry["required_partial"]) + [
            f"{a['required']} (adjacent: {', '.join(a['adjacent_found'])})"
            for a in telemetry["required_adjacent"]
        ]
        critical_blockers: List[str] = []
        if is_incomplete_jd:
            critical_blockers.append("Incomplete JD: missing core skills, responsibilities, and experience requirements")
        if conc_total >= 3 and conc_ratio == 0.0:
            critical_blockers.append("Zero concrete mandatory technical skill overlap with target JD")
        if exp_fit.get("exp_ratio") is not None and exp_fit["exp_ratio"] < 0.55:
            critical_blockers.append(
                f"Experience shortfall: {exp_fit['candidate_effective_years']}y evidenced vs {exp_fit['required_min_years']}y required"
            )
        if edu_fit.get("missing_requirement"):
            critical_blockers.append(edu_fit["missing_requirement"])
        if conc_total >= 3 and conc_ratio is not None and 0.0 < conc_ratio < 0.40:
            critical_blockers.append(f"Severe mandatory stack gap ({conc_ratio:.0%} concrete coverage)")
        for er in (extra_rejection_reasons or []):
            critical_blockers.append(er)

        if not is_eligible:
            max_tier = "LOW"
            score = min(score, INELIGIBLE_MATCH_CAP)

        telemetry["preferred_applicable"] = preferred_applicable
        telemetry["raw_weighted_score"] = raw_weighted_score
        telemetry["mandatory_cap_applied"] = mandatory_cap_applied
        telemetry["dimension_weights"] = dict(DIMENSION_WEIGHTS)

        return MatchEvaluationResult(
            profile_name=profile_name,
            matching_score=round(score, 1),
            matched_role=default_role,
            keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
            dimension_scores=dim_scores,
            telemetry=telemetry,
            experience_fit=exp_fit,
            domain_fit=domain_fit,
            education_fit=edu_fit,
            matched_keywords=telemetry["required_matched"] + telemetry["preferred_matched"],
            partial_matches=partial_list,
            missing_keywords=missing_mand,
            missing_mandatory=missing_mand,
            critical_blockers=_clean_str_list(critical_blockers),
            applied_caps=applied_caps,
            strengths=(
                [f"Evidenced skills: {', '.join(telemetry['required_matched_in_experience'][:6])}"]
                if telemetry["required_matched_in_experience"]
                else []
            ),
            llm_tier=max_tier,
            max_tier=max_tier,
            effective_mand_ratio=eff_mand_ratio,
            is_incomplete_jd=is_incomplete_jd,
            job_info=job_info,
            latex_source=latex_source,
            resume_text=resume_text,
            is_eligible=is_eligible,
            extra_rejection_reasons=list(extra_rejection_reasons or []),
            used_deterministic_fallback=used_fallback,
        )

    def run(
        self,
        request: MatchEvaluationRequest | Dict[str, Any],
        context: Optional[SharedAgentContext] = None,
    ) -> MatchEvaluationResult:
        if isinstance(request, dict):
            request = MatchEvaluationRequest(**request)
        profile_name, latex_source, resume_text, job_info = self._resolve_inputs(request)
        telemetry = compute_deterministic_keyword_overlap(
            resume_text,
            job_info,
            reference_date=request.reference_date,
        )

        if request.deterministic_only:
            reason = "deterministic_audit" if request.is_eligible else "eligibility_gate_deterministic"
            res = self._build_deterministic_result(
                profile_name,
                latex_source,
                resume_text,
                job_info,
                telemetry,
                reason=reason,
                is_eligible=request.is_eligible,
                extra_rejection_reasons=request.extra_rejection_reasons,
                used_fallback=False,
            )
            if context is not None:
                context.set_artifact("match_evaluation", res)
            return res

        default_role = _derive_default_matched_role(profile_name, job_info)
        exp_fit = telemetry["experience_fit"]
        domain_fit = telemetry.get("domain_fit") or {}
        edu_fit = telemetry.get("education_fit") or {}

        try:
            prompt = get_resume_matching_prompt(profile_name, resume_text, job_info, telemetry)
            max_retries = int(self.config.get("max_json_retries", 2))
            llm_result = self._invoke_json_with_retry(prompt, max_attempts=max_retries)

            raw_llm_score_val = llm_result.get("overall_recruiter_score", llm_result.get("matching_score"))
            raw_llm_score = _clamp_score(raw_llm_score_val, 0.0) if raw_llm_score_val is not None else None
            raw_sel_val = llm_result.get("selection_probability")
            llm_sel_prob = _clamp_score(raw_sel_val, 0.0) if raw_sel_val is not None else None
            llm_tier = normalize_shortlisting_chances(llm_result.get("shortlisting_chances"))
            matched_role = str(llm_result.get("matched_role") or "").strip()[:80] or default_role

            raw_dims = llm_result.get("dimension_scores") if isinstance(llm_result.get("dimension_scores"), dict) else {}
            has_structured_dims = bool(raw_dims) and any(k in raw_dims for k in DIMENSION_WEIGHTS)
            applied_caps: List[str] = []

            mand_assess = _parse_requirement_assessment(llm_result.get("mandatory_requirements"))
            pref_assess = _parse_requirement_assessment(llm_result.get("preferred_requirements"))
            pref_applicable_flag = llm_result.get("preferred_applicable", True)
            pref_items = list(job_info.get("preferred_skills") or []) + list(job_info.get("secondary_skills") or [])
            has_concrete_jd_preferred = (telemetry.get("preferred_concrete_total", 0) > 0) or any(
                _is_concrete_tech_requirement(s) for s in (job_info.get("secondary_skills") or [])
            ) or (pref_assess["total"] > 0)
            preferred_applicable = has_concrete_jd_preferred if pref_items else bool(pref_applicable_flag)

            # Parse resume sections once for hallucination-free reconciliation against actual resume text
            _r_secs = _parse_resume_sections(resume_text)
            _r_full_low = (resume_text or "").lower()
            _r_exp_raw = f"{_r_secs.get('experience', '')}\n{_r_secs.get('projects', '')}\n{_r_secs.get('achievements', '')}"
            _r_exp_low = _r_exp_raw.lower()
            _r_sk_raw = _r_secs.get("skills", "")
            _r_sk_low = _r_sk_raw.lower()

            dim_scores: Dict[str, float] = {}
            if has_structured_dims:
                default_dim_map = {
                    "mandatory_skills": round((telemetry["required_strict_ratio"] or telemetry["weighted_keyword_ratio"]) * 100.0, 1),
                    "experience_years": round(min(1.0, exp_fit["exp_ratio"]) * 100.0, 1) if exp_fit["exp_ratio"] is not None else 70.0,
                    "responsibilities_alignment": round((0.60 * telemetry["responsibility_term_ratio"] + 0.40 * telemetry.get("semantic_similarity", 0.5)) * 100.0, 1),
                    "projects_practical_depth": 50.0,
                    "domain_knowledge": round(domain_fit.get("domain_fit_ratio", 0.5) * 100.0, 1),
                    "preferred_qualifications": 50.0,
                    "required_qualifications": 90.0 if edu_fit.get("meets_education", True) else 25.0,
                }
                for dim_name in DIMENSION_WEIGHTS:
                    dim_scores[dim_name] = _clamp_score(raw_dims.get(dim_name), default_dim_map[dim_name])

            # Evidence-first mandatory reconciliation with section-aware credit:
            # 1) Correct false MISSING items that ARE explicitly evidenced in this resume AND profile.
            # 2) Credit EXACT items listed ONLY in SKILLS at EVIDENCE_CREDIT["EXACT_SKILLS"] (0.80),
            #    matching the rubric instead of inflating every LLM EXACT item to 100%.
            exact_verified_lower = {r.lower() for r in mand_assess["exact"]}
            partial_verified_lower = {r.lower() for r in mand_assess["partial"]}
            profile_backed_lower = {s.lower() for s in (telemetry.get("required_profile_backed_missing") or [])}

            raw_mand_items = llm_result.get("mandatory_requirements")
            ev_text_by_req: Dict[str, str] = {}
            if isinstance(raw_mand_items, list):
                for _it in raw_mand_items:
                    if isinstance(_it, dict):
                        _rk = str(_it.get("req") or "").strip().lower()
                        if _rk:
                            ev_text_by_req[_rk] = str(_it.get("evidence") or "").strip().lower()

            _skills_only_ev_re = re.compile(
                r"^(?:skills?(?:\s+(?:list|section|row))?|core\s+(?:technical\s+)?skills?|technical\s+skills?|listed\s+in\s+skills?)\.?$",
                re.IGNORECASE,
            )

            def _effective_exact_credit(req_label: str) -> float:
                r_st, _, _ = _score_skill_expression(
                    req_label, _r_full_low, _r_exp_low, _r_sk_low,
                    full_raw=resume_text, exp_proj_raw=_r_exp_raw, skills_raw=_r_sk_raw,
                )
                if r_st == "EXACT_EXP":
                    return EVIDENCE_CREDIT["EXACT_EXP"]
                if r_st == "EXACT_SKILLS":
                    return EVIDENCE_CREDIT["EXACT_SKILLS"]
                ev_note = ev_text_by_req.get(req_label.lower(), "")
                if ev_note and _skills_only_ev_re.match(ev_note):
                    return EVIDENCE_CREDIT["EXACT_SKILLS"]
                return EVIDENCE_CREDIT["EXACT_EXP"]

            reconciled_mand_missing: List[str] = []
            reconciled_mand_exact: List[str] = list(mand_assess["exact"])
            for miss_item in mand_assess["missing"]:
                r_status, _, _ = _score_skill_expression(
                    miss_item, _r_full_low, _r_exp_low, _r_sk_low,
                    full_raw=resume_text, exp_proj_raw=_r_exp_raw, skills_raw=_r_sk_raw,
                )
                v_status, _, _ = check_term_against_profile_corpus(miss_item)
                if r_status in ("EXACT_EXP", "EXACT_SKILLS") and v_status in ("EXACT_EXP", "EXACT_SKILLS"):
                    reconciled_mand_exact.append(miss_item)
                    exact_verified_lower.add(miss_item.lower())
                    applied_caps.append(f"rescued_false_missing({miss_item[:28]})")
                else:
                    reconciled_mand_missing.append(miss_item)

            if mand_assess["total"] > 0:
                exact_credit_sum = sum(_effective_exact_credit(item) for item in reconciled_mand_exact)
                reconciled_mand_ratio = (
                    exact_credit_sum + len(mand_assess["partial"]) * 0.45
                ) / mand_assess["total"]
            else:
                reconciled_mand_ratio = None

            if has_structured_dims and mand_assess["total"] >= 2 and reconciled_mand_ratio is not None:
                mand_ref = reconciled_mand_ratio * 100.0
                mand_hi = round(min(100.0, mand_ref + 10.0), 1)
                mand_lo = round(max(0.0, mand_ref - 8.0), 1)
                if dim_scores["mandatory_skills"] > mand_hi:
                    dim_scores["mandatory_skills"] = mand_hi
                    applied_caps.append(f"mand_table_cap({mand_hi})")
                elif dim_scores["mandatory_skills"] < mand_lo and reconciled_mand_ratio >= 0.40:
                    dim_scores["mandatory_skills"] = mand_lo
                    applied_caps.append(f"mand_table_floor({mand_lo})")

            # Anti-hallucination sanity guard ONLY when deterministic check detects a large gap
            # AND the LLM did not produce a structured evidence table (or claimed far above regex).
            conc_total = telemetry["required_concrete_total"]
            conc_ratio = telemetry["required_concrete_ratio"]
            if has_structured_dims and conc_total >= 3 and conc_ratio is not None:
                if mand_assess["total"] < 2:
                    conc_dim_cap = round(min(100.0, conc_ratio * 100.0 + 12.0), 1)
                    if dim_scores["mandatory_skills"] > conc_dim_cap:
                        dim_scores["mandatory_skills"] = conc_dim_cap
                        applied_caps.append(f"concrete_tech_dim_cap({conc_dim_cap})")
                elif reconciled_mand_ratio is not None and (reconciled_mand_ratio - conc_ratio) > 0.40:
                    # Gentle sanity ceiling only for genuinely unverified named tools (not broad phrases).
                    unverified_named_tools = [
                        s for s in telemetry["required_missing"]
                        if s.lower() not in exact_verified_lower
                        and s.lower() not in partial_verified_lower
                        and s.lower() not in profile_backed_lower
                        and _is_concrete_tech_requirement(s)
                        and len(s.split()) <= 3
                    ]
                    if unverified_named_tools:
                        max_fair_ratio = max(conc_ratio, 1.0 - (len(unverified_named_tools) / max(1, conc_total)))
                        sanity_cap = round(min(100.0, max_fair_ratio * 100.0 + 8.0), 1)
                        if dim_scores["mandatory_skills"] > sanity_cap:
                            dim_scores["mandatory_skills"] = sanity_cap
                            applied_caps.append(f"unverified_tool_cap({sanity_cap})")

            if has_structured_dims and not edu_fit.get("meets_education", True):
                if dim_scores["required_qualifications"] > 35.0:
                    dim_scores["required_qualifications"] = 35.0
                    applied_caps.append("edu_cap(missing_degree)")

            if has_structured_dims and domain_fit.get("missing_domains") and domain_fit.get("domain_fit_ratio", 1.0) < 0.40:
                dom_cap = round(min(55.0, domain_fit.get("domain_fit_ratio", 0.0) * 100.0 + 20.0), 1)
                if dim_scores["domain_knowledge"] > dom_cap:
                    dim_scores["domain_knowledge"] = dom_cap
                    applied_caps.append(f"domain_cap({dom_cap})")

            if has_structured_dims and telemetry.get("semantic_clusters_checked", 0) >= 2:
                sem_pct = round(telemetry.get("semantic_similarity", 0.5) * 100.0, 1)
                dim_scores["responsibilities_alignment"] = round(
                    0.93 * dim_scores["responsibilities_alignment"] + 0.07 * sem_pct,
                    1,
                )

            pref_conc_total = telemetry.get("preferred_concrete_total", 0)
            pref_conc_ratio = telemetry.get("preferred_concrete_ratio")
            if has_structured_dims and preferred_applicable:
                if pref_assess["total"] >= 1 and pref_assess["ratio"] is not None:
                    pref_ref = pref_assess["ratio"] * 100.0
                    pref_hi = round(min(100.0, pref_ref + 12.0), 1)
                    pref_lo = round(max(0.0, pref_ref - 12.0), 1)
                    if dim_scores["preferred_qualifications"] > pref_hi:
                        dim_scores["preferred_qualifications"] = pref_hi
                        applied_caps.append(f"pref_table_cap({pref_hi})")
                    elif dim_scores["preferred_qualifications"] < pref_lo:
                        dim_scores["preferred_qualifications"] = pref_lo
                        applied_caps.append(f"pref_table_floor({pref_lo})")
                elif pref_conc_total >= 2 and pref_conc_ratio is not None:
                    pref_ref = pref_conc_ratio * 100.0
                    pref_hi = round(min(100.0, pref_ref + 18.0), 1)
                    pref_lo = round(max(0.0, pref_ref - 15.0), 1)
                    if dim_scores["preferred_qualifications"] > pref_hi:
                        dim_scores["preferred_qualifications"] = pref_hi
                        applied_caps.append(f"pref_tech_cap({pref_hi})")
                    elif dim_scores["preferred_qualifications"] < pref_lo:
                        dim_scores["preferred_qualifications"] = pref_lo
                        applied_caps.append(f"pref_tech_floor({pref_lo})")

            exp_cap, exp_max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)

            raw_weighted_score: Optional[float] = None
            if has_structured_dims:
                raw_weighted_score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
                score = raw_weighted_score
            else:
                score = raw_llm_score if raw_llm_score is not None else min(80.0, round(telemetry["weighted_keyword_ratio"] * 100.0, 1))
                applied_caps.append("no_dimension_scores")

            max_tier = exp_max_tier
            if exp_cap is not None:
                score = min(score, exp_cap)

            if mand_assess["total"] >= 2 and reconciled_mand_ratio is not None:
                effective_mand_ratio = reconciled_mand_ratio
            elif conc_total >= 3 and conc_ratio is not None:
                effective_mand_ratio = conc_ratio
            else:
                effective_mand_ratio = None

            mandatory_cap_applied: Optional[float] = None
            if effective_mand_ratio is not None and effective_mand_ratio < 1.0:
                mand_cap = interpolate_mandatory_cap(effective_mand_ratio)
                if score > mand_cap:
                    score = mand_cap
                    mandatory_cap_applied = mand_cap
                if effective_mand_ratio < 0.35:
                    max_tier = _downgrade_tier(max_tier, "LOW")
                    applied_caps.append(f"severe_mand_shortfall({effective_mand_ratio:.0%})")
                elif effective_mand_ratio < 0.62:
                    max_tier = _downgrade_tier(max_tier, "LOW" if effective_mand_ratio < 0.42 else "MEDIUM")
                    applied_caps.append(f"moderate_mand_shortfall({effective_mand_ratio:.0%})")
                elif effective_mand_ratio < 0.85:
                    max_tier = _downgrade_tier(max_tier, "HIGH")
                    applied_caps.append(f"minor_mand_gap({effective_mand_ratio:.0%})")

            # Unified hard-constraint caps matching deterministic fallback path
            if not edu_fit.get("meets_education", True):
                if score > MISSING_DEGREE_MATCH_CAP:
                    score = MISSING_DEGREE_MATCH_CAP
                max_tier = _downgrade_tier(max_tier, "MEDIUM")
                if "edu_cap(missing_degree)" not in applied_caps:
                    applied_caps.append("edu_cap(missing_degree)")

            if not request.is_eligible:
                if score > INELIGIBLE_MATCH_CAP:
                    score = INELIGIBLE_MATCH_CAP
                max_tier = "LOW"
                applied_caps.append("ineligible_match_cap")

            critical_blockers = _clean_str_list(llm_result.get("critical_blockers"))
            is_incomplete_jd = bool(telemetry.get("is_incomplete_jd"))
            if is_incomplete_jd:
                score = min(score, INCOMPLETE_JD_MATCH_CAP)
                max_tier = _downgrade_tier(max_tier, "LOW")
                applied_caps.append("incomplete_jd")
                if not any("incomplete" in b.lower() or "insufficient" in b.lower() for b in critical_blockers):
                    critical_blockers.append("Incomplete JD: insufficient technical skills or responsibilities specified")
            if conc_total >= 3 and conc_ratio == 0.0:
                score = min(score, 12.0)
                max_tier = _downgrade_tier(max_tier, "LOW")
                applied_caps.append("zero_mandatory_overlap")
                if not any("zero" in b.lower() or "stack" in b.lower() for b in critical_blockers):
                    critical_blockers.append("Zero concrete mandatory technical skill overlap with target JD")
            if edu_fit.get("missing_requirement"):
                if not any("degree" in b.lower() or "master" in b.lower() or "phd" in b.lower() for b in critical_blockers):
                    critical_blockers.append(edu_fit["missing_requirement"])

            non_dup_blockers = [
                b for b in critical_blockers
                if not re.search(r"\b(?:experience|yoe|degree|master'?s|phd|doctorate)\b", str(b).lower())
            ]
            if len(non_dup_blockers) >= 2:
                score = min(score, 66.0)
                max_tier = _downgrade_tier(max_tier, "LOW" if score < 55.0 else "MEDIUM")
                applied_caps.append(f"multiple_blockers({len(non_dup_blockers)})")
            elif len(non_dup_blockers) == 1:
                is_hard_blocker = conc_total >= 3 and conc_ratio is not None and conc_ratio < 0.35
                cap_val = 70.0 if is_hard_blocker else 84.0
                score = min(score, cap_val)
                max_tier = _downgrade_tier(max_tier, "MEDIUM" if is_hard_blocker else "HIGH")
                applied_caps.append("single_blocker")

            # Reconcile missing_mandatory so verified resume skills are NEVER falsely flagged as missing.
            raw_llm_missing_mandatory = _clean_str_list(
                list(llm_result.get("missing_mandatory") or []) + reconciled_mand_missing
            )
            llm_missing_mandatory: List[str] = []
            for miss_item in raw_llm_missing_mandatory:
                r_status, _, _ = _score_skill_expression(
                    miss_item, _r_full_low, _r_exp_low, _r_sk_low,
                    full_raw=resume_text, exp_proj_raw=_r_exp_raw, skills_raw=_r_sk_raw,
                )
                v_status, _, _ = check_term_against_profile_corpus(miss_item)
                if r_status in ("EXACT_EXP", "EXACT_SKILLS") and v_status in ("EXACT_EXP", "EXACT_SKILLS"):
                    continue
                llm_missing_mandatory.append(miss_item)

            # Only append deterministic misses that the LLM did NOT verify as EXACT/PARTIAL
            # AND that are genuinely absent from the candidate's factual profile corpus.
            det_genuine_missing = [
                s for s in telemetry["required_missing"]
                if _is_concrete_tech_requirement(s)
                and s.lower() not in exact_verified_lower
                and s.lower() not in partial_verified_lower
                and s.lower() not in profile_backed_lower
                and (mand_assess["total"] < 2 or len(s.split()) <= 3)
            ]
            missing_mandatory = _clean_str_list(llm_missing_mandatory + det_genuine_missing)
            if missing_mandatory:
                max_tier = _downgrade_tier(max_tier, "HIGH")
                mand_ceiling = 93.0 if len(missing_mandatory) == 1 else 88.0
                if score > mand_ceiling:
                    score = mand_ceiling
                    applied_caps.append("missing_mandatory_no_very_high")

            score = max(0.0, min(100.0, round(score, 1)))
            # Filter LLM matched_keywords against actual resume + profile evidence so unowned OR-alternatives
            # (e.g. "BigQuery" when JD says "BigQuery / PostgreSQL") are never displayed as matched.
            verified_llm_matched: List[str] = []
            for kw in _clean_str_list(llm_result.get("matched_keywords") or []):
                kw_low = kw.lower()
                if kw_low in exact_verified_lower:
                    verified_llm_matched.append(kw)
                    continue
                r_st, _, _ = _score_skill_expression(
                    kw, _r_full_low, _r_exp_low, _r_sk_low,
                    full_raw=resume_text, exp_proj_raw=_r_exp_raw, skills_raw=_r_sk_raw,
                )
                v_st, _, _ = check_term_against_profile_corpus(kw)
                if r_st in ("EXACT_EXP", "EXACT_SKILLS") and v_st in ("EXACT_EXP", "EXACT_SKILLS"):
                    verified_llm_matched.append(kw)
            matched = _clean_str_list(
                verified_llm_matched + reconciled_mand_exact + telemetry["required_matched"] + telemetry["preferred_matched"]
            )
            partial_matches = _clean_str_list(
                list(llm_result.get("partial_matches") or [])
                + mand_assess["partial"]
                + telemetry["required_partial"]
                + [f"{a['required']} (adjacent: {', '.join(a['adjacent_found'])})" for a in telemetry["required_adjacent"]]
            )
            missing_set_clean = {m.lower() for m in matched}
            missing = [
                m for m in (
                    _clean_str_list(list(llm_result.get("missing_keywords") or []) + missing_mandatory)
                    or telemetry["required_missing"]
                )
                if m.lower() not in missing_set_clean
            ]

            telemetry["preferred_applicable"] = preferred_applicable
            telemetry["raw_weighted_score"] = raw_weighted_score
            telemetry["mandatory_cap_applied"] = mandatory_cap_applied
            telemetry["dimension_weights"] = dict(DIMENSION_WEIGHTS)

            res = MatchEvaluationResult(
                profile_name=profile_name,
                matching_score=score,
                matched_role=matched_role,
                keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
                dimension_scores=dim_scores,
                telemetry=telemetry,
                experience_fit=exp_fit,
                domain_fit=domain_fit,
                education_fit=edu_fit,
                matched_keywords=matched,
                partial_matches=partial_matches,
                missing_keywords=missing,
                missing_mandatory=missing_mandatory,
                critical_blockers=critical_blockers,
                applied_caps=applied_caps,
                strengths=_clean_str_list(llm_result.get("strengths")),
                llm_gaps=_clean_str_list(llm_result.get("gaps")),
                llm_rejection_reasons=_clean_str_list(llm_result.get("rejection_reasons")),
                llm_improvement_suggestions=_clean_str_list(llm_result.get("improvement_suggestions")),
                llm_missing_mandatory=llm_missing_mandatory,
                raw_llm_score=raw_llm_score,
                llm_selection_probability=llm_sel_prob,
                llm_tier=llm_tier,
                max_tier=max_tier,
                effective_mand_ratio=effective_mand_ratio,
                is_incomplete_jd=is_incomplete_jd,
                summary=str(llm_result.get("summary") or "").strip(),
                job_info=job_info,
                latex_source=latex_source,
                resume_text=resume_text,
                is_eligible=request.is_eligible,
                extra_rejection_reasons=list(request.extra_rejection_reasons or []),
                used_deterministic_fallback=False,
            )
        except AllTokensExhaustedException:
            raise
        except Exception as err:
            logger.warning("Resume matching LLM failed for '%s'; using deterministic fallback: %s", profile_name, err)
            res = self._build_deterministic_result(
                profile_name,
                latex_source,
                resume_text,
                job_info,
                telemetry,
                reason="deterministic_fallback",
                is_eligible=request.is_eligible,
                extra_rejection_reasons=request.extra_rejection_reasons,
                used_fallback=True,
            )

        if context is not None:
            context.set_artifact("match_evaluation", res)
        return res
