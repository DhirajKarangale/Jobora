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
)
from graphs.prompts import (
    get_structuring_prompt,
    get_eligibility_prompt,
    get_resume_selection_prompt,
)

CLEANING_MODELS = [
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
_INTERCHANGEABLE_DBS = {"postgresql", "postgres", "mysql", "oracle", "sql server", "mssql", "mongodb", "dynamodb"}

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
        raise RuntimeError(f"LLM cleaning step failed: {str(e)}") from e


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


# ---------------------------------------------------------------------------
# Layer 1: Deterministic Hard Filters
# Checks both portal DB role and LLM-structured role, incompatible domains,
# empty JD extractions, and experience ceilings.
# ---------------------------------------------------------------------------

def apply_hard_filters(
    structured_data: Dict[str, Any],
    raw_text: str = "",
    job_role: str = "",
) -> Dict[str, Any]:
    """Apply deterministic hard filters that are objectively verifiable."""
    parsed_profile = parse_candidate_profile()
    rules_config = parsed_profile["rules_config"]

    candidate_exp = parsed_profile["candidate_experience"]
    exp_hard_ceiling = rules_config.get("experience_hard_ceiling_years", 5)

    structured_role = str(structured_data.get("role", "")).strip()
    portal_role = _clean_portal_role(job_role)
    exp_str = str(structured_data.get("experience", "")).strip()
    domain_str = str(structured_data.get("domain", "")).strip()

    roles_to_check = []
    if portal_role:
        roles_to_check.append(("portal role", portal_role.lower()))
    if structured_role and structured_role.lower() != "not provided":
        roles_to_check.append(("structured role", structured_role.lower()))

    # 1. Seniority & Non-Target Title Rejection (on BOTH portal title and structured role)
    seniority_hard_reject = rules_config.get("seniority_hard_reject", [])
    for source_label, role_lower in roles_to_check:
        for title in seniority_hard_reject:
            title_clean = title.strip().lower()
            if not title_clean:
                continue
            pattern = r"(?<![a-z0-9])" + re.escape(title_clean) + r"(?![a-z0-9])"
            if re.search(pattern, role_lower):
                return {
                    "override": True,
                    "eligible": "NO",
                    "reason": f"Ineligible: {source_label} '{role_lower}' contains non-target designation '{title_clean}'.",
                }

    # 2. Explicit Incompatible Stack/Discipline in Title
    for source_label, role_lower in roles_to_check:
        for pat in _TITLE_INCOMPATIBLE_PATTERNS:
            m = re.search(pat, role_lower)
            if m:
                return {
                    "override": True,
                    "eligible": "NO",
                    "reason": f"Ineligible: {source_label} '{role_lower}' explicitly specifies incompatible stack/role '{m.group(0)}'.",
                }

    # 3. Incompatible Domain Rejection
    if _is_incompatible_domain(domain_str, rules_config):
        return {
            "override": True,
            "eligible": "NO",
            "reason": f"Ineligible: Domain '{domain_str}' is incompatible with candidate's tracks.",
        }

    # 4. Empty / Unparseable JD Extraction Guard
    core_skills = structured_data.get("core_skills") or []
    secondary_skills = structured_data.get("secondary_skills") or []
    responsibilities = structured_data.get("responsibilities") or []
    if not core_skills and not secondary_skills and not responsibilities:
        return {
            "override": True,
            "eligible": "NO",
            "reason": "Ineligible: Structured JD has no core skills, secondary skills, or responsibilities.",
        }

    # 5. Experience Hard Ceiling
    numbers = [int(n) for n in re.findall(r"\d+", exp_str)]
    if numbers:
        min_req_exp = numbers[0]
        max_req_exp = max(numbers)
        if min_req_exp >= exp_hard_ceiling:
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: JD explicitly requires {min_req_exp}+ years (hard ceiling is {exp_hard_ceiling}, candidate has {candidate_exp}).",
            }
        if min_req_exp >= 4 and max_req_exp >= 7:
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: JD experience range ({exp_str}) targets senior 4-7+ years (candidate has {candidate_exp}).",
            }
    else:
        full_text_lower = raw_text[:5000].lower() if raw_text else ""
        candidate_req_patterns = [
            r"(?:requires?|minimum|at\s+least|with)\s+(?:of\s+)?([5-9]|\d{2,})\s*\+?\s*(?:years?|yrs?)(?:\s+(?:of\s+)?(?:relevant\s+|work\s+|professional\s+|software\s+)?experience)?",
            r"\b([5-9]|\d{2,})\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|work\s+|professional\s+|software\s+|hands-on\s+)?experience",
        ]
        for pat in candidate_req_patterns:
            match = re.search(pat, full_text_lower)
            if match:
                found_val = int(match.group(1))
                if found_val >= exp_hard_ceiling:
                    return {
                        "override": True,
                        "eligible": "NO",
                        "reason": f"Ineligible: Raw text requires {found_val}+ years experience: '{match.group(0)}'.",
                    }

    return {"override": False}


# ---------------------------------------------------------------------------
# Layer 2a: Deterministic Core Skill Overlap Check
# Word-boundary matching, OR-alternative awareness, and incompatible primary
# stack detection (prevents PHP/C#/.NET passing via HTML/CSS/JS/MySQL).
# ---------------------------------------------------------------------------

def _matches_single_skill(token: str, allowed_skills: set) -> bool:
    """Match a single normalized skill token against allowed_skills safely."""
    if not token:
        return False
    cs_clean = re.sub(r"\s+", " ", token.lower().strip())

    # Guard against platform-prefixed skills matching generic suffixes (e.g. "Salesforce APIs")
    if any(cs_clean.startswith(prefix) or prefix in cs_clean for prefix in _FALSE_SUBSTRING_PREFIXES):
        return cs_clean in allowed_skills

    # Guard against React Native matching React
    if "react native" in cs_clean:
        return "react native" in allowed_skills

    if cs_clean in allowed_skills:
        return True

    # Strip parenthetical notes e.g. "Java (8+)" -> "java", "Generative AI (LLMs, diffusion)" -> "generative ai"
    no_parens = re.sub(r"\([^)]*\)", "", cs_clean).strip()
    if no_parens and no_parens != cs_clean:
        if _matches_single_skill(no_parens, allowed_skills):
            return True

    # Strip common non-skill suffixes
    stripped = re.sub(
        r"\b(development|developer|engineer|programming|framework|frameworks|library|libraries|stack|technologies|tools|pipelines|pipeline|architectures|architecture|models|model|integration)\b",
        "",
        no_parens or cs_clean,
    ).strip()
    if stripped and stripped != cs_clean:
        if stripped in allowed_skills:
            return True

    # Word-boundary match for multi-word / descriptive phrases (e.g., "LLM integration (RAG, vector search)")
    for candidate_skill in allowed_skills:
        if len(candidate_skill) >= 3 and _contains_token(cs_clean, candidate_skill):
            # Avoid matching "react" inside "react native" or "java" inside "javascript"
            if candidate_skill == "react" and "react native" in cs_clean:
                continue
            return True
        if len(cs_clean) >= 4 and _contains_token(candidate_skill, cs_clean):
            return True

    return False


def _split_or_alternatives(cs_clean: str) -> List[str]:
    """Split explicit OR-alternative skill expressions like 'Java / C++ / C#' or 'Python or Go'."""
    if any(prefix in cs_clean for prefix in _FALSE_SUBSTRING_PREFIXES):
        return [cs_clean]
    # Split on slash or 'or' outside parentheses
    parts = [p.strip() for p in re.split(r"\s*/\s*|\s+\bor\b\s+", cs_clean) if p.strip()]
    return parts if len(parts) > 1 else [cs_clean]


def _matches_any_skill(cs: str, allowed_skills: set) -> bool:
    """Check if a core skill string (or any branch of an OR-alternative) matches candidate skills."""
    if not cs:
        return False
    cs_clean = re.sub(r"\s+", " ", cs.lower().strip())

    if _matches_single_skill(cs_clean, allowed_skills):
        return True

    alts = _split_or_alternatives(cs_clean)
    if len(alts) > 1:
        return any(_matches_single_skill(alt, allowed_skills) for alt in alts)

    # Also handle parenthetical examples like "Agent frameworks (LangChain, LangGraph)"
    paren_items = re.findall(r"\(([^)]+)\)", cs_clean)
    for p_text in paren_items:
        for item in re.split(r"[,;/]|\bor\b", p_text):
            item_c = item.strip()
            if len(item_c) >= 2 and _matches_single_skill(item_c, allowed_skills):
                return True

    return False


def _is_incompatible_skill(cs: str, incompatible_stacks: set) -> bool:
    """Return True if cs explicitly names an incompatible primary stack (and is NOT an OR-choice with a candidate skill)."""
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


def _group_interchangeable_core_skills(
    cleaned_core: List[str],
    raw_text: str = "",
) -> List[str]:
    """Collapse separately listed interchangeable languages/frameworks into OR-groups when appropriate.

    Example: ['Java', 'C++', 'C#'] -> ['Java / C++ / C#'] when JD lists them as alternatives
    (e.g. 'Java, C++, or C#'), preventing false rejections on Amazon/enterprise SDE roles.
    """
    raw_lower = (raw_text or "").lower()
    has_or_cue = bool(re.search(r"\b(or|such as|including|one of|either)\b|/", raw_lower))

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
        if len(items) >= 2 and (has_or_cue or key in ("fe", "cloud", "db") or len(items) >= 3):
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
    """Verify meaningful overlap with core skills, guarding against mismatched primary stacks
    and generic-only matches (like PHP Developer matching HTML/CSS/JS/MySQL)."""
    rules_config = rules_config or {}
    core_skills = structured_data.get("core_skills", [])

    if not core_skills or not isinstance(core_skills, list):
        return {"override": False}

    cleaned_core = [str(s).lower().strip() for s in core_skills if str(s).strip()]
    if not cleaned_core:
        return {"override": False}

    grouped_core = _group_interchangeable_core_skills(cleaned_core, raw_text=raw_text)

    incompatible_stacks = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    generic_skills = {s.lower().strip() for s in rules_config.get("generic_supporting_skills", [])}
    min_ratio = float(rules_config.get("core_skill_match_min_ratio", 0.4))

    matched: List[str] = []
    unmatched: List[str] = []
    incompatible_missing: List[str] = []

    for cs in grouped_core:
        if _matches_any_skill(cs, allowed_skills):
            matched.append(cs)
        else:
            unmatched.append(cs)
            # Only flag as hard incompatible if it isn't an OR-group containing any candidate skill
            if _is_incompatible_skill(cs, incompatible_stacks):
                incompatible_missing.append(cs)

    # Check 1: Explicit incompatible primary stack required (e.g., PHP, C#, .NET, Salesforce, ServiceNow)
    # Exception: minor incidental mention like mobile client list ("android", "ios") alongside strong Java+React match
    non_mobile_incompat = [s for s in incompatible_missing if s not in {"android", "ios"}]
    if non_mobile_incompat:
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible: Role requires incompatible primary stack(s): {', '.join(non_mobile_incompat)}."
            ),
            "match_ratio": len(matched) / len(grouped_core),
            "matched": matched,
            "unmatched": unmatched,
        }

    # Check 2: Generic-only match guard (e.g., matching HTML/CSS/JS/MySQL while missing primary non-generic skill)
    non_generic_matched = [m for m in matched if m not in generic_skills]
    non_generic_unmatched = [u for u in unmatched if u not in generic_skills]
    if unmatched and not non_generic_matched and non_generic_unmatched:
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible: Only generic supporting skills matched ({', '.join(matched) or 'none'}), "
                f"while primary required skills are missing ({', '.join(non_generic_unmatched[:6])})."
            ),
            "match_ratio": len(matched) / len(grouped_core),
            "matched": matched,
            "unmatched": unmatched,
        }

    # Check 3: Overall core skill overlap ratio (when >= 2 core requirement groups exist)
    match_ratio = len(matched) / len(grouped_core)
    if len(grouped_core) >= 2 and match_ratio < min_ratio:
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible: Candidate lacks {len(unmatched)}/{len(grouped_core)} core skill groups. "
                f"Missing: {', '.join(unmatched[:8])}. Match ratio: {match_ratio:.0%}."
            ),
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
        }

    return {
        "override": False,
        "match_ratio": match_ratio,
        "matched": matched,
        "unmatched": unmatched,
    }


# ---------------------------------------------------------------------------
# Layer 3: Post-LLM Programmatic Validation
# ---------------------------------------------------------------------------

def validate_llm_eligibility(
    llm_result: Dict[str, Any],
    rules_config: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Programmatically validate the LLM's structured eligibility output."""
    min_ratio = float(rules_config.get("core_skill_match_min_ratio", 0.4))
    incompatible_stacks = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}

    role_domain_match = llm_result.get("role_domain_match")
    core_skill_match_ratio = llm_result.get("core_skill_match_ratio")
    seniority_compatible = llm_result.get("seniority_compatible")
    eligible_raw = str(llm_result.get("eligible") or llm_result.get("Eligible") or "").strip().upper()
    reasoning = str(llm_result.get("reasoning") or llm_result.get("Reasoning") or "")
    role_domain = str(llm_result.get("role_domain") or "Unknown")
    structured_domain = str((structured_data or {}).get("domain") or "")

    missing_core = llm_result.get("candidate_missing_core_skills", [])
    core_required = llm_result.get("core_skills_required", [])

    rejection_reasons = []

    # Check 1: Role domain match (both LLM flag and programmatic domain check)
    if role_domain_match is False:
        rejection_reasons.append(f"Role domain '{role_domain}' does not match candidate's domain.")
    if _is_incompatible_domain(role_domain, rules_config) or _is_incompatible_domain(structured_domain, rules_config):
        rejection_reasons.append(f"Domain '{role_domain or structured_domain}' is in incompatible domains list.")

    # Check 2: Incompatible primary stack in LLM-reported missing skills
    # Also collect OR-satisfied branches (e.g. "C++" / "C#" when "java / c++ / c#" is in eval_structured)
    has_core_lower = {str(s).lower().strip() for s in (llm_result.get("candidate_has_core_skills") or []) if str(s).strip()}
    or_satisfied_branches: set[str] = set()
    for req_item in (structured_data or {}).get("core_skills", []) or []:
        req_s = str(req_item).lower().strip()
        alts = _split_or_alternatives(req_s)
        if len(alts) > 1:
            # If any branch was matched (either in LLM's has_core or simple token overlap), all sibling branches are non-blocking
            if any(any(h == alt or _contains_token(h, alt) or _contains_token(alt, h) for h in has_core_lower) for alt in alts) or not has_core_lower:
                for alt in alts:
                    or_satisfied_branches.add(alt)

    effective_missing = [
        str(s) for s in (missing_core if isinstance(missing_core, list) else [])
        if str(s).lower().strip() not in or_satisfied_branches
    ]

    if effective_missing:
        bad_missing = [
            s for s in effective_missing
            if _is_incompatible_skill(s, incompatible_stacks) and s.lower().strip() not in {"android", "ios"}
        ]
        if bad_missing:
            rejection_reasons.append(f"Missing incompatible primary stack(s): {', '.join(bad_missing[:5])}.")

    # Check 3: Core skill match ratio (skip override if OR-branches inflated LLM's missing count)
    if core_skill_match_ratio is not None and len(effective_missing) == len(missing_core if isinstance(missing_core, list) else []):
        try:
            ratio = float(core_skill_match_ratio)
            if ratio < min_ratio:
                rejection_reasons.append(
                    f"Core skill match ratio ({ratio:.0%}) is below minimum threshold ({min_ratio:.0%})."
                )
        except (ValueError, TypeError):
            pass

    # Check 4: Missing core skills aligned with min_ratio
    # Count missing skills against the LLM's own denominator (core_required, or has+missing),
    # and collapse multiple sub-items belonging to one slash-group in structured_data["core_skills"]
    # so ["Claude Code", "AWS Kiro", "OpenAI Codex", "GitHub Copilot"] counts as 1 group, not 4.
    collapsed_missing = []
    seen_groups = set()
    req_groups = [str(x).lower().strip() for x in ((structured_data or {}).get("core_skills") or []) if str(x).strip()]
    for m_item in effective_missing:
        m_low = m_item.lower().strip()
        matched_grp = None
        for idx, grp in enumerate(req_groups):
            alts = _split_or_alternatives(grp)
            if len(alts) > 1 and any(m_low == alt or _contains_token(alt, m_low) or _contains_token(m_low, alt) for alt in alts):
                matched_grp = f"__grp_{idx}"
                break
        if matched_grp:
            if matched_grp not in seen_groups:
                seen_groups.add(matched_grp)
                collapsed_missing.append(m_item)
        else:
            collapsed_missing.append(m_item)

    core_req_count = len(core_required) if isinstance(core_required, list) else 0
    denom = max(core_req_count, len(has_core_lower) + len(collapsed_missing))
    if core_req_count >= 2 and denom >= 2 and collapsed_missing:
        # Only count missing items that belong to core_required if core_required is populated cleanly
        missing_count = min(len(collapsed_missing), denom)
        actual_ratio = max(0.0, 1.0 - (missing_count / denom))
        if actual_ratio < min_ratio:
            rejection_reasons.append(
                f"Candidate missing too many core skills ({missing_count}/{denom}): "
                f"{', '.join(collapsed_missing[:6])}."
            )

    # Check 5: Seniority compatibility
    if seniority_compatible is False:
        rejection_reasons.append("Seniority level is not compatible with candidate's experience.")

    # Check 6: Parse LLM's eligible field with conservative default
    if any(neg in eligible_raw for neg in ["NO", "NOT", "INELIGIBLE", "FALSE", "REJECT"]):
        llm_says_no = True
    elif eligible_raw in ["YES", "TRUE", "ELIGIBLE"] or eligible_raw.startswith("YES"):
        llm_says_no = False
    else:
        llm_says_no = True

    if llm_says_no:
        rejection_reasons.append("LLM evaluation determined candidate is not eligible.")

    if rejection_reasons:
        combined_reasoning = (
            reasoning + " | Post-validation: " + "; ".join(rejection_reasons)
            if reasoning
            else "; ".join(rejection_reasons)
        )
        return {
            "Eligible": "NO",
            "Reasoning": combined_reasoning,
            "role_domain": role_domain,
            "validation_flags": rejection_reasons,
        }

    return {
        "Eligible": "YES",
        "Reasoning": reasoning,
        "role_domain": role_domain,
        "validation_flags": [],
    }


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

    # Preserve portal role if LLM failed to extract one
    extracted_role = str(structured_dict.get("role") or "").strip()
    if job_role and (not extracted_role or extracted_role.lower() == "not provided"):
        structured_dict["role"] = job_role

    return {"structured_data": structured_dict}


def eligibility_node(state: JDState) -> JDState:
    structured_data = state.get("structured_data", {})
    raw_text = state.get("raw_text", "")
    cleaned_text = state.get("current_text", "")
    job_role = state.get("job_role", "")
    company = state.get("company", "")

    # Layer 1: Deterministic hard filters (title, domain, empty extraction, experience ceiling)
    hard_filter_result = apply_hard_filters(structured_data, raw_text=raw_text, job_role=job_role)
    if hard_filter_result.get("override"):
        return {
            "eligibility_result": {
                "Eligible": "NO",
                "Reasoning": hard_filter_result.get("reason", "Ineligible based on hard filter."),
            },
            "profile_data": state.get("profile_data", ""),
        }

    # Load parsed profile (using compact_profile so prompts stay within Groq's 8k TPM limit)
    parsed_profile = parse_candidate_profile()
    compact_profile = state.get("profile_data", "") or parsed_profile.get("compact_profile", "")
    rules_config = parsed_profile.get("rules_config", {})
    allowed_skills = parsed_profile.get("allowed_skills", set())

    # Layer 2a: Deterministic core skill overlap & primary stack mismatch check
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
                "Reasoning": skill_check.get("reason", "Ineligible: core skill mismatch."),
            },
            "profile_data": compact_profile,
        }

    # Layer 2b: LLM semantic evaluation (preserve OR-grouped core_skills view if collapsed)
    eval_structured = dict(structured_data)
    raw_core = structured_data.get("core_skills", [])
    if isinstance(raw_core, list) and raw_core:
        grouped_view = _group_interchangeable_core_skills(
            [str(s).lower().strip() for s in raw_core if str(s).strip()],
            raw_text=cleaned_text or raw_text,
        )
        if len(grouped_view) < len(raw_core):
            eval_structured["core_skills"] = grouped_view

    prompt = get_eligibility_prompt(
        eval_structured,
        compact_profile,
        evidence_summary="",
        job_role=job_role,
        company=company,
    )
    llm_result = run_llm_json_step(cleaned_text, prompt, ELIGIBILITY_MODELS)

    # Layer 3: Post-LLM programmatic validation
    final_result = validate_llm_eligibility(llm_result, rules_config, structured_data=eval_structured)

    return {
        "eligibility_result": final_result,
        "profile_data": compact_profile,
    }


def load_all_resumes() -> str:
    return load_clean_resumes()


def resume_selector_node(state: JDState) -> JDState:
    structured_data = state.get("structured_data", {})
    job_role = state.get("job_role", "")
    all_resumes_text = load_all_resumes()

    prompt = get_resume_selection_prompt(structured_data, all_resumes_text, job_role=job_role)
    llm_result = run_llm_json_step(state.get("current_text", ""), prompt, ELIGIBILITY_MODELS)

    fit_resume_raw = str(llm_result.get("fit_resume") or "").strip()
    reasoning = str(llm_result.get("reasoning") or "")

    eligibility_result = dict(state.get("eligibility_result", {}))
    fit_upper = fit_resume_raw.upper().replace(" ", "").replace("_", "").replace("-", "")

    if "NONE" in fit_upper or fit_upper in ["NO", "INELIGIBLE", "FALSE", ""]:
        eligibility_result["Eligible"] = "NO"
        eligibility_result["fit_resume"] = "NONE"
        eligibility_result["Reasoning"] = eligibility_result.get("Reasoning", "") + f" | Resume Selector Rejected: {reasoning}"
    elif fit_upper == "AI" or "AIFULLSTACK" in fit_upper:
        eligibility_result["fit_resume"] = "AI"
        eligibility_result["Reasoning"] = eligibility_result.get("Reasoning", "") + f" | Selected Resume: AI - {reasoning}"
    elif "FULLSTACK" in fit_upper:
        eligibility_result["fit_resume"] = "FullStack"
        eligibility_result["Reasoning"] = eligibility_result.get("Reasoning", "") + f" | Selected Resume: FullStack - {reasoning}"
    else:
        eligibility_result["Eligible"] = "NO"
        eligibility_result["fit_resume"] = "NONE"
        eligibility_result["Reasoning"] = eligibility_result.get("Reasoning", "") + f" | Unrecognized resume '{fit_resume_raw}': {reasoning}"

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
        return {"id": jid, "source_job_id": sjid, "eligible": "NO", "reasoning": "Empty job description."}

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
    fit_resume_val = eligibility_result.get("fit_resume")
    reasoning_val = eligibility_result.get("Reasoning", "")

    return {
        "id": jid,
        "source_job_id": sjid,
        "eligible": eligible_val,
        "reasoning": reasoning_val,
        "cleaned_description": final_state.get("current_text", ""),
        "structured_data": final_state.get("structured_data", {}),
        "fit_resume": fit_resume_val,
    }
