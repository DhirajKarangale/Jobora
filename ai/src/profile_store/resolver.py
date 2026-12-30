"""Safe `$ref` resolver with an explicit `MISSING_FIELD` sentinel (never fabricates values)."""

from __future__ import annotations

import datetime
import re
from typing import Any, Optional

from profile_store.computed import (
    compute_compensation_displays,
    compute_current_employer,
    compute_education_summary,
    compute_experience_summary,
    compute_featured_project,
    compute_tech_stack_summary,
    compute_work_authorized_home,
)
from profile_store.loader import load_profile_bundle
from profile_store.models import ProfileBundle


class _MissingFieldType:
    """Explicit sentinel indicating a profile field is missing or null."""

    def __repr__(self) -> str:
        return "<MISSING_FIELD>"

    def __bool__(self) -> bool:
        return False


MISSING_FIELD = _MissingFieldType()

_INDEX_RE = re.compile(r"^([a-zA-Z0-9_]+)\[(\d+)\]$")


def _format_iso_date(iso_str: str, fmt: str) -> str:
    dt = datetime.date.fromisoformat(iso_str)
    if fmt == "ddmmyyyy":
        return dt.strftime("%d/%m/%Y")
    if fmt == "mmddyyyy":
        return dt.strftime("%m/%d/%Y")
    return iso_str


def resolve_ref(
    ref: str,
    bundle: Optional[ProfileBundle] = None,
    as_of: Optional[datetime.date] = None,
) -> Any:
    """Resolve a dotted profile path or `computed.*` pointer; returns `MISSING_FIELD` if missing."""
    b = bundle or load_profile_bundle()
    clean_ref = (ref or "").strip()
    if not clean_ref:
        return MISSING_FIELD

    # Handle computed references explicitly
    if clean_ref.startswith("computed."):
        parts = clean_ref.split(".")
        if parts[1] == "experience":
            exp = compute_experience_summary(b, as_of=as_of)
            val = exp.get(parts[2]) if len(parts) >= 3 else exp
            return MISSING_FIELD if val is None else val
        if parts[1] == "current_employer":
            cur = next((r.company for r in b.experience.roles if r.is_current), None)
            return MISSING_FIELD if cur is None else cur
        if parts[1] == "compensation":
            comp = compute_compensation_displays(b)
            val = comp.get(parts[2]) if len(parts) >= 3 else comp
            return MISSING_FIELD if val is None else val
        if parts[1] == "education":
            es = compute_education_summary(b)
            if len(parts) >= 3 and parts[2] in ("graduation_year", "degree_option_default", "has_bachelor", "has_postgrad"):
                val = es.get(parts[2])
                return MISSING_FIELD if val is None else val
            return MISSING_FIELD
        if parts[1] == "declarations" and len(parts) >= 3 and parts[2] == "work_authorized_home":
            return compute_work_authorized_home(b)
        if parts[1] == "projects" and len(parts) >= 3:
            fp = compute_featured_project(b)
            key_map = {"featured_summary": "summary", "featured_short": "short", "featured_title": "title"}
            val = fp.get(key_map.get(parts[2], ""))
            return MISSING_FIELD if val is None else val
        if parts[1] == "skills" and len(parts) >= 3:
            ts = compute_tech_stack_summary(b)
            key_map = {"tech_stack_summary": "summary", "tech_stack_short": "short", "tech_stack_top": "top"}
            val = ts.get(key_map.get(parts[2], ""))
            return MISSING_FIELD if val is None else val
        return MISSING_FIELD

    # Handle date format suffixes cleanly
    date_fmt = None
    if clean_ref.endswith(".ddmmyyyy"):
        date_fmt = "ddmmyyyy"
        clean_ref = clean_ref[: -len(".ddmmyyyy")]
    elif clean_ref.endswith(".mmddyyyy"):
        date_fmt = "mmddyyyy"
        clean_ref = clean_ref[: -len(".mmddyyyy")]

    tokens = clean_ref.split(".")
    root_name = tokens[0]
    if not hasattr(b, root_name):
        return MISSING_FIELD
    cur: Any = getattr(b, root_name)
    for tok in tokens[1:]:
        m = _INDEX_RE.match(tok)
        if m:
            attr, idx = m.group(1), int(m.group(2))
            cur = _step(cur, attr)
            if cur is MISSING_FIELD or not isinstance(cur, (list, tuple)) or idx >= len(cur):
                return MISSING_FIELD
            cur = cur[idx]
        else:
            cur = _step(cur, tok)
            if cur is MISSING_FIELD:
                return MISSING_FIELD

    if cur is None:
        return MISSING_FIELD
    if date_fmt and isinstance(cur, str):
        try:
            return _format_iso_date(cur, date_fmt)
        except ValueError:
            return MISSING_FIELD
    return cur


def _step(obj: Any, key: str) -> Any:
    if obj is None:
        return MISSING_FIELD
    if isinstance(obj, dict):
        return obj[key] if key in obj else MISSING_FIELD
    if hasattr(obj, key):
        return getattr(obj, key)
    return MISSING_FIELD
