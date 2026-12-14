import re
from typing import Any, Dict, List, Optional, Tuple

from graphs.constants import (
    _CANDIDATE_TITLE_TRACK_RE,
    _FALSE_SUBSTRING_PREFIXES,
    _INTERCHANGEABLE_BACKEND_LANGS,
    _INTERCHANGEABLE_CLOUDS,
    _INTERCHANGEABLE_DBS,
    _INTERCHANGEABLE_FRONTEND_FRAMEWORKS,
    _NEGATION_PREFIX_RE,
    _STRICT_ARCHITECT_RE,
    _TITLE_INCOMPATIBLE_PATTERNS,
    _clean_portal_role,
    _contains_token,
    _is_incompatible_domain,
    _is_incompatible_skill,
    _is_preferred_or_optional_skill,
    _split_or_alternatives,
    is_eligible_flag,
)
from graphs.experience import (
    _extract_exp_years_range,
    _is_valid_exp_years,
    _normalize_structured_data,
    _parse_exp_phrase,
    _to_optional_float,
)
from utils.profile_parser import parse_candidate_profile


def _is_negated_match(text: str, match_start: int) -> bool:
    prefix = text[max(0, match_start - 20) : match_start]
    return bool(re.search(_NEGATION_PREFIX_RE, prefix, re.IGNORECASE))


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
    candidate_exp_label = "~2.8 yrs" if candidate_exp == 2 else f"~{candidate_exp:g} yrs"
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
            if has_or_candidate and matched_tok not in {
                "data engineer", "data engineers", "qa engineer", "sdet", "test engineer",
                "partner solutions specialist", "rpa", "uipath", "salesforce", "servicenow", "sap", "abap",
            }:
                stretch_reasons.append(f"Title '{role_lower}' mentions '{matched_tok}' alongside a candidate-track stack.")
                continue
            if matched_tok in {"android", "ios"} and is_backend_api_context:
                continue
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
                "reason": f"Ineligible: JD requires {min_req_exp:g}+ years ({exp_source or 'extracted'}; hard ceiling is {exp_hard_ceiling:g}, candidate has {candidate_exp_label}).",
            }
        if min_req_exp >= 5 and max_req_exp is not None and max_req_exp >= 8:
            return {
                "override": True,
                "eligible": "NO",
                "reason": f"Ineligible: JD experience range ({exp_source or f'{min_req_exp:g}-{max_req_exp:g} yrs'}) targets senior 5-8+ yrs.",
            }
        if min_req_exp >= 4:
            stretch_reasons.append(
                f"Experience requirement ({exp_source or f'{min_req_exp:g}+ yrs'}) is slightly above {candidate_exp_label}; evaluate as STRETCH if core stack is strong."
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


def _has_local_or_cue(items: List[str], raw_text: str) -> bool:
    """Check whether raw_text actually presents `items` as alternatives (OR-list),
    instead of triggering on any unrelated '/' or 'or' in the entire JD."""
    if not raw_text or len(items) < 2:
        return False
    raw_lower = raw_text.lower()
    escaped_group = "(?:" + "|".join(re.escape(x) for x in items) + ")"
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
        return {
            "override": False,
            "matched": [],
            "unmatched": [],
            "incompatible_flags": [],
            "match_ratio": 1.0,
            "grouped_core": [],
        }

    cleaned_core = [str(s).lower().strip() for s in core_skills if str(s).strip()]
    if not cleaned_core:
        return {
            "override": False,
            "matched": [],
            "unmatched": [],
            "incompatible_flags": [],
            "match_ratio": 1.0,
            "grouped_core": [],
        }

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
            "grouped_core": grouped_core,
        }

    # Guard 2: 1 incompatible primary stack AND either low overlap (<50%) or ONLY generic basics matched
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
            "grouped_core": grouped_core,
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
            "grouped_core": grouped_core,
        }

    return {
        "override": False,
        "match_ratio": match_ratio,
        "matched": matched,
        "unmatched": unmatched,
        "incompatible_flags": non_mobile_incompat,
        "grouped_core": grouped_core,
    }


# ---------------------------------------------------------------------------
# Layer 3: Recall-First Post-LLM Validation
# ---------------------------------------------------------------------------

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
    elif is_eligible_flag(eligible_raw) or eligible_raw.startswith("YES"):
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
    # (only suppress siblings when at least one branch is actually present in candidate_has_core_skills)
    req_list = (structured_data or {}).get("required_core_skills") or (structured_data or {}).get("core_skills") or []
    or_satisfied_branches: set = set()
    for req_item in req_list:
        req_s = str(req_item).lower().strip()
        alts = _split_or_alternatives(req_s)
        if len(alts) > 1 and has_core_lower:
            if any(
                any(h == alt or _contains_token(h, alt) or _contains_token(alt, h) for h in has_core_lower)
                for alt in alts
            ):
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
