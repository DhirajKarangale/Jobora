"""Backward-compatible re-export shim for matching and optimization prompts."""

from agents.resume_matching.prompts import get_resume_matching_prompt  # noqa: F401
from agents.resume_optimization.prompts import (  # noqa: F401
    get_one_page_content_condense_prompt,
    get_resume_rules_repair_prompt,
    get_resume_slot_optimization_prompt,
)
from shared.resume_analysis import _build_full_job_payload, _compact_jd_text  # noqa: F401

__all__ = [
    "_build_full_job_payload",
    "_compact_jd_text",
    "get_one_page_content_condense_prompt",
    "get_resume_matching_prompt",
    "get_resume_rules_repair_prompt",
    "get_resume_slot_optimization_prompt",
]
