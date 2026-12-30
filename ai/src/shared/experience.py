import re
from typing import Any, Dict, Optional, Tuple

from shared.job_parsing import (
    _PLACEHOLDER_ROLES,
    _RAW_EXP_SKIP_SENTENCE_RE,
    _clean_string_list,
)

def _is_valid_exp_years(val: Optional[float]) -> bool:
    from profile_store import load_profile_bundle
    max_yoe = float(load_profile_bundle().job_rules.experience_policy.pre_llm_yoe_max)
    return val is not None and 0.0 <= val <= max_yoe


def _to_optional_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if val >= 0 else None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "n/a", "not provided"):
        return None
    try:
        v = float(s)
        return v if v >= 0 else None
    except ValueError:
        return None


def _parse_exp_phrase(phrase: str) -> Tuple[Optional[float], Optional[float]]:
    """Parse an experience string into (min_years, max_years), normalizing months & 'up to X'.

    Rejects calendar years (e.g. '2022-2024', 'Batch 2024') and non-experience numbers
    (e.g. 'CTC 15 LPA', '3-5 weeks') by requiring explicit units or strict bare ranges <= 25.
    """
    if not phrase:
        return None, None
    s = phrase.strip().lower()
    if not s or s in ("not provided", "none", "null", "n/a", "na"):
        return None, None

    # Strip parenthetical/trailing preferred clauses like "1-2 yrs (preferred 5+ yrs)"
    s = re.sub(r"\([^)]*(?:preferred|bonus|desired|plus|ideal)[^)]*\)", " ", s)
    s = re.split(r"[;,]\s*(?:preferred|desired|bonus|plus|ideal)", s)[0].strip()

    # Months handling (e.g. "24 months", "18-36 months", "18 to 36 months", "6+ months")
    m_range = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*(?:months?|mos?)\b", s)
    if m_range:
        lo = round(float(m_range.group(1)) / 12.0, 2)
        hi = round(float(m_range.group(2)) / 12.0, 2)
        if _is_valid_exp_years(lo) and _is_valid_exp_years(hi) and lo <= hi:
            return lo, hi
        return None, None

    m_single = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:months?|mos?)\b", s)
    if m_single and not re.search(r"\b(?:years?|yrs?)\b", s):
        val = round(float(m_single.group(1)) / 12.0, 2)
        if not _is_valid_exp_years(val):
            return None, None
        if re.search(r"\b(?:up\s+to|max(?:imum)?|under|less\s+than)\b", s):
            return 0.0, val
        is_open_ended = "+" in m_single.group(0) or bool(
            re.search(r"\b(?:min(?:imum)?|at\s+least|over|more\s+than)\b", s)
        )
        return val, None if is_open_ended else val

    # "Up to X years", "max X years", "under X years", "less than X years" (or strict bare "up to 5")
    m_upto = re.search(
        r"\b(?:up\s+to|max(?:imum)?|under|less\s+than)\s+(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\b",
        s,
    ) or re.match(
        r"^(?:up\s+to|max(?:imum)?|under|less\s+than)\s+(\d+(?:\.\d+)?)$",
        s,
    )
    if m_upto:
        val = float(m_upto.group(1))
        return (0.0, val) if _is_valid_exp_years(val) else (None, None)

    # "X - Y years", "X to Y years", "X or Y years" (or strict bare "0-5")
    y_range = re.search(
        r"(\d+(?:\.\d+)?)\s*\+?\s*(?:-|–|—|to|or)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b",
        s,
    ) or re.match(
        r"^(\d+(?:\.\d+)?)\s*\+?\s*(?:-|–|—|to|or)\s*(\d+(?:\.\d+)?)\s*\+?$",
        s,
    )
    if y_range:
        lo, hi = float(y_range.group(1)), float(y_range.group(2))
        if _is_valid_exp_years(lo) and _is_valid_exp_years(hi) and lo <= hi:
            return lo, hi
        return None, None

    # "X+ years" / "minimum X years" / "at least X years" (or strict bare "3+" / "2")
    y_min = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b", s) or re.match(
        r"^(?:(?:min(?:imum)?|at\s+least|over|more\s+than)\s+)?(\d+(?:\.\d+)?)\s*\+?$",
        s,
    )
    if y_min:
        val = float(y_min.group(1))
        if not _is_valid_exp_years(val):
            return None, None
        is_open_ended = "+" in y_min.group(0) or bool(
            re.search(r"\b(?:min(?:imum)?|at\s+least|over|more\s+than)\b", s)
        )
        return val, None if is_open_ended else val

    return None, None


def _extract_exp_years_range(
    structured_data: Dict[str, Any],
    raw_text: str = "",
) -> Tuple[Optional[float], Optional[float], str]:
    """Return (min_years, max_years, source_phrase) strictly for REQUIRED experience."""
    s_min = _to_optional_float(structured_data.get("required_min_exp_years"))
    s_max = _to_optional_float(structured_data.get("required_max_exp_years"))
    if not _is_valid_exp_years(s_min):
        s_min = None
    if not _is_valid_exp_years(s_max):
        s_max = None
    if s_min is not None and s_max is not None and s_max < s_min:
        s_max = None

    exp_str = str(structured_data.get("experience", "") or "").strip()

    # Guard against LLM accidentally copying raw month counts (e.g. "24 months" -> 24)
    if (
        exp_str
        and re.search(r"\b(?:months?|mos?)\b", exp_str, re.IGNORECASE)
        and not re.search(r"\b(?:years?|yrs?)\b", exp_str, re.IGNORECASE)
    ):
        p_min, p_max = _parse_exp_phrase(exp_str)
        if p_min is not None:
            return p_min, p_max, exp_str

    # Guard against "Up to 5 years" being turned into min=5 by LLM
    if exp_str and re.search(r"\b(?:up\s+to|max(?:imum)?|under|less\s+than)\b", exp_str, re.IGNORECASE):
        p_min, p_max = _parse_exp_phrase(exp_str)
        if p_min is not None:
            return p_min, p_max, exp_str

    if s_min is not None:
        return s_min, s_max, exp_str or f"{s_min:g}+ years"

    if exp_str:
        p_min, p_max = _parse_exp_phrase(exp_str)
        if p_min is not None:
            return p_min, p_max, exp_str

    if s_max is not None:
        return 0.0, s_max, exp_str or f"up to {s_max:g} years"

    # Fallback: scan cleaned/raw text conservatively, skipping preferred/company-age lines
    if raw_text:
        sentences = re.split(r"[\n.;!?]+", raw_text[:8000])
        range_patterns = [
            re.compile(
                r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b",
                re.IGNORECASE,
            ),
        ]
        req_patterns = [
            re.compile(
                r"(?:requires?|minimum|at\s+least|experience\s*[:\-]?)\s+(?:of\s+)?(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)(?:\s+(?:of\s+)?(?:relevant|work|professional|software|hands-on|industry|production)\s+experience)?",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant|work|professional|software|hands-on|industry|production)?\s*experience",
                re.IGNORECASE,
            ),
        ]
        for sent in sentences:
            sent_c = sent.strip()
            if not sent_c or _RAW_EXP_SKIP_SENTENCE_RE.search(sent_c):
                continue
            for rpat in range_patterns:
                rm = rpat.search(sent_c)
                if rm:
                    lo, hi = float(rm.group(1)), float(rm.group(2))
                    if _is_valid_exp_years(lo) and _is_valid_exp_years(hi) and lo <= hi:
                        return lo, hi, rm.group(0)
            for pat in req_patterns:
                m = pat.search(sent_c)
                if m:
                    val = float(m.group(1))
                    if _is_valid_exp_years(val):
                        return val, None, m.group(0)

    return None, None, ""


def _normalize_structured_data(structured_dict: Dict[str, Any], job_role: str = "") -> Dict[str, Any]:
    out = dict(structured_dict)

    # Support both new required_core_skills and legacy core_skills seamlessly
    req_core = _clean_string_list(out.get("required_core_skills"))
    legacy_core = _clean_string_list(out.get("core_skills"))
    merged_core = req_core if req_core else legacy_core
    out["required_core_skills"] = merged_core
    out["core_skills"] = merged_core  # Keep mirrored for existing frontend modals
    out["preferred_skills"] = _clean_string_list(out.get("preferred_skills"))
    out["secondary_skills"] = _clean_string_list(out.get("secondary_skills"))
    out["responsibilities"] = _clean_string_list(out.get("responsibilities"))
    out["extra"] = _clean_string_list(out.get("extra"))

    extracted_role = str(out.get("role") or "").strip()
    if job_role and (not extracted_role or extracted_role.lower() in _PLACEHOLDER_ROLES):
        out["role"] = job_role

    min_y, max_y, _ = _extract_exp_years_range(out, raw_text="")
    if min_y is not None:
        out["required_min_exp_years"] = min_y
    if max_y is not None:
        out["required_max_exp_years"] = max_y

    return out
