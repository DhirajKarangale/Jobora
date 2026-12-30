import json


def _trim_jd_smart(text: str, max_chars: int = 14000) -> str:
    """Keep both top (role/overview) and bottom (requirements/qualifications) of long JDs."""
    if not text or len(text) <= max_chars:
        return text or ""
    head_len = int(max_chars * 0.65)
    tail_len = max_chars - head_len - 60
    return f"{text[:head_len]}\n\n[...middle section truncated for length...]\n\n{text[-tail_len:]}"


def get_structuring_prompt(
    text: str,
    raw_text: str = "",
    job_role: str = "",
    company: str = "",
) -> str:
    header_parts = []
    if job_role:
        header_parts.append(f"PORTAL JOB TITLE: {job_role}")
    if company:
        header_parts.append(f"COMPANY: {company}")
    header_section = ("\n".join(header_parts) + "\n\n") if header_parts else ""

    from profile_store import load_profile_bundle as _load_pb
    _pb_s = _load_pb()
    _jr_dom = _pb_s.job_rules
    _domains_csv = ", ".join(
        f'"{d}"'
        for d in dict.fromkeys([*_jr_dom.compatible_domains, *_jr_dom.incompatible_domains, "Cloud Engineering", "Security Engineering"])
    )
    _emp_enum = ", ".join(f'"{k}"' for k in (_jr_dom.employment_type_catalog or {}).keys())
    _home_ccy = (_pb_s.private.compensation_current.currency or (_jr_dom.portal_search.get("expected_ctc") or {}).get("currency") or "INR").upper()
    _salary_hint = (
        f"if foreign currency, add approximate {_home_ccy} LPA in brackets"
        if _home_ccy == "INR"
        else f"if foreign currency, add approximate {_home_ccy} equivalent in brackets"
    )
    jd_body = _trim_jd_smart(text, max_chars=14000)

    return f"""Analyze the job posting below and extract a structured JSON object.

{header_section}Job Description:
{jd_body}

EXTRACTION RULES:
- Extract ONLY facts present in the PORTAL JOB TITLE, COMPANY, or Job Description. Do NOT invent skills or tools.
- Never replace a specific PORTAL JOB TITLE (e.g., "PHP Developer", "TechOps Manager", "Data Engineer") with a generic title like "Full Stack Developer".
- STRICTLY SEPARATE MANDATORY vs PREFERRED / NICE-TO-HAVE:
  * Put ONLY mandatory/core requirements in "required_core_skills".
  * Put "preferred", "nice to have", "bonus", "plus", "good to have", or "familiarity with" technologies in "preferred_skills".
  * Put general process/tooling (Git, Jira, Agile, Scrum, Linux, CI/CD) in "secondary_skills".
- OR-ALTERNATIVES RULE: When the JD allows choices such as "Java, C++, or C#", "React/Angular/Vue", "Java or Kotlin", or "Python/Go", group them as ONE string separated by " / " (e.g., "Java / C++ / C#", "React / Angular / Vue") inside "required_core_skills". Do NOT split OR-choices into separate mandatory items.
- EXPERIENCE NORMALIZATION:
  * Convert months to years (e.g., "18 months" -> 1.5, "24 months" -> 2, "18-36 months" -> min 1.5, max 3).
  * For "Up to 5 years" or "0 - 5 years" -> min 0, max 5.
  * Ignore years mentioned only under "preferred", "bonus", or company age (e.g., "we have 10+ years in business").
  * If no REQUIRED experience number is stated, use null.

JSON SCHEMA:
1. "role" (String): Exact official job title. Prefer explicit title from JD or PORTAL JOB TITLE.
2. "required_core_skills" (Array of Strings): Mandatory primary technical skills, languages, frameworks, platforms. Group OR-choices with " / ".
3. "preferred_skills" (Array of Strings): Nice-to-have / plus / bonus / preferred skills (never mix into required_core_skills).
4. "secondary_skills" (Array of Strings): Supporting tooling/methodology skills (Git, Docker, CI/CD, Agile, Jira, Linux, etc.).
5. "experience" (String): Exact required experience phrase (e.g., "0 - 5 years", "2+ years", "24 months"), or "Not provided".
6. "required_min_exp_years" (Number or null): Numeric minimum required experience in years.
7. "required_max_exp_years" (Number or null): Numeric maximum required experience in years (null if open-ended like "3+ years").
8. "education" (String): Degree requirements, or "Not provided".
9. "salary" (String): Exact salary range/currency ({_salary_hint}), or "Not provided".
10. "location" (String): Job location(s), or "Not provided".
11. "employment_type" (String): {_emp_enum or '"Full-Time"'}, "Full-Time (Implied)", or "Not provided".
12. "responsibilities" (Array of Strings): 5-8 key responsibilities describing day-to-day engineering work. [] if absent.
13. "domain" (String): Most accurate primary discipline from:
    {_domains_csv}.
    Note: Backend/API roles supporting mobile apps belong to "Backend Development", NOT Mobile Development. Do NOT classify a role as AI/LLM solely for mentioning AI coding tools (Cursor/Copilot) or an "AI-native" company tagline.
14. "extra" (Array of Strings): Operational notes only if stated (e.g., "Remote", "On-call rotation", "Night shift"), else [].

OUTPUT FORMAT:
Output ONLY a valid JSON object matching these keys (no markdown fences, no commentary):
{{
  "role": "",
  "required_core_skills": [],
  "preferred_skills": [],
  "secondary_skills": [],
  "experience": "",
  "required_min_exp_years": null,
  "required_max_exp_years": null,
  "education": "",
  "salary": "",
  "location": "",
  "employment_type": "",
  "responsibilities": [],
  "domain": "",
  "extra": []
}}
"""


def get_eligibility_prompt(
    structured_jd: dict,
    profile_text: str,
    evidence_summary: str = "",
    job_role: str = "",
    company: str = "",
    context_notes: str = "",
) -> str:
    jd_str = json.dumps(structured_jd, separators=(",", ":"), ensure_ascii=False)
    portal_ctx = ""
    if job_role or company:
        portal_ctx = f"PORTAL TITLE: {job_role or 'N/A'} | COMPANY: {company or 'N/A'}\n"

    notes_block = f"\nPIPELINE CONTEXT NOTES:\n{context_notes}\n" if context_notes else ""

    evidence_block = ""
    if evidence_summary and len(profile_text) + len(evidence_summary) < 18000:
        evidence_block = f"\nCANDIDATE EVIDENCE:\n{evidence_summary}\n"

    from profile_store import load_profile_bundle as _load_pb
    from profile_store.computed import get_employment_type_policy as _get_emp_pol
    _pb = _load_pb()
    _pref_cities_str = "/".join(c.title() for c in _pb.preferences.locations.preferred_cities)
    _rej_seniority = "/".join(_pb.job_rules.seniority_hard_reject)
    _blocked_geo = [c.title() for c in (*_pb.preferences.locations.explicit_no_cities, *_pb.preferences.locations.explicit_no_states)]
    _wm = _pb.preferences.work_modes
    _blocked_modes = [m for m, ok in (("remote-india", _wm.remote_india), ("remote-international", _wm.remote_international), ("hybrid", _wm.hybrid), ("onsite", _wm.onsite)) if not ok]
    _tier_lines: list[str] = []
    _track_desc_lines: list[str] = []
    for _tid, _spec in sorted(_pb.tracks.tracks.items(), key=lambda kv: kv[1].priority):
        _track_desc_lines.append(
            f'{_spec.priority}. "{_tid}" (Priority {_spec.priority} — {_spec.display_name}): {_spec.tech_family_label}.'
        )
        _ep = _spec.experience_policy
        _lp = _spec.location_policy
        _loc_rule = (
            "Location FULLY FLEXIBLE (non-home = STRETCH)"
            if _lp.allow_non_india_location
            else (
                f"{_pb.identity.current_location.country} + non-restricted remote only (reject non-{_pb.identity.current_location.country})"
                if not _lp.other_india_city_is_stretch
                else f"Remote or {_pref_cities_str} (other {_pb.identity.current_location.country} = STRETCH; reject non-{_pb.identity.current_location.country})"
            )
        )
        if _blocked_geo:
            _loc_rule += f"; EXCLUDE {'/'.join(_blocked_geo)}"
        if _blocked_modes:
            _loc_rule += f"; DISALLOW work modes: {'/'.join(_blocked_modes)}"
        _min_pct = int(round(_ep.core_skill_match_min_ratio * 100))
        _emp_t = _get_emp_pol(_pb, _tid)
        _emp_note = f"Contract=STRETCH" if _emp_t["allow_contract_for_track"] else ""
        _tier_lines.append(
            f'- "{_tid}": HIGH 0-{_ep.stretch_exp_threshold}y min; '
            f'STRETCH {_ep.stretch_exp_threshold}-{_ep.experience_hard_ceiling_years - 0.1:.1f}y min; '
            f'NO >={_ep.experience_hard_ceiling_years}y min or {_rej_seniority}. '
            f'{_loc_rule}. Skills >={_min_pct}% required core.'
            + (f" {_emp_note}." if _emp_note else "")
        )
    _track_desc_lines.append(f'{len(_tier_lines) + 1}. "OTHER" (Ignore): Unrelated stack/discipline -> MUST return eligible="NO", match_tier="NO".')
    _tracks_block = "\n".join(_track_desc_lines)
    _tier_lines.append('- "OTHER": ALWAYS role_category="OTHER", eligible="NO", match_tier="NO".')
    _tiers_block = "\n".join(_tier_lines)
    _emp_global = _get_emp_pol(_pb, None)
    _allowed_emp = "/".join(_emp_global["allowed_types"])
    _rej_emp = "/".join(_emp_global["disallowed_types"].keys())
    _unpaid_note = "; reject unpaid/volunteer" if not _pb.preferences.compensation_preference.accepts_unpaid else ""
    _emp_policy_line = f"ALLOWED: {_allowed_emp}" + (f" — REJECT: {_rej_emp}" if _rej_emp else "") + _unpaid_note
    _track_enum = "|".join([*sorted(_pb.tracks.tracks.keys(), key=lambda k: _pb.tracks.tracks[k].priority), "OTHER"])

    # Keep static instructions + candidate profile FIRST for provider prompt-prefix caching.
    return f"""You are a calibrated technical recruiter. Classify the job into EXACTLY ONE category by ACTUAL responsibilities & required_core_skills (NOT buzzwords) and judge eligibility:
{_tracks_block}

CANDIDATE PROFILE:
{profile_text}
{evidence_block}
ANTI-FALSE-POSITIVE & TRACK RULES:
- Ignore "AI-native"/"AI-powered" taglines, coding tools (Cursor/Copilot/Claude Code), "AI Team" labels on pure Java/MERN roles, and preferred_skills when classifying or rejecting.
- Java+Spring+React -> "Java" (never "MERN"); Node/Express/NestJS/GraphQL backend -> "MERN" (never "Java").
- Pure Python/Django/Flask (no AI), Go/Rust/Scala/Elixir/C++, PHP/Laravel, C#/.NET, Ruby/Rails, Mobile-only (Swift/iOS/Kotlin/Android/Flutter/RN), Data Eng (Spark/Databricks/Airflow/dbt without AI/ML), DevOps/SRE, QA/SDET, Embedded/AUTOSAR, Game/3D/Avatar/XR (Unity/Unreal/Three.js/WebGL), WebRTC/LiveKit/GStreamer, Robotics/ROS, Web3/Solidity, ERP/CRM/Low-code (Salesforce/SAP/ServiceNow/Shopify/UiPath/Power BI/Copilot Studio) -> "OTHER" (REJECT).
- OR-alternatives (e.g., "Java / C++ / Python", "React / Angular / Vue") match if candidate holds any listed option.

TIERED ELIGIBILITY (ALL TRACKS: {_emp_policy_line}):
{_tiers_block}

OUTPUT ONLY valid JSON (no markdown fences):
{{"role_category":"{_track_enum}","role_domain":"","role_domain_match":true,"core_skills_required":[],"candidate_has_core_skills":[],"candidate_missing_core_skills":[],"core_skill_match_ratio":0.0,"seniority_level":"junior|mid|senior|staff|principal|lead|manager|intern","seniority_compatible":true,"match_tier":"HIGH|STRETCH|NO","reasoning":"2 concise sentences on track, responsibilities, stack, exp/location tier, and verdict.","eligible":"YES|NO"}}

{portal_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}
{notes_block}"""

