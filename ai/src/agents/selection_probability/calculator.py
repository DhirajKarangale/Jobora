import re
from typing import Any, Dict, List, Optional

from shared.resume_models import SHORTLISTING_RANK, downgrade_tier
from shared.role_classifier import evaluate_location_fit
from shared.scoring_config import (
    DIMENSION_WEIGHTS,
    INELIGIBLE_PROBABILITY_CAP,
    MAX_PROBABILITY,
    MIN_PROBABILITY,
    NO_EXPERIENCE_OR_PROJECTS_PROBABILITY_CAP,
    PROBABILITY_CALIBRATION_STATUS,
    PROBABILITY_ESTIMATE_LABEL,
    PROBABILITY_LIMITATIONS,
    PROBABILITY_MODEL_VERSION,
    SCORING_VERSION,
    STUB_RESUME_PROBABILITY_CAP,
    ZERO_OVERLAP_PROBABILITY_CAP,
    compute_content_fit_score,
)

_downgrade_tier = downgrade_tier


def _base_shortlisting_curve(score: float) -> float:
    """Smooth cold-apply base shortlisting prior curve (100 -> 86.0, 95 -> 80.2, 90 -> 74.6, 70 -> 53.7)."""
    s = max(0.0, min(100.0, float(score)))
    return s * (0.55 + 0.31 * (s / 100.0))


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
    dimension_scores: Optional[Dict[str, float]] = None,
    preferred_applicable: bool = True,
    resume_completeness: Optional[Dict[str, Any]] = None,
    min_probability: float = MIN_PROBABILITY,
    max_probability: float = MAX_PROBABILITY,
    ineligible_cap: float = INELIGIBLE_PROBABILITY_CAP,
) -> Dict[str, Any]:
    """Compute deterministic, non-duplicated recruiter shortlisting estimate with full explanation.

    Design invariants:
    - Orthogonal decomposition: when `dimension_scores` are provided, `content_fit_score`
      excludes `experience_years`, `domain_knowledge`, and `required_qualifications` so
      those constraints are applied ONCE as explicit friction multipliers (zero double-counting).
    - 100% deterministic: `llm_selection_prob` is logged solely as `llm_subjective_prob`
      and is NOT blended into the score.
    - Every factor records `category` ("fixable" vs "immutable") and `impact_pts`.
    """
    has_dim_scores = bool(dimension_scores)
    if has_dim_scores:
        base_input_score = compute_content_fit_score(
            dimension_scores or {},
            preferred_applicable=preferred_applicable,
        )
    else:
        base_input_score = max(0.0, min(100.0, float(matching_score or 0.0)))

    base_from_match = _base_shortlisting_curve(base_input_score)
    sel = base_from_match
    applied_factors: List[Dict[str, Any]] = []

    def _record_mult(name: str, mult: float, before: float, category: str, reason: str) -> None:
        if abs(mult - 1.0) >= 0.005:
            applied_factors.append({
                "factor": name,
                "multiplier": round(mult, 3),
                "impact_pts": round(sel - before, 1),
                "category": category,
                "reason": reason,
            })

    factors: Dict[str, Any] = {
        "scoring_version": SCORING_VERSION,
        "probability_model_version": PROBABILITY_MODEL_VERSION,
        "probability_calibration_status": PROBABILITY_CALIBRATION_STATUS,
        "is_calibrated": False,
        "calibrated_probability_available": False,
        "observed_outcome_count": 0,
        "display_probability": None,
        "estimate_type": "heuristic_indicator",
        "estimate_label": PROBABILITY_ESTIMATE_LABEL,
        "limitations": list(PROBABILITY_LIMITATIONS),
        "base_input_score": round(base_input_score, 1),
        "content_fit_score": round(base_input_score, 1) if has_dim_scores else None,
        "base_from_match": round(base_from_match, 2),
        "llm_blended": False,
        "llm_subjective_prob": (
            round(max(min_probability, min(max_probability, float(llm_selection_prob))), 1)
            if llm_selection_prob is not None
            else None
        ),
    }

    unknown_jd_fields: List[str] = []
    if exp_fit.get("required_min_years") is None:
        unknown_jd_fields.append("experience_years")
    loc_check_val = str((job_info or {}).get("location") or "").strip().lower()
    if job_info and loc_check_val in ("", "not provided", "none", "n/a"):
        unknown_jd_fields.append("location")
    edu_check_val = str((job_info or {}).get("education") or "").strip().lower()
    if job_info and edu_check_val in ("", "not provided", "none", "n/a"):
        unknown_jd_fields.append("education")
    factors["unknown_jd_fields"] = unknown_jd_fields

    # 1. Experience gap factor (applied ONCE)
    exp_ratio = exp_fit.get("exp_ratio")
    cand_eff = float(exp_fit.get("candidate_effective_years") or 0.0)
    req_min = exp_fit.get("required_min_years")
    exp_mult = 1.0
    before = sel
    if exp_ratio is not None and exp_ratio < 0.95:
        if exp_ratio < 0.55:
            exp_mult = max(0.32, 0.28 + 0.65 * exp_ratio)
        elif exp_ratio < 0.75:
            exp_mult = 0.64 + 0.95 * (exp_ratio - 0.55)
        else:
            exp_mult = 0.83 + 0.85 * (exp_ratio - 0.75)
        sel *= exp_mult
        _record_mult(
            "experience_gap",
            exp_mult,
            before,
            "immutable",
            f"{cand_eff:g}y effective vs {req_min:g}y required (ratio {exp_ratio:.2f})"
            if req_min is not None
            else f"Experience ratio {exp_ratio:.2f}",
        )

    if exp_fit.get("overqualified"):
        before_oq = sel
        exp_mult *= 0.92
        sel *= 0.92
        _record_mult("overqualified", 0.92, before_oq, "immutable", "Candidate exceeds stated max experience range")
    factors["experience_multiplier"] = round(exp_mult, 3)

    # 2. Seniority title factor (smoothly scaled by how far below title floor candidate is)
    role_title = str((job_info or {}).get("role") or "").lower()
    sen_mult = 1.0
    sen_reason = ""
    if role_title:
        if re.search(r"\b(?:principal|director|vp|vice\s+president|head\s+of|manager)\b", role_title) and cand_eff < 5.0:
            sen_mult = 0.38 if cand_eff < 1.5 else (0.50 if cand_eff < 3.0 else 0.60)
            sen_reason = f"Principal/leadership title vs {cand_eff:g}y effective experience"
        elif re.search(r"\b(?:staff|architect|tech(?:nical)?\s+lead|team\s+lead|engineering\s+lead)\b", role_title) and cand_eff < 4.5:
            sen_mult = 0.50 if cand_eff < 1.5 else (0.64 if cand_eff < 2.5 else 0.76)
            sen_reason = f"Staff/Lead/Architect title vs {cand_eff:g}y effective experience"
        elif re.search(r"\b(?:senior|sr\.?|sde[\s-]*3|sde[\s-]*iii)\b", role_title):
            # Only apply Senior-title friction when candidate is below stated min YOE (or min YOE is unspecified and cand < 3.5y).
            below_req_min = (req_min is not None and cand_eff < float(req_min)) or (req_min is None and cand_eff < 3.5)
            if below_req_min:
                sen_mult = 0.65 if cand_eff < 1.5 else 0.88
                sen_reason = f"Senior title vs {cand_eff:g}y effective experience"
    if sen_mult < 1.0:
        before = sel
        sel *= sen_mult
        _record_mult("seniority_title", sen_mult, before, "immutable", sen_reason)
    factors["seniority_multiplier"] = round(sen_mult, 3)

    # 3. Missing mandatory skills (gentle non-duplicated adjustment only)
    mand_penalty = 0.0
    mand_ratio_mult = 1.0
    if not has_dim_scores:
        mand_penalty = min(18.0, len(missing_mandatory) * 3.5) if missing_mandatory else 0.0
        if mand_penalty:
            before = sel
            sel -= mand_penalty
            applied_factors.append({
                "factor": "missing_mandatory_skills",
                "multiplier": 1.0,
                "impact_pts": round(sel - before, 1),
                "category": "immutable",
                "reason": f"{len(missing_mandatory)} missing mandatory skill(s)",
            })
        if effective_mand_ratio is not None and effective_mand_ratio < 0.55:
            before = sel
            mand_ratio_mult = 0.62 + 0.69 * effective_mand_ratio
            sel *= mand_ratio_mult
            _record_mult("mandatory_ratio", mand_ratio_mult, before, "immutable", f"Mandatory ratio {effective_mand_ratio:.0%}")
    elif effective_mand_ratio is not None and effective_mand_ratio < 0.50:
        before = sel
        mand_ratio_mult = 0.78 + 0.44 * effective_mand_ratio
        sel *= mand_ratio_mult
        _record_mult("mandatory_floor", mand_ratio_mult, before, "immutable", f"Low mandatory coverage ({effective_mand_ratio:.0%})")
    factors["missing_mandatory_penalty"] = round(mand_penalty, 2)
    factors["mandatory_ratio_multiplier"] = round(mand_ratio_mult, 3)

    # 4. Skills-list-only vs bullet-evidenced proof (counts PROJECTS at 0.75x!)
    proven_ratio = exp_fit.get("proven_skill_ratio")
    if proven_ratio is None:
        proven_ratio = exp_fit.get("work_exp_skill_ratio")
    concrete_req_count = exp_fit.get("concrete_req_count", 0)
    work_mult = 1.0
    if proven_ratio is not None and concrete_req_count >= 2:
        pr = max(0.0, min(1.0, float(proven_ratio)))
        if pr < 0.15:
            work_mult = 0.55
        elif pr < 0.35:
            work_mult = 0.55 + 1.40 * (pr - 0.15)
        elif pr < 0.65:
            work_mult = 0.83 + 0.57 * (pr - 0.35)
    if work_mult < 1.0:
        before = sel
        sel *= work_mult
        _record_mult(
            "bullet_evidence_depth",
            work_mult,
            before,
            "fixable",
            f"Only {float(proven_ratio):.0%} of concrete skills backed by Work Exp/Projects bullets",
        )
    factors["work_exp_proof_multiplier"] = round(work_mult, 3)
    factors["proven_skill_ratio"] = round(float(proven_ratio), 3) if proven_ratio is not None else None

    # 4b. Resume completeness friction (prevents short/stub/keyword-only resumes from high estimates)
    comp_mult = 1.0
    if resume_completeness:
        comp_score = float(resume_completeness.get("completeness_score") or 0.0)
        if resume_completeness.get("is_stub_resume"):
            comp_mult = 0.25
            before = sel
            sel = min(sel * comp_mult, STUB_RESUME_PROBABILITY_CAP)
            _record_mult("incomplete_resume", comp_mult, before, "fixable", "Stub/empty resume lacks verifiable evidence")
        elif resume_completeness.get("has_no_exp_or_proj"):
            comp_mult = 0.45
            before = sel
            sel = min(sel * comp_mult, NO_EXPERIENCE_OR_PROJECTS_PROBABILITY_CAP)
            _record_mult("missing_exp_and_projects", comp_mult, before, "fixable", "Resume has no Work Experience or Projects sections")
        elif resume_completeness.get("is_short_or_incomplete"):
            comp_mult = max(0.45, round(0.40 + 0.60 * comp_score, 3))
            before = sel
            sel *= comp_mult
            _record_mult("thin_resume", comp_mult, before, "fixable", f"Short/incomplete resume (completeness {comp_score:.2f})")
    factors["completeness_multiplier"] = round(comp_mult, 3)
    factors["resume_completeness"] = dict(resume_completeness) if resume_completeness else None

    # 5. Education requirement (applied ONCE)
    edu_mult = 1.0
    if not education_fit.get("meets_education", True):
        edu_mult = 0.40 if education_fit.get("requires_phd") else 0.62
        before = sel
        sel *= edu_mult
        _record_mult(
            "education_requirement",
            edu_mult,
            before,
            "immutable",
            str(education_fit.get("missing_requirement") or "Mandatory degree requirement not met"),
        )
    factors["education_multiplier"] = edu_mult

    # 6. Specialized domain gap (applied ONCE)
    dom_mult = 1.0
    if domain_fit.get("missing_domains"):
        df_ratio = float(domain_fit.get("domain_fit_ratio", 1.0))
        if df_ratio < 0.40:
            dom_mult = 0.88
            before = sel
            sel *= dom_mult
            _record_mult(
                "domain_gap",
                dom_mult,
                before,
                "immutable",
                f"Missing specialized domain(s): {', '.join(domain_fit['missing_domains'][:3])}",
            )
        elif df_ratio < 0.70:
            dom_mult = 0.94
            before = sel
            sel *= dom_mult
            _record_mult(
                "partial_domain_gap",
                dom_mult,
                before,
                "immutable",
                f"Partial domain overlap; missing: {', '.join(domain_fit['missing_domains'][:3])}",
            )
    factors["domain_multiplier"] = dom_mult

    # 7. Location & employment-type friction (dynamic from profile/tracks.json & job_rules.employment_type_catalog)
    loc_mult = 1.0
    emp_mult = 1.0
    if job_info:
        from profile_store import load_profile_bundle as _load_pb_calc
        from profile_store.computed import get_employment_type_policy as _get_emp_pol_calc

        _pb_calc = _load_pb_calc()
        _fb_track = _pb_calc.tracks.fallback_track
        loc_val = str(job_info.get("location") or "")
        extra_list = job_info.get("extra") if isinstance(job_info.get("extra"), list) else []
        raw_cat = str(
            job_info.get("role_category")
            or (job_info.get("structured_data") or {}).get("role_category")
            or job_info.get("fit_resume")
            or _fb_track
        ).strip()
        loc_category = raw_cat if raw_cat in _pb_calc.tracks.tracks else _fb_track
        _track_spec = _pb_calc.tracks.tracks.get(loc_category)
        if loc_val and loc_val.lower() not in ("not provided", "none", "n/a"):
            loc_eval = evaluate_location_fit(loc_val, category=loc_category, extra=extra_list)
            if loc_eval.get("is_restricted_non_india"):
                _flex_loc = bool(_track_spec.location_policy.allow_non_india_location) if _track_spec else False
                loc_mult = 0.85 if _flex_loc else 0.55
                before = sel
                sel *= loc_mult
                _record_mult(
                    "location_restriction",
                    loc_mult,
                    before,
                    "immutable",
                    f"Non-home / restricted location '{loc_val}' ({loc_category} policy)",
                )
        emp_text = f"{job_info.get('employment_type') or ''} {' '.join(str(x) for x in extra_list)}".lower()
        emp_pol = _get_emp_pol_calc(_pb_calc, loc_category)
        best_emp_mult = 1.0
        best_emp_reason = ""
        for canon_name, info_d in {**emp_pol["disallowed_types"], **emp_pol["contract_relaxed_types"]}.items():
            aliases = sorted(info_d["aliases"], key=len, reverse=True)
            if not aliases:
                continue
            pat = r"\b(?:" + "|".join(re.escape(a).replace(r"\ ", r"[\s-]?").replace(r"\-", r"[\s-]?") for a in aliases) + r")\b"
            if re.search(pat, emp_text):
                cand_mult = float(info_d.get("selection_prob_multiplier", 0.9))
                if cand_mult < best_emp_mult:
                    best_emp_mult = cand_mult
                    best_emp_reason = f"'{canon_name}' role vs target [{', '.join(emp_pol['allowed_types'])}]"
        if best_emp_mult < 1.0:
            emp_mult = best_emp_mult
            before = sel
            sel *= emp_mult
            _record_mult("employment_type", emp_mult, before, "immutable", best_emp_reason)
    factors["location_multiplier"] = loc_mult
    factors["employment_type_multiplier"] = emp_mult

    # 8. Other critical blockers (deduplicate exp/edu/domain so they are NEVER double-counted)
    other_blockers = [
        b for b in (critical_blockers or [])
        if not re.search(r"\b(?:experience|yoe|degree|master'?s|phd|doctorate|domain)\b", str(b).lower())
    ]
    blocker_mult = 1.0
    if len(other_blockers) >= 2:
        blocker_mult = 0.58
    elif len(other_blockers) == 1:
        blocker_mult = 0.80
    if blocker_mult < 1.0:
        before = sel
        sel *= blocker_mult
        _record_mult("other_blockers", blocker_mult, before, "immutable", f"{len(other_blockers)} unresolved hiring blocker(s)")
    factors["blocker_multiplier"] = blocker_mult

    if not is_eligible:
        before = sel
        sel = min(sel * 0.55, ineligible_cap)
        factors["ineligible_capped"] = True
        applied_factors.append({
            "factor": "eligibility_gate",
            "multiplier": 0.55,
            "impact_pts": round(sel - before, 1),
            "category": "immutable",
            "reason": f"Failed eligibility gate (capped <= {ineligible_cap:.0f}%)",
        })
    else:
        factors["ineligible_capped"] = False

    # Zero mandatory skill overlap hard cap
    if effective_mand_ratio is not None and effective_mand_ratio == 0.0:
        before = sel
        sel = min(sel, ZERO_OVERLAP_PROBABILITY_CAP)
        if sel < before:
            _record_mult("zero_mandatory_overlap", round(sel / max(0.1, before), 3), before, "immutable", "Zero mandatory technical overlap")

    # Keep shortlist fit indicator realistically below JD Match score when match >= 40%.
    if matching_score >= 40.0:
        sel = min(sel, round(matching_score - 3.5, 1))
    else:
        sel = min(sel, round(matching_score, 1))

    final_prob = max(min_probability, min(max_probability, round(sel, 1)))
    factors["final_selection_probability"] = final_prob
    factors["applied_factors"] = applied_factors

    immutable_mult = (
        exp_mult * sen_mult * edu_mult * dom_mult * loc_mult * emp_mult * blocker_mult * mand_ratio_mult
    )
    factors["immutable_multiplier"] = round(immutable_mult, 3)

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
    *,
    dimension_scores: Optional[Dict[str, float]] = None,
    preferred_applicable: bool = True,
    resume_completeness: Optional[Dict[str, Any]] = None,
) -> float:
    """Compute deterministic uncalibrated shortlist-fit indicator (2-88%), cleanly distinct from JD Match %."""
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
            resume_completeness=resume_completeness,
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
