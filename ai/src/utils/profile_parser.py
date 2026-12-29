"""Backward-compatible profile adapter backed solely by `profile_store` (`<repo>/profile/`)."""

from __future__ import annotations

import logging
import os
import re
import threading
from typing import Any, Dict, List, Optional, Set, Tuple

from profile_store import (
    build_compact_profile_summary as _store_compact_summary,
    build_full_evidence_profile as _store_full_evidence,
    build_public_profile_markdown,
    compute_experience_summary,
    compute_owned_skill_index,
    get_generated_dir,
    get_profile_root,
    get_rules_dir,
    load_profile_bundle,
)
from utils.latex_cleaner import _strip_latex

logger = logging.getLogger(__name__)

PROFILE_DIR = str(get_profile_root())
PROFILE_PATH = str(get_generated_dir() / "profile_summary.md")
CONFIG_PATH = str(get_rules_dir() / "job_rules.json")

_CACHE_LOCK = threading.RLock()
_PROFILE_CACHE: Dict[str, Any] = {"hash": None, "parsed": None}


def _get_tracks_ordered():
    bundle = load_profile_bundle()
    return sorted(bundle.tracks.tracks.values(), key=lambda t: t.priority)


def get_canonical_resume_tracks() -> Tuple[str, ...]:
    return tuple(t.id for t in _get_tracks_ordered())


def get_resume_track_specs() -> Dict[str, Dict[str, Any]]:
    bundle = load_profile_bundle()
    specs: Dict[str, Dict[str, Any]] = {}
    for tid, t in bundle.tracks.tracks.items():
        deep = list(t.signals.get("deep_keywords") or [])
        core = list(t.signals.get("core_keywords") or [])
        specs[tid] = {
            "description": f"{t.display_name} ({t.tech_family_label})",
            "strong_signals": tuple(dict.fromkeys(deep + core + list(t.tech_family_keywords))),
            "required_signals": tuple((deep or core)[:3]),
            "forbidden_primary_signals": tuple(t.forbidden_primary_signals),
        }
    return specs


# Legacy module-level symbols kept dynamically populated for existing callers/tests.
CANONICAL_RESUME_TRACKS: Tuple[str, ...] = get_canonical_resume_tracks()
RESUME_TRACK_SPECS: Dict[str, Dict[str, Any]] = get_resume_track_specs()
RESUME_FILES: Dict[str, Tuple[str, str]] = {}


def load_rules_config() -> Dict[str, Any]:
    """Assemble legacy `rules_config` dict live from `profile/rules/{job_rules,tracks}.json` & `core/skills.json`."""
    bundle = load_profile_bundle()
    jr = bundle.job_rules
    exp = compute_experience_summary(bundle)
    role_tiers: Dict[str, Dict[str, Any]] = {}
    for tid, t in bundle.tracks.tracks.items():
        role_tiers[tid] = {
            "priority": t.priority,
            "experience_hard_ceiling_years": t.experience_policy.experience_hard_ceiling_years,
            "experience_senior_range_min": t.experience_policy.experience_senior_range_min,
            "experience_senior_range_max": t.experience_policy.experience_senior_range_max,
            "stretch_exp_threshold": t.experience_policy.stretch_exp_threshold,
            "core_skill_match_min_ratio": t.experience_policy.core_skill_match_min_ratio,
            "single_incompatible_min_ratio": t.experience_policy.single_incompatible_min_ratio,
            "allow_non_india_location": t.location_policy.allow_non_india_location,
            "allow_other_india_cities": t.location_policy.allow_other_india_cities,
            "other_india_city_is_stretch": t.location_policy.other_india_city_is_stretch,
            "allow_contract": t.allow_contract,
            "allow_stretch_seniority_titles": t.allow_stretch_seniority_titles,
            "flexible_adjacent_stacks": list(t.flexible_adjacent_stacks),
            "flexible_domains": list(t.flexible_domains),
        }

    return {
        "candidate_experience_years": exp["full_time_years_int"],
        "experience_hard_ceiling_years": jr.experience_policy.hard_ceiling_years,
        "experience_buffer_years": jr.experience_policy.buffer_years,
        "preferred_cities": list(bundle.preferences.locations.preferred_cities),
        "ai_relaxable_seniority_titles": list(jr.ai_relaxable_seniority_titles),
        "role_tiers": role_tiers,
        "seniority_hard_reject": list(jr.seniority_hard_reject),
        "compatible_domains": list(jr.compatible_domains),
        "incompatible_domains": list(jr.incompatible_domains),
        "incompatible_primary_stacks": list(jr.incompatible_primary_stacks),
        "generic_supporting_skills": list(bundle.skills.generic_supporting_skills),
        "core_skill_match_min_ratio": jr.core_skill_match_min_ratio,
        "skill_aliases": {k: list(v) for k, v in bundle.skills.skill_aliases.items()},
    }


def load_candidate_profile_text() -> str:
    """Return canonical PII-free public profile Markdown (cached by `profile_hash`)."""
    bundle = load_profile_bundle()
    with _CACHE_LOCK:
        if _PROFILE_CACHE.get("md_hash") == bundle.profile_hash and _PROFILE_CACHE.get("md_text"):
            return _PROFILE_CACHE["md_text"]
        text = build_public_profile_markdown(bundle)
        _PROFILE_CACHE["md_hash"] = bundle.profile_hash
        _PROFILE_CACHE["md_text"] = text
        return text


def get_verified_resume_files(
    profile_dir: Optional[str] = None,
) -> Dict[str, Tuple[str, str]]:
    """Return `{track: (relative_template_path, description)}` for all configured tracks."""
    bundle = load_profile_bundle()
    return {
        tid: (t.resume_template, f"{t.display_name} ({t.tech_family_label})")
        for tid, t in sorted(bundle.tracks.tracks.items(), key=lambda kv: kv[1].priority)
    }


def discover_verified_resumes(
    profile_dir: Optional[str] = None,
    *,
    force_refresh: bool = False,
) -> Tuple[Dict[str, Tuple[str, str]], Dict[str, Any]]:
    bundle = load_profile_bundle(force_reload=force_refresh)
    files = get_verified_resume_files(profile_dir)
    verification: Dict[str, Any] = {}
    root = str(get_profile_root())
    for tid, (rel_path, desc) in files.items():
        full_path = os.path.join(root, rel_path)
        exists = os.path.isfile(full_path)
        verification[tid] = {
            "filename": rel_path,
            "path": full_path,
            "exists": exists,
            "qualified": exists,
            "description": desc,
        }
    return files, verification


def _iter_resume_skill_lines(filepath: str) -> List[str]:
    if not os.path.isfile(filepath):
        return []
    with open(filepath, "r", encoding="utf-8") as f:
        raw = f.read()
    m = re.search(r"\\section\*?\{skills\}(.*?)(?=\\section\*?\{|\\end\{document\})", raw, re.S | re.I)
    if not m:
        return []
    items = re.findall(r"\\item\s+([^\n]+)", m.group(1))
    out: List[str] = []
    for item in items:
        clean = _strip_latex(item).strip()
        if clean:
            out.append(f"- {clean}")
    return out


def build_resume_profiles() -> Dict[str, str]:
    bundle = load_profile_bundle()
    root = str(get_profile_root())
    profiles: Dict[str, str] = {}
    for tid, t in sorted(bundle.tracks.tracks.items(), key=lambda kv: kv[1].priority):
        fp = os.path.join(root, t.resume_template)
        lines = _iter_resume_skill_lines(fp)
        skill_block = "\n".join(lines) if lines else f"- {t.tech_family_label}"
        profiles[tid] = (
            f"Track: {t.display_name} (Priority {t.priority})\n"
            f"Core focus: {t.tech_family_label}\n"
            f"Skills:\n{skill_block}"
        )
    return profiles


def build_compact_profile_summary(profile_text: str = "") -> str:
    return _store_compact_summary(load_profile_bundle())


def build_full_evidence_profile(profile_text: str = "") -> str:
    return _store_full_evidence(load_profile_bundle())


def _extract_resume_skills_by_track() -> Dict[str, Set[str]]:
    bundle = load_profile_bundle()
    by_track: Dict[str, Set[str]] = {tid: set() for tid in bundle.tracks.tracks}
    for sk in bundle.skills.owned_skills:
        for t in sk.track_tags:
            if t in by_track:
                by_track[t].add(sk.canonical.lower())
                by_track[t].update(a.lower() for a in sk.aliases)
    return by_track


def _extract_target_roles_from_bundle() -> Set[str]:
    bundle = load_profile_bundle()
    roles: Set[str] = set()
    for t in bundle.tracks.tracks.values():
        for r in t.target_roles:
            rl = r.lower().strip()
            if not rl:
                continue
            roles.add(rl)
            for kw in t.signals.get("role_keywords") or []:
                kw_l = str(kw).lower().strip()
                if kw_l:
                    roles.add(kw_l)
    return roles


def parse_candidate_profile() -> Dict[str, Any]:
    bundle = load_profile_bundle()
    with _CACHE_LOCK:
        if _PROFILE_CACHE["hash"] == bundle.profile_hash and _PROFILE_CACHE["parsed"] is not None:
            return _PROFILE_CACHE["parsed"]

        resume_files, resume_verification = discover_verified_resumes()
        RESUME_FILES.clear()
        RESUME_FILES.update(resume_files)

        skill_idx = compute_owned_skill_index(bundle)
        if skill_idx["conflicts"]:
            logger.warning(
                "Profile skill conflict between owned_skills and known_non_owned_skills: %s",
                skill_idx["conflicts"],
            )

        rules_config = load_rules_config()
        root = str(get_profile_root())
        exp_summary = compute_experience_summary(bundle)
        parsed = {
            "profile_hash": bundle.profile_hash,
            "profile_text": build_public_profile_markdown(bundle),
            "compact_profile": _store_compact_summary(bundle),
            "resume_profiles": build_resume_profiles(),
            "resume_file_map": {k: os.path.join(root, fn) for k, (fn, _) in resume_files.items()},
            "resume_verification": resume_verification,
            "resume_skills_by_track": _extract_resume_skills_by_track(),
            "candidate_experience": exp_summary["full_time_years_int"],
            "target_roles": _extract_target_roles_from_bundle(),
            "allowed_skills": set(skill_idx["aliases"]),
            "rules_config": rules_config,
        }
        _PROFILE_CACHE["hash"] = bundle.profile_hash
        _PROFILE_CACHE["parsed"] = parsed
        return parsed


RESUME_FILES.update(get_verified_resume_files())
