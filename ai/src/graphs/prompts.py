"""Backward-compatible re-export shim for agent prompts."""

from agents.eligibility.prompts import (  # noqa: F401
    _trim_jd_smart,
    get_eligibility_prompt,
    get_structuring_prompt,
)
from agents.resume_selection.prompts import get_resume_selection_prompt  # noqa: F401

__all__ = [
    "_trim_jd_smart",
    "get_eligibility_prompt",
    "get_resume_selection_prompt",
    "get_structuring_prompt",
]
