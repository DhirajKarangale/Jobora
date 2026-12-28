"""Backward-compatible facade composing `shared.resume_analysis`, `agents.resume_matching`, and `agents.selection_probability`."""

import datetime
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from agents.resume_matching.matcher import (  # noqa: F401
    _apply_experience_caps,
    _compute_weighted_score,
    _downgrade_tier,
    _invoke_json_with_retry,
    _parse_requirement_assessment,
)
from agents.resume_matching.prompts import get_resume_matching_prompt  # noqa: F401
from agents.selection_probability.calculator import (  # noqa: F401
    _compute_selection_probability,
    _reconcile_tier_with_score,
    compute_selection_probability_breakdown,
)
from llm import AllTokensExhaustedException
from shared.resume_analysis import (  # noqa: F401
    DIMENSION_WEIGHTS,
    _ADJACENT_TECH_GROUPS,
    _ALL_KNOWN_TECH_TOKENS,
    _DATE_RANGE_RE,
    _INDUSTRY_DOMAIN_TERMS,
    _MONTH_MAP,
    _PAIR_SPLIT_COMPOUNDS,
    _RESP_PROSE_FLUFF,
    _SEMANTIC_CONCEPT_CLUSTERS,
    _STOPWORDS,
    _STRICT_SYNONYMS,
    _UMBRELLA_EVIDENCE_MAP,
    _adjacent_candidates_for_term,
    _are_paren_items_same_family,
    _build_structured_diagnostics,
    _check_version_requirement,
    _clamp_score,
    _classify_single_clause,
    _classify_skill_expression,
    _clean_str_list,
    _compute_semantic_similarity,
    _contains_token_case_sensitive,
    _derive_default_matched_role,
    _evaluate_domain_fit,
    _evaluate_education_fit,
    _evaluate_experience_fit,
    _extract_headline_from_latex,
    _extract_meaningful_terms,
    _find_adjacent_hits,
    _get_canonical_profile_experience_years,
    _get_verified_profile_corpus,
    _humanize_cap,
    _is_concrete_tech_requirement,
    _is_concrete_tech_requirement_cached,
    _merge_month_intervals,
    _parse_description_dict,
    _parse_month_token,
    _parse_resume_sections,
    _score_single_clause,
    _score_skill_expression,
    _split_top_level_and_clauses,
    _strict_candidates_for_term,
    _strip_known_skill_descriptor,
    _strip_leading_qualifiers,
    _term_present_in,
    compute_deterministic_keyword_overlap,
    estimate_resume_experience_years,
    extract_resume_text_for_matching,
    fetch_job_information,
    get_resume_file_path,
    list_available_resumes,
    load_resume_latex,
)
from shared.resume_models import (  # noqa: F401
    ResumeMatchEvaluation,
    SHORTLISTING_RANK,
    normalize_shortlisting_chances,
)

logger = logging.getLogger(__name__)


def compute_deterministic_match_report(
    profile_name: str,
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
    *,
    extra_rejection_reasons: Optional[List[str]] = None,
    is_eligible: bool = True,
    reference_date: Optional[datetime.date] = None,
) -> ResumeMatchEvaluation:
    """Compute full 5-output diagnostic evaluation deterministically (0 LLM calls)."""
    valid_profile = profile_name if profile_name in list_available_resumes() else "MERN"
    try:
        latex_source = load_resume_latex(valid_profile)
        resume_text = extract_resume_text_for_matching(latex_source)
    except Exception:
        resume_text = ""
    job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)
    telemetry = compute_deterministic_keyword_overlap(resume_text, job_info, reference_date=reference_date)
    return _build_deterministic_evaluation_from_telemetry(
        valid_profile,
        job_info,
        telemetry,
        reason="deterministic_audit" if is_eligible else "eligibility_gate_deterministic",
        extra_rejection_reasons=extra_rejection_reasons,
        is_eligible=is_eligible,
    )


def _build_deterministic_evaluation_from_telemetry(
    profile_name: str,
    job_info: Dict[str, Any],
    telemetry: Dict[str, Any],
    reason: str,
    extra_rejection_reasons: Optional[List[str]] = None,
    is_eligible: bool = True,
) -> ResumeMatchEvaluation:
    default_role = _derive_default_matched_role(profile_name, job_info)
    exp_fit = telemetry["experience_fit"]
    domain_fit = telemetry.get("domain_fit") or {}
    edu_fit = telemetry.get("education_fit") or {}
    applied_caps: List[str] = [reason]

    raw_mand = round(
        (telemetry["required_strict_ratio"] if telemetry["required_strict_ratio"] is not None else telemetry["weighted_keyword_ratio"]) * 100.0,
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
    score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
    if exp_cap is not None:
        score = min(score, exp_cap)

    if not edu_fit.get("meets_education", True):
        score = min(score, 62.0)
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
        score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)

    if eff_mand_ratio is not None and eff_mand_ratio < 0.90:
        mand_cap = round(min(92.0, max(8.0, 10.0 + 86.0 * eff_mand_ratio)), 1)
        if score > mand_cap:
            score = mand_cap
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
        score = min(score, 50.0)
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
        score = min(score, 68.0)

    sel_prob = _compute_selection_probability(
        score,
        exp_fit,
        domain_fit,
        edu_fit,
        missing_mand,
        critical_blockers,
        eff_mand_ratio,
        llm_selection_prob=None,
        is_eligible=is_eligible,
        job_info=job_info,
    )
    if is_incomplete_jd:
        sel_prob = min(sel_prob, 28.0)
    chances = _reconcile_tier_with_score(
        score,
        max_tier,
        max_tier,
        selection_probability=sel_prob,
        has_blockers_or_missing_mand=bool(critical_blockers or missing_mand),
    )
    gap_analysis_dict, gap_bullets, rejection_reasons, resume_improvements = _build_structured_diagnostics(
        telemetry,
        score,
        sel_prob,
        missing_mand,
        partial_list,
        critical_blockers,
        applied_caps,
        extra_rejection_reasons=extra_rejection_reasons,
    )
    if is_incomplete_jd:
        gap_bullets.insert(0, "[Incomplete JD] Missing clear technical skills, responsibilities, and experience criteria.")
        gap_analysis_dict["summary_items"] = gap_bullets[:10]
        resume_improvements.insert(0, "Obtain complete JD details (mandatory stack, responsibilities, YOE) before tailoring.")

    return ResumeMatchEvaluation(
        matching_score=round(score, 1),
        selection_probability=sel_prob,
        shortlisting_chances=chances,
        matched_role=default_role,
        keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
        matched_keywords=telemetry["required_matched"] + telemetry["preferred_matched"],
        missing_keywords=missing_mand,
        strengths=[f"Evidenced skills: {', '.join(telemetry['required_matched_in_experience'][:6])}"] if telemetry["required_matched_in_experience"] else [],
        gaps=gap_bullets,
        improvement_suggestions=resume_improvements,
        gap_analysis=gap_analysis_dict,
        rejection_reasons=rejection_reasons,
        resume_improvements=resume_improvements,
        summary=(
            f"JD Match {round(score, 1)}% | Est. Selection Probability {sel_prob}% ({chances}). "
            + (rejection_reasons[0] if rejection_reasons else "Reasonable alignment with minor adjustments needed.")
        ),
        partial_matches=partial_list,
        missing_mandatory=missing_mand,
        critical_blockers=_clean_str_list(critical_blockers),
        dimension_scores=dim_scores,
        experience_fit=exp_fit,
        raw_llm_score=None,
        applied_caps=applied_caps,
    )


def _compute_fallback_evaluation(
    profile_name: str,
    job_info: Dict[str, Any],
    telemetry: Dict[str, Any],
    reason: str,
) -> ResumeMatchEvaluation:
    return _build_deterministic_evaluation_from_telemetry(
        profile_name,
        job_info,
        telemetry,
        reason="deterministic_fallback",
        is_eligible=True,
    )


def evaluate_resume_match(
    profile_name: str,
    resume_text: str,
    job_info: Dict[str, Any],
    reference_date: Optional[datetime.date] = None,
    *,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
    selection_probability_fn: Optional[Callable[..., float]] = None,
    reconcile_tier_fn: Optional[Callable[..., str]] = None,
) -> ResumeMatchEvaluation:
    telemetry = compute_deterministic_keyword_overlap(resume_text, job_info, reference_date=reference_date)
    default_role = _derive_default_matched_role(profile_name, job_info)
    exp_fit = telemetry["experience_fit"]
    domain_fit = telemetry.get("domain_fit") or {}
    edu_fit = telemetry.get("education_fit") or {}

    try:
        prompt = get_resume_matching_prompt(profile_name, resume_text, job_info, telemetry)
        llm_result = _invoke_json_with_retry(prompt, max_attempts=2, llm_text_fn=llm_text_fn)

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
        pref_applicable_flag = llm_result.get("preferred_applicable", True)
        pref_items = list(job_info.get("preferred_skills") or []) + list(job_info.get("secondary_skills") or [])
        has_concrete_jd_preferred = (telemetry.get("preferred_concrete_total", 0) > 0) or any(
            _is_concrete_tech_requirement(s) for s in (job_info.get("secondary_skills") or [])
        )
        preferred_applicable = has_concrete_jd_preferred if pref_items else bool(pref_applicable_flag)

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

        if has_structured_dims and mand_assess["total"] >= 2 and mand_assess["ratio"] is not None:
            mand_ref = mand_assess["ratio"] * 100.0
            mand_hi = round(min(100.0, mand_ref + 10.0), 1)
            mand_lo = round(max(0.0, mand_ref - 10.0), 1)
            if dim_scores["mandatory_skills"] > mand_hi:
                dim_scores["mandatory_skills"] = mand_hi
                applied_caps.append(f"mand_table_cap({mand_hi})")
            elif dim_scores["mandatory_skills"] < mand_lo and mand_assess["ratio"] >= 0.40:
                dim_scores["mandatory_skills"] = mand_lo
                applied_caps.append(f"mand_table_floor({mand_lo})")

        conc_total = telemetry["required_concrete_total"]
        conc_ratio = telemetry["required_concrete_ratio"]
        if has_structured_dims and conc_total >= 3 and conc_ratio is not None:
            conc_dim_cap = round(min(100.0, conc_ratio * 100.0 + 4.0), 1)
            if dim_scores["mandatory_skills"] > conc_dim_cap:
                dim_scores["mandatory_skills"] = conc_dim_cap
                applied_caps.append(f"concrete_tech_dim_cap({conc_dim_cap})")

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
        if has_structured_dims and preferred_applicable and pref_conc_total >= 2 and pref_conc_ratio is not None:
            pref_ref = pref_conc_ratio * 100.0
            pref_hi = round(min(100.0, pref_ref + 15.0), 1)
            pref_lo = round(max(0.0, pref_ref - 15.0), 1)
            if dim_scores["preferred_qualifications"] > pref_hi:
                dim_scores["preferred_qualifications"] = pref_hi
                applied_caps.append(f"pref_tech_cap({pref_hi})")
            elif dim_scores["preferred_qualifications"] < pref_lo:
                dim_scores["preferred_qualifications"] = pref_lo
                applied_caps.append(f"pref_tech_floor({pref_lo})")

        exp_cap, exp_max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)

        if has_structured_dims:
            score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
        else:
            score = raw_llm_score if raw_llm_score is not None else min(80.0, round(telemetry["weighted_keyword_ratio"] * 100.0, 1))
            applied_caps.append("no_dimension_scores")

        max_tier = exp_max_tier
        if exp_cap is not None:
            score = min(score, exp_cap)

        ratios: List[float] = []
        if mand_assess["total"] >= 2 and mand_assess["ratio"] is not None:
            ratios.append(mand_assess["ratio"])
        if conc_total >= 3 and conc_ratio is not None:
            ratios.append(min(1.0, conc_ratio + 0.10))
        effective_mand_ratio = min(ratios) if ratios else None

        if effective_mand_ratio is not None and effective_mand_ratio < 0.90:
            mand_cap = round(min(97.0, max(8.0, 10.0 + 86.0 * effective_mand_ratio)), 1)
            if score > mand_cap:
                score = mand_cap
            if effective_mand_ratio < 0.35:
                max_tier = _downgrade_tier(max_tier, "LOW")
                applied_caps.append(f"severe_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.62:
                max_tier = _downgrade_tier(max_tier, "LOW" if effective_mand_ratio < 0.42 else "MEDIUM")
                applied_caps.append(f"moderate_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.85:
                max_tier = _downgrade_tier(max_tier, "HIGH")
                applied_caps.append(f"minor_mand_gap({effective_mand_ratio:.0%})")

        critical_blockers = _clean_str_list(llm_result.get("critical_blockers"))
        if is_incomplete_jd := bool(telemetry.get("is_incomplete_jd")):
            score = min(score, 50.0)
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

        llm_missing_mandatory = _clean_str_list(
            list(llm_result.get("missing_mandatory") or []) + mand_assess["missing"]
        )
        missing_mandatory = _clean_str_list(
            llm_missing_mandatory
            + [s for s in telemetry["required_missing"] if _is_concrete_tech_requirement(s)]
        )
        if missing_mandatory:
            max_tier = _downgrade_tier(max_tier, "HIGH")
            mand_ceiling = 93.0 if len(missing_mandatory) == 1 else 88.0
            if score > mand_ceiling:
                score = mand_ceiling
                applied_caps.append("missing_mandatory_no_very_high")

        score = max(0.0, min(100.0, round(score, 1)))
        prob_fn = selection_probability_fn or _compute_selection_probability
        tier_fn = reconcile_tier_fn or _reconcile_tier_with_score
        selection_probability = prob_fn(
            score,
            exp_fit,
            domain_fit,
            edu_fit,
            missing_mandatory,
            critical_blockers,
            effective_mand_ratio,
            llm_selection_prob=llm_sel_prob,
            is_eligible=True,
            job_info=job_info,
        )
        if is_incomplete_jd:
            selection_probability = min(selection_probability, 28.0)
        chances = tier_fn(
            score,
            max_tier,
            llm_tier,
            selection_probability=selection_probability,
            has_blockers_or_missing_mand=bool(critical_blockers or missing_mandatory),
        )

        matched = _clean_str_list(llm_result.get("matched_keywords")) or (
            telemetry["required_matched"] + telemetry["preferred_matched"]
        )
        partial_matches = _clean_str_list(
            list(llm_result.get("partial_matches") or [])
            + mand_assess["partial"]
            + telemetry["required_partial"]
            + [f"{a['required']} (adjacent: {', '.join(a['adjacent_found'])})" for a in telemetry["required_adjacent"]]
        )
        missing = _clean_str_list(
            list(llm_result.get("missing_keywords") or []) + missing_mandatory
        ) or telemetry["required_missing"]
        strengths = _clean_str_list(llm_result.get("strengths"))
        llm_gaps = _clean_str_list(llm_result.get("gaps"))
        llm_rej = _clean_str_list(llm_result.get("rejection_reasons"))
        llm_sugg = _clean_str_list(llm_result.get("improvement_suggestions"))

        gap_analysis_dict, gap_bullets, rejection_reasons, resume_improvements = _build_structured_diagnostics(
            telemetry,
            score,
            selection_probability,
            missing_mandatory,
            partial_matches,
            critical_blockers,
            applied_caps,
            llm_gaps=llm_gaps,
            llm_rejection_reasons=llm_rej,
            llm_suggestions=llm_sugg,
        )
        summary = str(llm_result.get("summary") or "").strip()

        return ResumeMatchEvaluation(
            matching_score=score,
            selection_probability=selection_probability,
            shortlisting_chances=chances,
            matched_role=matched_role,
            keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
            matched_keywords=matched,
            missing_keywords=missing,
            strengths=strengths,
            gaps=gap_bullets,
            improvement_suggestions=resume_improvements,
            gap_analysis=gap_analysis_dict,
            rejection_reasons=rejection_reasons,
            resume_improvements=resume_improvements,
            summary=summary,
            partial_matches=partial_matches,
            missing_mandatory=missing_mandatory,
            critical_blockers=critical_blockers,
            dimension_scores=dim_scores,
            experience_fit=exp_fit,
            raw_llm_score=raw_llm_score,
            applied_caps=applied_caps,
            llm_missing_mandatory=llm_missing_mandatory,
        )
    except AllTokensExhaustedException:
        raise
    except Exception as err:
        logger.warning("Resume matching LLM failed for '%s'; using deterministic fallback: %s", profile_name, err)
        return _compute_fallback_evaluation(profile_name, job_info, telemetry, str(err))


def select_and_match_resume(
    profile_name: str,
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
    *,
    evaluate_fn: Optional[Callable[..., ResumeMatchEvaluation]] = None,
) -> Tuple[str, str, Dict[str, Any], ResumeMatchEvaluation]:
    latex_source = load_resume_latex(profile_name)
    plain_text = extract_resume_text_for_matching(latex_source)
    job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)
    eval_callable = evaluate_fn or evaluate_resume_match
    evaluation = eval_callable(profile_name, plain_text, job_info)
    return latex_source, plain_text, job_info, evaluation
