import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from llm import AllTokensExhaustedException, get_llm_response
from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_analysis import DIMENSION_WEIGHTS
from shared.resume_models import SHORTLISTING_RANK, downgrade_tier
from utils.parser import extract_json

logger = logging.getLogger(__name__)


def _invoke_json_with_retry(
    prompt: str,
    max_attempts: int = 2,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            req_prompt = (
                prompt
                if attempt == 1
                else prompt + "\n\nCRITICAL: Your previous output had invalid JSON syntax. Return strictly valid JSON with properly escaped characters and commas."
            )
            # Keep temperature=0.0 across retries for repeatable evaluations.
            if llm_text_fn is not None:
                raw = llm_text_fn(req_prompt, 0.0)
            else:
                raw = get_llm_response(req_prompt, temperature=0.0, model_names=ELIGIBILITY_MODELS)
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
    ratio = (len(exact) * 1.0 + len(partial) * 0.45) / total if total > 0 else None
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
            rel_cap = round(max(45.0, float(rel_ratio) * 115.0), 1)
            if dim_scores.get("experience_years", 75.0) > rel_cap:
                dim_scores["experience_years"] = rel_cap
                applied_caps.append(f"low_relevant_exp({exp_fit.get('relevant_years_estimate')}y)")
        return None, "VERY_HIGH"

    if exp_ratio >= 0.92:
        if low_rel_trigger:
            rel_cap = round(max(48.0, float(rel_ratio) * 115.0), 1)
            if dim_scores.get("experience_years", 85.0) > rel_cap:
                dim_scores["experience_years"] = rel_cap
                applied_caps.append(f"low_relevant_exp({exp_fit.get('relevant_years_estimate')}y/{req_min}y)")
        return None, "VERY_HIGH"

    target_exp = round(min(96.0, max(10.0, exp_ratio * 96.0)), 1)
    _clamp_exp_dim(max(10.0, round(target_exp - 6.0, 1)), min(98.0, round(target_exp + 6.0, 1)))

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


def _compute_weighted_score(
    dim_scores: Dict[str, float],
    *,
    preferred_applicable: bool,
) -> float:
    active_weights = {
        k: v
        for k, v in DIMENSION_WEIGHTS.items()
        if k != "preferred_qualifications" or preferred_applicable
    }
    total_w = sum(active_weights.values())
    if total_w <= 0:
        return 0.0
    weighted = sum(dim_scores.get(k, 0.0) * w for k, w in active_weights.items()) / total_w
    return max(0.0, min(100.0, round(weighted, 1)))


