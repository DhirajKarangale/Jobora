import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from graphs.constants import (
    ELIGIBILITY_MODELS,
    _contains_token,
    _split_or_alternatives,
)
from resume_creation.models import (
    ResumeMatchEvaluation,
    normalize_shortlisting_chances,
)
from resume_creation.prompts import get_resume_matching_prompt
from utils.db import get_job
from utils.generic_llm import AllTokensExhaustedException, get_llm_response
from utils.latex_cleaner import _strip_latex
from utils.parser import extract_json
from utils.profile_parser import PROFILE_DIR, get_verified_resume_files, parse_candidate_profile

logger = logging.getLogger(__name__)


def get_resume_file_path(profile_name: str) -> str:
    resume_files = get_verified_resume_files()
    if profile_name not in resume_files:
        raise ValueError(
            f"Unsupported resume profile '{profile_name}'. Expected one of: {', '.join(resume_files.keys())}."
        )
    filename, _ = resume_files[profile_name]
    path = os.path.join(PROFILE_DIR, filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Resume template for profile '{profile_name}' not found at: {path}")
    return path


def list_available_resumes() -> Dict[str, str]:
    resume_files = get_verified_resume_files()
    available: Dict[str, str] = {}
    for name, (filename, _) in resume_files.items():
        path = os.path.join(PROFILE_DIR, filename)
        if os.path.exists(path):
            available[name] = path
    return available


def load_resume_latex(profile_name: str) -> str:
    path = get_resume_file_path(profile_name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _parse_description_dict(raw_description: Any) -> Tuple[Optional[Dict[str, Any]], str]:
    if isinstance(raw_description, dict):
        return raw_description, json.dumps(raw_description, ensure_ascii=False)
    text = str(raw_description or "").strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed, text
        except json.JSONDecodeError:
            pass
    return None, text


def fetch_job_information(
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
) -> Dict[str, Any]:
    parsed_desc, raw_desc_text = _parse_description_dict(job.get("description"))
    sd = dict(structured_data or parsed_desc or {})

    req_core = list(sd.get("required_core_skills") or sd.get("core_skills") or [])
    pref_skills = list(sd.get("preferred_skills") or [])
    sec_skills = list(sd.get("secondary_skills") or [])
    responsibilities = list(sd.get("responsibilities") or [])
    extra = list(sd.get("extra") or [])

    desc_parts: List[str] = []
    if cleaned_text and cleaned_text.strip():
        desc_parts.append(cleaned_text.strip())
    elif raw_desc_text and parsed_desc is None:
        desc_parts.append(raw_desc_text)
    if responsibilities:
        desc_parts.append("Responsibilities:\n" + "\n".join(f"- {r}" for r in responsibilities))
    if extra:
        desc_parts.append("Additional Notes:\n" + "\n".join(f"- {x}" for x in extra))

    role = str(job.get("role") or sd.get("role") or "").strip() or "Software Engineer"
    company = str(job.get("company") or "").strip() or "Company"
    added_date = job.get("added_date")
    added_date_str = added_date.isoformat() if hasattr(added_date, "isoformat") else str(added_date or "")

    return {
        "id": str(job.get("id") or ""),
        "role": role,
        "company": company,
        "source": str(job.get("source") or ""),
        "source_job_id": str(job.get("source_job_id") or ""),
        "external_job_id": str(job.get("external_job_id") or ""),
        "apply_link": str(job.get("apply_link") or ""),
        "portal_link": str(job.get("portal_link") or ""),
        "added_date": added_date_str,
        "fit_resume": str(job.get("fit_resume") or ""),
        "domain": str(sd.get("domain") or "Not provided"),
        "experience": str(sd.get("experience") or "Not provided"),
        "required_min_exp_years": sd.get("required_min_exp_years"),
        "required_max_exp_years": sd.get("required_max_exp_years"),
        "education": str(sd.get("education") or "Not provided"),
        "salary": str(sd.get("salary") or "Not provided"),
        "location": str(sd.get("location") or "Not provided"),
        "employment_type": str(sd.get("employment_type") or "Not provided"),
        "match_tier": str(sd.get("match_tier") or ""),
        "eligibility_reason": str(sd.get("eligibility_reason") or ""),
        "secondary_resume": str(sd.get("secondary_resume") or ""),
        "required_core_skills": req_core,
        "preferred_skills": pref_skills,
        "secondary_skills": sec_skills,
        "responsibilities": responsibilities,
        "extra": extra,
        "cleaned_description": cleaned_text.strip() if cleaned_text else "",
        "raw_description": raw_desc_text,
        "description_text": "\n\n".join(desc_parts).strip(),
        "structured_data": sd,
    }


def fetch_job_information_from_db(conn, job_id: str) -> Optional[Dict[str, Any]]:
    job = get_job(conn, job_id)
    if not job:
        return None
    return fetch_job_information(job)


def _derive_default_matched_role(profile_name: str, job_info: Dict[str, Any]) -> str:
    raw_role = str(job_info.get("role") or "").strip()
    role_lower = raw_role.lower()
    if raw_role and role_lower not in ("software engineer", "software developer", "sde", "engineer", "developer"):
        return raw_role[:80]
    track_label = {
        "AI": "AI Engineer",
        "MERN": "MERN / Full-Stack Engineer",
        "Java": "Java Backend Developer",
    }.get(profile_name, profile_name)
    if raw_role:
        return f"{raw_role} ({track_label})"[:80]
    return track_label


def _skill_matches_resume(skill_expr: str, resume_lower: str, skill_aliases: Dict[str, List[str]]) -> bool:
    expr_lower = re.sub(r"\s+", " ", str(skill_expr or "").strip().lower())
    if not expr_lower:
        return False

    alternatives = _split_or_alternatives(expr_lower)
    for alt in alternatives:
        alt_clean = re.sub(r"\([^)]*\)", "", alt).strip() or alt
        candidates: Set[str] = {alt, alt_clean}
        for canon, aliases in skill_aliases.items():
            canon_l = canon.lower().strip()
            aliases_l = [a.lower().strip() for a in aliases]
            if alt_clean == canon_l or alt_clean in aliases_l:
                candidates.add(canon_l)
                candidates.update(aliases_l)
        for cand in candidates:
            if cand and _contains_token(resume_lower, cand):
                return True
        for paren in re.findall(r"\(([^)]+)\)", alt):
            for item in re.split(r"[,;/]|\bor\b", paren):
                ic = item.strip()
                if len(ic) >= 2 and _contains_token(resume_lower, ic):
                    return True
    return False


def compute_deterministic_keyword_overlap(
    resume_text: str,
    job_info: Dict[str, Any],
) -> Dict[str, Any]:
    parsed_profile = parse_candidate_profile()
    skill_aliases = parsed_profile.get("rules_config", {}).get("skill_aliases", {})
    resume_lower = (resume_text or "").lower()

    def _partition(items: List[str]) -> Tuple[List[str], List[str]]:
        matched, missing = [], []
        seen = set()
        for raw in items:
            s = str(raw or "").strip()
            key = s.lower()
            if not s or key in seen:
                continue
            seen.add(key)
            if _skill_matches_resume(s, resume_lower, skill_aliases):
                matched.append(s)
            else:
                missing.append(s)
        return matched, missing

    core_m, core_miss = _partition(job_info.get("required_core_skills", []))
    pref_m, pref_miss = _partition(job_info.get("preferred_skills", []))
    sec_m, sec_miss = _partition(job_info.get("secondary_skills", []))

    # Also measure overlap against key content words in responsibilities/role
    resp_text = " ".join(
        [str(job_info.get("role") or "")] + [str(r) for r in job_info.get("responsibilities", [])]
    ).lower()
    resp_terms = {
        tok
        for tok in re.findall(r"\b[a-z][a-z0-9+#.-]{2,}\b", resp_text)
        if tok not in {
            "the", "and", "for", "with", "that", "this", "from", "will", "have", "your",
            "you", "our", "are", "using", "across", "into", "over", "work", "working",
            "build", "building", "develop", "developing", "design", "designing", "team",
            "teams", "software", "engineer", "engineering", "applications", "application",
            "systems", "system", "experience", "strong", "high", "scalable", "reliable",
        }
    }
    resp_ratio = (
        sum(1 for t in resp_terms if _contains_token(resume_lower, t)) / len(resp_terms)
        if resp_terms
        else 0.7
    )

    weights = []
    scores = []
    if core_m or core_miss:
        weights.append(0.60)
        scores.append(len(core_m) / (len(core_m) + len(core_miss)))
    if pref_m or pref_miss:
        weights.append(0.15)
        scores.append(len(pref_m) / (len(pref_m) + len(pref_miss)))
    if sec_m or sec_miss:
        weights.append(0.10)
        scores.append(len(sec_m) / (len(sec_m) + len(sec_miss)))
    weights.append(0.15)
    scores.append(resp_ratio)

    weighted_ratio = sum(w * s for w, s in zip(weights, scores)) / sum(weights)

    return {
        "weighted_keyword_ratio": round(weighted_ratio, 3),
        "responsibility_term_ratio": round(resp_ratio, 3),
        "required_matched": core_m,
        "required_missing": core_miss,
        "preferred_matched": pref_m,
        "preferred_missing": pref_miss,
        "secondary_matched": sec_m,
        "secondary_missing": sec_miss,
    }


def _clean_str_list(val: Any) -> List[str]:
    if not isinstance(val, list):
        return []
    seen = set()
    out: List[str] = []
    for item in val:
        s = str(item or "").strip()
        k = s.lower()
        if s and k not in seen:
            seen.add(k)
            out.append(s)
    return out


def _clamp_score(value: Any, default: float) -> float:
    try:
        num = float(str(value).replace("%", "").strip())
    except (ValueError, TypeError):
        return default
    return max(0.0, min(100.0, round(num, 1)))


def _invoke_json_with_retry(prompt: str, max_attempts: int = 2) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            temp = 0.0 if attempt == 1 else 0.1
            req_prompt = (
                prompt
                if attempt == 1
                else prompt + "\n\nCRITICAL: Your previous output had invalid JSON syntax. Return strictly valid JSON with properly escaped characters and commas."
            )
            raw = get_llm_response(req_prompt, temperature=temp, model_names=ELIGIBILITY_MODELS)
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


def evaluate_resume_match(
    profile_name: str,
    resume_text: str,
    job_info: Dict[str, Any],
) -> ResumeMatchEvaluation:
    telemetry = compute_deterministic_keyword_overlap(resume_text, job_info)
    default_role = _derive_default_matched_role(profile_name, job_info)
    # Cap deterministic fallback at 88.0 so a JSON error never falsely claims 100% VERY_HIGH
    fallback_score = min(88.0, round(telemetry["weighted_keyword_ratio"] * 100.0, 1))

    try:
        prompt = get_resume_matching_prompt(profile_name, resume_text, job_info, telemetry)
        llm_result = _invoke_json_with_retry(prompt, max_attempts=2)

        score = _clamp_score(llm_result.get("matching_score"), fallback_score)
        chances = normalize_shortlisting_chances(llm_result.get("shortlisting_chances"))
        matched_role = str(llm_result.get("matched_role") or "").strip()[:80] or default_role

        # Guard against inflated scores when required core keywords are absent
        req_missing_count = len(telemetry["required_missing"])
        req_total = req_missing_count + len(telemetry["required_matched"])
        if req_total >= 3:
            req_ratio = len(telemetry["required_matched"]) / req_total
            if req_ratio < 0.70 and score > 95.0:
                score = round(min(score, 65.0 + req_ratio * 35.0), 1)
                if chances == "VERY_HIGH":
                    chances = "HIGH" if score >= 82.0 else "MEDIUM"

        # Keep consistency between numeric score and shortlisting tier
        if score <= 95.0 and chances == "VERY_HIGH":
            chances = "HIGH" if score >= 82.0 else ("MEDIUM" if score >= 68.0 else "LOW")
        elif score < 65.0 and chances in ("VERY_HIGH", "HIGH"):
            chances = "LOW" if score < 50.0 else "MEDIUM"

        matched = _clean_str_list(llm_result.get("matched_keywords")) or (
            telemetry["required_matched"] + telemetry["preferred_matched"]
        )
        missing = _clean_str_list(llm_result.get("missing_keywords")) or telemetry["required_missing"]
        strengths = _clean_str_list(llm_result.get("strengths"))
        gaps = _clean_str_list(llm_result.get("gaps"))
        suggestions = _clean_str_list(llm_result.get("improvement_suggestions"))
        summary = str(llm_result.get("summary") or "").strip()

        return ResumeMatchEvaluation(
            matching_score=score,
            shortlisting_chances=chances,
            matched_role=matched_role,
            keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
            matched_keywords=matched,
            missing_keywords=missing,
            strengths=strengths,
            gaps=gaps,
            improvement_suggestions=suggestions,
            summary=summary,
        )
    except AllTokensExhaustedException:
        raise
    except Exception as err:
        logger.warning("Resume matching LLM failed for '%s'; using deterministic fallback: %s", profile_name, err)
        chances = "HIGH" if fallback_score >= 82.0 else ("MEDIUM" if fallback_score >= 65.0 else "LOW")
        return ResumeMatchEvaluation(
            matching_score=fallback_score,
            shortlisting_chances=chances,
            matched_role=default_role,
            keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
            matched_keywords=telemetry["required_matched"] + telemetry["preferred_matched"],
            missing_keywords=telemetry["required_missing"],
            strengths=[],
            gaps=[f"Missing required keywords: {', '.join(telemetry['required_missing'])}"]
            if telemetry["required_missing"]
            else [],
            improvement_suggestions=[
                f"Align experience/skills phrasing with: {', '.join(telemetry['required_missing'])}"
            ]
            if telemetry["required_missing"]
            else [],
            summary=f"Deterministic keyword evaluation fallback ({err}).",
        )


def select_and_match_resume(
    profile_name: str,
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
) -> Tuple[str, str, Dict[str, Any], ResumeMatchEvaluation]:
    latex_source = load_resume_latex(profile_name)
    plain_text = _strip_latex(latex_source)
    job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)
    evaluation = evaluate_resume_match(profile_name, plain_text, job_info)
    return latex_source, plain_text, job_info, evaluation
