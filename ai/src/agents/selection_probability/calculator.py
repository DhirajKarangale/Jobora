import re
from typing import Any, Dict, List, Optional

from shared.resume_models import SHORTLISTING_RANK, downgrade_tier
from shared.role_classifier import evaluate_location_fit

_downgrade_tier = downgrade_tier


def compute_selection_probability_breakdown(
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
    *,
    min_probability: float = 2.0,
    max_probability: float = 88.0,
    ineligible_cap: float = 30.0,
) -> Dict[str, Any]:
    """Compute realistic recruiter shortlisting probability with per-factor breakdown."""
    # Smooth, realistic base shortlisting curve (100% match -> 86%, 90% -> 74.6%, 70% -> 53.7%, 50% -> 35.3%, 20% -> 12.2%)
    base_from_match = matching_score * (0.55 + 0.31 * (matching_score / 100.0))
    if llm_selection_prob is not None:
        capped_llm = min(max_probability, max(min_probability, llm_selection_prob))
        sel = 0.78 * base_from_match + 0.22 * capped_llm
    else:
        sel = base_from_match

    factors: Dict[str, Any] = {
        "base_from_match": round(base_from_match, 2),
        "llm_blended": llm_selection_prob is not None,
    }

    # 1. Experience gap factor (applied ONCE)
    exp_ratio = exp_fit.get("exp_ratio")
    cand_eff = float(exp_fit.get("candidate_effective_years") or 0.0)
    req_max = exp_fit.get("required_max_years")
    exp_mult = 1.0
    if exp_ratio is not None and exp_ratio < 0.95:
        if exp_ratio < 0.55:
            exp_mult = max(0.28, 0.25 + 0.67 * exp_ratio)
        elif exp_ratio < 0.75:
            exp_mult = 0.62 + 1.00 * (exp_ratio - 0.55)
        else:
            exp_mult = 0.82 + 0.90 * (exp_ratio - 0.75)
        sel *= exp_mult

    if exp_fit.get("overqualified"):
        exp_mult *= 0.90
        sel *= 0.90
    factors["experience_multiplier"] = round(exp_mult, 3)

    # 2. Seniority title factor (e.g., Senior/Lead/Staff title vs ~2.7y candidate)
    role_title = str((job_info or {}).get("role") or "").lower()
    sen_mult = 1.0
    if role_title:
        if re.search(r"\b(?:principal|director|vp|vice\s+president|head\s+of|manager)\b", role_title) and cand_eff < 5.0:
            sen_mult = 0.60
        elif re.search(r"\b(?:staff|architect|tech(?:nical)?\s+lead|team\s+lead|engineering\s+lead)\b", role_title) and cand_eff < 4.5:
            sen_mult = 0.76
        elif re.search(r"\b(?:senior|sr\.?|sde[\s-]*3|sde[\s-]*iii)\b", role_title) and cand_eff < 3.5:
            if req_max is None or req_max > 3.0:
                sen_mult = 0.85
    sel *= sen_mult
    factors["seniority_multiplier"] = round(sen_mult, 3)

    # 3. Missing mandatory skills (applied ONCE)
    mand_penalty = min(24.0, len(missing_mandatory) * 5.0) if missing_mandatory else 0.0
    if mand_penalty:
        sel -= mand_penalty
    mand_ratio_mult = 1.0
    if effective_mand_ratio is not None and effective_mand_ratio < 0.60:
        mand_ratio_mult = 0.55 + 0.75 * effective_mand_ratio
        sel *= mand_ratio_mult
    factors["missing_mandatory_penalty"] = round(mand_penalty, 2)
    factors["mandatory_ratio_multiplier"] = round(mand_ratio_mult, 3)

    # 4. Skills-only vs production WORK EXPERIENCE bullet proof
    work_stack_ratio = exp_fit.get("work_exp_skill_ratio")
    concrete_req_count = exp_fit.get("concrete_req_count", 0)
    work_mult = 1.0
    if work_stack_ratio is not None and concrete_req_count >= 3:
        if work_stack_ratio < 0.30:
            work_mult = 0.82
        elif work_stack_ratio < 0.60:
            work_mult = 0.92 + 0.26 * (work_stack_ratio - 0.30)
    sel *= work_mult
    factors["work_exp_proof_multiplier"] = round(work_mult, 3)

    # 5. Education requirement (applied ONCE)
    edu_mult = 1.0 if education_fit.get("meets_education", True) else 0.58
    sel *= edu_mult
    factors["education_multiplier"] = edu_mult

    # 6. Specialized domain gap
    dom_mult = (
        0.82
        if (domain_fit.get("missing_domains") and domain_fit.get("domain_fit_ratio", 1.0) < 0.40)
        else 1.0
    )
    sel *= dom_mult
    factors["domain_multiplier"] = dom_mult

    # 7. Location & employment-type friction (when job metadata is provided)
    loc_mult = 1.0
    emp_mult = 1.0
    if job_info:
        loc_val = str(job_info.get("location") or "")
        extra_list = job_info.get("extra") if isinstance(job_info.get("extra"), list) else []
        raw_cat = str(
            job_info.get("role_category")
            or (job_info.get("structured_data") or {}).get("role_category")
            or job_info.get("fit_resume")
            or "MERN"
        ).strip()
        loc_category = raw_cat if raw_cat in ("AI", "MERN", "Java") else "MERN"
        if loc_val and loc_val.lower() not in ("not provided", "none", "n/a"):
            loc_eval = evaluate_location_fit(loc_val, category=loc_category, extra=extra_list)
            if loc_eval.get("is_restricted_non_india"):
                # AI policy permits non-India roles as STRETCH with softer friction than MERN/Java.
                loc_mult = 0.85 if loc_category == "AI" else 0.55
                sel *= loc_mult
        emp_text = f"{job_info.get('employment_type') or ''} {' '.join(str(x) for x in extra_list)}".lower()
        if re.search(r"\b(?:intern|internship|trainee)\b", emp_text):
            emp_mult = 0.50
            sel *= emp_mult
        elif re.search(r"\b(?:contract|freelance|freelancer|part[\s-]?time|temporary)\b", emp_text):
            emp_mult = 0.88
            sel *= emp_mult
    factors["location_multiplier"] = loc_mult
    factors["employment_type_multiplier"] = emp_mult

    # 8. Other critical blockers (deduplicate experience/education so they are NEVER double-counted)
    other_blockers = [
        b for b in (critical_blockers or [])
        if not re.search(r"\b(?:experience|yoe|degree|master'?s|phd|doctorate)\b", str(b).lower())
    ]
    blocker_mult = 1.0
    if len(other_blockers) >= 2:
        blocker_mult = 0.55
    elif len(other_blockers) == 1:
        blocker_mult = 0.78
    sel *= blocker_mult
    factors["blocker_multiplier"] = blocker_mult

    if not is_eligible:
        sel = min(sel * 0.55, ineligible_cap)
        factors["ineligible_capped"] = True
    else:
        factors["ineligible_capped"] = False

    # Keep selection probability realistically below match score when match >= 40%.
    if matching_score >= 40.0:
        sel = min(sel, round(matching_score - 3.5, 1))
    else:
        sel = min(sel, round(matching_score, 1))

    final_prob = max(min_probability, min(max_probability, round(sel, 1)))
    factors["final_selection_probability"] = final_prob
    return {
        "selection_probability": final_prob,
        "factors": factors,
    }


def _compute_selection_probability(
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
    """Compute realistic recruiter shortlisting probability (0-88%), cleanly distinct from JD Match %."""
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
        )["selection_probability"]
    )


def _reconcile_tier_with_score(
    score: float,
    max_tier: str,
    llm_tier: str,
    selection_probability: Optional[float] = None,
    has_blockers_or_missing_mand: bool = False,
) -> str:
    sel = selection_probability if selection_probability is not None else score
    if score >= 92.0 and sel >= 75.0 and not has_blockers_or_missing_mand:
        base_tier = "VERY_HIGH"
    elif score >= 78.0 and sel >= 58.0 and not has_blockers_or_missing_mand:
        base_tier = "HIGH"
    elif score >= 78.0 and sel >= 58.0:
        base_tier = "HIGH" if llm_tier in ("HIGH", "VERY_HIGH") else "MEDIUM"
    elif score >= 55.0 and sel >= 35.0:
        base_tier = "MEDIUM"
    else:
        base_tier = "LOW"

    # Respect harsher LLM tier only when genuine blockers/gaps or borderline scores support it.
    if SHORTLISTING_RANK.get(llm_tier, 2) < SHORTLISTING_RANK.get(base_tier, 2):
        if has_blockers_or_missing_mand or score < 72.0 or sel < 50.0:
            base_tier = llm_tier
        elif score < 80.0 and base_tier == "HIGH":
            base_tier = "MEDIUM"
    return _downgrade_tier(base_tier, max_tier)


