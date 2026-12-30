import re
from typing import Any, Dict, List, Optional, Tuple

from shared.job_parsing import (
    ROLE_CATEGORY_PRIORITY,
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
from shared.experience import (
    _extract_exp_years_range,
    _is_valid_exp_years,
    _normalize_structured_data,
    _parse_exp_phrase,
    _to_optional_float,
)
from shared.role_classifier import (
    classify_job_role,
    evaluate_location_fit,
    resolve_final_role_category,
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


def _get_tier_config(rules_config: Dict[str, Any], role_category: str) -> Dict[str, Any]:
    from profile_store import load_profile_bundle
    bundle = load_profile_bundle()
    tiers = rules_config.get("role_tiers") or {}
    if role_category in tiers and isinstance(tiers[role_category], dict):
        return tiers[role_category]
    fb_track = bundle.tracks.fallback_track
    fb_spec = bundle.tracks.tracks.get(fb_track)
    if fb_spec:
        return {
            "priority": fb_spec.priority,
            "experience_hard_ceiling_years": float(fb_spec.experience_policy.experience_hard_ceiling_years),
            "experience_senior_range_min": float(fb_spec.experience_policy.experience_senior_range_min),
            "experience_senior_range_max": float(fb_spec.experience_policy.experience_senior_range_max),
            "stretch_exp_threshold": float(fb_spec.experience_policy.stretch_exp_threshold),
            "core_skill_match_min_ratio": float(fb_spec.experience_policy.core_skill_match_min_ratio),
            "single_incompatible_min_ratio": float(fb_spec.experience_policy.single_incompatible_min_ratio),
            "allow_non_india_location": bool(fb_spec.location_policy.allow_non_india_location),
            "allow_other_india_cities": bool(fb_spec.location_policy.allow_other_india_cities),
            "other_india_city_is_stretch": bool(fb_spec.location_policy.other_india_city_is_stretch),
            "allow_contract": bool(fb_spec.allow_contract),
            "allow_stretch_seniority_titles": bool(fb_spec.allow_stretch_seniority_titles),
            "flexible_adjacent_stacks": list(fb_spec.flexible_adjacent_stacks),
            "flexible_domains": list(fb_spec.flexible_domains),
        }
    ep = bundle.job_rules.experience_policy
    return {
        "priority": ROLE_CATEGORY_PRIORITY.get(role_category, len(bundle.tracks.tracks) + 1),
        "experience_hard_ceiling_years": float(ep.hard_ceiling_years),
        "experience_senior_range_min": float(ep.hard_ceiling_years),
        "experience_senior_range_max": float(ep.pre_llm_yoe_cutoff),
        "stretch_exp_threshold": float(ep.hard_ceiling_years - ep.buffer_years),
        "core_skill_match_min_ratio": float(bundle.job_rules.core_skill_match_min_ratio),
        "single_incompatible_min_ratio": float(bundle.job_rules.core_skill_match_min_ratio),
        "allow_non_india_location": False,
        "allow_other_india_cities": True,
        "other_india_city_is_stretch": False,
        "allow_contract": False,
        "allow_stretch_seniority_titles": False,
        "flexible_adjacent_stacks": [],
        "flexible_domains": [],
    }


def _is_domain_blocked_for_category(domain_str: str, rules_config: Dict[str, Any], role_category: str) -> Tuple[bool, bool]:
    """Return (hard_blocked, is_flexible_stretch_domain) for a job domain."""
    if not _is_incompatible_domain(domain_str, rules_config):
        return False, False
    tier_cfg = _get_tier_config(rules_config, role_category)
    flex_domains = {d.strip().lower() for d in tier_cfg.get("flexible_domains", [])}
    d_clean = (domain_str or "").strip().lower()
    if flex_domains and any(fd in d_clean or d_clean in fd for fd in flex_domains if fd):
        return False, True
    return True, False


# ---------------------------------------------------------------------------
# Layer 1: Priority-Tiered Deterministic Hard Filters
# AI (Priority 1): flexible exp/location/adjacent tools.
# MERN (Priority 2): moderate flexibility.
# Java (Priority 3): strict exp, seniority, skills, location, employment type.
# OTHER (Priority 4): completely ignore/reject.
# ---------------------------------------------------------------------------

def apply_hard_filters(
    structured_data: Dict[str, Any],
    raw_text: str = "",
    job_role: str = "",
    role_info: Optional[Dict[str, Any]] = None,
    company: str = "",
) -> Dict[str, Any]:
    from profile_store import load_profile_bundle
    from profile_store.computed import get_employment_type_policy, is_blacklisted_company

    bundle = load_profile_bundle()
    parsed_profile = parse_candidate_profile()
    rules_config = parsed_profile["rules_config"]

    comp_check = str(company or structured_data.get("company") or "").strip()
    if comp_check and is_blacklisted_company(comp_check, bundle):
        return {
            "override": True,
            "eligible": "NO",
            "role_category": "OTHER",
            "role_priority": ROLE_CATEGORY_PRIORITY["OTHER"],
            "reason": f"Ineligible: company '{comp_check}' is blacklisted in job_rules.blacklisted_companies.",
        }

    if role_info is None:
        role_info = classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)

    role_category = role_info.get("category", "OTHER")
    role_priority = int(role_info.get("priority", ROLE_CATEGORY_PRIORITY.get(role_category, len(bundle.tracks.tracks) + 1)))

    # 0. Incomplete / Empty Extraction Guard — NEVER silently drop without checking raw JD via LLM
    core_skills = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    secondary_skills = structured_data.get("secondary_skills") or []
    responsibilities = structured_data.get("responsibilities") or []
    extraction_incomplete = not core_skills and not secondary_skills and not responsibilities

    # Reject unambiguous non-target roles immediately
    if role_category == "OTHER" and role_info.get("is_unrelated_hard_block"):
        return {
            "override": True,
            "eligible": "NO",
            "role_category": "OTHER",
            "role_priority": ROLE_CATEGORY_PRIORITY["OTHER"],
            "reason": f"Ineligible (OTHER — ignored): {role_info.get('reason', 'Unrelated to target tracks.')}",
        }

    # For OTHER roles without a hard block, use configured fallback track baseline until LLM confirms category
    fb_track = bundle.tracks.fallback_track
    effective_tier_cat = role_category if role_category in bundle.tracks.tracks else fb_track
    tier_cfg = _get_tier_config(rules_config, effective_tier_cat)

    candidate_exp = parsed_profile["candidate_experience"]
    try:
        from shared.resume_analysis import get_canonical_profile_experience_summary

        _canon_exp = get_canonical_profile_experience_summary()
        candidate_exp_label = f"~{_canon_exp['effective_years']:g} yrs"
    except Exception:
        candidate_exp_label = f"~{candidate_exp:g} yrs"
    exp_hard_ceiling = float(tier_cfg.get("experience_hard_ceiling_years", rules_config.get("experience_hard_ceiling_years", 6)))
    exp_senior_min = float(tier_cfg.get("experience_senior_range_min", 5))
    exp_senior_max = float(tier_cfg.get("experience_senior_range_max", 8))
    stretch_exp_threshold = float(tier_cfg.get("stretch_exp_threshold", 4))
    allow_stretch_seniority = bool(tier_cfg.get("allow_stretch_seniority_titles", False))
    ai_relaxable = {t.strip().lower() for t in rules_config.get("ai_relaxable_seniority_titles", [])}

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

    # 1. Seniority & Non-Target Title Rejection (tiered by AI/MERN/Java!)
    seniority_hard_reject = rules_config.get("seniority_hard_reject", [])
    for source_label, role_lower in roles_to_check:
        arch_strict = _STRICT_ARCHITECT_RE.search(role_lower)
        if arch_strict and not _is_negated_match(role_lower, arch_strict.start()):
            matched_arch = arch_strict.group(0).strip().lower()
            if (
                allow_stretch_seniority
                and matched_arch == "technical architect"
                and (min_req_exp is None or min_req_exp < exp_hard_ceiling)
            ):
                stretch_reasons.append(f"AI flexible policy: '{role_lower}' kept as STRETCH despite '{matched_arch}'.")
            else:
                return {
                    "override": True,
                    "eligible": "NO",
                    "role_category": role_category,
                    "role_priority": role_priority,
                    "reason": f"Ineligible ({role_category}): {source_label} '{role_lower}' is senior architect title '{matched_arch}'.",
                }

        # Architect IC / Solutions / AI Architect rules
        if re.search(r"\barchitect\b", role_lower):
            if min_req_exp is not None and min_req_exp >= exp_hard_ceiling:
                return {
                    "override": True,
                    "eligible": "NO",
                    "role_category": role_category,
                    "role_priority": role_priority,
                    "reason": f"Ineligible ({role_category}): {source_label} '{role_lower}' requires {min_req_exp:g}+ yrs as Architect.",
                }
            if role_category == "AI" and re.search(r"\b(?:ai|ml|solutions?|software|application|cloud|genai|llm|agentic)\b", role_lower):
                stretch_reasons.append(f"AI flexible policy: Architect-level IC/Solutions title '{role_lower}' allowed as STRETCH.")
            elif role_category == "MERN" and re.search(r"\b(?:solutions?|software|application|cloud|web|front[\s-]?end|full[\s-]?stack)\b", role_lower) and (
                min_req_exp is None or min_req_exp <= 5
            ):
                stretch_reasons.append(f"MERN Architect-level IC/Solutions title '{role_lower}' flagged as STRETCH.")
            elif re.search(r"\b(?:ai|solutions?|software|application|cloud|genai|llm)\b", role_lower) and (
                min_req_exp is not None and min_req_exp <= 5
            ):
                stretch_reasons.append(f"Architect-level IC/Solutions title '{role_lower}' within <=5 yrs range.")
            elif min_req_exp is None and not re.search(r"\b(?:ai|genai|llm|solutions?)\b", role_lower):
                return {
                    "override": True,
                    "eligible": "NO",
                    "role_category": role_category,
                    "role_priority": role_priority,
                    "reason": f"Ineligible ({role_category}): {source_label} '{role_lower}' is an un-scoped Architect role.",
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
                if (
                    allow_stretch_seniority
                    and title_clean in ai_relaxable
                    and (min_req_exp is None or min_req_exp < exp_hard_ceiling)
                ):
                    stretch_reasons.append(
                        f"AI flexible policy: '{role_lower}' contains '{title_clean}', kept as STRETCH for hands-on AI review."
                    )
                    continue
                return {
                    "override": True,
                    "eligible": "NO",
                    "role_category": role_category,
                    "role_priority": role_priority,
                    "reason": f"Ineligible ({role_category}): {source_label} '{role_lower}' contains non-target designation '{title_clean}'.",
                }

    # 2. Explicit Incompatible Stack/Discipline in Title (AI-flex & OR-aware)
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
            if role_category == "AI" and matched_tok in {"data engineer", "data engineers", "devops", "c++", "cpp"}:
                stretch_reasons.append(f"AI flexible policy: title '{role_lower}' includes adjacent '{matched_tok}'.")
                continue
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
                "role_category": role_category,
                "role_priority": role_priority,
                "reason": f"Ineligible ({role_category}): {source_label} '{role_lower}' explicitly specifies incompatible stack/role '{matched_tok}'.",
            }

    # 3. Incompatible Domain Rejection (AI allows ML-adjacent Data/Infra/Systems domains as STRETCH)
    domain_blocked, domain_is_flex = _is_domain_blocked_for_category(domain_str, rules_config, role_category)
    if domain_blocked:
        return {
            "override": True,
            "eligible": "NO",
            "role_category": role_category,
            "role_priority": role_priority,
            "reason": f"Ineligible ({role_category}): Domain '{domain_str}' is incompatible with candidate's tracks.",
        }
    if domain_is_flex:
        stretch_reasons.append(f"AI flexible policy: adjacent domain '{domain_str}' kept eligible as STRETCH if role is hands-on AI/ML.")

    # 4. Experience Hard Ceiling (tiered: AI <=7.9 yrs, MERN <=6.9 yrs, Java <=5.9 yrs)
    if min_req_exp is not None:
        if min_req_exp >= exp_hard_ceiling:
            return {
                "override": True,
                "eligible": "NO",
                "role_category": role_category,
                "role_priority": role_priority,
                "reason": (
                    f"Ineligible ({role_category}): JD requires {min_req_exp:g}+ years "
                    f"({exp_source or 'extracted'}; {role_category} hard ceiling is {exp_hard_ceiling:g}, candidate has {candidate_exp_label})."
                ),
            }
        if min_req_exp >= exp_senior_min and max_req_exp is not None and max_req_exp >= exp_senior_max:
            return {
                "override": True,
                "eligible": "NO",
                "role_category": role_category,
                "role_priority": role_priority,
                "reason": (
                    f"Ineligible ({role_category}): JD experience range "
                    f"({exp_source or f'{min_req_exp:g}-{max_req_exp:g} yrs'}) targets senior {exp_senior_min:g}-{exp_senior_max:g}+ yrs."
                ),
            }
        if (role_category == "AI" and min_req_exp > stretch_exp_threshold) or (
            role_category != "AI" and min_req_exp >= stretch_exp_threshold
        ):
            stretch_reasons.append(
                f"Experience requirement ({exp_source or f'{min_req_exp:g}+ yrs'}) is above {candidate_exp_label}; "
                f"evaluate as STRETCH under {role_category} policy."
            )

    # 5. Dynamic Employment Type & Unpaid Compensation Checks (from preferences.json + job_rules.employment_type_catalog + tracks.json)
    emp_type_raw = str(structured_data.get("employment_type") or "").strip().lower()
    extra_notes_raw = " ".join(str(x) for x in (structured_data.get("extra") or []) if x).lower()
    emp_check_text = emp_type_raw if (emp_type_raw and emp_type_raw not in ("not provided", "none", "null", "n/a")) else ""
    combined_emp_text = f"{emp_check_text} {extra_notes_raw}".strip()
    emp_pol = get_employment_type_policy(bundle, track=effective_tier_cat)
    allowed_label = "/".join(emp_pol["allowed_types"])
    if combined_emp_text:
        for canon_name, spec_info in emp_pol["disallowed_types"].items():
            aliases = sorted(spec_info["aliases"], key=len, reverse=True)
            if not aliases:
                continue
            pat = r"\b(?:" + "|".join(re.escape(a).replace(r"\ ", r"[\s-]?").replace(r"\-", r"[\s-]?") for a in aliases) + r")\b"
            m_dis = re.search(pat, combined_emp_text)
            if m_dis and not _is_negated_match(combined_emp_text, m_dis.start()):
                return {
                    "override": True,
                    "eligible": "NO",
                    "role_category": role_category,
                    "role_priority": role_priority,
                    "reason": (
                        f"Ineligible ({role_category}): allowed employment type(s) [{allowed_label}]; "
                        f"'{canon_name}' roles are excluded ('{emp_check_text or m_dis.group(0)}')."
                    ),
                }
        for canon_name, spec_info in emp_pol["contract_relaxed_types"].items():
            aliases = sorted(spec_info["aliases"], key=len, reverse=True)
            if not aliases:
                continue
            pat = r"\b(?:" + "|".join(re.escape(a).replace(r"\ ", r"[\s-]?").replace(r"\-", r"[\s-]?") for a in aliases) + r")\b"
            m_rel = re.search(pat, combined_emp_text)
            if m_rel and not _is_negated_match(combined_emp_text, m_rel.start()):
                stretch_reasons.append(f"Employment type '{emp_check_text or m_rel.group(0)}' ({canon_name}) allowed as STRETCH for {effective_tier_cat}.")

    if not bundle.preferences.compensation_preference.accepts_unpaid:
        sal_raw = f"{structured_data.get('salary') or ''} {extra_notes_raw} {portal_role}".lower()
        m_unpaid = re.search(r"\b(?:unpaid|no\s+pay|non[\s-]?paid|volunteer(?:ing)?|equity[\s-]?only|commission[\s-]?only)\b", sal_raw)
        if m_unpaid and not _is_negated_match(sal_raw, m_unpaid.start()):
            return {
                "override": True,
                "eligible": "NO",
                "role_category": role_category,
                "role_priority": role_priority,
                "reason": f"Ineligible ({role_category}): unpaid/equity-only role excluded by preferences.compensation_preference.accepts_unpaid=false ('{m_unpaid.group(0)}').",
            }

    # 6. Location Compatibility Check (tiered: AI flexible, MERN moderate, Java strict)
    location_check = evaluate_location_fit(
        str(structured_data.get("location") or ""),
        category=effective_tier_cat,
        extra=structured_data.get("extra") if isinstance(structured_data.get("extra"), list) else None,
        raw_text=raw_text,
        rules_config=rules_config,
    )
    if location_check["status"] == "REJECT" and role_category not in ("AI", "OTHER"):
        return {
            "override": True,
            "eligible": "NO",
            "role_category": role_category,
            "role_priority": role_priority,
            "location_check": location_check,
            "reason": f"Ineligible ({role_category}): {location_check['reason']}",
        }
    if location_check["status"] == "STRETCH" or (
        role_category == "AI" and location_check.get("is_restricted_non_india")
    ):
        stretch_reasons.append(location_check["reason"])

    return {
        "override": False,
        "extraction_incomplete": extraction_incomplete,
        "stretch_reasons": stretch_reasons,
        "min_req_exp": min_req_exp,
        "max_req_exp": max_req_exp,
        "role_category": role_category,
        "role_priority": role_priority,
        "role_info": role_info,
        "location_check": location_check,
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
    role_category: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute core skill overlap against required_core_skills ONLY, using role-tier strictness
    configured in `profile/rules/job_rules.json` (defaults: AI 0.40, MERN 0.45, Java 0.50).
    """
    rules_config = rules_config or {}
    from profile_store import load_profile_bundle
    _bundle = load_profile_bundle()
    effective_cat = role_category if role_category in _bundle.tracks.tracks else _bundle.tracks.fallback_track
    tier_cfg = _get_tier_config(rules_config, effective_cat)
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

    all_incompatible_stacks = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    flexible_adjacent = {s.lower().strip() for s in tier_cfg.get("flexible_adjacent_stacks", [])}
    incompatible_stacks = (
        all_incompatible_stacks.difference(flexible_adjacent)
        if role_category == "AI"
        else all_incompatible_stacks
    )

    generic_skills = {s.lower().strip() for s in rules_config.get("generic_supporting_skills", [])}
    min_ratio = float(tier_cfg.get("core_skill_match_min_ratio", rules_config.get("core_skill_match_min_ratio", 0.35)))
    single_incompat_min_ratio = float(tier_cfg.get("single_incompatible_min_ratio", 0.50))

    matched: List[str] = []
    unmatched: List[str] = []
    incompatible_missing: List[str] = []
    adjacent_missing: List[str] = []

    for cs in grouped_core:
        if _matches_any_skill(cs, allowed_skills):
            matched.append(cs)
        else:
            unmatched.append(cs)
            if _is_incompatible_skill(cs, incompatible_stacks):
                incompatible_missing.append(cs)
            elif role_category == "AI" and _is_incompatible_skill(cs, flexible_adjacent):
                adjacent_missing.append(cs)

    match_ratio = len(matched) / len(grouped_core)
    non_generic_matched = [m for m in matched if m not in generic_skills]
    non_mobile_incompat = list(incompatible_missing)

    # Guard 1: 2+ distinct hard-incompatible primary stacks required
    if len(non_mobile_incompat) >= 2:
        return {
            "override": True,
            "eligible": "NO",
            "reason": f"Ineligible ({effective_cat}): Role requires multiple incompatible primary stacks: {', '.join(non_mobile_incompat)}.",
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat,
            "grouped_core": grouped_core,
        }

    # Guard 2: 1 hard-incompatible primary stack AND either weak overlap or ONLY generic basics matched
    if len(non_mobile_incompat) == 1 and (match_ratio < single_incompat_min_ratio or not non_generic_matched):
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible ({effective_cat}): Role requires incompatible primary stack '{non_mobile_incompat[0]}' "
                f"with weak non-generic overlap (match ratio: {match_ratio:.0%}, min: {single_incompat_min_ratio:.0%}, "
                f"matched: {', '.join(matched) or 'none'})."
            ),
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat,
            "grouped_core": grouped_core,
        }

    # Guard 2b: AI roles requiring 2+ missing adjacent stacks (e.g. Go + Spark + Databricks) with weak core overlap
    if role_category == "AI" and len(adjacent_missing) >= 2 and match_ratio < 0.55:
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible (AI): Role requires multiple unowned adjacent stacks ({', '.join(adjacent_missing)}) "
                f"with weak core overlap ({len(matched)}/{len(grouped_core)} = {match_ratio:.0%})."
            ),
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat + adjacent_missing,
            "grouped_core": grouped_core,
        }

    # Guard 3: Weak core skill overlap across ALL tracks (tiered thresholds: AI 40%, MERN 45%, Java 50%)
    if len(grouped_core) >= 3 and match_ratio < min_ratio:
        return {
            "override": True,
            "eligible": "NO",
            "reason": (
                f"Ineligible ({effective_cat}): Weak core skill overlap ({len(matched)}/{len(grouped_core)} = {match_ratio:.0%}, "
                f"min required: {min_ratio:.0%}). Missing: {', '.join(unmatched[:8])}."
            ),
            "match_ratio": match_ratio,
            "matched": matched,
            "unmatched": unmatched,
            "incompatible_flags": non_mobile_incompat + adjacent_missing,
            "grouped_core": grouped_core,
        }

    return {
        "override": False,
        "match_ratio": match_ratio,
        "matched": matched,
        "unmatched": unmatched,
        "incompatible_flags": non_mobile_incompat + adjacent_missing,
        "grouped_core": grouped_core,
    }


# ---------------------------------------------------------------------------
# Layer 3: Tiered Post-LLM Validation (AI flexible, MERN moderate, Java strict, OTHER ignored)
# ---------------------------------------------------------------------------

def validate_llm_eligibility(
    llm_result: Dict[str, Any],
    rules_config: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    min_req_exp: Optional[float] = None,
    role_info: Optional[Dict[str, Any]] = None,
    location_check: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    generic_skills = {s.lower().strip() for s in rules_config.get("generic_supporting_skills", [])}

    role_domain_match = llm_result.get("role_domain_match")
    core_skill_match_ratio = llm_result.get("core_skill_match_ratio")
    seniority_compatible = llm_result.get("seniority_compatible")
    eligible_raw = str(llm_result.get("eligible") or llm_result.get("Eligible") or "").strip().upper()
    tier_raw = str(llm_result.get("match_tier") or "").strip().upper()
    reasoning = str(llm_result.get("reasoning") or llm_result.get("Reasoning") or "").strip()
    role_domain = str(llm_result.get("role_domain") or "Unknown")
    structured_domain = str((structured_data or {}).get("domain") or "")

    base_role_info = role_info or classify_job_role(structured_data or {})
    final_category, cat_override_note = resolve_final_role_category(llm_result, base_role_info)
    final_priority = ROLE_CATEGORY_PRIORITY.get(final_category, 4)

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
    if cat_override_note:
        downgrade_reasons.append(cat_override_note)

    # Priority 4: Completely ignore/reject roles unrelated to AI, MERN, or Java
    if final_category == "OTHER":
        hard_rejection_reasons.append("Role is unrelated to AI, MERN, or Java (classified as OTHER — ignored).")

    from profile_store import load_profile_bundle as _load_pb_v
    _bundle_v = _load_pb_v()
    tier_cfg = _get_tier_config(rules_config, final_category if final_category in _bundle_v.tracks.tracks else _bundle_v.tracks.fallback_track)
    min_ratio = float(tier_cfg.get("core_skill_match_min_ratio", rules_config.get("core_skill_match_min_ratio", 0.35)))
    single_incompat_min_ratio = float(tier_cfg.get("single_incompatible_min_ratio", 0.50))
    exp_hard_ceiling = float(tier_cfg.get("experience_hard_ceiling_years", rules_config.get("experience_hard_ceiling_years", 6)))

    incompatible_stacks = {s.lower().strip() for s in rules_config.get("incompatible_primary_stacks", [])}
    if final_category == "AI":
        incompatible_stacks = incompatible_stacks.difference(
            {s.lower().strip() for s in tier_cfg.get("flexible_adjacent_stacks", [])}
        )

    if llm_says_no:
        hard_rejection_reasons.append("LLM evaluation determined candidate is not eligible.")

    # Enforce location policy for final resolved category (catches LLM flipping OTHER/AI -> MERN/Java or custom track!)
    if final_category not in ("AI", "OTHER"):
        loc_eval = location_check
        if loc_eval is None or loc_eval.get("_evaluated_for") != final_category:
            sd = structured_data or {}
            loc_eval = evaluate_location_fit(
                str(sd.get("location") or ""),
                category=final_category,
                extra=sd.get("extra") if isinstance(sd.get("extra"), list) else None,
                rules_config=rules_config,
            )
        if loc_eval["status"] == "REJECT":
            hard_rejection_reasons.append(loc_eval["reason"])
        elif loc_eval["status"] == "STRETCH":
            downgrade_reasons.append(loc_eval["reason"])
    elif final_category == "AI":
        sd = structured_data or {}
        loc_eval = location_check or evaluate_location_fit(
            str(sd.get("location") or ""),
            category="AI",
            extra=sd.get("extra") if isinstance(sd.get("extra"), list) else None,
            rules_config=rules_config,
        )
        if loc_eval.get("is_restricted_non_india"):
            downgrade_reasons.append(loc_eval["reason"])

    # Hard override 1: Unambiguous incompatible domain (respecting AI flexibility)
    if final_category != "OTHER" and role_domain_match is False:
        dom_blocked_1, _ = _is_domain_blocked_for_category(role_domain, rules_config, final_category)
        dom_blocked_2, _ = _is_domain_blocked_for_category(structured_domain, rules_config, final_category)
        if dom_blocked_1 or dom_blocked_2:
            hard_rejection_reasons.append(f"Domain '{role_domain or structured_domain}' is incompatible.")

    # Hard override 2: Incompatible primary stacks missing (tiered!)
    ratio_val: Optional[float] = None
    if core_skill_match_ratio is not None:
        try:
            ratio_val = float(core_skill_match_ratio)
        except (ValueError, TypeError):
            ratio_val = None

    if effective_missing and final_category != "OTHER":
        bad_missing = [
            s for s in effective_missing
            if _is_incompatible_skill(s, incompatible_stacks)
        ]
        if len(bad_missing) >= 2:
            hard_rejection_reasons.append(f"Missing multiple incompatible primary stacks: {', '.join(bad_missing[:5])}.")
        elif len(bad_missing) == 1:
            if not has_non_generic:
                hard_rejection_reasons.append(
                    f"Missing incompatible primary stack '{bad_missing[0]}' with no non-generic match."
                )
            elif ratio_val is not None and ratio_val < single_incompat_min_ratio:
                hard_rejection_reasons.append(
                    f"{final_category} check: missing incompatible stack '{bad_missing[0]}' with ratio {ratio_val:.0%} < {single_incompat_min_ratio:.0%}."
                )
            else:
                downgrade_reasons.append(f"Includes adjacent/unowned stack '{bad_missing[0]}'.")

    # Tiered core skill ratio & seniority checks
    if not hard_rejection_reasons:
        raw_missing_count = len(missing_core) if isinstance(missing_core, list) else 0
        if ratio_val is not None:
            effective_ratio = ratio_val
            if len(effective_missing) != raw_missing_count and req_list:
                # Recompute ratio after stripping preferred/OR-sibling items instead of skipping the guard.
                effective_ratio = max(0.0, min(1.0, 1.0 - (len(effective_missing) / max(1, len(req_list)))))
            if effective_ratio < min_ratio:
                hard_rejection_reasons.append(
                    f"{final_category} check: core skill match ratio ({effective_ratio:.0%}) is below minimum {min_ratio:.0%}."
                )

        if seniority_compatible is False:
            if min_req_exp is not None and min_req_exp >= exp_hard_ceiling:
                hard_rejection_reasons.append(f"Seniority level exceeds {final_category} experience hard ceiling ({exp_hard_ceiling:g} yrs).")
            elif final_category == "Java":
                hard_rejection_reasons.append("Java strict check: seniority level is incompatible with candidate's experience.")
            else:
                downgrade_reasons.append(f"Borderline seniority — flagged as STRETCH under {final_category} policy.")

    if hard_rejection_reasons:
        combined_reasoning = (
            reasoning + " | Post-validation: " + "; ".join(hard_rejection_reasons)
            if reasoning
            else "; ".join(hard_rejection_reasons)
        )
        return {
            "Eligible": "NO",
            "match_tier": "NO",
            "role_category": final_category,
            "role_priority": final_priority,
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
        "role_category": final_category,
        "role_priority": final_priority,
        "Reasoning": reasoning,
        "role_domain": role_domain,
        "validation_flags": downgrade_reasons,
    }
