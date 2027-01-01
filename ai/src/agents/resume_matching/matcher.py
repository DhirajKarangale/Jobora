from typing import Any, Dict, List, Optional, Set, Tuple

from shared.resume_analysis import DIMENSION_WEIGHTS
from shared.resume_models import SHORTLISTING_RANK, downgrade_tier
from shared.scoring_config import (
    EVIDENCE_CREDIT,
    NO_EXPERIENCE_OR_PROJECTS_MATCH_CAP,
    STUB_RESUME_MATCH_CAP,
    THIN_RESUME_MATCH_CAP,
)


def _parse_requirement_assessment(raw_list: Any) -> Dict[str, Any]:
    exact: List[str] = []
    partial: List[str] = []
    missing: List[str] = []
    if not isinstance(raw_list, list):
        return {"exact": exact, "partial": partial, "missing": missing, "total": 0, "ratio": None}

    seen: Set[str] = set()
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        req = str(item.get("req") or "").strip()
        if not req or req.lower() in seen:
            continue
        seen.add(req.lower())
        status = str(item.get("status") or "").strip().upper()
        if status == "EXACT":
            exact.append(req)
        elif status == "PARTIAL":
            partial.append(req)
        else:
            missing.append(req)

    total = len(exact) + len(partial) + len(missing)
    ratio = (len(exact) * EVIDENCE_CREDIT["EXACT_EXP"] + len(partial) * EVIDENCE_CREDIT["PARTIAL"]) / total if total > 0 else None
    return {"exact": exact, "partial": partial, "missing": missing, "total": total, "ratio": ratio}


def _downgrade_tier(current: str, max_allowed: str) -> str:
    if SHORTLISTING_RANK.get(current, 2) > SHORTLISTING_RANK.get(max_allowed, 4):
        return max_allowed
    return current


def _apply_experience_caps(
    dim_scores: Dict[str, float],
    exp_fit: Dict[str, Any],
    applied_caps: List[str],
) -> Tuple[Optional[float], str]:
    """Smoothly calibrate experience_years dimension and overall score cap around deterministic YOE ratio."""
    exp_ratio = exp_fit.get("exp_ratio")
    req_min = exp_fit.get("required_min_years")
    cand_eff = exp_fit.get("candidate_effective_years")
    rel_ratio = exp_fit.get("relevant_exp_ratio")
    work_ratio = exp_fit.get("work_exp_skill_ratio")
    concrete_req_count = exp_fit.get("concrete_req_count", 0)
    low_rel_trigger = (
        concrete_req_count >= 4
        and rel_ratio is not None
        and rel_ratio < 0.25
        and (work_ratio is None or work_ratio < 0.20)
    )

    def _clamp_exp_dim(lo: float, hi: float) -> None:
        cur = dim_scores.get("experience_years", (lo + hi) / 2.0)
        if cur > hi:
            dim_scores["experience_years"] = hi
        elif cur < lo:
            dim_scores["experience_years"] = lo

    if exp_ratio is None or not req_min:
        if low_rel_trigger:
            rel_cap = round(max(15.0, float(rel_ratio) * 115.0), 1)
            if dim_scores.get("experience_years", 75.0) > rel_cap:
                dim_scores["experience_years"] = rel_cap
                applied_caps.append(f"low_relevant_exp({exp_fit.get('relevant_years_estimate')}y)")
        return None, "VERY_HIGH"

    if exp_ratio >= 0.92:
        if low_rel_trigger:
            rel_cap = round(max(15.0, float(rel_ratio) * 115.0), 1)
            if dim_scores.get("experience_years", 85.0) > rel_cap:
                dim_scores["experience_years"] = rel_cap
                applied_caps.append(f"low_relevant_exp({exp_fit.get('relevant_years_estimate')}y/{req_min}y)")
        return None, "VERY_HIGH"

    # Never artificially floor 0.0 years to 10.0.
    target_exp = round(min(96.0, max(0.0, exp_ratio * 96.0)), 1)
    _clamp_exp_dim(max(0.0, round(target_exp - 6.0, 1)), min(98.0, round(target_exp + 6.0, 1)))

    # Let the weighted 15% experience_years dimension carry most of the signal instead of
    # hard-flattening wildly different roles to the same 60.9%. Apply only gentle ceilings.
    if exp_ratio < 0.55:
        applied_caps.append(f"severe_exp_gap({cand_eff}y<{req_min}y)")
        return 82.0, "MEDIUM"
    if exp_ratio < 0.75:
        applied_caps.append(f"major_exp_gap({cand_eff}y<{req_min}y)")
        return 90.0, "HIGH"
    applied_caps.append(f"moderate_exp_gap({cand_eff}y<{req_min}y)")
    return 95.0, "HIGH"


def apply_resume_completeness_caps(
    score: float,
    max_tier: str,
    dim_scores: Dict[str, float],
    resume_completeness: Dict[str, Any],
    applied_caps: List[str],
) -> Tuple[float, str]:
    """Prevent short, empty, or keyword-only resumes from receiving artificially high scores."""
    if not resume_completeness:
        return score, max_tier

    comp_score = float(resume_completeness.get("completeness_score") or 0.0)
    is_stub = bool(resume_completeness.get("is_stub_resume"))
    no_exp_proj = bool(resume_completeness.get("has_no_exp_or_proj"))
    is_thin = bool(resume_completeness.get("is_short_or_incomplete"))
    bullet_count = int(resume_completeness.get("bullet_count") or 0)

    if is_stub:
        dim_scores["projects_practical_depth"] = 0.0
        dim_scores["responsibilities_alignment"] = min(dim_scores.get("responsibilities_alignment", 0.0), 10.0)
        score = min(score, round(STUB_RESUME_MATCH_CAP * max(0.25, comp_score * 2.0), 1))
        max_tier = _downgrade_tier(max_tier, "LOW")
        applied_caps.append("stub_resume_cap")
        return score, max_tier

    if no_exp_proj:
        dim_scores["projects_practical_depth"] = 0.0
        dim_scores["responsibilities_alignment"] = min(dim_scores.get("responsibilities_alignment", 0.0), 20.0)
        score = min(score, NO_EXPERIENCE_OR_PROJECTS_MATCH_CAP)
        max_tier = _downgrade_tier(max_tier, "LOW")
        applied_caps.append("no_experience_or_projects_cap")
        return score, max_tier

    if is_thin:
        if bullet_count < 2:
            dim_scores["projects_practical_depth"] = min(dim_scores.get("projects_practical_depth", 0.0), 35.0)
        thin_cap = round(min(THIN_RESUME_MATCH_CAP, max(32.0, 28.0 + 38.0 * comp_score)), 1)
        if score > thin_cap:
            score = thin_cap
            applied_caps.append(f"thin_resume_cap({comp_score:.2f})")
        max_tier = _downgrade_tier(max_tier, "MEDIUM")

    return score, max_tier


def _compute_weighted_score(
    dim_scores: Dict[str, float],
    *,
    preferred_applicable: bool,
    experience_applicable: bool = True,
    domain_applicable: bool = True,
    qualifications_applicable: bool = True,
) -> float:
    active_weights = {
        k: v
        for k, v in DIMENSION_WEIGHTS.items()
        if (k != "preferred_qualifications" or preferred_applicable)
        and (k != "experience_years" or experience_applicable)
        and (k != "domain_knowledge" or domain_applicable)
        and (k != "required_qualifications" or qualifications_applicable)
    }
    total_w = sum(active_weights.values())
    if total_w <= 0:
        return 0.0
    weighted = sum(dim_scores.get(k, 0.0) * w for k, w in active_weights.items()) / total_w
    return max(0.0, min(100.0, round(weighted, 1)))


