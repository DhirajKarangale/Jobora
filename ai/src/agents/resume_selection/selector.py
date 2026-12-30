import re
from typing import Any, Dict, List, Optional, Tuple

from profile_store import load_profile_bundle as _load_pb
from shared.job_parsing import (
    _contains_token,
    _strip_ai_noise,
    get_valid_resumes,
)
from shared.role_classifier import classify_job_role

_SEL_CACHE: Dict[str, Any] = {"hash": None, "track_kw": {}, "tie_order": ()}


def _sync_selector_profile() -> Tuple[Dict[str, Dict[str, Any]], Tuple[str, ...]]:
    """Refresh per-track keyword tables dynamically whenever `profile/rules/tracks.json` changes."""
    bundle = _load_pb()
    if _SEL_CACHE.get("hash") == bundle.profile_hash and _SEL_CACHE.get("track_kw"):
        return _SEL_CACHE["track_kw"], _SEL_CACHE["tie_order"]

    ordered = sorted(bundle.tracks.tracks.values(), key=lambda t: t.priority)
    track_kw: Dict[str, Dict[str, Any]] = {}
    for spec in ordered:
        sig = spec.signals or {}
        deep = tuple(sig.get("deep_keywords") or ())
        light = tuple(sig.get("light_keywords") or ())
        core = tuple(sig.get("core_keywords") or ())
        excl = tuple(sig.get("selector_exclusive_keywords") or ())
        lean = tuple(sig.get("selector_leaning_keywords") or ())
        shared_core = tuple(sig.get("selector_shared_core_keywords") or ())
        shared_db = tuple(sig.get("selector_shared_db_dist_keywords") or ())
        family = tuple(spec.tech_family_keywords or ())
        forb = tuple(x.lower().strip() for x in (spec.forbidden_primary_signals or ()) if x.strip())
        title_re_raw = sig.get("title_regex")
        title_re = re.compile(title_re_raw, re.IGNORECASE) if title_re_raw else None
        norm_aliases = {
            re.sub(r"[\s_\-/().,:]+", "", s.upper())
            for s in (spec.id, spec.display_name, *spec.target_roles[:12])
            if s and s.strip()
        }
        track_kw[spec.id] = {
            "priority": spec.priority,
            "deep": deep,
            "light": light,
            "core": core,
            "exclusive": excl,
            "leaning": lean,
            "shared": tuple(dict.fromkeys([*shared_core, *shared_db])),
            "family": family,
            "forbidden": forb,
            "title_re": title_re,
            "norm_aliases": norm_aliases,
            "display_low": spec.display_name.lower(),
            "id_norm": re.sub(r"[\s_\-/().,:]+", "", spec.id.upper()),
        }

    cfg_order = list(bundle.job_rules.classifier_rules.tie_break_order or ())
    ordered_ids = [t.id for t in ordered]
    tie_order = tuple(
        [tid for tid in cfg_order if tid in track_kw]
        + [tid for tid in ordered_ids if tid not in cfg_order]
    )

    _SEL_CACHE["hash"] = bundle.profile_hash
    _SEL_CACHE["track_kw"] = track_kw
    _SEL_CACHE["tie_order"] = tie_order
    return track_kw, tie_order


def _normalize_resume_choice(raw: str) -> Optional[str]:
    """Normalize an LLM or legacy resume label dynamically to a configured track ID."""
    if not raw:
        return None
    norm = re.sub(r"[\s_\-/().,:]+", "", str(raw).strip().upper())
    if not norm or norm in ("NONE", "NO", "INELIGIBLE", "FALSE", "NULL", "NA"):
        return None

    track_kw, tie_order = _sync_selector_profile()
    # 1. Exact ID match
    for tid in tie_order:
        if norm == track_kw[tid]["id_norm"]:
            return tid
    # 2. Compound alias matches against configured track target_roles/display_names
    for tid in tie_order:
        if norm in track_kw[tid]["norm_aliases"]:
            return tid
    # 3. Substring matching against track IDs and track-family keywords
    for tid in tie_order:
        id_n = track_kw[tid]["id_norm"]
        if len(id_n) >= 3 and id_n in norm:
            return tid
        if id_n == "AI" and (re.search(r"(?:^|[^A-Z])AI(?:[^A-Z]|$)", str(raw).upper()) or any(k in norm for k in ("LLM", "RAG", "AGENTIC", "GENAI", "FORWARDDEPLOYED", "APPLIEDAI", "FDE"))):
            return tid
    # 4. Keyword match against raw string for legacy role labels (e.g. "Spring Boot", "Node Backend", "Full-Stack")
    raw_low = str(raw).lower()
    best_tid: Optional[str] = None
    best_score = 0.0
    for tid in tie_order:
        info = track_kw[tid]
        sc = 0.0
        if info["title_re"] and info["title_re"].search(raw_low):
            sc += 4.0
        sc += _count_any(raw_low, info["exclusive"]) * 3.0
        sc += _count_any(raw_low, info["deep"]) * 2.5
        sc += _count_any(raw_low, info["family"]) * 2.0
        sc += _count_any(raw_low, info["core"]) * 1.5
        if sc > best_score:
            best_score = sc
            best_tid = tid
    return best_tid


def _has_any(text: str, kws: Tuple[str, ...]) -> bool:
    return any(_contains_token(text, kw) for kw in kws)


def _count_any(text: str, kws: Tuple[str, ...]) -> int:
    return sum(1 for kw in kws if _contains_token(text, kw))


def _score_tracks(
    text: str,
    track_kw: Dict[str, Dict[str, Any]],
    *,
    include_shared: bool = True,
) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for tid, info in track_kw.items():
        sc = 0.0
        if info["title_re"] and info["title_re"].search(text):
            sc += 2.5
        sc += _count_any(text, info["deep"]) * 3.0
        sc += _count_any(text, info["light"]) * 1.1
        sc += _count_any(text, info["exclusive"]) * 2.8
        sc += _count_any(text, info["core"]) * 1.8
        sc += _count_any(text, info["family"]) * 0.8
        sc += _count_any(text, info["leaning"]) * 1.2
        if include_shared and _has_any(text, info["shared"]):
            sc += 0.5
        forb_hits = _count_any(text, info["forbidden"])
        if forb_hits and sc > 0:
            sc = max(0.0, sc - forb_hits * 0.5)
        scores[tid] = sc
    return scores


def _pick_secondary_resume(
    primary: str,
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
    role_info: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    track_kw, tie_order = _sync_selector_profile()
    valid_resumes = get_valid_resumes()
    info = role_info or classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)
    sec_cat = info.get("secondary_category")
    if sec_cat in valid_resumes and sec_cat != primary:
        return sec_cat

    req_list = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    pref_list = (structured_data.get("preferred_skills") or []) + (structured_data.get("secondary_skills") or [])
    combined = _strip_ai_noise(
        f"{job_role} {structured_data.get('role', '')} {' '.join(map(str, req_list))} {' '.join(map(str, pref_list))}"
    ).lower()

    scores = _score_tracks(combined, track_kw, include_shared=True)
    others = [(k, v) for k, v in scores.items() if k != primary and v > 0]
    if not others:
        return None
    others.sort(key=lambda kv: (-kv[1], tie_order.index(kv[0]) if kv[0] in tie_order else 999))
    return others[0][0]


def select_resume_deterministically(
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
    role_category: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """Deterministic content-aligned resume selector returning (primary, secondary) dynamically from `tracks.json`."""
    track_kw, tie_order = _sync_selector_profile()
    valid_resumes = get_valid_resumes()
    role_info = classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)

    if role_category in valid_resumes:
        primary = role_category
    elif role_info.get("category") in valid_resumes:
        primary = role_info["category"]
    else:
        req_list = [
            str(x).strip()
            for x in (structured_data.get("required_core_skills") or structured_data.get("core_skills") or [])
            if str(x).strip()
        ]
        title_clean = _strip_ai_noise(f"{job_role} {structured_data.get('role', '')}").lower()
        req_text = _strip_ai_noise(" ".join(req_list)).lower()
        body_text = _strip_ai_noise((raw_text or "")[:3000]).lower()
        probe = f"{title_clean} {req_text} {body_text if not req_list else ''}"
        scores = _score_tracks(probe, track_kw, include_shared=False)
        primary = max(tie_order, key=lambda k: (scores.get(k, 0.0), -tie_order.index(k)))

    secondary = _pick_secondary_resume(
        primary,
        structured_data,
        job_role=job_role,
        raw_text=raw_text,
        role_info=role_info,
    )
    return primary, secondary
