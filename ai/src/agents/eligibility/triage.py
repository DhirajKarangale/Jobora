"""Conservative pre-LLM triage filter to skip obvious non-target jobs at zero token cost."""

from __future__ import annotations

import re
from typing import Optional, Tuple

from shared.job_parsing import (
    _CANDIDATE_TITLE_TRACK_RE,
    _RAW_EXP_SKIP_SENTENCE_RE,
    _clean_portal_role,
)

# Strictly unambiguous non-target titles (checked ONLY when title lacks OR-paired candidate tracks).
_HARD_SKIP_TITLE_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\bphp\b", "php"),
    (r"\blaravel\b", "laravel"),
    (r"\bwordpress\b", "wordpress"),
    (r"\bdrupal\b", "drupal"),
    (r"\bmagento\b", "magento"),
    (r"\bsalesforce\b", "salesforce"),
    (r"\bservicenow\b", "servicenow"),
    (r"\bshopify\b", "shopify"),
    (r"\bsharepoint\b", "sharepoint"),
    (r"\b(?:sap|abap)\b", "sap"),
    (r"\buipath\b", "uipath"),
    (r"\brpa\b", "rpa"),
    (r"\b(?:flutter|swift|objective-c|xamarin|maui)\b", "mobile-native"),
    (r"\b(?:ios|android)\s+(?:developer|engineer|lead|architect)\b", "mobile-native"),
    (r"\b(?:unity(?:3d)?|unreal(?:\s+engine)?|godot|blender)\b", "game-3d"),
    (r"\b(?:solidity|web3|blockchain)\s+(?:developer|engineer)\b", "web3"),
    (r"\b(?:qa\s+engineer|sdet|test\s+engineer|manual\s+tester)\b", "qa"),
    (r"\b(?:intern|internship|trainee|apprentice|apprenticeship|co[\s-]?op)\b", "non-full-time"),
    (r"\b(?:part[\s-]?time|freelance|freelancer|contractor)\b", "non-full-time"),
    (r"\b(?:director|vp|vice\s+president|head\s+of|principal|distinguished|fellow)\b", "seniority"),
    (r"\b(?:engineering\s+manager|delivery\s+manager|project\s+manager|program\s+manager|product\s+manager)\b", "management"),
)

_NEGATION_RE = re.compile(r"(?:\bno\s+|\bnot\s+|\bnon[-\s]+|\bexcluding\s+|\bwithout\s+|\bexcept\s+)$", re.IGNORECASE)
_OR_SEP_RE = re.compile(r"/|\bor\b|,", re.IGNORECASE)
_HIGH_YOE_RE = re.compile(
    r"(?:requires?|minimum|at\s+least|must\s+have|experience\s*[:\-]?)\s+(?:of\s+)?(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b"
    r"|\b(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant|work|professional|software|hands-on|industry|production)\s+experience\b",
    re.IGNORECASE,
)
# Conservative cutoff: well above the 5-year hard ceiling in rules_config.json so borderline jobs still hit the LLM.
_PRE_LLM_YOE_CUTOFF = 7.0


def pre_llm_triage(job_role: str, raw_text: str) -> Optional[Tuple[str, str]]:
    """Return `(category, reason)` to reject obvious non-target jobs before any LLM call, else `None`."""
    cleaned_role = _clean_portal_role(job_role)
    if cleaned_role:
        role_low = cleaned_role.lower()
        has_or_candidate = bool(_OR_SEP_RE.search(role_low) and _CANDIDATE_TITLE_TRACK_RE.search(role_low))
        for pat, label in _HARD_SKIP_TITLE_PATTERNS:
            m = re.search(pat, role_low)
            if not m:
                continue
            prefix = role_low[max(0, m.start() - 20) : m.start()]
            if _NEGATION_RE.search(prefix):
                continue
            # Never skip titles that pair an off-track term with AI/React/Node/Java (e.g., "Java / PHP").
            if has_or_candidate and label not in ("non-full-time", "seniority", "management"):
                continue
            # Preserve AI flexibility for "Principal" / "Director" only? No — rules_config hard-rejects those for ALL tracks.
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
            if _PRE_LLM_YOE_CUTOFF <= years <= 25.0:
                return (
                    "OTHER",
                    f"Pre-LLM triage rejected JD requiring {years:g}+ years experience ('{s[:120]}').",
                )

    return None
