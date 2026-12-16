import json
from typing import Any, Dict, List, Optional

from resume_creation.models import ResumeMatchEvaluation
from resume_creation.projects_catalog import build_project_catalog_prompt_payload
from resume_creation.rules_validator import load_resume_creation_rules


def _build_full_job_payload(job_info: Dict[str, Any], *, include_eligibility_hints: bool = True) -> Dict[str, Any]:
    """Build the complete, untrimmed job details payload sent to LLMs.

    For strict matching/scoring, pass include_eligibility_hints=False so prior
    eligibility labels (fit_resume/match_tier/eligibility_reason) do not bias
    the recruiter evaluation and duplicate raw/cleaned descriptions are omitted.
    """
    structured = dict(job_info.get("structured_data") or {})
    description_text = str(job_info.get("description_text") or "").strip()
    cleaned_description = str(job_info.get("cleaned_description") or "").strip()
    raw_description = str(job_info.get("raw_description") or "").strip()

    if not include_eligibility_hints:
        # Remove upstream routing/eligibility verdicts that could anchor the scorer upward.
        for biased_key in (
            "fit_resume",
            "secondary_resume",
            "match_tier",
            "role_category",
            "role_priority",
            "eligibility_reason",
            "resume_profile",
            "matched_role",
            "resume_match_score",
            "shortlisting_chances",
            "resume_optimization_attempts",
            "resume_best_attempt",
            "resume_page_count",
            "resume_match_summary",
        ):
            structured.pop(biased_key, None)

        # Build a single complete job description without duplicating identical JSON/text copies.
        full_jd = description_text or cleaned_description
        if not full_jd and raw_description and not (raw_description.startswith("{") and raw_description.endswith("}")):
            full_jd = raw_description

        payload: Dict[str, Any] = {
            "role": job_info.get("role", ""),
            "company": job_info.get("company", ""),
            "domain": job_info.get("domain", ""),
            "experience": job_info.get("experience", ""),
            "required_min_exp_years": job_info.get("required_min_exp_years"),
            "required_max_exp_years": job_info.get("required_max_exp_years"),
            "education": job_info.get("education", ""),
            "location": job_info.get("location", ""),
            "employment_type": job_info.get("employment_type", ""),
            "required_core_skills": job_info.get("required_core_skills", []),
            "preferred_skills": job_info.get("preferred_skills", []),
            "secondary_skills": job_info.get("secondary_skills", []),
            "responsibilities": job_info.get("responsibilities", []),
            "extra": job_info.get("extra", []),
            "job_description": full_jd,
        }
        # Preserve any additional unstructured keys from structured_data not already lifted above.
        known_keys = set(payload.keys()) | {"core_skills", "role", "company", "salary"}
        extra_structured = {k: v for k, v in structured.items() if k not in known_keys and v not in (None, "", [], {})}
        if extra_structured:
            payload["additional_job_fields"] = extra_structured
        return payload

    payload = {
        "id": job_info.get("id", ""),
        "role": job_info.get("role", ""),
        "company": job_info.get("company", ""),
        "source": job_info.get("source", ""),
        "domain": job_info.get("domain", ""),
        "experience": job_info.get("experience", ""),
        "required_min_exp_years": job_info.get("required_min_exp_years"),
        "required_max_exp_years": job_info.get("required_max_exp_years"),
        "education": job_info.get("education", ""),
        "salary": job_info.get("salary", ""),
        "location": job_info.get("location", ""),
        "employment_type": job_info.get("employment_type", ""),
        "apply_link": job_info.get("apply_link", ""),
        "portal_link": job_info.get("portal_link", ""),
        "added_date": job_info.get("added_date", ""),
        "fit_resume": job_info.get("fit_resume", ""),
        "secondary_resume": job_info.get("secondary_resume", ""),
        "match_tier": job_info.get("match_tier", ""),
        "eligibility_reason": job_info.get("eligibility_reason", ""),
        "required_core_skills": job_info.get("required_core_skills", []),
        "preferred_skills": job_info.get("preferred_skills", []),
        "secondary_skills": job_info.get("secondary_skills", []),
        "responsibilities": job_info.get("responsibilities", []),
        "extra": job_info.get("extra", []),
        "structured_data": structured,
        "job_description": description_text,
    }
    if cleaned_description and cleaned_description != description_text:
        payload["cleaned_description"] = cleaned_description
    if raw_description and raw_description != description_text and raw_description != cleaned_description:
        payload["raw_description"] = raw_description

    return payload


def get_resume_matching_prompt(
    profile_name: str,
    resume_text: str,
    job_info: Dict[str, Any],
    keyword_telemetry: Dict[str, Any],
) -> str:
    job_payload = _build_full_job_payload(job_info, include_eligibility_hints=False)
    exp_fit = keyword_telemetry.get("experience_fit") or {}
    compact_telemetry = {
        "strict_required_exact_in_exp_or_projects": keyword_telemetry.get("required_matched_in_experience", []),
        "strict_required_skills_list_only": keyword_telemetry.get("required_matched_skills_only", []),
        "strict_required_partial_or_compound": keyword_telemetry.get("required_partial", []),
        "strict_required_adjacent_only": keyword_telemetry.get("required_adjacent", []),
        "strict_required_missing": keyword_telemetry.get("required_missing", []),
        "strict_preferred_exact": keyword_telemetry.get("preferred_matched", []),
        "strict_preferred_partial": keyword_telemetry.get("preferred_partial", []),
        "strict_preferred_missing": keyword_telemetry.get("preferred_missing", []),
        "strict_secondary_exact": keyword_telemetry.get("secondary_matched", []),
        "strict_secondary_missing": keyword_telemetry.get("secondary_missing", []),
        "experience_check": exp_fit,
        "reference_date": keyword_telemetry.get("reference_date", ""),
    }

    return f"""You are a strict senior technical recruiter, Applicant Tracking System (ATS), and AI resume screener.
Your job is to objectively evaluate how well the candidate's ACTUAL resume text matches the COMPLETE job description below.
You must be skeptical, rigorous, and realistic — do NOT inflate scores, do NOT give benefit of the doubt, and do NOT assume any skill, tool, degree, certification, domain, or year of experience that is NOT explicitly supported by the resume text.

STRICT EVIDENCE RULES:
1. Read EVERY requirement in the complete job description (not just the skill lists). Also catch mandatory requirements embedded inside prose/responsibilities.
2. Distinguish clearly between:
   - EXACT: Requirement explicitly present AND backed by concrete work experience or project evidence (slightly lower credit if mentioned only in the SKILLS list with zero bullet evidence).
   - PARTIAL: Adjacent/related technology or partial coverage only (e.g. React is NOT Next.js; FAISS/Qdrant is NOT Pinecone; Jenkins is NOT GitHub Actions; Jest is NOT JUnit; Spring Boot is NOT Hibernate; NoSQL/Cassandra is NOT MongoDB; basic SQL is NOT database administration). Do NOT mark adjacent tools as EXACT.
   - MISSING: Not explicitly supported anywhere in the resume.
3. Years of experience MUST be computed strictly from the WORK EXPERIENCE dates shown on the resume as of {keyword_telemetry.get("reference_date", "today")}. Do NOT count college years, hackathons, or personal project years as professional work experience.
4. A few matching buzzwords do NOT justify a high score. Missing mandatory skills, missing core frameworks/languages, wrong role/domain, or significant years-of-experience shortfalls MUST be penalized accurately in their OWN dimension and listed in critical_blockers when genuinely blocking.
5. Score EACH dimension INDEPENDENTLY and proportionally to its own evidence — do NOT double-penalize or cascade one dimension's gap into unrelated dimensions (e.g., a 5-year YOE gap reduces experience_years, NOT mandatory_skills or preferred_qualifications; missing preferred tools reduces preferred_qualifications, NOT mandatory_skills).
6. Do NOT reward resume formatting, bullet style, or project ordering — score actual job requirement satisfaction and hiring readiness.
7. Set "preferred_applicable" to false ONLY if the job description has zero preferred/nice-to-have/bonus/secondary requirements.

SCORING DIMENSIONS (each an integer 0-100; Python computes the final weighted score):
- mandatory_skills (35%): Proportional strictly to mandatory_requirements coverage (EXACT with work/project evidence ≈ 100%, EXACT skills-list-only ≈ 80%, PARTIAL/adjacent ≈ 45%, MISSING = 0%). Example: 7 of 10 EXACT and 3 MISSING ≈ 70; 0 of 7 EXACT ≈ 0-5.
- experience_years (15%): Strictly relevant professional work experience duration & seniority vs job requirement (using resume dates only). Anchors: ratio >= 1.0 = 80-100 (adjust for relevance); ratio 0.75-0.99 = 68-82; ratio 0.50-0.74 = 42-62; ratio 0.35-0.49 = 25-38; ratio < 0.35 = 5-22.
- responsibilities_alignment (15%): Overlap between actual duties/ownership in WORK EXPERIENCE bullets and the job's core responsibilities + target role/headline alignment. Score proportionally (e.g. matches 2 of 3 core duties ≈ 60-70, NOT 15).
- projects_practical_depth (10%): Relevance and hands-on depth of projects and technical achievements toward the target stack (architecture, scale, testing, measurable outcomes). Score independently of YOE gaps.
- domain_knowledge (10%): Explicit industry/product/technical domain overlap (e.g. fintech, healthcare, e-commerce, privacy/compliance, enterprise analytics, document AI, real-time comms). Generic software dev does NOT score high for a specialized domain (score 20-40 if adjacent, 0-15 if unrelated).
- preferred_qualifications (10%): Proportional strictly to preferred/nice-to-have/secondary coverage (e.g. 2 of 3 EXACT ≈ 65-70; 0 of 4 ≈ 0-15).
- required_qualifications (5%): Education/degree level, mandatory certifications, and non-skill mandatory qualifiers. If no special degree/cert is required and the candidate holds a relevant CS/engineering degree, score 85-95. If a required degree/cert is missing, score 0-40.

CRITICAL BLOCKERS:
- List ONLY genuine hiring blockers (e.g. missing mandatory primary language/framework, severe YOE shortfall, wrong domain/role family, missing mandatory degree/certification). Leave empty [] if there are no true blockers.

SHORTLISTING CHANCES GUIDE:
- VERY_HIGH: >95% overall AND zero missing mandatory requirements AND zero critical blockers AND experience meets requirement.
- HIGH: 80-95% overall AND zero critical blockers (strong fit, minor/secondary gaps only).
- MEDIUM: 60-79% overall OR 1 material mandatory/experience gap (borderline, worth manual review).
- LOW: <60% overall OR severe mandatory stack/YOE/domain mismatch (unlikely to pass recruiter screen).

DETERMINISTIC AUDIT TELEMETRY (strict lexical check; verify against full resume & JD):
{json.dumps(compact_telemetry, ensure_ascii=False)}

COMPLETE JOB DESCRIPTION & REQUIREMENTS:
{json.dumps(job_payload, ensure_ascii=False)}

COMPLETE RESUME TEXT ({profile_name}):
{resume_text}

STRICT JSON RULES:
- Return ONLY a valid JSON object (no markdown fences, no commentary).
- Evaluate requirements FIRST before assigning dimension scores.
- Do NOT put double quotes inside string values (use single quotes if needed).
- Keep arrays concise: max 10 items in mandatory_requirements, max 6 in preferred_requirements, max 8 in other arrays. Keep evidence notes short (<= 10 words).

JSON SCHEMA:
{{
  "matched_role": "concise role title this resume genuinely aligns with for this job",
  "mandatory_requirements": [
    {{"req": "", "status": "EXACT|PARTIAL|MISSING", "evidence": "brief resume citation or NONE"}}
  ],
  "preferred_requirements": [
    {{"req": "", "status": "EXACT|PARTIAL|MISSING"}}
  ],
  "preferred_applicable": true,
  "dimension_scores": {{
    "mandatory_skills": 0,
    "experience_years": 0,
    "responsibilities_alignment": 0,
    "projects_practical_depth": 0,
    "domain_knowledge": 0,
    "preferred_qualifications": 0,
    "required_qualifications": 0
  }},
  "matched_keywords": [],
  "partial_matches": [],
  "missing_keywords": [],
  "missing_mandatory": [],
  "critical_blockers": [],
  "strengths": [],
  "gaps": [],
  "improvement_suggestions": [],
  "shortlisting_chances": "LOW",
  "overall_recruiter_score": 0,
  "summary": "2 concise, honest sentences summarizing exact strengths, major gaps, and shortlisting likelihood."
}}
"""


def get_resume_slot_optimization_prompt(
    profile_name: str,
    template_payload: Dict[str, Any],
    job_info: Dict[str, Any],
    evaluation: ResumeMatchEvaluation,
    candidate_profile_truth: str,
    attempt: int = 1,
    project_catalog: Optional[List[Dict[str, Any]]] = None,
    rules_text: Optional[str] = None,
) -> str:
    full_rules = (rules_text or load_resume_creation_rules()).strip()
    job_payload = _build_full_job_payload(job_info)
    catalog_payload = (
        project_catalog
        if project_catalog is not None
        else build_project_catalog_prompt_payload()
    )
    proj_slots = template_payload.get("projects", [])
    slot_bullet_counts = [len(p.get("bullets", [])) for p in proj_slots]
    ach_count = len(template_payload.get("achievements", []))

    eval_feedback = {
        "current_score": evaluation.matching_score,
        "current_shortlisting_chances": evaluation.shortlisting_chances,
        "matched_role": evaluation.matched_role,
        "dimension_scores": evaluation.dimension_scores,
        "experience_fit": evaluation.experience_fit,
        "applied_caps": evaluation.applied_caps,
        "matched_keywords": evaluation.matched_keywords,
        "partial_matches": evaluation.partial_matches,
        "missing_mandatory": evaluation.missing_mandatory,
        "missing_keywords": evaluation.missing_keywords,
        "critical_blockers": evaluation.critical_blockers,
        "strengths": evaluation.strengths,
        "gaps": evaluation.gaps,
        "improvement_suggestions": evaluation.improvement_suggestions,
        "summary": evaluation.summary,
    }
    attempt_guidance = (
        f"\nITERATIVE REFINEMENT (Attempt {attempt}): Build on CURRENT_TEMPLATE_SLOTS, keep every already-matched keyword, "
        "and specifically eliminate every remaining item in missing_mandatory, missing_keywords, partial_matches, "
        "critical_blockers, gaps, and any dimension_scores below 98."
        if attempt > 1
        else ""
    )

    return f"""You are an expert technical resume optimizer dynamically tailoring CONTENT ONLY inside a locked LaTeX resume template (Attempt {attempt}, structured slot-filling mode).

MANDATORY RESUME CREATION RULES (COMPLETE, VERBATIM — FOLLOW EVERY RULE STRICTLY):
{full_rules}

MAXIMUM JD ALIGNMENT & ATS TAILORING POLICY (TARGET > 98% MATCH):
- Primary objective: tailor the resume to align as closely as possible with COMPLETE TARGET JOB DETAILS, targeting a strict matching score above 98% and VERY_HIGH shortlisting chances.
- Do NOT ask for confirmation or hesitate to incorporate a skill, technology, tool, framework, methodology, responsibility, or domain term from the JD.
- Directly incorporate ALL mandatory, preferred, and secondary skills, technologies, frameworks, tools, domain terminology, and core responsibilities mentioned in the JD across ALL FOUR sections: Role (`headline`), `skills`, `experience`, and `projects`.
- Use exact JD terminology (so ATS parsers and strict lexical matching score items as EXACT rather than PARTIAL/adjacent). Upgrade any adjacent or partial term to the exact JD term wherever the JD specifies one.
- Do NOT dump keywords only into `skills`: weave every mandatory and key preferred technology, tool, and responsibility into concrete `Action -> Tech -> Metric/Impact` bullets in `experience` and `projects` so they receive full evidence credit.
- Preserve locked structural fields outside your JSON: employer names, role header dates, education/CGPA, achievement text/links, and verified `\\href` URLs.{attempt_guidance}
- Use simple, active, professional, grammatically correct, human-readable engineering language. Zero spelling or grammar errors. No dangling pronouns (its, this, that) and no robotic keyword stuffing.

SLOT-FILLING INSTRUCTIONS (ALL OTHER LAYOUT/PREAMBLE/CONTACT/EDUCATION/URLS ARE LOCKED OUTSIDE YOUR JSON):
1. `headline` (Role): Mirror the target JD role title and core specialization cleanly, ASCII '-' only, max 58 chars, concise. (Renderer syncs `pdftitle` automatically.)
2. `skills`: EXACT same row count ({len(template_payload.get("skills", []))}). Copy each row's exact `label` verbatim. Front-load and directly incorporate ALL JD mandatory, preferred, and secondary skills, languages, frameworks, cloud/infra tools, databases, and methodologies in the appropriate rows using exact JD spelling. NO trailing period. Keep balanced lengths (125-300 chars for 5 rows; up to 375 chars if 4 rows).
3. `experience`: EXACT same company count and bullet count per company.
   - `summary`: 1 line, MUST start with `Summary: `, max 145 visible chars INCLUDING `Summary: ` (so keep description <= 136 chars), end with `.`. Mirror the target JD role, domain, and primary stack.
   - `bullets`: Rewrite bullets to directly incorporate JD responsibilities, domain context, workflows, and exact JD technologies/tools. Keep 1 visual line each (`103-120` visible chars), distinct strong opening verbs, Action -> Tech -> Metric/Impact, end with `.`, selectively wrap key JD tech/metrics in `**bold**`.
4. `achievements_order`: Permutation of `[0..{max(0, ach_count - 1)}]` prioritizing the most role-relevant existing achievements (do NOT rewrite achievement text or drop links).
5. `projects`: EXACT same count ({len(proj_slots)}) and bullet count per slot: {slot_bullet_counts}.
   - Choose and order {len(proj_slots)} DISTINCT projects from PROJECT_CATALOG (most relevant first) using each project's exact `title` (preserves verified URLs and inline links).
   - `tech_stack`: Replace generic catalog tech with the target JD's exact stack/frameworks/tools (do NOT copy `default_tech_stack` verbatim when JD technologies differ), 1 line, max 86 chars, and visible header `<title> (<year>) - <tech_stack>` max 105 chars.
   - `summary`: Reframe directly for the target JD domain, users, and problem space; 1 line, MUST start with `Summary: `, max 145 visible chars INCLUDING `Summary: ` (keep description <= 136 chars), end with `.`.
   - `bullets`: Rewrite bullets (do NOT copy catalog highlights verbatim) to demonstrate hands-on production depth with target JD frameworks, tools, architecture patterns, domain workflows, and measurable outcomes; 1 visual line each (`103-120` visible chars), distinct opening verbs per project, end with `.`, preserve any inline package/link names from `inline_links` so hyperlinks remain intact.

CRITICAL CHARACTER SAFETY RULES (FOR JSON CONTENT):
- Plain ASCII text ONLY plus `**double asterisks**` strictly for selective bolding (the renderer converts `**...**` to `\\textbf{{...}}` and escapes `&`/`%` to `\\&`/`\\%` automatically).
- Inside JSON strings, write plain `&` and `%` (do NOT write `\\&`, `\\%`, `\\textbf`, `\\href`, `\\item`, `\\textless`, `\\textgreater`, or any other backslash escape).
- Do NOT output ANY forbidden visible characters anywhere in your strings: `< > [ ] {{ }} " \\ ` | ^ _ * ? ! = ~ $ #` (use ONLY `, . : ; ' - ( ) + % / &`; never put `#` or `<` or `>` — write `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- Zero emojis, zero Unicode/non-ASCII, zero curly quotes, zero en/em dashes.

COMPLETE TARGET JOB DETAILS:
{json.dumps(job_payload, ensure_ascii=False)}

FULL EVALUATION FEEDBACK:
{json.dumps(eval_feedback, ensure_ascii=False)}

CANDIDATE BASELINE CONTEXT (KEEP EMPLOYERS, DATES, EDUCATION, ACHIEVEMENTS & URLS LOCKED):
{candidate_profile_truth}

PROJECT_CATALOG (CHOOSE & ORDER {len(proj_slots)} DISTINCT PROJECTS):
{json.dumps(catalog_payload, ensure_ascii=False)}

CURRENT_TEMPLATE_SLOTS:
{json.dumps(template_payload, ensure_ascii=False)}

OUTPUT FORMAT:
Return ONLY a valid JSON object (no markdown fences, no commentary, no double quotes inside string values):
{{
  "headline": "",
  "skills": [
    {{"label": "", "value": ""}}
  ],
  "experience": [
    {{"company": "", "summary": "Summary: ...", "bullets": [""]}}
  ],
  "achievements_order": [0, 1, 2, 3, 4],
  "projects": [
    {{"title": "", "tech_stack": "", "summary": "Summary: ...", "bullets": [""]}}
  ]
}}
"""


def get_one_page_content_condense_prompt(
    template_payload: Dict[str, Any],
    page_count: int,
    rules_text: Optional[str] = None,
) -> str:
    full_rules = (rules_text or load_resume_creation_rules()).strip()
    ach_count = len(template_payload.get("achievements", []))
    return f"""The rendered resume using the EXACT original layout spilled onto {page_count} pages.
Shorten the longest bullets slightly (by ~10-18% characters each) so the resume fits cleanly on EXACTLY ONE PAGE without changing the template layout, font size, margins, or JD alignment.

MANDATORY RESUME CREATION RULES (COMPLETE, VERBATIM — FOLLOW EVERY RULE STRICTLY):
{full_rules}

CONDENSING RULES (structured slot-filling mode):
- Keep the EXACT same headline, exact skill category labels, exact skill row count (no trailing periods), exact companies, exact `Summary: ` prefix (max 145 chars, ends with `.`), exact project titles and order, exact project `tech_stack` (max 86 chars), and exact project `summary` with `Summary: ` prefix (max 145 chars, ends with `.`).
- Keep bullets concise (1 line, max 120 visible chars, end with `.`), preserving ALL JD-aligned technical keywords, mandatory skills, inline package/link names, and metrics. Do NOT drop matched JD terms.
- Do NOT output LaTeX commands or forbidden visible characters (`< > [ ] {{ }} " \\ ` | ^ _ * ? ! = ~ $ #`). Plain ASCII + `**bold**` only; write plain `&` and `%` (renderer escapes them for LaTeX).
- Keep `achievements_order` as `[0..{max(0, ach_count - 1)}]`.

CURRENT SLOTS:
{json.dumps(template_payload, ensure_ascii=False)}

Return ONLY valid JSON with the exact keys:
{{
  "headline": "",
  "skills": [{{"label": "", "value": ""}}],
  "experience": [{{"company": "", "summary": "Summary: ...", "bullets": [""]}}],
  "achievements_order": [0, 1, 2, 3, 4],
  "projects": [{{"title": "", "tech_stack": "", "summary": "Summary: ...", "bullets": [""]}}]
}}
"""


def get_resume_rules_repair_prompt(
    latex_source: str,
    violations: List[str],
    rules_text: Optional[str] = None,
) -> str:
    full_rules = (rules_text or load_resume_creation_rules()).strip()
    violations_block = "\n".join(f"- {v}" for v in violations)
    return f"""You are a strict LaTeX/LuaLaTeX resume repair editor.
Fix EVERY violation listed below using minimal surgical replacements while preserving 100% of the JD-aligned content, preamble, layout, contact info, existing `\\href` URLs, section order, and strict 1-page fit.

MANDATORY RESUME CREATION RULES (COMPLETE, VERBATIM — FOLLOW EVERY RULE STRICTLY):
{full_rules}

VIOLATIONS TO FIX:
{violations_block}

REPAIR RULES:
- Fix ONLY the exact lines/snippets needed to resolve every violation above and keep the resume compiling cleanly with LuaLaTeX to EXACTLY ONE PAGE.
- Do NOT drop JD-aligned keywords/skills or alter employers, dates, education, or URLs; do NOT invent URLs.
- Do NOT use forbidden characters (`< > [ ] {{ }} " \\ ` | ^ _ * ? ! = ~ $ #`) in visible text, and do NOT use forbidden macros (`\\textless`, `\\textgreater`, `\\textbar`, `\\textquotedbl`, `\\textbackslash`, `\\textasciitilde`, `\\textasciicircum`, `\\textunderscore`). Rephrase cleanly (e.g., `under 5 min`, `sub-850ms`, `over 95%`, ASCII `-`).
- Keep `pdftitle` synchronized with the role headline using exact format `pdftitle={{Dhiraj Karangale - <exact headline> Resume}}`, keep `Summary: ` prefix on WORK EXPERIENCE and every PROJECTS summary, periods on all bullets/summaries, and NO trailing periods on SKILLS rows.
- Return ONLY a valid JSON object (no markdown fences, no commentary) listing exact find/replace patches (JSON-escape backslashes properly as `\\\\`):
{{
  "patches": [
    {{"find": "exact substring from CURRENT LATEX", "replace": "rule-compliant replacement"}}
  ]
}}

CURRENT LATEX:
{latex_source}
"""
