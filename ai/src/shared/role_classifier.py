import re
from typing import Any, Dict, List, Optional, Tuple

from shared.job_parsing import (
    ROLE_CATEGORY_PRIORITY,
    VALID_ROLE_CATEGORIES,
    _clean_portal_role,
    _contains_token,
    _split_or_alternatives,
    _strip_ai_noise,
)

# ---------------------------------------------------------------------------
# Signal Lexicons (boundary-safe; noise-stripped before matching)
# ---------------------------------------------------------------------------

from profile_store import load_profile_bundle as _load_profile_bundle

_RC_CACHE: Dict[str, Any] = {"hash": None}


def _sync_classifier_profile() -> None:
    """Refresh all track/classifier regexes and lexicons whenever `profile/` changes."""
    bundle = _load_profile_bundle()
    if _RC_CACHE.get("hash") == bundle.profile_hash:
        return
    global _RC_BUNDLE, _JR, _AI_SIG, _MERN_SIG, _JAVA_SIG
    global _AI_TITLE_STRONG_RE, _AI_TEAM_ONLY_TITLE_RE, _DEEP_AI_KW, _LIGHT_AI_KW, _AI_RESP_RE
    global _MERN_TITLE_RE, _MERN_CORE_KW, _MERN_SUPPORT_KW, _MERN_RESP_RE
    global _JAVA_TITLE_RE, _JAVA_CORE_KW, _JAVA_RESP_RE
    global _NON_TARGET_TITLE_PATTERNS, _OFF_TARGET_STACKS, _HARD_DISCIPLINE_OVERRIDE_STACKS, _NON_MERN_JAVA_PY_STACKS
    global _PREFERRED_INDIA_CITIES_RE, _OTHER_INDIA_LOC_RE
    _RC_BUNDLE = bundle
    _JR = bundle.job_rules
    _tracks_map = bundle.tracks.tracks
    _AI_SIG = _tracks_map["AI"].signals if "AI" in _tracks_map else {}
    _MERN_SIG = _tracks_map["MERN"].signals if "MERN" in _tracks_map else {}
    _JAVA_SIG = _tracks_map["Java"].signals if "Java" in _tracks_map else {}
    _AI_TITLE_STRONG_RE = re.compile(_AI_SIG["title_regex"], re.IGNORECASE) if _AI_SIG.get("title_regex") else re.compile(r"$^")
    _AI_TEAM_ONLY_TITLE_RE = re.compile(_AI_SIG["team_only_title_regex"], re.IGNORECASE) if _AI_SIG.get("team_only_title_regex") else re.compile(r"$^")
    _DEEP_AI_KW = tuple(_AI_SIG.get("deep_keywords") or ())
    _LIGHT_AI_KW = tuple(_AI_SIG.get("light_keywords") or ())
    _AI_RESP_RE = re.compile(_AI_SIG["resp_regex"], re.IGNORECASE) if _AI_SIG.get("resp_regex") else re.compile(r"$^")
    _MERN_TITLE_RE = re.compile(_MERN_SIG["title_regex"], re.IGNORECASE) if _MERN_SIG.get("title_regex") else re.compile(r"$^")
    _MERN_CORE_KW = tuple(_MERN_SIG.get("core_keywords") or ())
    _MERN_SUPPORT_KW = tuple(_MERN_SIG.get("support_keywords") or ())
    _MERN_RESP_RE = re.compile(_MERN_SIG["resp_regex"], re.IGNORECASE) if _MERN_SIG.get("resp_regex") else re.compile(r"$^")
    _JAVA_TITLE_RE = re.compile(_JAVA_SIG["title_regex"], re.IGNORECASE) if _JAVA_SIG.get("title_regex") else re.compile(r"$^")
    _JAVA_CORE_KW = tuple(_JAVA_SIG.get("core_keywords") or ())
    _JAVA_RESP_RE = re.compile(_JAVA_SIG["resp_regex"], re.IGNORECASE) if _JAVA_SIG.get("resp_regex") else re.compile(r"$^")
    _NON_TARGET_TITLE_PATTERNS = tuple(
        (p.label, p.pattern) for p in _JR.classifier_rules.non_target_title_patterns
    )
    _OFF_TARGET_STACKS = tuple(_JR.classifier_rules.off_target_stacks)
    _HARD_DISCIPLINE_OVERRIDE_STACKS = tuple(_JR.classifier_rules.hard_discipline_override_stacks)
    _NON_MERN_JAVA_PY_STACKS = tuple(_JR.classifier_rules.non_mern_java_py_stacks)
    from profile_store.computed import expand_city_aliases
    pref_terms = expand_city_aliases(list(bundle.preferences.locations.preferred_cities), bundle)
    _PREFERRED_INDIA_CITIES_RE = re.compile(
        r"\b(?:" + "|".join(re.escape(t) for t in pref_terms) + r")\b",
        re.IGNORECASE,
    ) if pref_terms else re.compile(r"$^")
    lc = _JR.location_catalog
    all_india = [x.lower() for x in ((lc.india_markers + lc.india_cities + lc.india_states) if lc else []) if x.strip()]
    _OTHER_INDIA_LOC_RE = re.compile(
        r"\b(?:" + "|".join(re.escape(t) for t in all_india) + r")\b",
        re.IGNORECASE,
    ) if all_india else re.compile(r"$^")
    _RC_CACHE["hash"] = bundle.profile_hash


_RC_BUNDLE: Any = None
_JR: Any = None
_AI_SIG: Dict[str, Any] = {}
_MERN_SIG: Dict[str, Any] = {}
_JAVA_SIG: Dict[str, Any] = {}
_AI_TITLE_STRONG_RE = re.compile(r"$^")
_AI_TEAM_ONLY_TITLE_RE = re.compile(r"$^")
_DEEP_AI_KW: Tuple[str, ...] = ()
_LIGHT_AI_KW: Tuple[str, ...] = ()
_AI_RESP_RE = re.compile(r"$^")
_MERN_TITLE_RE = re.compile(r"$^")
_MERN_CORE_KW: Tuple[str, ...] = ()
_MERN_SUPPORT_KW: Tuple[str, ...] = ()
_MERN_RESP_RE = re.compile(r"$^")
_JAVA_TITLE_RE = re.compile(r"$^")
_JAVA_CORE_KW: Tuple[str, ...] = ()
_JAVA_RESP_RE = re.compile(r"$^")
_NON_TARGET_TITLE_PATTERNS: Tuple[Tuple[str, str], ...] = ()
_OFF_TARGET_STACKS: Tuple[str, ...] = ()
_HARD_DISCIPLINE_OVERRIDE_STACKS: Tuple[str, ...] = ()
_NON_MERN_JAVA_PY_STACKS: Tuple[str, ...] = ()
_PREFERRED_INDIA_CITIES_RE = re.compile(r"$^")
_OTHER_INDIA_LOC_RE = re.compile(r"$^")

# Noise cleanup helpers so isolated English/domain words never trigger false positives
_NON_AI_AGENT_RE = re.compile(
    r"\b(?:travel|support|customer(?:\s+service)?|sales|insurance|real\s+estate|call\s+center|"
    r"service|helpdesk|collection|field|delivery|booking|user|client|voice\s+support|human)\s+agents?\b",
    re.IGNORECASE,
)
_NON_AI_RAG_RE = re.compile(r"\brag\s+status\b|\bred[\s/,]+amber[\s/,]+green\b", re.IGNORECASE)
_NON_AI_LLM_RE = re.compile(r"\bll\.m\.?\b|\bmaster\s+of\s+laws\b", re.IGNORECASE)
_NON_JAVA_SPRING_RE = re.compile(
    r"\bspring\s+(?:semester|term|cohort|intern(?:ship)?|program|20\d{2}|batch)\b",
    re.IGNORECASE,
)
_NON_NODE_RE = re.compile(
    r"\b(?:cluster|worker|graph|tree|dom|compute|k8s|kubernetes|network|blockchain|validator|rpc|master|slave|edge)\s+nodes?\b",
    re.IGNORECASE,
)
_NON_AI_FDE_CONTEXT_RE = re.compile(
    r"\b(?:mechanical|electrical|civil|hardware|network|field\s+service|hvac|manufacturing|fiber|telecom\s+tower)\b",
    re.IGNORECASE,
)
_sync_classifier_profile()


def _clean_text_for_classification(text: str) -> str:
    cleaned = _strip_ai_noise(text or "")
    cleaned = _NON_AI_AGENT_RE.sub(" ", cleaned)
    cleaned = _NON_AI_RAG_RE.sub(" ", cleaned)
    cleaned = _NON_AI_LLM_RE.sub(" ", cleaned)
    cleaned = _NON_JAVA_SPRING_RE.sub(" ", cleaned)
    cleaned = _NON_NODE_RE.sub(" ", cleaned)
    return cleaned.lower()


def _has_any(text: str, kws: Tuple[str, ...]) -> bool:
    return any(_contains_token(text, kw) for kw in kws)


def _count_any(text: str, kws: Tuple[str, ...]) -> int:
    return sum(1 for kw in kws if _contains_token(text, kw))


def _split_req_items_and_or_groups(req_skills: List[str]) -> Tuple[List[str], List[List[str]]]:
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


def _has_spring_signal(text: str) -> bool:
    if _has_any(text, _JAVA_CORE_KW):
        return True
    if _contains_token(text, "spring") and (
        _contains_token(text, "java") or re.search(r"\bspring\s*(?:boot|mvc|security|data|cloud|batch|framework|webflux)\b", text)
    ):
        return True
    return False


def _has_bare_spring_in_skills(req_text: str) -> bool:
    return _contains_token(req_text, "spring") and not bool(
        re.search(r"\bspring\s+(?:semester|term|cohort|intern|20\d{2})\b", req_text)
    )


def _extract_location_signals(
    location_str: str,
    extra: Optional[List[str]] = None,
    raw_text: str = "",
) -> Tuple[str, str]:
    """Return (primary_location_text, fallback_remote_notes) without scanning random HQ lines."""
    loc = str(location_str or "").strip()
    if loc.lower() in ("not provided", "none", "null", "n/a", "na"):
        loc = ""

    extra_loc_parts: List[str] = []
    for item in extra or []:
        s = str(item or "").strip()
        if s and re.search(
            r"\b(?:remote|wfh|work\s+from\s+home|hybrid|on[\s-]?site|onsite|relocation|india|bangalore|bengaluru|pune|hyderabad|us|uk|europe|global|worldwide|timezone|visa)\b",
            s,
            re.IGNORECASE,
        ):
            extra_loc_parts.append(s)

    if not loc and raw_text:
        m = re.search(r"(?:^|\n)\s*(?:location|work\s+location|job\s+location)\s*[:\-]\s*([^\n]{2,120})", raw_text, re.IGNORECASE)
        if m:
            loc = m.group(1).strip()

    return loc, " | ".join(extra_loc_parts)


# Location regexes are rebuilt live inside `_sync_classifier_profile()`.
_REMOTE_RE = re.compile(r"\b(?:remote|work\s+from\s+home|wfh|telecommute|distributed\s+team)\b", re.IGNORECASE)
_WORLDWIDE_REMOTE_RE = re.compile(
    r"\b(?:worldwide|global(?:ly)?|anywhere(?:\s+in\s+the\s+world)?|international|apac|asia[\s-]?pacific|remote\s*[-–—:(]\s*global)\b",
    re.IGNORECASE,
)
_NON_INDIA_LOC_RE = re.compile(
    r"\b(?:united\s+states|u\.s\.a\.?|u\.s\.|usa|us[\s-]?only|us[\s-]?based|"
    r"remote\s*[-–—:(]\s*us\b|\bus\s+remote\b|\bremote\s+us\b|"
    r"north\s+america|canada|united\s+kingdom|\buk\b|england|scotland|wales|"
    r"london|manchester|ireland|dublin|germany|berlin|munich|hamburg|frankfurt|"
    r"france|paris|netherlands|amsterdam|rotterdam|spain|madrid|barcelona|"
    r"portugal|lisbon|italy|milan|rome|poland|warsaw|krakow|sweden|stockholm|"
    r"norway|oslo|denmark|copenhagen|finland|helsinki|switzerland|zurich|geneva|"
    r"austria|vienna|belgium|brussels|czech|prague|romania|bucharest|"
    r"israel|tel\s+aviv|singapore|australia|sydney|melbourne|brisbane|"
    r"new\s+zealand|auckland|japan|tokyo|south\s+korea|seoul|china|beijing|shanghai|"
    r"hong\s+kong|taiwan|uae|dubai|abu\s+dhabi|saudi\s+arabia|riyadh|qatar|doha|"
    r"mexico|brazil|sao\s+paulo|argentina|latam|latin\s+america|emea|"
    r"europe|eu[\s-]?only|european\s+union|"
    r"san\s+francisco|new\s+york|nyc|seattle|austin|boston|chicago|los\s+angeles|"
    r"san\s+jose|palo\s+alto|mountain\s+view|sunnyvale|menlo\s+park|denver|"
    r"atlanta|dallas|miami|california|texas|washington\s+state|massachusetts|"
    r"illinois|florida|colorado|virginia|ontario|toronto|vancouver|montreal|"
    r"bay\s+area|silicon\s+valley)\b",
    re.IGNORECASE,
)
_EXPLICIT_REMOTE_RESTRICTION_RE = re.compile(
    r"(?:only\s+(?:in|from)\s+(?:the\s+)?(?:us|usa|u\.s\.|uk|eu|europe|canada|australia)|"
    r"(?:us|usa|u\.s\.|uk|eu|europe|canada|australia)\s+only|"
    r"must\s+(?:be\s+based|reside|live)\s+in\s+(?:the\s+)?(?:us|usa|u\.s\.|uk|eu|europe|canada|australia)|"
    r"remote\s*[-–—:(]\s*(?:us|usa|u\.s\.|uk|eu|europe|canada|emea|latam|north\s+america))(?![a-z0-9])",
    re.IGNORECASE,
)


def evaluate_location_fit(
    location_str: str,
    *,
    category: str = "Java",
    extra: Optional[List[str]] = None,
    raw_text: str = "",
    rules_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate location compatibility using tiered flexibility backed live by `profile/`.
    """
    _sync_classifier_profile()
    cfg = rules_config or {}
    tier_cfg = (cfg.get("role_tiers") or {}).get(category, {})
    allow_non_india = bool(tier_cfg.get("allow_non_india_location", category == "AI"))
    other_india_is_stretch = bool(tier_cfg.get("other_india_city_is_stretch", category == "Java"))

    loc, extra_loc = _extract_location_signals(location_str, extra=extra, raw_text=raw_text)
    combined = f"{loc} {extra_loc}".strip()

    if not combined:
        return {
            "status": "FLEXIBLE_ALLOW" if category == "AI" else "STRETCH",
            "is_remote": False,
            "is_india": False,
            "is_preferred_city": False,
            "is_restricted_non_india": False,
            "location": loc or "Not provided",
            "reason": "Location not specified; verify remote/India eligibility.",
        }

    from profile_store import load_profile_bundle as _load_pb
    from profile_store.computed import expand_city_aliases

    _pb = _load_pb()
    _pref_cities = [c.title() for c in _pb.preferences.locations.preferred_cities]
    _pref_cities_label = "/".join(_pref_cities)
    _pref_terms = expand_city_aliases(list(_pb.preferences.locations.preferred_cities), _pb)
    _pref_cities_re = re.compile(
        r"\b(?:" + "|".join(re.escape(t) for t in _pref_terms) + r")\b",
        re.IGNORECASE,
    ) if _pref_terms else _PREFERRED_INDIA_CITIES_RE
    _blocked_geo = expand_city_aliases(
        [*_pb.preferences.locations.explicit_no_cities, *_pb.preferences.locations.explicit_no_states],
        _pb,
    )
    _is_hybrid_or_onsite_txt = bool(re.search(r"\b(?:hybrid|on[\s-]?site|onsite|in[\s-]?office|in[\s-]?person)\b", combined, re.IGNORECASE))
    _has_blocked_geo = any(b and re.search(rf"\b{re.escape(b)}\b", combined.lower()) for b in _blocked_geo)
    _wm = _pb.preferences.work_modes
    # Blocked city/state rejects whenever onsite/hybrid is mentioned OR it is not clearly remote-anywhere.
    if _has_blocked_geo and (_is_hybrid_or_onsite_txt or not _REMOTE_RE.search(combined) or _EXPLICIT_REMOTE_RESTRICTION_RE.search(combined)):
        return {
            "status": "REJECT",
            "is_remote": bool(_REMOTE_RE.search(combined)),
            "is_india": True,
            "is_preferred_city": False,
            "is_restricted_non_india": False,
            "location": loc or combined,
            "reason": f"Location '{loc or combined}' is explicitly excluded in preferences.locations.",
        }
    if _is_hybrid_or_onsite_txt and not _wm.hybrid and "hybrid" in combined.lower() and not _REMOTE_RE.search(combined):
        return {
            "status": "REJECT",
            "is_remote": False,
            "is_india": True,
            "is_preferred_city": False,
            "is_restricted_non_india": False,
            "location": loc or combined,
            "reason": "Hybrid work mode disabled in preferences.work_modes.hybrid.",
        }
    if re.search(r"\b(?:on[\s-]?site|onsite|in[\s-]?office|in[\s-]?person)\b", combined, re.IGNORECASE) and not _wm.onsite and not _REMOTE_RE.search(combined) and "hybrid" not in combined.lower():
        return {
            "status": "REJECT",
            "is_remote": False,
            "is_india": True,
            "is_preferred_city": False,
            "is_restricted_non_india": False,
            "location": loc or combined,
            "reason": "Onsite work mode disabled in preferences.work_modes.onsite.",
        }

    _locCat = _pb.job_rules.location_catalog
    if _locCat and (_locCat.india_markers or _locCat.india_cities or _locCat.india_states):
        _all_india_toks = [
            x.lower() for x in (*_locCat.india_markers, *_locCat.india_cities, *_locCat.india_states) if x.strip()
        ]
        _other_india_re = re.compile(
            r"\b(?:" + "|".join(re.escape(t) for t in _all_india_toks) + r")\b",
            re.IGNORECASE,
        )
    else:
        _other_india_re = _OTHER_INDIA_LOC_RE

    is_preferred_city = bool(_pref_cities_re.search(combined))
    is_other_india = bool(_other_india_re.search(combined))
    is_india = is_preferred_city or is_other_india
    is_remote = bool(_REMOTE_RE.search(combined))
    is_worldwide = bool(_WORLDWIDE_REMOTE_RE.search(combined))
    has_non_india = bool(_NON_INDIA_LOC_RE.search(combined))
    has_explicit_restriction = bool(_EXPLICIT_REMOTE_RESTRICTION_RE.search(combined))

    # Multi-location listing that includes India or worldwide remote is eligible
    if is_preferred_city:
        return {
            "status": "PREFERRED",
            "is_remote": is_remote,
            "is_india": True,
            "is_preferred_city": True,
            "is_restricted_non_india": False,
            "location": loc or combined,
            "reason": f"Matches preferred India location ({loc or combined}).",
        }

    if is_remote and (is_india or is_worldwide or (not has_non_india and not has_explicit_restriction)):
        return {
            "status": "PREFERRED",
            "is_remote": True,
            "is_india": is_india,
            "is_preferred_city": False,
            "is_restricted_non_india": False,
            "location": loc or combined,
            "reason": f"Remote-friendly location ({loc or combined}).",
        }

    if is_other_india:
        if other_india_is_stretch:
            return {
                "status": "STRETCH",
                "is_remote": is_remote,
                "is_india": True,
                "is_preferred_city": False,
                "is_restricted_non_india": False,
                "location": loc or combined,
                "reason": f"Location '{loc or combined}' is in India but outside primary cities ({_pref_cities_label}).",
            }
        return {
            "status": "FLEXIBLE_ALLOW",
            "is_remote": is_remote,
            "is_india": True,
            "is_preferred_city": False,
            "is_restricted_non_india": False,
            "location": loc or combined,
            "reason": f"India location '{loc or combined}' accepted under {category} flexibility.",
        }

    # Explicit non-India location (on-site/hybrid or non-India-restricted remote)
    if has_non_india or has_explicit_restriction:
        if allow_non_india:
            return {
                "status": "FLEXIBLE_ALLOW",
                "is_remote": is_remote,
                "is_india": False,
                "is_preferred_city": False,
                "is_restricted_non_india": True,
                "location": loc or combined,
                "reason": f"Non-preferred location '{loc or combined}' kept eligible under flexible AI policy (evaluate as STRETCH).",
            }
        return {
            "status": "REJECT",
            "is_remote": is_remote,
            "is_india": False,
            "is_preferred_city": False,
            "is_restricted_non_india": True,
            "location": loc or combined,
            "reason": f"Location '{loc or combined}' is outside India / non-India-restricted for {category} role.",
        }

    return {
        "status": "FLEXIBLE_ALLOW" if category == "AI" else "STRETCH",
        "is_remote": is_remote,
        "is_india": False,
        "is_preferred_city": False,
        "is_restricted_non_india": False,
        "location": loc or combined,
        "reason": f"Ambiguous location '{loc or combined}'; verify remote/India availability.",
    }


def classify_job_role(
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
) -> Dict[str, Any]:
    """Classify a job into priority tracks: AI (1) > MERN (2) > Java (3) > OTHER (4).

    Analyzes actual job title, domain, required_core_skills, and responsibilities —
    NOT isolated keywords, AI coding tools (Cursor/Copilot), or preferred/bonus mentions.
    """
    _sync_classifier_profile()
    portal_role = _clean_portal_role(job_role)
    structured_role = str(structured_data.get("role") or "").strip()
    if structured_role.lower() == "not provided":
        structured_role = ""
    raw_title = f"{portal_role} {structured_role}".strip()
    # Strip parenthetical preferred/optional hints in title e.g. "(LLM nice to have)"
    cleaned_title = re.sub(
        r"\([^)]*(?:pref|preferred|optional|plus|bonus|nice\s*to\s*have)[^)]*\)",
        " ",
        raw_title,
    )
    cleaned_title = re.sub(r"_+", " ", cleaned_title)
    title_clean = _clean_text_for_classification(cleaned_title)
    domain_clean = _clean_text_for_classification(str(structured_data.get("domain") or ""))

    req_list = [
        str(x).strip()
        for x in (structured_data.get("required_core_skills") or structured_data.get("core_skills") or [])
        if str(x).strip()
    ]
    pref_list = [
        str(x).strip()
        for x in (structured_data.get("preferred_skills") or [])
        if str(x).strip()
    ]
    sec_list = [
        str(x).strip()
        for x in (structured_data.get("secondary_skills") or [])
        if str(x).strip()
    ]
    resp_list = [
        str(x).strip()
        for x in (structured_data.get("responsibilities") or [])
        if str(x).strip()
    ]

    req_singles, req_groups = _split_req_items_and_or_groups(req_list)
    req_text = _clean_text_for_classification(" ".join(req_list))
    strict_req_text = _clean_text_for_classification(" ".join(req_singles))
    pref_text = _clean_text_for_classification(" ".join(pref_list + sec_list))
    resp_text = _clean_text_for_classification(" ".join(resp_list))
    body_text = _clean_text_for_classification((raw_text or "")[:5000])
    extraction_incomplete = not req_list and not sec_list and not resp_list

    # 1. Title signals
    title_ai_team_only = bool(_AI_TEAM_ONLY_TITLE_RE.search(title_clean))
    title_has_fde = bool(re.search(r"\b(?:forward[\s-]?deploy(?:ed|ment)|\bfde\b)\b", title_clean))
    is_non_ai_fde = title_has_fde and bool(_NON_AI_FDE_CONTEXT_RE.search(f"{title_clean} {resp_text} {req_text}"))
    title_is_fde = title_has_fde and not is_non_ai_fde
    title_is_ai = (bool(_AI_TITLE_STRONG_RE.search(title_clean)) or title_is_fde) and not title_ai_team_only
    if is_non_ai_fde:
        # Only reject FDE title as non-AI when no explicit AI/ML/LLM/Agentic title token is also present
        title_is_ai = bool(re.search(r"\b(?:ai|gen\s*ai|generative\s+ai|llm|agentic|ml|machine\s+learning|rag|nlp)\b", title_clean)) and not title_ai_team_only
    # Check incompatible non-target titles (Salesforce AI Specialist, ServiceNow, PHP, QA, Data Eng, etc.)
    non_target_title_hit = None
    for label, pat in _NON_TARGET_TITLE_PATTERNS:
        m = re.search(pat, title_clean)
        if m:
            # Allow OR-style titles like "Java / Go Engineer" or "React / Flutter"
            has_or = bool(re.search(r"/|\bor\b|,", title_clean))
            has_candidate_stack = bool(
                re.search(r"\b(?:java|spring|react|next\.?js|node\.?js|express|nestjs|mern|typescript|javascript|ai|genai|llm|agentic|ml|machine\s+learning|forward[\s-]?deploy)\b", title_clean)
            )
            if has_or and has_candidate_stack and label not in {"enterprise-low-code", "rpa", "qa/testing", "non-eng-biz"}:
                continue
            # Allow AI/ML/LLM roles even if title mentions data engineering / mlops / devops / c++
            if title_is_ai and label in {"data-eng", "devops/sre", "pure-c++/go/rust/scala/elixir"}:
                continue
            non_target_title_hit = (label, m.group(0))
            break

    # "Salesforce AI Engineer" / "SAP AI" / "ServiceNow AI" / "Real-Time Avatar (3D)" / "Unity" must stay OTHER
    if non_target_title_hit and non_target_title_hit[0] in {"enterprise-low-code", "rpa", "qa/testing", "non-eng-biz", "php/laravel", "dotnet/c#", "ruby", "embedded", "game/3d/avatar", "robotics/web3"}:
        return {
            "category": "OTHER",
            "priority": ROLE_CATEGORY_PRIORITY["OTHER"],
            "secondary_category": None,
            "confidence": "HIGH",
            "signals": [f"non_target_title:{non_target_title_hit[0]}:{non_target_title_hit[1]}"],
            "is_ai_team_only": False,
            "is_unrelated_hard_block": True,
            "extraction_incomplete": extraction_incomplete,
            "reason": f"Unrelated role title '{raw_title}' ({non_target_title_hit[0]}: '{non_target_title_hit[1]}').",
        }

    domain_is_ai = any(
        tok in domain_clean
        for tok in ("ai / llm", "ai / ml", "agentic ai", "forward deployed", "machine learning", "ai platform", "nlp", "computer vision")
    )
    domain_is_mern = any(tok in domain_clean for tok in ("frontend", "web development"))
    domain_is_java = "java backend" in domain_clean

    # 2. Core skills & responsibilities signals
    req_deep_ai_cnt = _count_any(req_text, _DEEP_AI_KW)
    req_light_ai_cnt = _count_any(req_text, _LIGHT_AI_KW)
    resp_deep_ai_cnt = _count_any(resp_text, _DEEP_AI_KW)
    resp_light_ai_cnt = _count_any(resp_text, _LIGHT_AI_KW)
    resp_ai_action_cnt = len(_AI_RESP_RE.findall(resp_text))
    body_deep_ai_cnt = _count_any(body_text, _DEEP_AI_KW)
    body_ai_action_cnt = len(_AI_RESP_RE.findall(body_text))

    # Avoid bare "node" false hits in free-form body text
    mern_core_no_bare_node = tuple(k for k in _MERN_CORE_KW if k != "node")
    req_mern_core_cnt = _count_any(req_text, _MERN_CORE_KW)
    req_mern_strict_cnt = _count_any(strict_req_text, _MERN_CORE_KW)
    req_mern_support_cnt = _count_any(req_text, _MERN_SUPPORT_KW)
    resp_mern_cnt = _count_any(resp_text, mern_core_no_bare_node)
    resp_mern_action_cnt = len(_MERN_RESP_RE.findall(resp_text))
    body_mern_cnt = _count_any(body_text, mern_core_no_bare_node)
    title_is_mern = bool(_MERN_TITLE_RE.search(title_clean))

    req_mern_node_exclusive = _has_any(
        strict_req_text,
        ("express", "express.js", "expressjs", "nestjs", "nest.js", "next.js", "nextjs", "graphql", "mern"),
    )
    req_node = _has_any(strict_req_text, ("node.js", "nodejs", "node")) or req_mern_node_exclusive
    req_react = _has_any(strict_req_text, ("react", "react.js", "reactjs", "next.js", "nextjs"))
    req_js_ts = _has_any(strict_req_text, ("typescript", "javascript", "es6", "es6+"))
    title_is_node_or_mern = bool(
        re.search(r"\b(?:node(?:\.js|js)?|express(?:\.js|js)?|nest(?:\.js|js)?|next(?:\.js|js)?|mern|react(?:\.js|js)?|front[\s-]?end|ui\s+(?:developer|engineer)|web\s+developer)\b", title_clean)
    )

    req_java_strict = _has_spring_signal(strict_req_text) or _has_bare_spring_in_skills(strict_req_text)
    req_java_any = _has_spring_signal(req_text) or _has_bare_spring_in_skills(req_text)
    req_java_cnt = _count_any(req_text, _JAVA_CORE_KW) + (1 if _has_bare_spring_in_skills(req_text) and req_java_cnt_check(req_text) else 0)
    resp_java_cnt = _count_any(resp_text, _JAVA_CORE_KW)
    resp_java_action_cnt = len(_JAVA_RESP_RE.findall(resp_text))
    body_java_cnt = _count_any(body_text, _JAVA_CORE_KW)
    title_is_java = bool(_JAVA_TITLE_RE.search(title_clean))

    has_or_java_node = any(
        any(_contains_token(a, "java") for a in g) and any(_has_any(a, ("node.js", "nodejs", "node")) for a in g)
        for g in req_groups
    )
    has_or_java_python = any(
        any(_contains_token(a, "java") for a in g) and any(_contains_token(a, "python") for a in g)
        for g in req_groups
    )
    has_or_react = any(
        any(_has_any(a, ("react", "react.js", "reactjs", "next.js", "nextjs", "angular", "vue")) for a in g)
        for g in req_groups
    )

    # Also catch OR-groups where EVERY alternative is off-target (e.g. "Unity / Unreal Engine / Three.js", "WebRTC / LiveKit").
    all_off_target_groups = [
        " / ".join(g)
        for g in req_groups
        if g and all(_has_any(alt, _OFF_TARGET_STACKS) for alt in g)
    ]
    hard_discipline_hits = [
        s for s in req_singles
        if _has_any(s, _HARD_DISCIPLINE_OVERRIDE_STACKS)
    ] + [
        " / ".join(g)
        for g in req_groups
        if g and all(_has_any(alt, _HARD_DISCIPLINE_OVERRIDE_STACKS) for alt in g)
    ]
    if hard_discipline_hits:
        return {
            "category": "OTHER",
            "priority": ROLE_CATEGORY_PRIORITY["OTHER"],
            "secondary_category": None,
            "confidence": "HIGH",
            "signals": [f"hard_discipline_stack:{s}" for s in hard_discipline_hits[:4]],
            "is_ai_team_only": title_ai_team_only,
            "is_unrelated_hard_block": True,
            "extraction_incomplete": extraction_incomplete,
            "reason": f"Requires specialized non-target discipline/stack(s): {', '.join(hard_discipline_hits[:4])}.",
        }

    # Check if mandatory core stacks are strictly off-target (PHP, .NET, Ruby, Salesforce, etc.)
    # Also ensure "react" doesn't rescue "react native"
    off_target_strict = [
        s for s in req_singles
        if _has_any(s, _OFF_TARGET_STACKS)
        and not _has_any(s, _DEEP_AI_KW)
        and ("react native" in s or not _has_any(s, ("java", "spring boot", "node.js", "express.js", "nestjs")))
    ] + all_off_target_groups
    has_real_ai_evidence = (
        title_is_ai
        or domain_is_ai
        or req_deep_ai_cnt >= 1
        or resp_deep_ai_cnt >= 1
        or resp_ai_action_cnt >= 1
        or (extraction_incomplete and (body_deep_ai_cnt >= 2 or body_ai_action_cnt >= 2))
    )

    if len(off_target_strict) >= 1 and not has_real_ai_evidence:
        # e.g., PHP + Laravel + JS + SQL, or C# + .NET + React, or Salesforce + SQL
        return {
            "category": "OTHER",
            "priority": ROLE_CATEGORY_PRIORITY["OTHER"],
            "secondary_category": None,
            "confidence": "HIGH",
            "signals": [f"off_target_required_stack:{s}" for s in off_target_strict[:4]],
            "is_ai_team_only": title_ai_team_only,
            "is_unrelated_hard_block": True,
            "extraction_incomplete": extraction_incomplete,
            "reason": f"Requires incompatible non-target primary stack(s): {', '.join(off_target_strict[:4])}.",
        }

    # Pure non-target backend/data/devops titles (e.g. Data Engineer, DevOps, Django Dev, Go Dev, C++ Dev)
    # when there is NO genuine AI engineering work and NO MERN/Java core ownership.
    has_real_mern_evidence = (
        req_mern_node_exclusive
        or (req_react and (req_node or req_js_ts or req_mern_support_cnt >= 1 or title_is_mern))
        or (req_node and (req_js_ts or req_mern_support_cnt >= 1 or title_is_mern))
        or (req_js_ts and (title_is_mern or domain_is_mern or resp_mern_action_cnt >= 1))
        or (has_or_react and (title_is_mern or domain_is_mern or req_js_ts or req_node))
        or (req_mern_strict_cnt >= 2)
    )
    has_real_java_evidence = (
        req_java_strict
        or (title_is_java and not has_or_java_node)
        or (domain_is_java and not req_mern_node_exclusive)
        or (resp_java_cnt >= 1 or resp_java_action_cnt >= 1)
    )

    if non_target_title_hit and not has_real_ai_evidence:
        if non_target_title_hit[0] in {"data-eng", "devops/sre", "pure-c++/go/rust/scala/elixir", "pure-python-non-ai", "mobile-only"}:
            return {
                "category": "OTHER",
                "priority": ROLE_CATEGORY_PRIORITY["OTHER"],
                "secondary_category": None,
                "confidence": "HIGH",
                "signals": [f"non_target_title:{non_target_title_hit[0]}:{non_target_title_hit[1]}"],
                "is_ai_team_only": title_ai_team_only,
                "is_unrelated_hard_block": True,
                "extraction_incomplete": extraction_incomplete,
                "reason": f"Title '{raw_title}' targets '{non_target_title_hit[1]}' ({non_target_title_hit[0]}), outside AI/MERN/Java.",
            }

    # 3. Compute semantic track scores using live weights from profile/rules/job_rules.json -> classifier_rules.score_weights
    _w = _JR.classifier_rules.score_weights or {}
    _guards = _JR.classifier_rules.override_guards or {}
    _all_track_ids = list(_RC_BUNDLE.tracks.tracks.keys())
    _tie_order = list(_JR.classifier_rules.tie_break_order or sorted(_all_track_ids, key=lambda k: _RC_BUNDLE.tracks.tracks[k].priority))
    scores: Dict[str, float] = {k: 0.0 for k in dict.fromkeys([*_all_track_ids, "AI", "MERN", "Java"])}
    signals: List[str] = []

    # Score any custom tracks added to tracks.json beyond the built-in AI/MERN/Java heuristic rules
    _custom_tracks = [tid for tid in _all_track_ids if tid not in ("AI", "MERN", "Java")]
    for _ctid in _custom_tracks:
        _cspec = _RC_BUNDLE.tracks.tracks[_ctid]
        _csig = _cspec.signals or {}
        _ctitle_re = _csig.get("title_regex")
        _cresp_re = _csig.get("resp_regex")
        _ccore = tuple(str(x).lower() for x in (_csig.get("core_keywords") or _csig.get("deep_keywords") or _cspec.tech_family_keywords or []))
        if _ctitle_re and re.search(_ctitle_re, raw_title, re.IGNORECASE):
            scores[_ctid] += float(_w.get("mern_title", 4.5))
            signals.append(f"title:{_ctid.lower()}")
        if _cspec.display_name and _cspec.display_name.lower() in domain_clean:
            scores[_ctid] += float(_w.get("mern_domain", 3.0))
            signals.append(f"domain:{_ctid.lower()}")
        _ccore_hits = sum(1 for kw in _ccore if kw and _contains_token(req_text, kw))
        if _ccore_hits:
            scores[_ctid] += min(_ccore_hits, 6) * float(_w.get("mern_req_core", 2.2))
            signals.append(f"req_{_ctid.lower()}:{_ccore_hits}")
        if _cresp_re and re.search(_cresp_re, resp_text, re.IGNORECASE):
            scores[_ctid] += 2.5
            signals.append(f"resp:{_ctid.lower()}")

    if title_is_ai:
        scores["AI"] += float(_w.get("ai_title", 6.0))
        signals.append("title:ai")
    if domain_is_ai:
        scores["AI"] += float(_w.get("ai_domain", 4.0))
        signals.append("domain:ai")
    if req_deep_ai_cnt:
        scores["AI"] += min(req_deep_ai_cnt, int(_w.get("ai_req_deep_cap", 5))) * float(_w.get("ai_req_deep", 3.0))
        signals.append(f"req_deep_ai:{req_deep_ai_cnt}")
    if resp_deep_ai_cnt:
        scores["AI"] += min(resp_deep_ai_cnt, int(_w.get("ai_resp_deep_cap", 4))) * float(_w.get("ai_resp_deep", 2.5))
        signals.append(f"resp_deep_ai:{resp_deep_ai_cnt}")
    if resp_ai_action_cnt:
        scores["AI"] += min(resp_ai_action_cnt, int(_w.get("ai_resp_action_cap", 4))) * float(_w.get("ai_resp_action", 2.2))
        signals.append(f"resp_ai_actions:{resp_ai_action_cnt}")
    # Light AI only adds modest score (won't hijack a React+Node or Java+Spring role)
    if req_light_ai_cnt:
        scores["AI"] += min(req_light_ai_cnt, int(_w.get("ai_req_light_cap", 4))) * float(_w.get("ai_req_light", 1.1))
        signals.append(f"req_light_ai:{req_light_ai_cnt}")
    if resp_light_ai_cnt and (title_is_ai or req_deep_ai_cnt or resp_ai_action_cnt):
        scores["AI"] += min(resp_light_ai_cnt, int(_w.get("ai_resp_light_cap", 3))) * float(_w.get("ai_resp_light", 1.0))

    if title_is_mern:
        scores["MERN"] += float(_w.get("mern_title", 4.5))
        signals.append("title:mern")
    if domain_is_mern:
        scores["MERN"] += float(_w.get("mern_domain", 3.0))
        signals.append("domain:mern")
    if req_mern_core_cnt:
        scores["MERN"] += min(req_mern_core_cnt, int(_w.get("mern_req_core_cap", 6))) * float(_w.get("mern_req_core", 2.2))
        signals.append(f"req_mern:{req_mern_core_cnt}")
    if req_mern_node_exclusive:
        scores["MERN"] += float(_w.get("mern_req_node_exclusive", 3.0))
        signals.append("req_mern_node_exclusive")
    if resp_mern_cnt or resp_mern_action_cnt:
        scores["MERN"] += min(resp_mern_cnt, int(_w.get("mern_resp_kw_cap", 4))) * float(_w.get("mern_resp_kw", 1.5)) + min(resp_mern_action_cnt, int(_w.get("mern_resp_action_cap", 3))) * float(_w.get("mern_resp_action", 1.5))
        signals.append(f"resp_mern:{resp_mern_cnt}/{resp_mern_action_cnt}")

    if title_is_java and not has_or_java_node:
        scores["Java"] += float(_w.get("java_title", 5.0))
        signals.append("title:java")
    if domain_is_java:
        scores["Java"] += float(_w.get("java_domain", 3.5))
        signals.append("domain:java")
    if req_java_cnt:
        scores["Java"] += min(req_java_cnt, int(_w.get("java_req_cap", 5))) * float(_w.get("java_req", 2.6))
        signals.append(f"req_java:{req_java_cnt}")
    if resp_java_cnt or resp_java_action_cnt:
        scores["Java"] += min(resp_java_cnt, int(_w.get("java_resp_kw_cap", 4))) * float(_w.get("java_resp_kw", 1.8)) + min(resp_java_action_cnt, int(_w.get("java_resp_action_cap", 3))) * float(_w.get("java_resp_action", 1.8))
        signals.append(f"resp_java:{resp_java_cnt}/{resp_java_action_cnt}")

    if extraction_incomplete and body_text:
        if body_deep_ai_cnt or body_ai_action_cnt:
            scores["AI"] += min(body_deep_ai_cnt, 4) * 2.0 + min(body_ai_action_cnt, 3) * 1.8
            signals.append(f"body_ai:{body_deep_ai_cnt}/{body_ai_action_cnt}")
        if body_mern_cnt:
            scores["MERN"] += min(body_mern_cnt, 5) * 1.4
            signals.append(f"body_mern:{body_mern_cnt}")
        if body_java_cnt:
            scores["Java"] += min(body_java_cnt, 4) * 1.8
            signals.append(f"body_java:{body_java_cnt}")

    # 4. Priority-ordered structural classification (AI > MERN > Java > OTHER)
    category = "OTHER"
    confidence = "LOW"
    reason = ""
    is_unrelated_hard_block = False

    # Pure Java backend labeled "for AI team" with zero real AI skills/responsibilities stays Java!
    pure_non_ai_java_team = (
        title_ai_team_only
        and (req_java_strict or title_is_java)
        and req_deep_ai_cnt == 0
        and resp_deep_ai_cnt == 0
        and resp_ai_action_cnt == 0
    )

    # Strong AI wins FIRST (highest priority) — unless it's clearly a pure Java/MERN role with only light/noise AI
    heavy_java_no_deep_ai = (
        (req_java_cnt >= 3 or (req_java_strict and title_is_java))
        and req_deep_ai_cnt == 0
        and resp_deep_ai_cnt == 0
        and resp_ai_action_cnt == 0
        and req_light_ai_cnt <= 1
    )
    ai_wins = (
        not pure_non_ai_java_team
        and not heavy_java_no_deep_ai
        and (
            (title_is_ai and not ((req_java_strict or title_is_java) and req_deep_ai_cnt == 0 and req_light_ai_cnt == 0 and resp_ai_action_cnt == 0))
            or req_deep_ai_cnt >= 1
            or resp_deep_ai_cnt >= 1
            or resp_ai_action_cnt >= 1
            or (domain_is_ai and (req_light_ai_cnt >= 1 or resp_light_ai_cnt >= 1 or title_is_ai or extraction_incomplete))
            or (req_light_ai_cnt >= 2 and not has_real_java_evidence and not req_mern_node_exclusive)
            or (extraction_incomplete and (body_deep_ai_cnt >= 2 or body_ai_action_cnt >= 2))
        )
    )

    # Guard: "MERN / Full-Stack Developer" with ONLY light AI API usage (e.g. OpenAI API) stays MERN
    if ai_wins and not title_is_ai and not domain_is_ai and req_deep_ai_cnt == 0 and resp_deep_ai_cnt == 0:
        if has_real_mern_evidence and (req_mern_node_exclusive or title_is_mern) and resp_ai_action_cnt == 0:
            ai_wins = False
            signals.append("guard:light_ai_kept_mern")
        elif has_real_java_evidence and req_java_strict and resp_ai_action_cnt == 0:
            ai_wins = False
            signals.append("guard:light_ai_kept_java")

    if ai_wins:
        category = "AI"
        confidence = "HIGH" if (title_is_ai or req_deep_ai_cnt >= 1 or resp_deep_ai_cnt >= 1 or resp_ai_action_cnt >= 1) else "MEDIUM"
        reason = "Classified as AI (Priority 1) based on AI/ML/LLM/Agentic/FDE role title, required skills, or responsibilities."
    elif (req_java_strict or (title_is_java and not has_or_java_node)) and not req_mern_node_exclusive and not (has_or_java_node and req_react):
        # Java / Spring Boot (+ optional React full-stack) MUST get Java (MERN resume has zero Java/Spring)
        category = "Java"
        confidence = "HIGH" if (req_java_strict or title_is_java) else "MEDIUM"
        reason = "Classified as Java (Priority 3) based on Java/Spring Boot backend or Java full-stack requirements."
    elif has_real_mern_evidence or (title_is_node_or_mern and not req_java_strict) or (has_or_java_node and req_react):
        category = "MERN"
        confidence = "HIGH" if (req_mern_node_exclusive or (req_react and (req_node or req_js_ts)) or title_is_node_or_mern) else "MEDIUM"
        reason = "Classified as MERN (Priority 2) based on React/Node.js/Express/JS-TS frontend or full-stack web requirements."
    elif has_real_java_evidence or (has_or_java_python and not req_react and not req_node):
        category = "Java"
        confidence = "MEDIUM" if has_or_java_python else "HIGH"
        reason = "Classified as Java (Priority 3) based on Java/Spring requirements or Java-compatible backend track."
    elif _custom_tracks and max((scores.get(k, 0.0) for k in _custom_tracks), default=0.0) >= 4.0:
        best_custom = max(_custom_tracks, key=lambda k: (scores.get(k, 0.0), -_RC_BUNDLE.tracks.tracks[k].priority))
        category = best_custom
        confidence = "HIGH" if scores.get(best_custom, 0.0) >= 6.0 else "MEDIUM"
        reason = f"Classified as {best_custom} based on custom track signals configured in tracks.json."
    elif extraction_incomplete and max(scores.values()) > 0:
        best_track = max(_tie_order, key=lambda k: (scores.get(k, 0.0), -_tie_order.index(k)))
        category = best_track
        confidence = "LOW"
        reason = f"Tentatively classified as {best_track} from raw JD excerpt (structured extraction incomplete)."
    elif req_list:
        # Check if core skills are strictly non-AI/non-MERN/non-Java (e.g., Python/Django/Celery or Go/PostgreSQL)
        has_non_target_lang = any(_has_any(s, _NON_MERN_JAVA_PY_STACKS) for s in req_singles)
        has_any_track_core = req_mern_strict_cnt > 0 or req_java_any or req_deep_ai_cnt > 0 or req_light_ai_cnt > 0
        if has_non_target_lang and not has_any_track_core:
            category = "OTHER"
            confidence = "HIGH"
            is_unrelated_hard_block = True
            reason = "Role relies on non-target stack (e.g. pure Python/Django/Go/Rust/C++) with no AI, MERN, or Java focus."
        else:
            category = "OTHER"
            confidence = "MEDIUM"
            reason = "No strong AI, MERN, or Java responsibility or required-skill ownership detected."
    else:
        category = "OTHER"
        confidence = "LOW"
        reason = "Insufficient role signals; send to LLM with raw JD excerpt to verify AI/MERN/Java fit."

    # Pick secondary category when genuinely multi-track
    secondary: Optional[str] = None
    if category == "AI":
        if req_java_any or title_is_java or has_or_java_python:
            secondary = "Java"
        elif req_react or req_node or title_is_mern or req_mern_core_cnt > 0:
            secondary = "MERN"
    elif category == "MERN":
        if req_light_ai_cnt > 0 or req_deep_ai_cnt > 0 or _has_any(pref_text, _DEEP_AI_KW + _LIGHT_AI_KW):
            secondary = "AI"
        elif req_java_any or has_or_java_node or title_is_java:
            secondary = "Java"
    elif category == "Java":
        if req_light_ai_cnt > 0 or req_deep_ai_cnt > 0 or _has_any(pref_text, _DEEP_AI_KW + _LIGHT_AI_KW):
            secondary = "AI"
        elif req_react or req_mern_core_cnt > 0 or title_is_mern:
            secondary = "MERN"

    _RC_BUNDLE_ORDER = sorted(_RC_BUNDLE.tracks.tracks.values(), key=lambda t: t.priority)
    _prios_live = {t.id: int(t.priority) for t in _RC_BUNDLE_ORDER}
    _prios_live["OTHER"] = max(_prios_live.values(), default=0) + 1
    return {
        "category": category,
        "priority": _prios_live.get(category, _prios_live["OTHER"]),
        "secondary_category": secondary,
        "confidence": confidence,
        "signals": signals,
        "is_ai_team_only": title_ai_team_only,
        "is_unrelated_hard_block": is_unrelated_hard_block,
        "extraction_incomplete": extraction_incomplete,
        "scores": {k: round(v, 2) for k, v in scores.items()},
        "reason": reason,
    }


def req_java_cnt_check(req_text: str) -> bool:
    """True when bare 'spring' appears without a more specific Spring compound keyword already counted."""
    return not bool(
        re.search(
            r"\b(?:spring\s*boot|spring\s+framework|spring\s+security|spring\s+data|spring\s+mvc|spring\s+cloud|spring\s+batch|spring\s+webflux)\b",
            req_text,
        )
    )


def normalize_role_category(raw: Any) -> Optional[str]:
    if not raw:
        return None
    _sync_classifier_profile()
    norm = re.sub(r"[\s_\-/().,:]+", "", str(raw).strip().upper())
    if not norm:
        return None
    if norm in ("OTHER", "NONE", "IGNORE", "IGNORED", "UNRELATED", "NO", "INELIGIBLE", "NA", "NULL"):
        return "OTHER"
    # 1. Dynamically match any configured track ID or display name from tracks.json first
    for tid, spec in sorted(_RC_BUNDLE.tracks.tracks.items(), key=lambda kv: kv[1].priority):
        tid_n = re.sub(r"[\s_\-/().,:]+", "", tid.upper())
        disp_n = re.sub(r"[\s_\-/().,:]+", "", spec.display_name.upper())
        if norm == tid_n or norm == disp_n:
            return tid
    # 2. Match common compound track synonyms against tracks actually configured in tracks.json
    tracks_map = _RC_BUNDLE.tracks.tracks
    if "AI" in tracks_map and (norm in ("AIML", "GENAI", "GENERATIVEAI", "LLM", "ML", "AGENTIC", "AGENTICAI", "FDE", "APPLIEDAI", "FORWARDDEPLOYED") or re.search(r"(?:^|[^A-Z])AI(?:[^A-Z]|$)", str(raw).upper()) or "LLM" in norm or "AGENTIC" in norm or "GENAI" in norm):
        return "AI"
    if "Java" in tracks_map and (norm in ("JAVABACKEND", "JAVAFULLSTACK", "SPRING", "SPRINGBOOT", "BACKEND") or "JAVA" in norm or "SPRING" in norm):
        return "Java"
    if "MERN" in tracks_map and (norm in ("MERNSTACK", "FULLSTACK", "FRONTEND", "NODE", "NODEJS", "REACT", "WEB", "JAVASCRIPT", "TYPESCRIPT") or "MERN" in norm or "FULLSTACK" in norm or "FRONTEND" in norm or "NODE" in norm or "REACT" in norm):
        return "MERN"
    # 3. Substring match on any additional custom track ID (>= 3 chars)
    for tid in sorted(tracks_map.keys(), key=lambda k: tracks_map[k].priority):
        tid_n = re.sub(r"[\s_\-/().,:]+", "", tid.upper())
        if len(tid_n) >= 3 and tid_n in norm:
            return tid
    return None


def resolve_final_role_category(
    llm_result: Dict[str, Any],
    role_info: Dict[str, Any],
) -> Tuple[str, Optional[str]]:
    """Combine deterministic and LLM role classifications while blocking known misclassifications.

    Returns (final_category, override_note_or_None).
    """
    from shared.job_parsing import get_valid_role_categories
    det_cat = role_info.get("category") if role_info.get("category") in get_valid_role_categories() else "OTHER"
    det_conf = role_info.get("confidence", "LOW")
    signals = set(role_info.get("signals") or [])
    llm_cat = normalize_role_category(llm_result.get("role_category"))

    _sync_classifier_profile()
    _guards = _JR.classifier_rules.override_guards or {}

    # Hard block from unrelated title/stack always wins (governed by override_guards)
    if _guards.get("hard_unrelated_block_always_wins", True) and det_cat == "OTHER" and role_info.get("is_unrelated_hard_block"):
        if llm_cat and llm_cat != "OTHER":
            return "OTHER", f"Overrode LLM category '{llm_cat}' to 'OTHER': {role_info.get('reason', '')}"
        return "OTHER", None

    # No LLM category returned -> trust deterministic classifier
    if llm_cat is None:
        return det_cat, None

    # Prevent LLM from classifying pure Java/MERN roles with light/team-only AI as AI
    if _guards.get("light_ai_or_ai_team_keeps_mern_java", True) and llm_cat == "AI" and det_cat in ("Java", "MERN") and det_conf == "HIGH":
        if "guard:light_ai_kept_mern" in signals or "guard:light_ai_kept_java" in signals or role_info.get("is_ai_team_only"):
            return det_cat, f"Overrode false-positive AI classification to '{det_cat}' (no deep AI responsibilities/skills)."

    # Prevent LLM from sending a mandatory Java/Spring role to MERN (MERN resume has zero Java/Spring!)
    if _guards.get("mandatory_java_spring_never_mern", True) and llm_cat == "MERN" and det_cat == "Java" and det_conf == "HIGH":
        return "Java", "Overrode LLM category 'MERN' to 'Java' because role requires Java/Spring (MERN resume has no Java/Spring)."

    # Prevent LLM from sending a Node/Express/NestJS role to Java (Java resume has zero Node/Express/NestJS!)
    if _guards.get("mandatory_node_express_nest_next_graphql_never_java", True) and llm_cat == "Java" and det_cat == "MERN" and "req_mern_node_exclusive" in signals:
        return "MERN", "Overrode LLM category 'Java' to 'MERN' because role requires Node.js/Express/NestJS/Next.js/GraphQL."

    return llm_cat, None
