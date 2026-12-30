"""Conservative pre-LLM triage filter to skip obvious non-target jobs at zero token cost."""

from __future__ import annotations

import re
from typing import Optional, Tuple

from profile_store import load_profile_bundle
from profile_store.computed import get_employment_type_policy, is_blacklisted_company
from shared.job_parsing import (
    _CANDIDATE_TITLE_TRACK_RE,
    _RAW_EXP_SKIP_SENTENCE_RE,
    _clean_portal_role,
)

_NEGATION_RE = re.compile(r"(?:\bno\s+|\bnot\s+|\bnon[-\s]+|\bexcluding\s+|\bwithout\s+|\bexcept\s+)$", re.IGNORECASE)
_OR_SEP_RE = re.compile(r"/|\bor\b|,", re.IGNORECASE)
_HIGH_YOE_RE = re.compile(
    r"(?:requires?|minimum|at\s+least|must\s+have|experience\s*[:\-]?)\s+(?:of\s+)?(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b"
    r"|\b(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant|work|professional|software|hands-on|industry|production)\s+experience\b",
    re.IGNORECASE,
)


def _load_triage_rules() -> Tuple[Tuple[Tuple[str, str], ...], float, float]:
    bundle = load_profile_bundle()
    patterns = list(
        (r.pattern, r.label)
        for r in bundle.job_rules.pre_llm_triage.hard_skip_title_patterns
    )
    # Dynamically reject disallowed employment types from preferences.employment_types + employment_type_catalog.
    emp_pol = get_employment_type_policy(bundle, track=None)
    disallowed_aliases = sorted(
        {a for info in emp_pol["disallowed_types"].values() for a in info["aliases"] if a.strip()},
        key=len,
        reverse=True,
    )
    if disallowed_aliases:
        alt = "|".join(re.escape(a).replace(r"\ ", r"[\s-]?").replace(r"\-", r"[\s-]?") for a in disallowed_aliases)
        patterns.append((rf"\b(?:{alt})\b", "employment-type"))
    ep = bundle.job_rules.experience_policy
    return tuple(patterns), float(ep.pre_llm_yoe_cutoff), float(ep.pre_llm_yoe_max)


def pre_llm_triage(job_role: str, raw_text: str, company: str = "") -> Optional[Tuple[str, str]]:
    """Return `(category, reason)` to reject obvious non-target jobs before any LLM call, else `None`."""
    if company and is_blacklisted_company(company):
        return ("OTHER", f"Pre-LLM triage rejected blacklisted company '{company}'.")
    hard_skip_patterns, pre_llm_yoe_cutoff, pre_llm_yoe_max = _load_triage_rules()
    cleaned_role = _clean_portal_role(job_role)
    if cleaned_role:
        role_low = cleaned_role.lower()
        has_or_candidate = bool(_OR_SEP_RE.search(role_low) and _CANDIDATE_TITLE_TRACK_RE.search(role_low))
        for pat, label in hard_skip_patterns:
            m = re.search(pat, role_low)
            if not m:
                continue
            prefix = role_low[max(0, m.start() - 20) : m.start()]
            if _NEGATION_RE.search(prefix):
                continue
            if has_or_candidate and label not in ("employment-type", "seniority", "management"):
                continue
            return (
                "OTHER",
                f"Pre-LLM triage rejected title '{cleaned_role}' (matched '{m.group(0).strip()}', rule={label}).",
            )

    if raw_text:
        for sent in re.split(r"[\n.;!?]+", raw_text[:3000]):
            s = sent.strip()
            if not s or _RAW_EXP_SKIP_SENTENCE_RE.search(s):
                continue
            m = _HIGH_YOE_RE.search(s)
            if not m:
                continue
            num_str = m.group(1) or m.group(2)
            try:
                years = float(num_str)
            except (TypeError, ValueError):
                continue
            if pre_llm_yoe_cutoff <= years <= pre_llm_yoe_max:
                return (
                    "OTHER",
                    f"Pre-LLM triage rejected JD requiring {years:g}+ years experience ('{s[:120]}').",
                )

    return None
