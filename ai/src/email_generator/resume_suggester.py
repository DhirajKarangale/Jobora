"""Deterministic resume recommendation for Email Generator when a JD is provided."""

from __future__ import annotations

from typing import Any, Dict, Optional

from agents.resume_selection.selector import select_resume_deterministically
from shared.job_parsing import VALID_RESUMES
from shared.role_classifier import classify_job_role
from utils.profile_parser import get_verified_resume_files

_TRACK_LABELS: Dict[str, str] = {
    "AI": "AI / Agentic AI Resume",
    "MERN": "Full-Stack / MERN Resume",
    "Java": "Java / Spring Boot Resume",
}


def suggest_resume_for_jd(jd_text: str, role: str = "") -> Optional[Dict[str, Any]]:
    """Return the most relevant content-verified resume for the provided JD.

    Returns None when no JD text is provided.
    """
    clean_jd = (jd_text or "").strip()
    if not clean_jd:
        return None

    clean_role = (role or "").strip()
    role_info = classify_job_role({}, job_role=clean_role, raw_text=clean_jd)
    category = role_info.get("category")

    primary, secondary = select_resume_deterministically(
        {},
        job_role=clean_role,
        raw_text=clean_jd,
        role_category=category if category in VALID_RESUMES else None,
    )

    verified_files = get_verified_resume_files()
    primary_entry = verified_files.get(primary)
    primary_filename = primary_entry[0] if primary_entry else f"Resume_DhirajKarangale_{primary}.txt"

    secondary_filename: Optional[str] = None
    if secondary and secondary != primary:
        sec_entry = verified_files.get(secondary)
        secondary_filename = sec_entry[0] if sec_entry else f"Resume_DhirajKarangale_{secondary}.txt"
    else:
        secondary = None

    reason = str(role_info.get("reason") or "").strip()
    if not reason:
        reason = f"Best aligned with the {_TRACK_LABELS.get(primary, primary)} track based on the JD."

    return {
        "track": primary,
        "label": _TRACK_LABELS.get(primary, primary),
        "filename": primary_filename,
        "secondaryTrack": secondary,
        "secondaryFilename": secondary_filename,
        "confidence": str(role_info.get("confidence") or "MEDIUM").upper(),
        "reason": reason,
    }
