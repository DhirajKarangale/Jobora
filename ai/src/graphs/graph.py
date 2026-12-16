import logging
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from graphs.constants import (
    ELIGIBILITY_MODELS,
    ROLE_CATEGORY_PRIORITY,
    STRUCTURING_MODELS,
    VALID_RESUMES,
    VALID_ROLE_CATEGORIES,
    _clean_portal_role,
    _deterministic_clean_jd,
    is_eligible_flag,
)
from graphs.eligibility import (
    _group_interchangeable_core_skills,
    apply_hard_filters,
    check_core_skill_overlap,
    validate_llm_eligibility,
)
from graphs.experience import (
    _extract_exp_years_range,
    _normalize_structured_data,
    _parse_exp_phrase,
)
from graphs.role_classifier import (
    classify_job_role,
    evaluate_location_fit,
    resolve_final_role_category,
)

logger = logging.getLogger(__name__)
from graphs.prompts import (
    get_eligibility_prompt,
    get_resume_selection_prompt,
    get_structuring_prompt,
)
from graphs.resume_selector import (
    _normalize_resume_choice,
    select_resume_deterministically,
)
from utils.generic_llm import AllTokensExhaustedException, invoke_llm
from utils.profile_parser import (
    build_resume_profiles,
    get_verified_resume_files,
    load_candidate_profile_text,
    parse_candidate_profile,
)

__all__ = [
    "JDState",
    "VALID_RESUMES",
    "VALID_ROLE_CATEGORIES",
    "ROLE_CATEGORY_PRIORITY",
    "is_eligible_flag",
    "classify_job_role",
    "evaluate_location_fit",
    "resolve_final_role_category",
    "apply_hard_filters",
    "check_core_skill_overlap",
    "validate_llm_eligibility",
    "select_resume_deterministically",
    "_normalize_resume_choice",
    "_normalize_structured_data",
    "_parse_exp_phrase",
    "_extract_exp_years_range",
    "_group_interchangeable_core_skills",
    "eligibility_node",
    "resume_selector_node",
    "should_select_resume",
    "jd_cleaner_graph",
    "process_job_description",
]


class JDState(TypedDict):
    raw_text: str
    current_text: str
    job_role: str
    company: str
    structured_data: Dict[str, Any]
    profile_data: str
    eligibility_result: Dict[str, Any]


def run_llm_json_step(text: str, prompt: str, models: List[str]) -> Dict[str, Any]:
    if not text or not text.strip():
        return {}
    try:
        result = invoke_llm(models, prompt, parse_as_json=True)
        if isinstance(result, dict) and result:
            return result
        raise ValueError("LLM output did not return valid non-empty JSON dict.")
    except AllTokensExhaustedException:
        raise
    except Exception as e:
        raise RuntimeError(f"LLM JSON step failed: {str(e)}") from e


# ---------------------------------------------------------------------------
# LangGraph Node Functions
# ---------------------------------------------------------------------------

def text_cleaning_node(state: JDState) -> JDState:
    cleaned = _deterministic_clean_jd(state["current_text"])
    return {"current_text": cleaned}


def structuring_node(state: JDState) -> JDState:
    text = state["current_text"]
    raw_text = state.get("raw_text", "")
    job_role = state.get("job_role", "")
    company = state.get("company", "")

    prompt = get_structuring_prompt(text, raw_text=raw_text, job_role=job_role, company=company)
    structured_dict = run_llm_json_step(text, prompt, STRUCTURING_MODELS)
    normalized = _normalize_structured_data(structured_dict, job_role=job_role)

    return {"structured_data": normalized}


def eligibility_node(state: JDState) -> JDState:
    structured_data = state.get("structured_data", {})
    raw_text = state.get("raw_text", "")
    cleaned_text = state.get("current_text", "")
    effective_text = cleaned_text or raw_text
    job_role = state.get("job_role", "")
    company = state.get("company", "")

    # Layer 0: Priority-ordered role classification (AI=1 > MERN=2 > Java=3 > OTHER=4)
    role_info = classify_job_role(structured_data, job_role=job_role, raw_text=effective_text)

    # Layer 1: Tiered deterministic hard filters (AI flexible, MERN moderate, Java strict, OTHER ignored)
    hard_filter_result = apply_hard_filters(
        structured_data,
        raw_text=effective_text,
        job_role=job_role,
        role_info=role_info,
    )
    if hard_filter_result.get("override"):
        rej_cat = hard_filter_result.get("role_category", role_info.get("category", "OTHER"))
        return {
            "eligibility_result": {
                "Eligible": "NO",
                "match_tier": "NO",
                "role_category": rej_cat,
                "role_priority": hard_filter_result.get("role_priority", ROLE_CATEGORY_PRIORITY.get(rej_cat, 4)),
                "Reasoning": hard_filter_result.get("reason", "Ineligible based on hard filter."),
            },
            "profile_data": state.get("profile_data", ""),
        }

    parsed_profile = parse_candidate_profile()
    compact_profile = state.get("profile_data", "") or parsed_profile.get("compact_profile", "")
    rules_config = parsed_profile.get("rules_config", {})
    allowed_skills = parsed_profile.get("allowed_skills", set())

    role_category = hard_filter_result.get("role_category", role_info.get("category", "OTHER"))
    role_priority = hard_filter_result.get("role_priority", ROLE_CATEGORY_PRIORITY.get(role_category, 4))
    location_check = hard_filter_result.get("location_check")
    if isinstance(location_check, dict):
        location_check = dict(location_check)
        location_check["_evaluated_for"] = role_category

    # Layer 2a: Core skill overlap (required_core_skills ONLY, tiered by role category)
    skill_check = check_core_skill_overlap(
        structured_data,
        allowed_skills,
        rules_config=rules_config,
        raw_text=effective_text,
        role_category=role_category if role_category in VALID_RESUMES else None,
    )
    if skill_check.get("override"):
        return {
            "eligibility_result": {
                "Eligible": "NO",
                "match_tier": "NO",
                "role_category": role_category,
                "role_priority": role_priority,
                "Reasoning": skill_check.get("reason", "Ineligible: core skill mismatch."),
            },
            "profile_data": compact_profile,
        }

    # Build concise context notes for the LLM
    notes: List[str] = [
        f"Pre-classified role category: {role_category} (priority={role_priority}, confidence={role_info.get('confidence', 'LOW')}) — {role_info.get('reason', '')}"
    ]
    if hard_filter_result.get("stretch_reasons"):
        notes.extend(hard_filter_result["stretch_reasons"])
    if skill_check.get("incompatible_flags"):
        notes.append(
            f"Note: core list contains {', '.join(skill_check['incompatible_flags'])}; verify if truly mandatory dealbreaker or adjacent/bonus."
        )
    if hard_filter_result.get("extraction_incomplete"):
        notes.append("Structuring was sparse/incomplete — rely on RAW JD EXCERPT below to classify and evaluate fairly.")
    if structured_data.get("required_core_skills"):
        notes.append(
            f"Skill overlap telemetry (required only): {skill_check.get('match_ratio', 0):.0%} "
            f"(matched={skill_check.get('matched', [])[:10]}, unmatched={skill_check.get('unmatched', [])[:10]})."
        )

    eval_structured = dict(structured_data)
    raw_core = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    grouped_view = skill_check.get("grouped_core") or []
    if isinstance(raw_core, list) and grouped_view and len(grouped_view) < len(raw_core):
        eval_structured["required_core_skills"] = grouped_view
        eval_structured["core_skills"] = grouped_view

    if hard_filter_result.get("extraction_incomplete"):
        eval_structured["raw_jd_excerpt"] = effective_text[:6000]

    prompt = get_eligibility_prompt(
        eval_structured,
        compact_profile,
        evidence_summary="",
        job_role=job_role,
        company=company,
        context_notes="\n".join(f"- {n}" for n in notes),
    )
    llm_result = run_llm_json_step(effective_text, prompt, ELIGIBILITY_MODELS)

    # Layer 3: Tiered post-LLM validation
    final_result = validate_llm_eligibility(
        llm_result,
        rules_config,
        structured_data=eval_structured,
        min_req_exp=hard_filter_result.get("min_req_exp"),
        role_info=role_info,
        location_check=location_check,
    )

    return {
        "eligibility_result": final_result,
        "profile_data": compact_profile,
    }


def resume_selector_node(state: JDState) -> JDState:
    """Selection-only node: picks content-verified resume from ('AI', 'MERN', 'Java').
    Enforces strict role-category alignment: AI->AI, MERN->MERN, Java->Java."""
    structured_data = state.get("structured_data", {})
    job_role = state.get("job_role", "")
    raw_text = state.get("current_text", "") or state.get("raw_text", "")
    parsed_profile = parse_candidate_profile()
    resume_profiles_text = parsed_profile.get("resume_profiles") or build_resume_profiles()
    verified_files = get_verified_resume_files()

    eligibility_result = dict(state.get("eligibility_result", {}))
    role_category = eligibility_result.get("role_category")

    fit_resume: Optional[str] = None
    secondary_resume: Optional[str] = None
    reasoning = ""

    try:
        prompt = get_resume_selection_prompt(
            structured_data,
            resume_profiles_text,
            job_role=job_role,
            role_category=role_category if role_category in VALID_RESUMES else "",
        )
        llm_result = run_llm_json_step(raw_text, prompt, ELIGIBILITY_MODELS)
        fit_resume = _normalize_resume_choice(llm_result.get("fit_resume", ""))
        secondary_raw = _normalize_resume_choice(llm_result.get("secondary_resume", ""))
        secondary_resume = secondary_raw if secondary_raw and secondary_raw != fit_resume else None
        reasoning = str(llm_result.get("reasoning") or "").strip()
    except AllTokensExhaustedException:
        raise
    except Exception as err:
        logger.warning("Resume selector LLM failed for role '%s'; using deterministic fallback: %s", job_role, err)
        reasoning = f"Fallback selection used ({str(err)[:120]})."

    # Strict alignment invariant: classified AI -> AI, MERN -> MERN, Java -> Java
    if role_category in VALID_RESUMES and fit_resume != role_category:
        prev_choice = fit_resume
        fit_resume = role_category
        if prev_choice in VALID_RESUMES and prev_choice != fit_resume and not secondary_resume:
            secondary_resume = prev_choice
        if secondary_resume == fit_resume:
            secondary_resume = None
        if prev_choice:
            logger.info(
                "Aligned resume selection for role '%s' from LLM choice '%s' to verified track '%s'.",
                job_role,
                prev_choice,
                fit_resume,
            )

    if fit_resume not in VALID_RESUMES:
        fb_primary, fb_secondary = select_resume_deterministically(
            structured_data,
            job_role=job_role,
            raw_text=raw_text,
            role_category=role_category if role_category in VALID_RESUMES else None,
        )
        fit_resume = fb_primary
        if secondary_resume == fit_resume:
            secondary_resume = None
        if not secondary_resume and fb_secondary and fb_secondary != fit_resume:
            secondary_resume = fb_secondary
        if not reasoning:
            reasoning = "Selected via deterministic content-verified track fallback."

    if fit_resume not in verified_files:
        logger.error("Selected resume track '%s' is missing a verified resume file in ai/profile/!", fit_resume)

    eligibility_result["fit_resume"] = fit_resume
    eligibility_result["secondary_resume"] = secondary_resume
    eligibility_result["role_category"] = role_category if role_category in VALID_ROLE_CATEGORIES else fit_resume
    eligibility_result["role_priority"] = ROLE_CATEGORY_PRIORITY.get(eligibility_result["role_category"], 4)
    eligibility_result["Reasoning"] = (
        f"{eligibility_result.get('Reasoning', '')} | Selected Resume: {fit_resume}"
        + (f" (alt: {secondary_resume})" if secondary_resume else "")
        + (f" - {reasoning}" if reasoning else "")
    ).strip(" |")

    return {"eligibility_result": eligibility_result}


def should_select_resume(state: JDState):
    elig_result = state.get("eligibility_result", {})
    eligible = elig_result.get("Eligible", elig_result.get("eligible", "NO"))
    if is_eligible_flag(eligible):
        return "resume_selector"
    return END


builder = StateGraph(JDState)

builder.add_node("text_cleaning", text_cleaning_node)
builder.add_node("structuring", structuring_node)
builder.add_node("eligibility_evaluator", eligibility_node)
builder.add_node("resume_selector", resume_selector_node)

builder.add_edge(START, "text_cleaning")
builder.add_edge("text_cleaning", "structuring")
builder.add_edge("structuring", "eligibility_evaluator")
builder.add_conditional_edges(
    "eligibility_evaluator",
    should_select_resume,
    {"resume_selector": "resume_selector", END: END},
)
builder.add_edge("resume_selector", END)

jd_cleaner_graph = builder.compile()


def process_job_description(job_input: Any, job_id: str = "", source_job_id: str = "") -> Dict[str, Any]:
    if isinstance(job_input, dict):
        raw_text = job_input.get("description", "")
        jid = str(job_input.get("id", job_id))
        sjid = str(job_input.get("source_job_id", source_job_id))
        job_role = _clean_portal_role(job_input.get("role", ""))
        company = str(job_input.get("company") or "").strip()
    else:
        raw_text = str(job_input or "")
        jid = job_id
        sjid = source_job_id
        job_role = ""
        company = ""

    if not raw_text:
        return {
            "id": jid,
            "source_job_id": sjid,
            "eligible": "NO",
            "match_tier": "NO",
            "role_category": "OTHER",
            "role_priority": ROLE_CATEGORY_PRIORITY["OTHER"],
            "reasoning": "Empty job description.",
        }

    parsed_profile = parse_candidate_profile()
    compact_profile = parsed_profile.get("compact_profile", "") or load_candidate_profile_text()

    initial_state: JDState = {
        "raw_text": raw_text,
        "current_text": raw_text,
        "job_role": job_role,
        "company": company,
        "structured_data": {},
        "profile_data": compact_profile,
        "eligibility_result": {},
    }

    final_state = jd_cleaner_graph.invoke(initial_state)
    eligibility_result = final_state.get("eligibility_result", {})
    eligible_val = eligibility_result.get("Eligible", eligibility_result.get("eligible", "NO"))
    match_tier_val = eligibility_result.get("match_tier") or ("HIGH" if is_eligible_flag(eligible_val) else "NO")
    role_category_val = eligibility_result.get("role_category") or (
        eligibility_result.get("fit_resume") if is_eligible_flag(eligible_val) else "OTHER"
    )
    role_priority_val = eligibility_result.get("role_priority") or ROLE_CATEGORY_PRIORITY.get(role_category_val, 4)
    fit_resume_val = eligibility_result.get("fit_resume")
    secondary_resume_val = eligibility_result.get("secondary_resume")
    reasoning_val = eligibility_result.get("Reasoning", "")

    return {
        "id": jid,
        "source_job_id": sjid,
        "eligible": eligible_val,
        "match_tier": match_tier_val,
        "role_category": role_category_val,
        "role_priority": role_priority_val,
        "reasoning": reasoning_val,
        "cleaned_description": final_state.get("current_text", ""),
        "structured_data": final_state.get("structured_data", {}),
        "fit_resume": fit_resume_val,
        "secondary_resume": secondary_resume_val,
    }
