"""Centralized path resolution for the repo-root `profile/` directory."""

from __future__ import annotations

import os
from pathlib import Path


def get_repo_root() -> Path:
    """Return `E:\\FullStack\\Jobora` (3 levels above `ai/src/profile_store/paths.py`)."""
    return Path(__file__).resolve().parents[3]


def get_profile_root() -> Path:
    """Return the active profile root (`JOBORA_PROFILE_DIR` override or `<repo>/profile`)."""
    override = os.environ.get("JOBORA_PROFILE_DIR", "").strip()
    if override:
        return Path(override).resolve()
    return (get_repo_root() / "profile").resolve()


def get_core_dir() -> Path:
    return get_profile_root() / "core"


def get_rules_dir() -> Path:
    return get_profile_root() / "rules"


def get_schemas_dir() -> Path:
    return get_profile_root() / "schemas"


def get_templates_dir() -> Path:
    return get_profile_root() / "templates" / "resume"


def get_generated_dir() -> Path:
    return get_profile_root() / "generated"


def get_manifest_path() -> Path:
    return get_profile_root() / "manifest.json"
