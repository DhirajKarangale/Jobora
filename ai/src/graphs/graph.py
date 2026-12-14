import html
import os
import re
import sys
import unicodedata
from typing import TypedDict, Dict, Any, List, Optional, Tuple
from langgraph.graph import StateGraph, START, END

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from utils.generic_llm import invoke_llm, AllTokensExhaustedException
from utils.profile_parser import (
    parse_candidate_profile,
    load_candidate_profile_text,
    load_clean_resumes,
    build_resume_profiles,
)
from graphs.prompts import (
    get_structuring_prompt,
    get_eligibility_prompt,
    get_resume_selection_prompt,
)

STRUCTURING_MODELS = [
    "qwen2_5",
    "llama3_3_70b",
    "deepseek_v3",
    "llama3",
    "hermes",
    "deepseek_r1_distill_llama_8b",
    "qwen2_5_7b",
    "phi3_mini",
    "gemma_7b",
    "zephyr",
]

ELIGIBILITY_MODELS = [
    "qwen2_5",
    "llama3_3_70b",
    "deepseek_v3",
    "llama3",
    "deepseek_r1_distill_llama_8b",
    "hermes",
    "mistral",
    "qwen2_5_7b",
    "phi3_mini",
    "gemma_7b",
    "zephyr",
]

VALID_RESUMES = ("AI", "Backend", "FullStack")

_PLACEHOLDER_ROLES = {
    "",
    "not provided",
    "none",
    "null",
    "n/a",
    "na",
    "no response insights available yet",
    "use ai to assess how you fit",
}

_INTERCHANGEABLE_BACKEND_LANGS = {
    "java", "python", "c++", "c#", "go", "golang", "ruby", "scala", "kotlin", "c"
}
_INTERCHANGEABLE_FRONTEND_FRAMEWORKS = {
    "react", "react.js", "reactjs", "angular", "vue", "vue.js", "svelte", "next.js", "nextjs"
}
_INTERCHANGEABLE_CLOUDS = {"aws", "azure", "gcp", "google cloud"}
_INTERCHANGEABLE_DBS = {"postgresql", "postgres", "mysql", "oracle", "sql server", "mssql", "mongodb", "dynamodb", "cassandra"}

_CANDIDATE_TITLE_TRACK_RE = re.compile(
    r"\b(?:java|spring(?:\s+boot)?|python|fastapi|node(?:\.js|js)?|express|nestjs|typescript|javascript|react(?:\.js|js)?|next\.js|nextjs|full[\s-]?stack|ai|genai|llm|agentic|rag)\b",
    re.IGNORECASE,
)

_FALSE_SUBSTRING_PREFIXES = (
    "salesforce", "servicenow", "shopify", "sharepoint", "apigee",
    "power bi", "power platform", "copilot studio", "databricks",
    "actian", "dynamics", "filemaker", "preevision", "uipath",
)

_TITLE_INCOMPATIBLE_PATTERNS = [
    r"\bphp\b",
    r"\blaravel\b",
    r"\bwordpress\b",
    r"\bdrupal\b",
    r"\bmagento\b",
    r"\b(?:dot\s*net|\.net|asp\.net)\b",
    r"(?<![a-z0-9])c#(?![a-z0-9])",
    r"\bruby(?:\s+on\s+rails)?\b",
    r"\bsalesforce\b",
    r"\bservicenow\b",
    r"\bshopify\b",
    r"\bsharepoint\b",
    r"\b(?:sap|abap)\b",
    r"\bfilemaker\b",
    r"\bpreevision\b",
    r"\bautosar\b",
    r"\bmaui\b",
    r"\bxamarin\b",
    r"\bflutter\b",
    r"\bios\b",
    r"\bswift\b",
    r"\bandroid\b",
    r"\bkotlin\b",
    r"(?<![a-z0-9])(?:c\+\+|cpp)(?![a-z0-9])",
    r"\brpa\b",
    r"\buipath\b",
    r"\bdata\s+engineer(?:s)?\b",
    r"\bdevops\b",
    r"\b(?:qa\s+engineer|sdet|test\s+engineer)\b",
    r"\bpartner\s+solutions\s+specialist\b",
]

_NEGATION_PREFIX_RE = r"(?:\bno\b|\bnot\b|\bnon[-\s]|\bexcluding\b|\bwithout\b|\bexcept\b)"
_PREFERRED_MARKER_RE = re.compile(
    r"\b(?:preferred|nice[\s-]*to[\s-]*have|good[\s-]*to[\s-]*have|bonus|optional|plus|desired|familiarity|exposure|advantage)\b",
    re.IGNORECASE,
)
_RAW_EXP_SKIP_SENTENCE_RE = re.compile(
    r"\b(?:preferred|desired|nice[\s-]*to[\s-]*have|bonus|plus|good[\s-]*to[\s-]*have|ideally|in\s+business|founded|established|history|serving|clients|customers|combined|equivalent|track\s+record)\b",
    re.IGNORECASE,
)
_STRICT_ARCHITECT_RE = re.compile(
    r"\b(?:enterprise|technical|principal|staff|chief|salesforce|erp)\s+architect\b",
    re.IGNORECASE,
)


class JDState(TypedDict):
    raw_text: str
    current_text: str
    job_role: str
    company: str
    structured_data: Dict[str, Any]
    profile_data: str
    eligibility_result: Dict[str, Any]


def load_candidate_profile() -> str:
    return load_candidate_profile_text()


def _clean_portal_role(role: Any) -> str:
    if not role:
        return ""
    cleaned = str(role).strip()
    if cleaned.lower() in _PLACEHOLDER_ROLES:
        return ""
    return cleaned


def _deterministic_clean_jd(raw_text: str) -> str:
    """Losslessly clean HTML/unicode artifacts and whitespace without risking LLM truncation."""
    if not raw_text or not raw_text.strip():
        return ""
    text = html.unescape(raw_text)
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", " ")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(?:p|div|li|h[1-6]|tr)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def run_llm_step(text: str, prompt: str, models: list[str]) -> str:
    if not text or not text.strip():
        return ""
    try:
        result = invoke_llm(models, prompt, parse_as_json=False)
        return result.strip() if result else text
    except AllTokensExhaustedException:
        raise
    except Exception as e:
        raise RuntimeError(f"LLM step failed: {str(e)}") from e


def run_llm_json_step(text: str, prompt: str, models: list[str]) -> Dict[str, Any]:
    if not text or not text.strip():
        return {}
    try:
        result = invoke_llm(models, prompt, parse_as_json=True)
        if isinstance(result, dict) and result:
            return result
        raise ValueError("LLM output did not return valid non-empty JSON dict.")
    except AllTokensExhaustedException:
        raise
    except Exception as e:
        raise RuntimeError(f"LLM JSON step failed: {str(e)}") from e


def _clean_string_list(val: Any) -> List[str]:
    if not isinstance(val, list):
        return []
    seen = set()
    out = []
    for item in val:
        s = str(item or "").strip()
        key = s.lower()
        if s and key not in seen:
            seen.add(key)
            out.append(s)
    return out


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
    """Parse an experience string into (min_years, max_years), normalizing months & 'up to X'."""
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
        return round(float(m_range.group(1)) / 12.0, 2), round(float(m_range.group(2)) / 12.0, 2)
    m_single = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:months?|mos?)\b", s)
    if m_single and not re.search(r"\b(?:years?|yrs?)\b", s):
        val = round(float(m_single.group(1)) / 12.0, 2)
        if re.search(r"\b(?:up\s+to|max(?:imum)?|under|less\s+than)\b", s):
            return 0.0, val
        return val, None if "+" in s else val

    # "Up to X years", "max X years", "under X years", "less than X years"
    m_upto = re.search(r"\b(?:up\s+to|max(?:imum)?|under|less\s+than)\s+(\d+(?:\.\d+)?)\s*(?:years?|yrs?)", s)
    if m_upto:
        return 0.0, float(m_upto.group(1))

    # "X - Y years", "X to Y years", "X or Y years"
    y_range = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to|or)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)?", s)
    if y_range:
        return float(y_range.group(1)), float(y_range.group(2))

    # "X+ years" / "minimum X years" / "at least X years"
    y_min = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)?", s)
    if y_min:
        val = float(y_min.group(1))
        if "+" in s or re.search(r"\b(?:min(?:imum)?|at\s+least|over|more\s+than)\b", s):
            return val, None
        return val, val

    return None, None


def _extract_exp_years_range(
    structured_data: Dict[str, Any],
    raw_text: str = "",
) -> Tuple[Optional[float], Optional[float], str]:
    """Return (min_years, max_years, source_phrase) strictly for REQUIRED experience."""
    s_min = _to_optional_float(structured_data.get("required_min_exp_years"))
    s_max = _to_optional_float(structured_data.get("required_max_exp_years"))
    exp_str = str(structured_data.get("experience", "") or "").strip()

    # Guard against LLM accidentally copying raw month counts (e.g. "24 months" -> 24)
    if exp_str and re.search(r"\b(?:months?|mos?)\b", exp_str, re.IGNORECASE) and not re.search(r"\b(?:years?|yrs?)\b", exp_str, re.IGNORECASE):
        p_min, p_max = _parse_exp_phrase(exp_str)
        if p_min is not None:
            return p_min, p_max, exp_str

    # Guard against "Up to 5 years" being turned into min=5 by LLM
    if exp_str and re.search(r"\b(?:up\s+to|max(?:imum)?|under|less\s+than)\b", exp_str, re.IGNORECASE):
        p_min, p_max = _parse_exp_phrase(exp_str)
        if p_min is not None:
            return p_min, p_max, exp_str

    if s_min is not None:
        return s_min, s_max, exp_str or f"{s_min}+ years"

    if exp_str:
        p_min, p_max = _parse_exp_phrase(exp_str)
        if p_min is not None:
            return p_min, p_max, exp_str

    # Fallback: scan raw text conservatively, skipping preferred/company-age lines
    if raw_text:
        sentences = re.split(r"[\n.;!?]+", raw_text[:8000])
        req_patterns = [
            re.compile(
                r"(?:requires?|minimum|at\s+least)\s+(?:of\s+)?(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)(?:\s+(?:of\s+)?(?:relevant|work|professional|software|hands-on|industry|production)\s+experience)?",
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
            for pat in req_patterns:
                m = pat.search(sent_c)
                if m:
                    val = float(m.group(1))
                    if 0 <= val <= 25:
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


def _contains_token(haystack: str, token: str) -> bool:
    """Check token presence with alphanumeric/+/#/. boundaries so 'java' != 'javascript'."""
    if not haystack or not token:
        return False
    pattern = r"(?<![a-z0-9+#.])" + re.escape(token) + r"(?![a-z0-9+#.])"
    return bool(re.search(pattern, haystack))


def _is_incompatible_domain(domain_str: str, rules_config: Dict[str, Any]) -> bool:
    if not domain_str:
        return False
    d_clean = domain_str.strip().lower()
    if not d_clean or d_clean == "not provided":
        return False
    incompatible = {d.strip().lower() for d in rules_config.get("incompatible_domains", [])}
    if d_clean in incompatible:
        return True
    for bad in incompatible:
        if bad in d_clean:
            return True
    return False


def _is_negated_match(text: str, match_start: int) -> bool:
    prefix = text[max(0, match_start - 20) : match_start]
    return bool(re.search(_NEGATION_PREFIX_RE + r"\s+$", prefix, re.IGNORECASE))


def _title_has_or_candidate_track(role_lower: str) -> bool:
    """True if title combines options with '/', 'or', or ',' AND names one of candidate's core stacks."""
    if not re.search(r"/|\bor\b|,", role_lower):
        return False
    return bool(_CANDIDATE_TITLE_TRACK_RE.search(role_lower))


# ---------------------------------------------------------------------------
# Layer 1: Recall-First Deterministic Hard Filters
# Only rejects unambiguous mismatches; flags borderline roles as STRETCH hints.
# ---------------------------------------------------------------------------

def apply_hard_filters(
    structured_data: Dict[str, Any],
    raw_text: str = "",
    job_role: str = "",
) -> Dict[str, Any]:
    parsed_profile = parse_candidate_profile()
    rules_config = parsed_profile["rules_config"]

    candidate_exp = parsed_profile["candidate_experience"]
    exp_hard_ceiling = float(rules_config.get("experience_hard_ceiling_years", 6))

    structured_role = str(structured_data.get("role", "")).strip()
    portal_role = _clean_portal_role(job_role)
    domain_str = str(structured_data.get("domain", "")).strip()

    min_req_exp, max_req_exp, exp_source = _extract_exp_years_range(structured_data, raw_text=raw_text)
    stretch_reasons: List[str] = []

    roles_to_check = []
    if portal_role:
        roles_to_check.append(("portal role", portal_role.lower()))
    if structured_role and structured_role.lower() != "not provided":
        roles_to_check.append(("structured role", structured_role.lower()))

    # 1. Seniority & Non-Target Title Rejection (negation-safe & architect-smart)
    seniority_hard_reject = rules_config.get("seniority_hard_reject", [])
    for source_label, role_lower in roles_to_check:
        # Strict senior architect titles always rejected
        arch_strict = _STRICT_ARCHITECT_RE.search(role_lower)
        if arch_strict and not _is_negated_match(role_lower, arch_strict.start()):
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: {source_label} '{role_lower}' is senior architect title '{arch_strict.group(0)}'.",
            }
        # Generic/Solutions/AI Architect allowed as STRETCH if required exp <= 5 (or unstated with AI context)
        if re.search(r"\barchitect\b", role_lower):
            if min_req_exp is not None and min_req_exp >= exp_hard_ceiling:
                return {
                    "override": True,
                    "eligible": "NO",
                    "reason": f"Ineligible: {source_label} '{role_lower}' requires {min_req_exp:g}+ yrs as Architect.",
                }
            if re.search(r"\b(?:ai|solutions?|software|application|cloud|genai|llm)\b", role_lower) and (
                min_req_exp is not None and min_req_exp <= 5
            ):
                stretch_reasons.append(f"Architect-level IC/Solutions title '{role_lower}' within <=5 yrs range.")
            elif min_req_exp is None and not re.search(r"\b(?:ai|genai|llm|solutions?)\b", role_lower):
                return {
                    "override": True,
                    "eligible": "NO",
                    "reason": f"Ineligible: {source_label} '{role_lower}' is an un-scoped Architect role.",
                }
            else:
                stretch_reasons.append(f"Review Architect title '{role_lower}' carefully for hands-on scope.")

        for title in seniority_hard_reject:
            title_clean = title.strip().lower()
            if not title_clean:
                continue
            pattern = r"(?<![a-z0-9])" + re.escape(title_clean) + r"(?![a-z0-9])"
            m = re.search(pattern, role_lower)
            if m and not _is_negated_match(role_lower, m.start()):
                return {
                    "override": True,
                    "eligible": "NO",
                    "reason": f"Ineligible: {source_label} '{role_lower}' contains non-target designation '{title_clean}'.",
                }

    # 2. Explicit Incompatible Stack/Discipline in Title (OR-aware & platform-context-aware)
    for source_label, role_lower in roles_to_check:
        has_or_candidate = _title_has_or_candidate_track(role_lower)
        is_backend_api_context = bool(
            re.search(r"\b(?:backend|back-end|api|server|distributed|microservices|platform)\b", role_lower)
            and not re.search(r"\b(?:android|ios|mobile)\s+(?:developer|engineer|lead|architect)\b", role_lower)
        )
        for pat in _TITLE_INCOMPATIBLE_PATTERNS:
            m = re.search(pat, role_lower)
            if not m or _is_negated_match(role_lower, m.start()):
                continue
            matched_tok = m.group(0).strip().lower()
            # Allow OR-alternatives like "Backend Engineer (Java / Kotlin)" or "SWE - C++ / Java / Python"
            if has_or_candidate and matched_tok not in {
                "data engineer", "data engineers", "qa engineer", "sdet", "test engineer",
                "partner solutions specialist", "rpa", "uipath", "salesforce", "servicenow", "sap", "abap",
            }:
                stretch_reasons.append(f"Title '{role_lower}' mentions '{matched_tok}' alongside a candidate-track stack.")
                continue
            # Allow backend/API roles supporting mobile platforms ("Backend Engineer for Android Platform")
            if matched_tok in {"android", "ios"} and is_backend_api_context:
                continue
            # Allow hybrid software titles that include DevOps alongside coding track ("Full Stack Engineer (React / DevOps)")
            if matched_tok == "devops" and _CANDIDATE_TITLE_TRACK_RE.search(role_lower):
                stretch_reasons.append(f"Title '{role_lower}' blends coding track with DevOps.")
                continue
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: {source_label} '{role_lower}' explicitly specifies incompatible stack/role '{matched_tok}'.",
            }

    # 3. Incompatible Domain Rejection
    if _is_incompatible_domain(domain_str, rules_config):
        return {
            "override": True,
            "eligible": "NO",
            "reason": f"Ineligible: Domain '{domain_str}' is incompatible with candidate's tracks.",
        }

    # 4. Experience Hard Ceiling (months-safe, 'up to'-safe, STRETCH-friendly for 4-5+ IC roles)
    if min_req_exp is not None:
        if min_req_exp >= exp_hard_ceiling:
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: JD requires {min_req_exp:g}+ years ({exp_source or 'extracted'}; hard ceiling is {exp_hard_ceiling:g}, candidate has ~{candidate_exp}.8 yrs).",
            }
        if min_req_exp >= 5 and max_req_exp is not None and max_req_exp >= 8:
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: JD experience range ({exp_source or f'{min_req_exp:g}-{max_req_exp:g} yrs'}) targets senior 5-8+ yrs.",
            }
        if min_req_exp >= 4:
            stretch_reasons.append(
                f"Experience requirement ({exp_source or f'{min_req_exp:g}+ yrs'}) is slightly above ~2.8 yrs; evaluate as STRETCH if core stack is strong."
            )

    # 5. Incomplete / Empty Extraction Guard — NEVER silently drop; route raw JD to LLM
    core_skills = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    secondary_skills = structured_data.get("secondary_skills") or []
    responsibilities = structured_data.get("responsibilities") or []
    extraction_incomplete = not core_skills and not secondary_skills and not responsibilities

    return {
        "override": False,
        "extraction_incomplete": extraction_incomplete,
        "stretch_reasons": stretch_reasons,
        "min_req_exp": min_req_exp,
        "max_req_exp": max_req_exp,
    }


# ---------------------------------------------------------------------------
# Layer 2a: Recall-First Core Skill Overlap Telemetry & Targeted Guards
# ---------------------------------------------------------------------------

def _matches_single_skill(token: str, allowed_skills: set) -> bool:
    if not token:
        return False
    cs_clean = re.sub(r"\s+", " ", token.lower().strip())

    if any(cs_clean.startswith(prefix) or prefix in cs_clean for prefix in _FALSE_SUBSTRING_PREFIXES):
        return cs_clean in allowed_skills

    if "react native" in cs_clean:
        return "react native" in allowed_skills

    if cs_clean in allowed_skills:
        return True

    no_parens = re.sub(r"\([^)]*\)", "", cs_clean).strip()
    if no_parens and no_parens != cs_clean:
        if _matches_single_skill(no_parens, allowed_skills):
            return True

    stripped = re.sub(
        r"\b(development|developer|engineer|programming|framework|frameworks|library|libraries|stack|technologies|tools|pipelines|pipeline|architectures|architecture|models|model|integration)\b",
        "",
        no_parens or cs_clean,
    ).strip()
    if stripped and stripped != cs_clean:
        if stripped in allowed_skills:
            return True

    for candidate_skill in allowed_skills:
        if len(candidate_skill) >= 3 and _contains_token(cs_clean, candidate_skill):
            if candidate_skill == "react" and "react native" in cs_clean:
                continue
            return True
        if len(cs_clean) >= 4 and _contains_token(candidate_skill, cs_clean):
            return True

    return False


def _split_or_alternatives(cs_clean: str) -> List[str]:
    if any(prefix in cs_clean for prefix in _FALSE_SUBSTRING_PREFIXES):
        return [cs_clean]
    parts = [p.strip() for p in re.split(r"\s*/\s*|\s+\bor\b\s+", cs_clean) if p.strip()]
    return parts if len(parts) > 1 else [cs_clean]


def _matches_any_skill(cs: str, allowed_skills: set) -> bool:
    if not cs:
        return False
    cs_clean = re.sub(r"\s+", " ", cs.lower().strip())

    if _matches_single_skill(cs_clean, allowed_skills):
        return True

    alts = _split_or_alternatives(cs_clean)
    if len(alts) > 1:
        return any(_matches_single_skill(alt, allowed_skills) for alt in alts)

    paren_items = re.findall(r"\(([^)]+)\)", cs_clean)
    for p_text in paren_items:
        for item in re.split(r"[,;/]|\bor\b", p_text):
            item_c = item.strip()
            if len(item_c) >= 2 and _matches_single_skill(item_c, allowed_skills):
                return True

    return False


def _is_incompatible_skill(cs: str, incompatible_stacks: set) -> bool:
    cs_clean = re.sub(r"\s+", " ", cs.lower().strip())
    if cs_clean in incompatible_stacks:
        return True
    no_parens = re.sub(r"\([^)]*\)", "", cs_clean).strip()
    if no_parens in incompatible_stacks:
        return True
    for bad in incompatible_stacks:
        if len(bad) >= 2 and _contains_token(cs_clean, bad):
            return True
    return False


def _has_local_or_cue(items: List[str], raw_text: str) -> bool:
    """Check whether raw_text actually presents `items` as alternatives (OR-list),
    instead of triggering on any unrelated '/' or 'or' in the entire JD."""
    if not raw_text or len(items) < 2:
        return False
    raw_lower = raw_text.lower()
    escaped_group = "(?:" + "|".join(re.escape(x) for x in items) + ")"
    # Match patterns like "java, python, or c++" or "java/c++" or "one of java, c++"
    alt_patterns = [
        rf"{escaped_group}\s*(?:/|\bor\b)\s*{escaped_group}",
        rf"{escaped_group}\s*,\s*{escaped_group}\s*,?\s*(?:or|and/or)\s+{escaped_group}",
        rf"(?:one\s+of|either|such\s+as|proficient\s+in\s+any\s+of)\s+(?:[\w+#.]+\s*,\s*){{0,3}}{escaped_group}",
    ]
    return any(re.search(pat, raw_lower) for pat in alt_patterns)


def _group_interchangeable_core_skills(
    cleaned_core: List[str],
    raw_text: str = "",
) -> List[str]:
    buckets: Dict[str, List[str]] = {
        "lang": [],
        "fe": [],
        "cloud": [],
        "db": [],
    }
    others: List[str] = []

    for cs in cleaned_core:
        if "/" in cs or " or " in cs:
            others.append(cs)
            continue
        if cs in _INTERCHANGEABLE_BACKEND_LANGS:
            buckets["lang"].append(cs)
        elif cs in _INTERCHANGEABLE_FRONTEND_FRAMEWORKS:
            buckets["fe"].append(cs)
        elif cs in _INTERCHANGEABLE_CLOUDS:
            buckets["cloud"].append(cs)
        elif cs in _INTERCHANGEABLE_DBS:
            buckets["db"].append(cs)
        else:
            others.append(cs)

    grouped = list(others)
    for key, items in buckets.items():
        if len(items) >= 2 and (key in ("cloud", "db") or _has_local_or_cue(items, raw_text)):
            grouped.append(" / ".join(items))
        else:
            grouped.extend(items)

    return grouped


def check_core_skill_overlap(
    structured_data: Dict[str, Any],
    allowed_skills: set,
    rules_config: Optional[Dict[str, Any]] = None,
    raw_text: str = "",
) -> Dict[str, Any]:
    """Compute core skill overlap against required_core_skills ONLY.
    Hard-rejects only clearly off-stack roles so strong matches with 1 leaked/minor
    incompatible skill or generic-only stacks still reach the semantic LLM check."""
    rules_config = rules_config or {}
    core_skills = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []

    if not core_skills or not isinstance(core_skills, list):
        return {"override": False, "matched": [], "unmatched": [], "incompatible_flags": [], "match_ratio": 1.0}

    cleaned_core = [str(s).lower().strip() for s in core_skills if str(s).strip()]
    if not cleaned_core:
        return {"override": False, "matched": [], "unmatched": [], "incompatible_flags": [], "match_ratio": 1.0}

    grouped_core = _group_interchangeable_core_skills(cleaned_core, raw_text=raw_text)

    incompatible_stacks = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    generic_skills = {s.lower().strip() for s in rules_config.get("generic_supporting_skills", [])}
    min_ratio = float(rules_config.get("core_skill_match_min_ratio", 0.35))

    matched: List[str] = []
    unmatched: List[str] = []
    incompatible_missing: List[str] = []

    for cs in grouped_core:
        if _matches_any_skill(cs, allowed_skills):
            matched.append(cs)
        else:
            unmatched.append(cs)
            if _is_incompatible_skill(cs, incompatible_stacks):
                incompatible_missing.append(cs)

    match_ratio = len(matched) / len(grouped_core)
    non_generic_matched = [m for m in matched if m not in generic_skills]
    non_mobile_incompat = [s for s in incompatible_missing if s not in {"android", "ios"}]

    # Guard 1: 2+ distinct incompatible primary stacks required
    if len(non_mobile_incompat) >= 2:
        return {
            "override": True,
            "eligible": "NO",
            "reason": f"Ineligible: Role requires multiple incompatible primary stacks: {', '.join(non_mobile_incompat)}.",
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat,
        }

    # Guard 2: 1 incompatible primary stack AND either low overlap (<50%) or ONLY generic basics matched (e.g. PHP + HTML/CSS/JS/MySQL)
    if len(non_mobile_incompat) == 1 and (match_ratio < 0.5 or not non_generic_matched):
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible: Role requires incompatible primary stack '{non_mobile_incompat[0]}' "
                f"with weak non-generic overlap (match ratio: {match_ratio:.0%}, matched: {', '.join(matched) or 'none'})."
            ),
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat,
        }

    # Guard 3: Completely off-stack (3+ core requirements, ratio below floor, AND zero non-generic track match)
    if len(grouped_core) >= 3 and match_ratio < min_ratio and not non_generic_matched:
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible: Weak core skill overlap ({len(matched)}/{len(grouped_core)} = {match_ratio:.0%}) "
                f"and no primary track skill matched. Missing: {', '.join(unmatched[:8])}."
            ),
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat,
        }

    # Otherwise pass to LLM with rich telemetry (even if 1 incompatible skill or generic-only like JS/Postgres/GraphQL)
    return {
        "override": False,
        "match_ratio": match_ratio,
        "matched": matched,
        "unmatched": unmatched,
        "incompatible_flags": non_mobile_incompat,
    }


# ---------------------------------------------------------------------------
# Layer 3: Recall-First Post-LLM Validation
# ---------------------------------------------------------------------------

def _is_preferred_or_optional_skill(skill_str: str) -> bool:
    return bool(_PREFERRED_MARKER_RE.search(skill_str or ""))


def validate_llm_eligibility(
    llm_result: Dict[str, Any],
    rules_config: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    min_req_exp: Optional[float] = None,
) -> Dict[str, Any]:
    min_ratio = float(rules_config.get("core_skill_match_min_ratio", 0.35))
    exp_hard_ceiling = float(rules_config.get("experience_hard_ceiling_years", 6))
    incompatible_stacks = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    generic_skills = {s.lower().strip() for s in rules_config.get("generic_supporting_skills", [])}

    role_domain_match = llm_result.get("role_domain_match")
    core_skill_match_ratio = llm_result.get("core_skill_match_ratio")
    seniority_compatible = llm_result.get("seniority_compatible")
    eligible_raw = str(llm_result.get("eligible") or llm_result.get("Eligible") or "").strip().upper()
    tier_raw = str(llm_result.get("match_tier") or "").strip().upper()
    reasoning = str(llm_result.get("reasoning") or llm_result.get("Reasoning") or "").strip()
    role_domain = str(llm_result.get("role_domain") or "Unknown")
    structured_domain = str((structured_data or {}).get("domain") or "")

    # Determine initial LLM verdict & tier
    if tier_raw in ("HIGH", "STRETCH", "NO"):
        llm_says_no = tier_raw == "NO"
        match_tier = tier_raw
    elif any(neg in eligible_raw for neg in ["NO", "NOT", "INELIGIBLE", "FALSE", "REJECT"]):
        llm_says_no = True
        match_tier = "NO"
    elif eligible_raw in ["YES", "TRUE", "ELIGIBLE"] or eligible_raw.startswith("YES"):
        llm_says_no = False
        match_tier = "HIGH"
    else:
        llm_says_no = True
        match_tier = "NO"

    missing_core = llm_result.get("candidate_missing_core_skills", [])
    has_core_lower = {
        str(s).lower().strip()
        for s in (llm_result.get("candidate_has_core_skills") or [])
        if str(s).strip()
    }
    has_non_generic = [s for s in has_core_lower if s not in generic_skills]

    # Collect OR-satisfied sibling branches from required_core_skills / core_skills
    req_list = (structured_data or {}).get("required_core_skills") or (structured_data or {}).get("core_skills") or []
    or_satisfied_branches: set[str] = set()
    for req_item in req_list:
        req_s = str(req_item).lower().strip()
        alts = _split_or_alternatives(req_s)
        if len(alts) > 1:
            if any(any(h == alt or _contains_token(h, alt) or _contains_token(alt, h) for h in has_core_lower) for alt in alts) or not has_core_lower:
                or_satisfied_branches.update(alts)

    # Filter out preferred/nice-to-have entries AND OR-satisfied siblings
    effective_missing = [
        str(s)
        for s in (missing_core if isinstance(missing_core, list) else [])
        if str(s).strip()
        and not _is_preferred_or_optional_skill(str(s))
        and str(s).lower().strip() not in or_satisfied_branches
    ]

    hard_rejection_reasons: List[str] = []
    downgrade_reasons: List[str] = []

    if llm_says_no:
        hard_rejection_reasons.append("LLM evaluation determined candidate is not eligible.")

    # Hard override 1: Unambiguous incompatible domain
    if role_domain_match is False and (
        _is_incompatible_domain(role_domain, rules_config) or _is_incompatible_domain(structured_domain, rules_config)
    ):
        hard_rejection_reasons.append(f"Domain '{role_domain or structured_domain}' is incompatible.")

    # Hard override 2: Multiple missing mandatory incompatible stacks, or 1 with zero non-generic match
    if effective_missing:
        bad_missing = [
            s for s in effective_missing
            if _is_incompatible_skill(s, incompatible_stacks) and s.lower().strip() not in {"android", "ios"}
        ]
        if len(bad_missing) >= 2:
            hard_rejection_reasons.append(f"Missing multiple incompatible primary stacks: {', '.join(bad_missing[:5])}.")
        elif len(bad_missing) == 1 and not has_non_generic:
            hard_rejection_reasons.append(f"Missing incompatible primary stack '{bad_missing[0]}' with no non-generic match.")
        elif len(bad_missing) == 1:
            downgrade_reasons.append(f"Includes adjacent/unowned stack '{bad_missing[0]}'.")

    # Soft downgrade: low LLM-reported ratio or borderline seniority instead of blind veto
    if not hard_rejection_reasons:
        if core_skill_match_ratio is not None and len(effective_missing) == len(missing_core if isinstance(missing_core, list) else []):
            try:
                ratio = float(core_skill_match_ratio)
                if ratio < min_ratio:
                    downgrade_reasons.append(f"Core skill match ratio ({ratio:.0%}) is below {min_ratio:.0%}.")
            except (ValueError, TypeError):
                pass
        if seniority_compatible is False:
            if min_req_exp is not None and min_req_exp >= exp_hard_ceiling:
                hard_rejection_reasons.append("Seniority level exceeds experience hard ceiling.")
            else:
                downgrade_reasons.append("Borderline seniority — flagged as STRETCH.")

    if hard_rejection_reasons:
        combined_reasoning = (
            reasoning + " | Post-validation: " + "; ".join(hard_rejection_reasons)
            if reasoning
            else "; ".join(hard_rejection_reasons)
        )
        return {
            "Eligible": "NO",
            "match_tier": "NO",
            "Reasoning": combined_reasoning,
            "role_domain": role_domain,
            "validation_flags": hard_rejection_reasons,
        }

    if downgrade_reasons and match_tier == "HIGH":
        match_tier = "STRETCH"
        reasoning = (reasoning + " | Note: " + "; ".join(downgrade_reasons)).strip()

    return {
        "Eligible": "YES",
        "match_tier": match_tier if match_tier in ("HIGH", "STRETCH") else "HIGH",
        "Reasoning": reasoning,
        "role_domain": role_domain,
        "validation_flags": downgrade_reasons,
    }


# ---------------------------------------------------------------------------
# Deterministic 3-Resume Fallback Scorer (Selection Only — NEVER returns NONE)
# ---------------------------------------------------------------------------

def _normalize_resume_choice(raw: str) -> Optional[str]:
    if not raw:
        return None
    norm = re.sub(r"[\s_\-/().,:]+", "", str(raw).strip().upper())
    if not norm or norm in ("NONE", "NO", "INELIGIBLE", "FALSE", "NULL", "NA"):
        return None
    # Handle explicit compound labels first so order doesn't misclassify
    if "NODEBACKEND" in norm or "NODEJSBACKEND" in norm or "EXPRESSBACKEND" in norm or "NESTJSBACKEND" in norm:
        return "FullStack"
    if "JAVAFULLSTACK" in norm or "FULLSTACKJAVA" in norm or "BACKENDJAVA" in norm or "JAVABACKEND" in norm or "SPRINGBOOT" in norm or "JAVASPRING" in norm:
        return "Backend"
    if "AIFULLSTACK" in norm or "FULLSTACKAI" in norm or "AIENGINEER" in norm or "AGENTICAI" in norm or "GENAI" in norm or "FORWARDDEPLOYED" in norm:
        return "AI"
    if norm in ("AI", "LLM", "ML", "RAG", "APPLIEDAI"):
        return "AI"
    if norm in ("BACKEND", "JAVA", "SPRING", "DISTRIBUTEDSYSTEMS", "API", "SERVERSIDE"):
        return "Backend"
    if norm in ("FULLSTACK", "FRONTEND", "MERN", "WEB", "PRODUCTENGINEER", "SOFTWAREENGINEER", "NODE"):
        return "FullStack"
    if "BACKEND" in norm:
        return "Backend"
    if "FULLSTACK" in norm or "FRONTEND" in norm or "MERN" in norm:
        return "FullStack"
    if re.search(r"(?:^|[^A-Z])AI(?:[^A-Z]|$)", str(raw).upper()) or "LLM" in norm or "RAG" in norm:
        return "AI"
    return None


_AI_CODING_TOOLS_RE = re.compile(
    r"\b(?:cursor|github\s+copilot|ai\s+coding\s+tools?|claude\s+code|openai\s+codex|windsurf|codeium|tabnine|ai[- ]assisted\s+coding)\b",
    re.IGNORECASE,
)


def _strip_ai_coding_tools(text: str) -> str:
    return _AI_CODING_TOOLS_RE.sub(" ", text or "")


def _split_req_items_and_or_groups(req_skills: List[str]) -> Tuple[List[str], List[List[str]]]:
    """Return (strict_single_items, or_alternative_groups) from required_core_skills."""
    singles: List[str] = []
    groups: List[List[str]] = []
    for raw in req_skills:
        s = str(raw or "").lower().strip()
        if not s:
            continue
        alts = _split_or_alternatives(s)
        if len(alts) > 1:
            groups.append(alts)
        else:
            singles.append(s)
    return singles, groups


def select_resume_deterministically(
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
) -> Tuple[str, Optional[str]]:
    """Deterministic fallback aligned to the actual 3 resumes:
    - AI: mostly AI/LLM/Agentic/RAG + Python/FastAPI, little React/Node/SQL (NO Java/Spring, NO Express/NestJS/Next.js)
    - FullStack: mostly React/Next.js/TS + Node/Express/NestJS/GraphQL + SQL, little applied AI (NO Java/Spring, NO Python/FastAPI/LangGraph)
    - Backend: mostly Java/Spring/JPA/Distributed Systems/SQL/Redis, little React/TS/Redux/TanStack Query + light AI (NO Node/Express/NestJS, NO Python/FastAPI)
    """
    raw_title = f"{job_role} {structured_data.get('role', '')}".lower()
    domain_text = str(structured_data.get("domain") or "").lower()
    # Strip parenthetical preferred/optional clauses in title like "(pref Java)" or "(RAG bonus)"
    cleaned_title = re.sub(r"\([^)]*(?:pref|preferred|optional|plus|bonus|nice\s*to\s*have)[^)]*\)", " ", raw_title)
    title_text = _strip_ai_coding_tools(f"{cleaned_title} {domain_text}")
    role_title_only = _strip_ai_coding_tools(cleaned_title)

    req_list = [
        str(x).strip()
        for x in (structured_data.get("required_core_skills") or structured_data.get("core_skills") or [])
        if str(x).strip()
    ]
    pref_list = [
        str(x).strip()
        for key in ("preferred_skills", "secondary_skills")
        for x in (structured_data.get(key) or [])
        if str(x).strip()
    ]

    req_text = _strip_ai_coding_tools(" ".join(req_list).lower())
    pref_text = _strip_ai_coding_tools(" ".join(pref_list).lower())
    body_text = _strip_ai_coding_tools((raw_text or "")[:3000].lower())
    req_singles, req_groups = _split_req_items_and_or_groups(req_list)
    strict_req_text = _strip_ai_coding_tools(" ".join(req_singles).lower())

    def _has_any(text: str, kws: Tuple[str, ...]) -> bool:
        return any(_contains_token(text, kw) for kw in kws)

    def _count_any(text: str, kws: Tuple[str, ...]) -> int:
        return sum(1 for kw in kws if _contains_token(text, kw))

    # Keyword families mapped faithfully to the 3 actual resume files
    deep_ai_kw = (
        "langchain", "langgraph", "mcp", "model context protocol", "google adk",
        "claude agent sdk", "a2a", "agentic", "multi-agent", "react agent", "react agents",
        "hybrid rag", "qdrant", "faiss", "pgvector", "pinecone", "bm25", "tf-idf",
        "cross-encoder", "reranking", "langsmith", "langfuse", "ragas", "deepeval",
        "llm evaluation", "llm evals", "llm-as-a-judge", "ai-as-a-judge", "evals",
        "ocr", "vlm", "tesseract", "rapidocr", "faster-whisper", "voice ai", "stt", "tts",
        "pytorch", "hugging face", "snowflake cortex", "vertex ai", "bedrock",
        "text-to-sql", "nl2sql", "agent memory", "llm gateway", "forward deployed",
    )
    light_ai_kw = (
        "llm", "llms", "genai", "generative ai", "rag", "openai", "claude", "gemini",
        "prompt engineering", "context engineering", "semantic caching", "prompt caching",
        "structured outputs", "embeddings", "vector database", "vector db", "ai", "ml", "nlp",
    )
    python_kw = ("python", "fastapi", "asyncio", "sqlalchemy", "pydantic", "django", "flask")
    java_spring_kw = (
        "java", "spring boot", "springboot", "spring", "spring security", "spring data",
        "spring data jpa", "spring mvc", "hibernate", "jpa", "junit", "junit 5", "mockito",
        "hikaricp", "j2ee", "maven", "gradle", "concurrency", "multithreading",
    )
    fs_exclusive_kw = (
        "express", "express.js", "expressjs", "nestjs", "nest.js", "next.js", "nextjs",
        "graphql", "kubernetes", "k8s", "cassandra", "sqlite", "stripe", "jest",
        "react testing library", "module federation", "micro-frontend", "micro-frontends",
        "zustand", "tailwind", "tailwind css", "vite", "html", "html5", "css", "css3",
        "mern", "cloudinary", "bff", "framer motion",
    )
    shared_db_dist_both = (
        "mysql", "mssql", "mongodb", "acid", "cte", "ctes", "redis streams", "dlq",
        "dead-letter", "outbox", "idempotency", "rate limiting", "grpc", "protobuf", "microservices",
    )
    backend_leaning_kw = ("distributed systems", "system design", "dsa", "kafka", "b-tree", "explain analyze", "hikaricp")
    shared_core_kw = ("sql", "postgresql", "postgres", "redis", "rest", "rest api", "sse", "websockets")

    scores = {"AI": 0.0, "Backend": 0.0, "FullStack": 0.0}

    # Title signals (weighted carefully so "AI-native" or "LLM APIs" in a Full-Stack title doesn't drown out FullStack)
    ai_role_title_re = re.compile(
        r"\b(?:ai|genai|generative\s+ai|llm|rag|agentic(?:\s+ai)?|ml|nlp|applied\s+ai|forward\s+deployed)\s+(?:full[\s-]?stack\s+)?(?:engineer|developer|architect|scientist|specialist|lead|builder)\b"
        r"|\b(?:full[\s-]?stack|founding|staff|senior|principal|software|backend|product)\s+(?:ai|genai|llm|agentic)\s+(?:engineer|developer|builder)?\b"
        r"|\bforward\s+deployed\b|\bai\s+copilot\b|\bai\s+platform\b",
        re.IGNORECASE,
    )
    ai_title_strong = ("agentic", "forward deployed", "applied ai", "ai engineer", "ai developer", "ai platform", "ai agent", "founding ai", "ai full-stack", "ai full stack", "full-stack ai", "full stack ai", "llm engineer", "rag engineer", "genai engineer", "ml engineer", "ai copilot")
    is_ai_role_title = bool(ai_role_title_re.search(role_title_only) or _has_any(role_title_only, ai_title_strong) or "ai / llm" in domain_text) and not _has_any(role_title_only, ("ai-native", "ai native"))
    if is_ai_role_title:
        scores["AI"] += 5.0
    elif _contains_token(role_title_only, "ai") and not _has_any(role_title_only, ("ai-native", "ai native")):
        scores["AI"] += 2.0

    for kw in ("java", "spring", "spring boot", "microservices", "distributed", "database engineer"):
        if _contains_token(role_title_only, kw):
            scores["Backend"] += 4.5
    if _has_any(title_text, ("backend", "back-end", "api engineer")):
        scores["Backend"] += 2.0  # Mild only — overridden if Node.js or Python/FastAPI owns the stack!

    for kw in ("full-stack", "full stack", "fullstack", "frontend", "front-end", "react", "next.js", "nextjs", "mern", "web developer", "ui engineer", "product engineer", "node.js", "nodejs", "node"):
        if _contains_token(role_title_only, kw):
            scores["FullStack"] += 3.5

    # Weighted skill & body scoring
    def _apply_weights(text: str, mult: float) -> None:
        if not text:
            return
        scores["AI"] += _count_any(text, deep_ai_kw) * 3.0 * mult
        scores["AI"] += _count_any(text, light_ai_kw) * 1.1 * mult
        scores["AI"] += _count_any(text, python_kw) * 2.5 * mult
        scores["Backend"] += _count_any(text, java_spring_kw) * 3.0 * mult
        scores["FullStack"] += _count_any(text, fs_exclusive_kw) * 2.8 * mult

        if _contains_token(text, "node.js") or _contains_token(text, "nodejs"):
            scores["FullStack"] += 2.8 * mult
            scores["AI"] += 0.6 * mult
        if _contains_token(text, "react") or _contains_token(text, "react.js") or _contains_token(text, "reactjs"):
            scores["FullStack"] += 2.4 * mult
            scores["AI"] += 0.6 * mult
            scores["Backend"] += 0.6 * mult
        if _contains_token(text, "typescript") or _contains_token(text, "javascript"):
            scores["FullStack"] += 1.8 * mult
            scores["AI"] += 0.3 * mult
            scores["Backend"] += 0.3 * mult
        if _has_any(text, ("redux", "redux toolkit", "tanstack query", "react query")):
            scores["FullStack"] += 1.6 * mult
            scores["Backend"] += 0.5 * mult

        both_cnt = _count_any(text, shared_db_dist_both)
        scores["Backend"] += both_cnt * 0.9 * mult
        scores["FullStack"] += both_cnt * 0.8 * mult
        scores["AI"] += _count_any(text, shared_core_kw) * 0.4 * mult
        scores["Backend"] += _count_any(text, shared_core_kw) * 0.5 * mult
        scores["FullStack"] += _count_any(text, shared_core_kw) * 0.5 * mult
        scores["Backend"] += _count_any(text, backend_leaning_kw) * 1.3 * mult
        scores["FullStack"] += _count_any(text, backend_leaning_kw) * 0.3 * mult

    _apply_weights(req_text, 1.0)
    _apply_weights(pref_text, 0.25)
    # Use body only lightly when skills exist; more strongly when extraction was empty/sparse
    _apply_weights(body_text, 0.15 if req_list else 0.7)

    # Structural ownership checks (use strict_req_text so preferred_skills & OR-choices don't override!)
    req_deep_ai_skills = _has_any(req_text, deep_ai_kw)
    req_any_ai_skills = req_deep_ai_skills or _has_any(req_text, light_ai_kw)
    req_deep_ai = req_deep_ai_skills or is_ai_role_title
    req_java_spring = _has_any(strict_req_text, ("java", "spring boot", "springboot", "spring security", "spring data", "spring mvc", "hibernate", "jpa"))
    req_node_exclusive = _has_any(strict_req_text, ("express", "express.js", "expressjs", "nestjs", "nest.js", "next.js", "nextjs", "graphql", "mern"))
    req_node = _has_any(strict_req_text, ("node.js", "nodejs", "node")) or req_node_exclusive
    req_python = _has_any(strict_req_text, ("python", "fastapi", "django", "flask"))
    req_react = _has_any(strict_req_text, ("react", "react.js", "reactjs", "next.js", "nextjs"))
    req_light_ai_only = not req_deep_ai and _has_any(req_text, light_ai_kw)

    # Detect OR-choice groups like "Java / Python / C++" or "Java / Node.js"
    has_or_java_python = any(
        any(_contains_token(a, "java") for a in g) and any(_contains_token(a, "python") for a in g)
        for g in req_groups
    )
    has_or_java_node = any(
        any(_contains_token(a, "java") for a in g) and any(_has_any(a, ("node.js", "nodejs", "node")) for a in g)
        for g in req_groups
    )

    # Check if role title (cleaned of parenthetical pref/bonus) explicitly names a primary language
    title_java = _has_any(role_title_only, ("java", "spring", "spring boot")) and not has_or_java_node
    title_node = _has_any(role_title_only, ("node.js", "nodejs", "nestjs", "express", "mern", "next.js", "nextjs"))
    title_python = _has_any(role_title_only, ("python", "fastapi"))
    title_ai_team_only = bool(re.search(r"\bai\s+team\b|\bfor\s+ai\b", role_title_only)) and not req_deep_ai_skills

    primary: Optional[str] = None
    if req_deep_ai and not title_ai_team_only:
        # Pure Java/Spring backend job with zero AI skills required stays Backend (e.g. "Java Backend Engineer - AI Platform")
        if (req_java_spring or title_java) and not req_any_ai_skills:
            primary = "Backend"
        elif req_java_spring and not req_deep_ai_skills and not is_ai_role_title:
            primary = "Backend"
        else:
            primary = "AI"
    elif (req_java_spring or title_java) and not req_node_exclusive and not (has_or_java_node and req_react):
        # Java/Spring (+/- React, +/- light AI) -> Backend! FullStack resume has ZERO Java/Spring.
        primary = "Backend"
    elif (req_node_exclusive or title_node or (req_node and not req_java_spring and not req_python)):
        # Node/Express/NestJS/GraphQL/Next.js/MERN (+/- light AI) -> FullStack! Backend has ZERO Node/Express/NestJS.
        primary = "FullStack"
    elif (req_python or title_python) and not req_java_spring and not req_node_exclusive:
        # Python/FastAPI (+/- light AI, no Java/Spring) -> AI! AI is the ONLY resume with Python/FastAPI.
        if req_node and req_react and not req_light_ai_only and not _has_any(strict_req_text, ("fastapi",)):
            primary = "FullStack"
        else:
            primary = "AI"
    elif has_or_java_python and not req_react and not req_deep_ai:
        primary = "Backend"
    elif has_or_java_node and req_react:
        primary = "FullStack"
    elif not req_list and not title_java and not title_node and not title_python:
        # Sparse extraction: rely purely on weighted scores + title cues
        primary = None

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], ["Backend", "FullStack", "AI"].index(kv[0])))
    if primary is None:
        if ranked[0][1] == 0:
            primary = "FullStack" if _has_any(title_text, ("full-stack", "full stack", "fullstack", "frontend", "web", "ui", "product")) else "Backend"
        else:
            primary = ranked[0][0]

    # Pick most helpful distinct secondary resume based on actual signals
    other_candidates = [(k, v) for k, v in ranked if k != primary and v > 0]
    if primary == "AI":
        if req_java_spring or has_or_java_python or title_java:
            secondary: Optional[str] = "Backend"
        elif req_react or req_node or _has_any(title_text, ("full-stack", "full stack", "fullstack")):
            secondary = "FullStack"
        else:
            secondary = other_candidates[0][0] if other_candidates else None
    elif primary == "Backend":
        if req_light_ai_only or _has_any(pref_text, deep_ai_kw + light_ai_kw):
            secondary = "AI"
        elif req_react or _has_any(title_text, ("full-stack", "full stack", "fullstack")):
            secondary = "FullStack"
        else:
            secondary = other_candidates[0][0] if other_candidates else None
    else:  # FullStack
        if req_light_ai_only or _has_any(title_text, ("ai-native", "ai native")) or _has_any(pref_text, deep_ai_kw + light_ai_kw):
            secondary = "AI"
        elif req_java_spring or has_or_java_node or _has_any(title_text, ("backend", "back-end")):
            secondary = "Backend"
        else:
            secondary = other_candidates[0][0] if other_candidates else None

    return primary, secondary


# ---------------------------------------------------------------------------
# LangGraph Node Functions
# ---------------------------------------------------------------------------

def text_cleaning_node(state: JDState) -> JDState:
    cleaned = _deterministic_clean_jd(state["current_text"])
    return {"current_text": cleaned}


def structuring_node(state: JDState) -> JDState:
    text = state["current_text"]
    raw_text = state.get("raw_text", "")
    job_role = state.get("job_role", "")
    company = state.get("company", "")

    prompt = get_structuring_prompt(text, raw_text=raw_text, job_role=job_role, company=company)
    structured_dict = run_llm_json_step(text, prompt, STRUCTURING_MODELS)
    normalized = _normalize_structured_data(structured_dict, job_role=job_role)

    return {"structured_data": normalized}


def eligibility_node(state: JDState) -> JDState:
    structured_data = state.get("structured_data", {})
    raw_text = state.get("raw_text", "")
    cleaned_text = state.get("current_text", "")
    job_role = state.get("job_role", "")
    company = state.get("company", "")

    # Layer 1: Recall-first hard filters
    hard_filter_result = apply_hard_filters(structured_data, raw_text=raw_text, job_role=job_role)
    if hard_filter_result.get("override"):
        return {
            "eligibility_result": {
                "Eligible": "NO",
                "match_tier": "NO",
                "Reasoning": hard_filter_result.get("reason", "Ineligible based on hard filter."),
            },
            "profile_data": state.get("profile_data", ""),
        }

    parsed_profile = parse_candidate_profile()
    compact_profile = state.get("profile_data", "") or parsed_profile.get("compact_profile", "")
    rules_config = parsed_profile.get("rules_config", {})
    allowed_skills = parsed_profile.get("allowed_skills", set())

    # Layer 2a: Core skill overlap (required_core_skills ONLY)
    skill_check = check_core_skill_overlap(
        structured_data,
        allowed_skills,
        rules_config=rules_config,
        raw_text=cleaned_text or raw_text,
    )
    if skill_check.get("override"):
        return {
            "eligibility_result": {
                "Eligible": "NO",
                "match_tier": "NO",
                "Reasoning": skill_check.get("reason", "Ineligible: core skill mismatch."),
            },
            "profile_data": compact_profile,
        }

    # Build concise context notes for the LLM
    notes: List[str] = []
    if hard_filter_result.get("stretch_reasons"):
        notes.extend(hard_filter_result["stretch_reasons"])
    if skill_check.get("incompatible_flags"):
        notes.append(
            f"Note: core list contains {', '.join(skill_check['incompatible_flags'])}; verify if truly mandatory dealbreaker or just minor/bonus/context."
        )
    if hard_filter_result.get("extraction_incomplete"):
        notes.append("Structuring was sparse/incomplete — rely on RAW JD EXCERPT below to evaluate fairly.")
    if structured_data.get("required_core_skills"):
        notes.append(
            f"Skill overlap telemetry (required only): {skill_check.get('match_ratio', 0):.0%} "
            f"(matched={skill_check.get('matched', [])[:10]}, unmatched={skill_check.get('unmatched', [])[:10]})."
        )

    eval_structured = dict(structured_data)
    raw_core = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    if isinstance(raw_core, list) and raw_core:
        grouped_view = _group_interchangeable_core_skills(
            [str(s).lower().strip() for s in raw_core if str(s).strip()],
            raw_text=cleaned_text or raw_text,
        )
        if len(grouped_view) < len(raw_core):
            eval_structured["required_core_skills"] = grouped_view
            eval_structured["core_skills"] = grouped_view

    if hard_filter_result.get("extraction_incomplete"):
        eval_structured["raw_jd_excerpt"] = (cleaned_text or raw_text)[:6000]

    prompt = get_eligibility_prompt(
        eval_structured,
        compact_profile,
        evidence_summary="",
        job_role=job_role,
        company=company,
        context_notes="\n".join(f"- {n}" for n in notes),
    )
    llm_result = run_llm_json_step(cleaned_text, prompt, ELIGIBILITY_MODELS)

    # Layer 3: Recall-first post-LLM validation
    final_result = validate_llm_eligibility(
        llm_result,
        rules_config,
        structured_data=eval_structured,
        min_req_exp=hard_filter_result.get("min_req_exp"),
    )

    return {
        "eligibility_result": final_result,
        "profile_data": compact_profile,
    }


def load_all_resumes() -> str:
    return load_clean_resumes()


def resume_selector_node(state: JDState) -> JDState:
    """Selection-only node: picks best resume from (AI, Backend, FullStack). NEVER vetoes an eligible job."""
    structured_data = state.get("structured_data", {})
    job_role = state.get("job_role", "")
    raw_text = state.get("current_text", "") or state.get("raw_text", "")
    parsed_profile = parse_candidate_profile()
    resume_profiles_text = parsed_profile.get("resume_profiles") or build_resume_profiles()

    eligibility_result = dict(state.get("eligibility_result", {}))

    fit_resume: Optional[str] = None
    secondary_resume: Optional[str] = None
    reasoning = ""

    try:
        prompt = get_resume_selection_prompt(structured_data, resume_profiles_text, job_role=job_role)
        llm_result = run_llm_json_step(raw_text, prompt, ELIGIBILITY_MODELS)
        fit_resume = _normalize_resume_choice(llm_result.get("fit_resume", ""))
        secondary_raw = _normalize_resume_choice(llm_result.get("secondary_resume", ""))
        secondary_resume = secondary_raw if secondary_raw and secondary_raw != fit_resume else None
        reasoning = str(llm_result.get("reasoning") or "").strip()
    except AllTokensExhaustedException:
        raise
    except Exception as err:
        reasoning = f"Fallback selection used ({str(err)[:120]})."

    if fit_resume not in VALID_RESUMES:
        fb_primary, fb_secondary = select_resume_deterministically(structured_data, job_role=job_role, raw_text=raw_text)
        fit_resume = fb_primary
        if not secondary_resume and fb_secondary and fb_secondary != fit_resume:
            secondary_resume = fb_secondary
        if not reasoning:
            reasoning = "Selected via deterministic track-overlap fallback."

    eligibility_result["fit_resume"] = fit_resume
    eligibility_result["secondary_resume"] = secondary_resume
    eligibility_result["Reasoning"] = (
        f"{eligibility_result.get('Reasoning', '')} | Selected Resume: {fit_resume}"
        + (f" (alt: {secondary_resume})" if secondary_resume else "")
        + (f" - {reasoning}" if reasoning else "")
    ).strip(" |")

    return {"eligibility_result": eligibility_result}


builder = StateGraph(JDState)

builder.add_node("text_cleaning", text_cleaning_node)
builder.add_node("structuring", structuring_node)
builder.add_node("eligibility_evaluator", eligibility_node)
builder.add_node("resume_selector", resume_selector_node)

builder.add_edge(START, "text_cleaning")
builder.add_edge("text_cleaning", "structuring")
builder.add_edge("structuring", "eligibility_evaluator")


def should_select_resume(state: JDState):
    elig_result = state.get("eligibility_result", {})
    eligible = elig_result.get("Eligible", elig_result.get("eligible", "NO"))
    if eligible in ["YES", "TRUE", "ELIGIBLE"]:
        return "resume_selector"
    return END


builder.add_conditional_edges(
    "eligibility_evaluator",
    should_select_resume,
    {"resume_selector": "resume_selector", END: END},
)
builder.add_edge("resume_selector", END)

jd_cleaner_graph = builder.compile()


def process_job_description(job_input: Any, job_id: str = "", source_job_id: str = "") -> Dict[str, Any]:
    if isinstance(job_input, dict):
        raw_text = job_input.get("description", "")
        jid = str(job_input.get("id", job_id))
        sjid = str(job_input.get("source_job_id", source_job_id))
        job_role = _clean_portal_role(job_input.get("role", ""))
        company = str(job_input.get("company") or "").strip()
    else:
        raw_text = str(job_input or "")
        jid = job_id
        sjid = source_job_id
        job_role = ""
        company = ""

    if not raw_text:
        return {
            "id": jid,
            "source_job_id": sjid,
            "eligible": "NO",
            "match_tier": "NO",
            "reasoning": "Empty job description.",
        }

    parsed_profile = parse_candidate_profile()
    compact_profile = parsed_profile.get("compact_profile", "") or load_candidate_profile()

    initial_state: JDState = {
        "raw_text": raw_text,
        "current_text": raw_text,
        "job_role": job_role,
        "company": company,
        "structured_data": {},
        "profile_data": compact_profile,
        "eligibility_result": {},
    }

    final_state = jd_cleaner_graph.invoke(initial_state)
    eligibility_result = final_state.get("eligibility_result", {})
    eligible_val = eligibility_result.get("Eligible", eligibility_result.get("eligible", "NO"))
    match_tier_val = eligibility_result.get("match_tier") or ("HIGH" if eligible_val in ("YES", "TRUE", "ELIGIBLE") else "NO")
    fit_resume_val = eligibility_result.get("fit_resume")
    secondary_resume_val = eligibility_result.get("secondary_resume")
    reasoning_val = eligibility_result.get("Reasoning", "")

    return {
        "id": jid,
        "source_job_id": sjid,
        "eligible": eligible_val,
        "match_tier": match_tier_val,
        "reasoning": reasoning_val,
        "cleaned_description": final_state.get("current_text", ""),
        "structured_data": final_state.get("structured_data", {}),
        "fit_resume": fit_resume_val,
        "secondary_resume": secondary_resume_val,
    }
