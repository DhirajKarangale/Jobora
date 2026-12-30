import re
from typing import Any, Dict, Optional, Tuple

from shared.job_parsing import (
    VALID_RESUMES,
    _contains_token,
    _strip_ai_noise,
)
from profile_store import load_profile_bundle as _load_pb
from shared.role_classifier import classify_job_role

_SEL_CACHE: Dict[str, Any] = {"hash": None}
_DEEP_AI_KW: Tuple[str, ...] = ()
_LIGHT_AI_KW: Tuple[str, ...] = ()
_JAVA_SPRING_KW: Tuple[str, ...] = ()
_MERN_EXCLUSIVE_KW: Tuple[str, ...] = ()
_SHARED_DB_DIST_BOTH_KW: Tuple[str, ...] = ()
_JAVA_LEANING_KW: Tuple[str, ...] = ()
_SHARED_CORE_KW: Tuple[str, ...] = ()


def _sync_selector_profile() -> None:
    """Refresh track keyword lists dynamically whenever `profile/` changes."""
    bundle = _load_pb()
    if _SEL_CACHE.get("hash") == bundle.profile_hash:
        return
    global _DEEP_AI_KW, _LIGHT_AI_KW, _JAVA_SPRING_KW
    global _MERN_EXCLUSIVE_KW, _SHARED_DB_DIST_BOTH_KW, _JAVA_LEANING_KW, _SHARED_CORE_KW
    ai_sig = bundle.tracks.tracks["AI"].signals
    mern_sig = bundle.tracks.tracks["MERN"].signals
    java_sig = bundle.tracks.tracks["Java"].signals
    _DEEP_AI_KW = tuple(ai_sig.get("deep_keywords") or ())
    _LIGHT_AI_KW = tuple(ai_sig.get("light_keywords") or ())
    _JAVA_SPRING_KW = tuple(java_sig.get("core_keywords") or ())
    _MERN_EXCLUSIVE_KW = tuple(mern_sig.get("selector_exclusive_keywords") or mern_sig.get("core_keywords") or ())
    _JAVA_LEANING_KW = tuple(java_sig.get("selector_leaning_keywords") or ())
    _SHARED_CORE_KW = tuple(java_sig.get("selector_shared_core_keywords") or ())
    _SHARED_DB_DIST_BOTH_KW = tuple(java_sig.get("selector_shared_db_dist_keywords") or ())
    _SEL_CACHE["hash"] = bundle.profile_hash


_sync_selector_profile()


def _normalize_resume_choice(raw: str) -> Optional[str]:
    """Normalize LLM or legacy resume names to canonical ('AI', 'MERN', 'Java')."""
    if not raw:
        return None
    norm = re.sub(r"[\s_\-/().,:]+", "", str(raw).strip().upper())
    if not norm or norm in ("NONE", "NO", "INELIGIBLE", "FALSE", "NULL", "NA"):
        return None
    # Explicit compound labels first so ordering doesn't misclassify
    if "NODEBACKEND" in norm or "NODEJSBACKEND" in norm or "EXPRESSBACKEND" in norm or "NESTJSBACKEND" in norm:
        return "MERN"
    if (
        "JAVAFULLSTACK" in norm
        or "FULLSTACKJAVA" in norm
        or "BACKENDJAVA" in norm
        or "JAVABACKEND" in norm
        or "SPRINGBOOT" in norm
        or "JAVASPRING" in norm
    ):
        return "Java"
    if (
        "AIFULLSTACK" in norm
        or "FULLSTACKAI" in norm
        or "AIENGINEER" in norm
        or "AGENTICAI" in norm
        or "GENAI" in norm
        or "FORWARDDEPLOYED" in norm
        or "APPLIEDAI" in norm
        or norm == "FDE"
    ):
        return "AI"
    if norm in ("AI", "LLM", "ML", "RAG", "AIML", "GENERATIVEAI", "AGENTIC"):
        return "AI"
    if norm in ("JAVA", "BACKEND", "SPRING", "DISTRIBUTEDSYSTEMS", "API", "SERVERSIDE"):
        return "Java"
    if norm in ("MERN", "MERNSTACK", "FULLSTACK", "FRONTEND", "WEB", "PRODUCTENGINEER", "NODE", "NODEJS", "REACT"):
        return "MERN"
    if "JAVA" in norm or "SPRING" in norm:
        return "Java"
    if "MERN" in norm or "FULLSTACK" in norm or "FRONTEND" in norm or "NODE" in norm or "REACT" in norm:
        return "MERN"
    if "BACKEND" in norm:
        return "Java"
    if re.search(r"(?:^|[^A-Z])AI(?:[^A-Z]|$)", str(raw).upper()) or "LLM" in norm or "RAG" in norm or "AGENTIC" in norm:
        return "AI"
    return None


def _has_any(text: str, kws: Tuple[str, ...]) -> bool:
    return any(_contains_token(text, kw) for kw in kws)


def _count_any(text: str, kws: Tuple[str, ...]) -> int:
    return sum(1 for kw in kws if _contains_token(text, kw))


def _pick_secondary_resume(
    primary: str,
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
    role_info: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    _sync_selector_profile()
    info = role_info or classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)
    sec_cat = info.get("secondary_category")
    if sec_cat in VALID_RESUMES and sec_cat != primary:
        return sec_cat

    req_list = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    pref_list = (structured_data.get("preferred_skills") or []) + (structured_data.get("secondary_skills") or [])
    combined = _strip_ai_noise(
        f"{job_role} {structured_data.get('role', '')} {' '.join(map(str, req_list))} {' '.join(map(str, pref_list))}"
    ).lower()

    scores = {"AI": 0.0, "MERN": 0.0, "Java": 0.0}
    scores["AI"] += _count_any(combined, _DEEP_AI_KW) * 3.0 + _count_any(combined, _LIGHT_AI_KW) * 1.1
    scores["Java"] += _count_any(combined, _JAVA_SPRING_KW) * 3.0 + _count_any(combined, _JAVA_LEANING_KW) * 1.0
    scores["MERN"] += _count_any(combined, _MERN_EXCLUSIVE_KW) * 2.5
    if _has_any(combined, ("react", "react.js", "reactjs", "node.js", "nodejs", "typescript", "javascript")):
        scores["MERN"] += 2.0
    if _has_any(combined, _SHARED_CORE_KW) or _has_any(combined, _SHARED_DB_DIST_BOTH_KW):
        scores["Java"] += 0.5
        scores["MERN"] += 0.5

    others = [(k, v) for k, v in scores.items() if k != primary and v > 0]
    if not others:
        return None
    from profile_store import load_profile_bundle
    jr = load_profile_bundle().job_rules
    tie_order = list(jr.classifier_rules.tie_break_order or sorted(load_profile_bundle().tracks.tracks.keys(), key=lambda k: load_profile_bundle().tracks.tracks[k].priority))
    others.sort(key=lambda kv: (-kv[1], tie_order.index(kv[0]) if kv[0] in tie_order else 999))
    return others[0][0]


def select_resume_deterministically(
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
    role_category: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """Deterministic content-aligned resume selector returning (primary, secondary) from ('AI', 'MERN', 'Java').

    Priority & content alignment:
    - AI roles -> 'AI' (verified AI/Agentic/LLM/RAG/Python/FastAPI resume)
    - MERN / JS-TS / Frontend / Node.js roles -> 'MERN' (verified React/Node/Express/Next/MongoDB/SQL resume)
    - Java / Spring Boot / Java Full-Stack roles -> 'Java' (verified Java/Spring/JPA/Hibernate/React resume)
    """
    _sync_selector_profile()
    role_info = classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)

    if role_category in VALID_RESUMES:
        primary = role_category
    elif role_info.get("category") in VALID_RESUMES:
        primary = role_info["category"]
    else:
        # Tie-break fallback solely for already-approved jobs lacking a clear category tag
        req_list = [
            str(x).strip()
            for x in (structured_data.get("required_core_skills") or structured_data.get("core_skills") or [])
            if str(x).strip()
        ]
        title_clean = _strip_ai_noise(f"{job_role} {structured_data.get('role', '')}").lower()
        req_text = _strip_ai_noise(" ".join(req_list)).lower()
        body_text = _strip_ai_noise((raw_text or "")[:3000]).lower()
        probe = f"{title_clean} {req_text} {body_text if not req_list else ''}"

        scores = {
            "AI": _count_any(probe, _DEEP_AI_KW) * 3.0 + _count_any(probe, _LIGHT_AI_KW) * 1.1,
            "MERN": _count_any(probe, _MERN_EXCLUSIVE_KW) * 2.8
            + (2.5 if _has_any(probe, ("react", "node.js", "nodejs", "typescript")) else 0.0),
            "Java": _count_any(probe, _JAVA_SPRING_KW) * 3.0 + _count_any(probe, _JAVA_LEANING_KW) * 1.2,
        }
        primary = max(("AI", "MERN", "Java"), key=lambda k: (scores[k], -["AI", "MERN", "Java"].index(k)))

    secondary = _pick_secondary_resume(
        primary,
        structured_data,
        job_role=job_role,
        raw_text=raw_text,
        role_info=role_info,
    )
    return primary, secondary
