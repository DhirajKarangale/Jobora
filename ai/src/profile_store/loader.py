"""Thread-safe, mtime + SHA-256 cached loader for `profile/`."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from profile_store.models import (
    AchievementsProfile,
    AutoApplyRulesProfile,
    CommunicationRulesProfile,
    EducationProfile,
    ExperienceProfile,
    IdentityProfile,
    JobRulesProfile,
    PreferencesProfile,
    PrivateProfile,
    ProfileBundle,
    ProjectsProfile,
    ResumeLayoutRulesProfile,
    SkillsProfile,
    TracksProfile,
    WorkflowPoliciesProfile,
)
from profile_store.paths import get_manifest_path, get_profile_root

_LOCK = threading.RLock()
_CACHE: Dict[str, Any] = {
    "root": None,
    "sig": None,
    "bundle": None,
}


def _file_sig(path: Path) -> Tuple[str, int, int]:
    try:
        st = os.stat(path)
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(path), -1, -1)


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Profile file missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _compute_manifest_paths(root: Path, manifest: Dict[str, Any]) -> List[Path]:
    paths: List[Path] = [root / "manifest.json"]
    files = manifest.get("files") or {}
    for group_name in ("core", "rules"):
        group = files.get(group_name) or {}
        for rel in group.values():
            if isinstance(rel, str):
                paths.append(root / rel)
    tpls = files.get("templates") or {}
    master_rel = tpls.get("master_template")
    if isinstance(master_rel, str) and master_rel.strip():
        paths.append(root / master_rel)
    resume_map = tpls.get("resume") or {}
    seen: set[Path] = set(paths)
    for rel in resume_map.values():
        if isinstance(rel, str):
            p = root / rel
            if p not in seen:
                seen.add(p)
                paths.append(p)
    # Dynamically discover every track template from rules/tracks.json (single source of truth).
    tracks_rel = (files.get("rules") or {}).get("tracks")
    if isinstance(tracks_rel, str):
        tracks_path = root / tracks_rel
        if tracks_path.is_file():
            try:
                tracks_data = json.loads(tracks_path.read_text(encoding="utf-8"))
                for spec in (tracks_data.get("tracks") or {}).values():
                    rel = spec.get("resume_template") if isinstance(spec, dict) else None
                    if isinstance(rel, str) and rel.strip():
                        p = root / rel
                        if p not in seen:
                            seen.add(p)
                            paths.append(p)
            except Exception:
                pass
    return paths


def _sha256_bundle(root: Path, paths: List[Path]) -> str:
    """Compute a cross-language canonical SHA-256 over POSIX relative paths and raw file bytes."""
    h = hashlib.sha256()
    keyed = sorted(
        ((p.resolve().relative_to(root.resolve()).as_posix(), p) for p in paths),
        key=lambda item: item[0],
    )
    for rel, p in keyed:
        h.update(rel.encode("utf-8"))
        h.update(b"\n")
        if p.is_file():
            h.update(p.read_bytes())
        else:
            h.update(b"<MISSING>")
        h.update(b"\n")
    return h.hexdigest()


def load_profile_bundle(force_reload: bool = False) -> ProfileBundle:
    """Load and validate the complete `profile/` bundle with hot-reload caching."""
    with _LOCK:
        root = get_profile_root()
        manifest_path = get_manifest_path()
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Profile manifest not found at: {manifest_path}")

        manifest = _read_json(manifest_path)
        tracked_paths = _compute_manifest_paths(root, manifest)
        sig = tuple(_file_sig(p) for p in tracked_paths)

        if (
            not force_reload
            and _CACHE["root"] == str(root)
            and _CACHE["sig"] == sig
            and _CACHE["bundle"] is not None
        ):
            return _CACHE["bundle"]

        files = manifest["files"]
        core = files["core"]
        rules = files["rules"]

        md_path = root / rules["resume_creation_rules_md"]
        if not md_path.is_file():
            raise FileNotFoundError(f"Resume creation rules markdown missing: {md_path}")

        bundle = ProfileBundle(
            root=str(root),
            profile_hash=_sha256_bundle(root, tracked_paths),
            manifest=manifest,
            identity=IdentityProfile.model_validate(_read_json(root / core["identity"])),
            private=PrivateProfile.model_validate(_read_json(root / core["private"])),
            experience=ExperienceProfile.model_validate(_read_json(root / core["experience"])),
            projects=ProjectsProfile.model_validate(_read_json(root / core["projects"])),
            skills=SkillsProfile.model_validate(_read_json(root / core["skills"])),
            education=EducationProfile.model_validate(_read_json(root / core["education"])),
            achievements=AchievementsProfile.model_validate(_read_json(root / core["achievements"])),
            preferences=PreferencesProfile.model_validate(_read_json(root / core["preferences"])),
            job_rules=JobRulesProfile.model_validate(_read_json(root / rules["job_rules"])),
            tracks=TracksProfile.model_validate(_read_json(root / rules["tracks"])),
            auto_apply_rules=AutoApplyRulesProfile.model_validate(_read_json(root / rules["auto_apply_rules"])),
            communication_rules=CommunicationRulesProfile.model_validate(_read_json(root / rules["communication_rules"])),
            resume_layout_rules=ResumeLayoutRulesProfile.model_validate(_read_json(root / rules["resume_layout_rules"])),
            workflow_policies=WorkflowPoliciesProfile.model_validate(_read_json(root / rules["workflow_policies"])),
            resume_creation_rules_md=md_path.read_text(encoding="utf-8").strip(),
        )
        _CACHE["root"] = str(root)
        _CACHE["sig"] = sig
        _CACHE["bundle"] = bundle
        return bundle


def reload_profile() -> ProfileBundle:
    """Force reload from disk (bypassing cache)."""
    return load_profile_bundle(force_reload=True)


def get_profile_hash() -> str:
    return load_profile_bundle().profile_hash


def get_master_resume_template_path(bundle: Optional[ProfileBundle] = None) -> Path:
    b = bundle or load_profile_bundle()
    rel = (
        b.resume_layout_rules.master_template
        or (b.manifest.get("files", {}).get("templates") or {}).get("master_template")
        or "templates/resume/master_template.tex"
    )
    return Path(b.root) / rel


def get_resume_template_path(track: str, bundle: Optional[ProfileBundle] = None) -> Path:
    b = bundle or load_profile_bundle()
    spec = b.tracks.tracks.get(track)
    if not spec:
        raise KeyError(f"Unknown track '{track}'. Valid tracks: {list(b.tracks.tracks)}")
    return Path(b.root) / spec.resume_template


def get_all_resume_template_paths(bundle: Optional[ProfileBundle] = None) -> Dict[str, Path]:
    b = bundle or load_profile_bundle()
    return {
        tid: Path(b.root) / spec.resume_template
        for tid, spec in sorted(b.tracks.tracks.items(), key=lambda kv: kv[1].priority)
    }


def clear_profile_cache() -> None:
    with _LOCK:
        _CACHE["root"] = None
        _CACHE["sig"] = None
        _CACHE["bundle"] = None
