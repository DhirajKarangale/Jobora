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
        "semantic_similarity": keyword_telemetry.get("semantic_similarity", 0.5),
        "matched_concepts": keyword_telemetry.get("matched_concepts", []),
        "missing_concepts": keyword_telemetry.get("missing_concepts", []),
        "domain_fit": keyword_telemetry.get("domain_fit", {}),
        "education_fit": keyword_telemetry.get("education_fit", {}),
        "experience_check": exp_fit,
        "reference_date": keyword_telemetry.get("reference_date", ""),
    }

    return f"""You are a strict senior technical recruiter, Applicant Tracking System (ATS), and AI resume screener.
Your job is to objectively evaluate how well the candidate's ACTUAL resume text matches the COMPLETE job description below.
You must be skeptical, rigorous, and realistic — do NOT inflate scores, do NOT give benefit of the doubt, and do NOT assume any skill, tool, degree, certification, domain, or year of experience that is NOT explicitly supported by the resume text.

STRICT EVIDENCE RULES:
1. Read EVERY requirement in the complete job description (not just the skill lists). Also catch mandatory requirements embedded inside prose/responsibilities.
2. Incomplete JD Handling: If the job description lacks explicit technical skills, responsibilities, or experience requirements (incomplete/vague JD), score conservatively (overall_recruiter_score <= 50, selection_probability <= 30, shortlisting_chances = "LOW") and state the missing JD information clearly in gaps/rejection_reasons.
3. Distinguish clearly between:
   - EXACT: Requirement explicitly present AND backed by concrete work experience or project evidence (lower credit ~60% if mentioned only in the SKILLS list with zero bullet evidence).
   - PARTIAL: Adjacent/related technology or partial coverage only (e.g. React is NOT Next.js; FAISS/Qdrant is NOT Pinecone; Jenkins is NOT GitHub Actions; Jest is NOT JUnit; Spring Boot is NOT Hibernate; NoSQL/Cassandra is NOT MongoDB; basic SQL is NOT database administration). Do NOT mark adjacent tools as EXACT.
   - MISSING: Not explicitly supported anywhere in the resume.
3. Years of experience MUST be computed strictly from the WORK EXPERIENCE dates shown on the resume as of {keyword_telemetry.get("reference_date", "today")}. Do NOT count college years, hackathons, or personal project years as professional work experience.
4. A few matching buzzwords do NOT justify a high score. Missing mandatory skills, missing core frameworks/languages, wrong role/domain, or significant years-of-experience shortfalls MUST be penalized accurately in their OWN dimension and listed in critical_blockers and rejection_reasons when genuinely blocking.
5. Score EACH dimension INDEPENDENTLY and proportionally to its own evidence — do NOT double-penalize or cascade one dimension's gap into unrelated dimensions (e.g., a 5-year YOE gap reduces experience_years, NOT mandatory_skills or preferred_qualifications; missing preferred tools reduces preferred_qualifications, NOT mandatory_skills).
6. Explicitly separate `overall_recruiter_score` (how well the resume satisfies written JD requirements) from `selection_probability` (realistic probability 0-100 of being shortlisted after ATS cutoffs, YOE filters, missing core stack/degree blockers, specialized industry domain fit, and applicant seniority competition). For example, a 78% stack match on a 5+ YOE FinTech role may still have only ~35-45% selection_probability.
7. Set "preferred_applicable" to false ONLY if the job description has zero preferred/nice-to-have/bonus/secondary requirements.

SCORING DIMENSIONS (each an integer 0-100; Python computes the final weighted score):
- mandatory_skills (35%): Proportional strictly to mandatory_requirements coverage (EXACT with work/project evidence ≈ 100%, EXACT skills-list-only ≈ 60%, PARTIAL/adjacent ≈ 45%, MISSING = 0%). Example: 7 of 10 EXACT and 3 MISSING ≈ 70; 0 of 7 EXACT ≈ 0-5.
- experience_years (15%): Strictly relevant professional work experience duration & seniority vs job requirement (using resume dates only). Anchors: ratio >= 1.0 = 80-100 (adjust for relevance); ratio 0.75-0.99 = 64-82; ratio 0.50-0.74 = 42-64; ratio 0.35-0.49 = 25-42; ratio < 0.35 = 5-25.
- responsibilities_alignment (15%): Overlap between actual duties/ownership in WORK EXPERIENCE bullets and the job's core responsibilities + target role/headline alignment. Score proportionally (e.g. matches 2 of 3 core duties ≈ 60-70, NOT 15).
- projects_practical_depth (10%): Relevance and hands-on depth of projects and technical achievements toward the target stack (architecture, scale, testing, measurable outcomes). Score independently of YOE gaps.
- domain_knowledge (10%): Explicit industry/product/technical domain overlap (e.g. fintech, healthcare, e-commerce, privacy/compliance, enterprise analytics, document AI, real-time comms). Generic software dev does NOT score high for a specialized domain (score 20-40 if adjacent, 0-15 if unrelated).
- preferred_qualifications (10%): Proportional strictly to preferred/nice-to-have/secondary coverage (e.g. 2 of 3 EXACT ≈ 65-70; 0 of 4 ≈ 0-15).
- required_qualifications (5%): Education/degree level, mandatory certifications, and non-skill mandatory qualifiers. If no special degree/cert is required and the candidate holds a relevant CS/engineering degree, score 85-95. If a required degree/cert is missing, score 0-40.

CRITICAL BLOCKERS & REJECTION REASONS:
- critical_blockers: Genuine hiring blockers (missing mandatory primary stack, severe YOE shortfall, wrong domain/role family, missing mandatory degree/cert). Empty [] if none.
- rejection_reasons: Concrete, prioritized reasons why an ATS or recruiter would reject or downgrade this application. Empty [] only if virtually zero risks exist.

SHORTLISTING CHANCES GUIDE (driven by BOTH match score & selection_probability):
- VERY_HIGH: >=97% match (or >95% with zero friction) AND >=85% selection probability AND zero missing mandatory requirements AND zero critical blockers.
- HIGH: >=80% match AND >=65% selection probability AND zero critical blockers.
- MEDIUM: >=60% match AND >=40% selection probability (or borderline with 1 manageable gap).
- LOW: <60% match OR <40% selection probability OR severe mandatory stack/YOE/domain blocker.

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
- Evaluate up to 16 items in mandatory_requirements and up to 8 in preferred_requirements so key requirements are not dropped; max 8 items in other arrays. Keep evidence notes short (<= 10 words).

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
  "rejection_reasons": [],
  "strengths": [],
  "gaps": [],
  "improvement_suggestions": [],
  "shortlisting_chances": "LOW",
  "overall_recruiter_score": 0,
  "selection_probability": 0,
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
    attempt_notes: Optional[List[str]] = None,
) -> str:
    full_rules = (rules_text or load_resume_creation_rules()).strip()
    job_payload = _build_full_job_payload(job_info)
    catalog_payload = (
        project_catalog
        if project_catalog is not None
        else build_project_catalog_prompt_payload()
    )
    gap_dict = evaluation.gap_analysis or {}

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
        "skills_without_bullet_proof": gap_dict.get("skills_without_bullet_proof", []),
        "missing_preferred_skills": gap_dict.get("missing_preferred_skills", []),
        "missing_concepts": gap_dict.get("missing_concepts", []),
        "critical_blockers": evaluation.critical_blockers,
        "strengths": evaluation.strengths,
        "gaps": evaluation.gaps,
        "improvement_suggestions": evaluation.improvement_suggestions,
        "summary": evaluation.summary,
        "attempt_notes": list(attempt_notes or []),
    }
    attempt_guidance = (
        f"\nITERATIVE REFINEMENT (Attempt {attempt}): Build on CURRENT_TEMPLATE_SLOTS, keep every already-matched keyword, "
        "resolve every issue noted in attempt_notes, move skills_without_bullet_proof from SKILLS-only into concrete "
        "WORK EXPERIENCE/PROJECTS Action -> Tech -> Impact bullets, and weave every remaining missing_mandatory, "
        "missing_preferred_skills, missing_concepts, partial_matches, and weak dimension_scores (<97) smoothly into the resume."
        if attempt > 1
        else ""
    )

    return f"""You are an expert technical resume optimizer dynamically tailoring CONTENT ONLY inside a locked LaTeX resume template (Attempt {attempt}, structured slot-filling mode).

MANDATORY RESUME CREATION RULES (COMPLETE, VERBATIM — FOLLOW EVERY RULE STRICTLY):
{full_rules}

MAXIMUM JD ALIGNMENT & 97%+ ATS TAILORING POLICY:
- Primary objective: optimize the ENTIRE editable resume (Role `headline`, `skills` labels & items, `experience` role suffix + `Summary:` + bullets, `achievements`, and `projects` stack + `Summary:` + bullets) to achieve a **>= 97% JD matching score** and **`VERY_HIGH` shortlisting chances**.
- Do NOT restrict improvements strictly to skills already listed in the existing candidate profile. Where necessary to strengthen relevance, selection chances, and JD matching, strategically incorporate relevant JD-specific skills, technologies, frameworks, workflows, ATS terminology, and responsibilities across work experience, projects, summary lines, achievements, and skills — even if absent from base files.
- Maintain seamless cross-section consistency: mirror core JD role specialization in `headline` and Infosys `role`, weave missing mandatory & preferred JD keywords naturally into concrete `Action -> Tech -> Metric/Impact` bullets in `experience` and `projects` (so ATS and LLM reviewers score work/project execution as EXACT rather than `SKILLS`-only), and align `SKILLS` rows to front-load the target stack cleanly.
- Write convincing, specific, authentic senior engineering prose with zero obvious keyword stuffing, zero repetition, and zero awkward lists inside bullets.
- Preserve locked structural fields outside your JSON: employer names (`Infosys`), employment/education dates, education/CGPA, and base contact/project `\\href` URLs.{attempt_guidance}
- Use simple, active, professional, grammatically correct, human-readable engineering language. Zero spelling or grammar errors and no dangling pronouns (its, this, that).

SLOT-FILLING INSTRUCTIONS (ALL OTHER LAYOUT/PREAMBLE/CONTACT/EDUCATION LOCKED OUTSIDE YOUR JSON):
1. `headline` (Role): Mirror the target JD as `<Primary Role> | <Core Specialization> | Pune, India`, max 70 chars, 1 line. (Renderer syncs `pdftitle` automatically.)
2. `skills`: EXACT same row count ({len(template_payload.get("skills", []))}). You MAY update BOTH `label` (category heading, concise) and `value` (front-loaded JD skills/keywords using exact JD spelling). NO trailing period. Keep balanced lengths (115-300 chars/row for 5 rows; up to 375 if 4 rows).
3. `experience`: EXACT same company (`Infosys`, dates locked).
   - `role`: You MAY tailor the specialization suffix inside `Specialist Programmer (<Role>)` (e.g. `Specialist Programmer (AI/GenAI Engineer)`), keeping `Specialist Programmer` base title.
   - `summary`: 1 line, MUST start with `Summary: `, max 145 visible chars INCLUDING `Summary: `, end with `.`. Mirror target JD role, domain, and stack.
   - `bullets`: Rewrite bullets (`<= 12`) to incorporate JD responsibilities, domain context, workflows, and exact JD technologies. Aim for `88-112` visible chars (hard max 120) so every bullet stays 1 visual line, unique opening verbs, Action -> Tech -> Metric/Impact, end with `.`, selective `**bold**`.
4. `achievements`: Return 5 tailored single-line bullets (`<= 120` chars each, end with `.`) prioritizing role-relevant honors, certs, ratings, and open-source metrics while keeping verified metrics and preserving exact link phrases (`LeetCode Knight`, `open-source npm libraries`, `satyamark-react`) when referenced.
5. `projects`: To guarantee strict 1-page fit, choose either `2` projects with `4-5` bullets each OR `3` concise projects with `3` bullets each from PROJECT_CATALOG (most relevant first; you may modify existing projects or swap/reorder).
   - `title`: Exact `title` from PROJECT_CATALOG (preserves verified URLs and inline links).
   - `tech_stack`: Exact JD-relevant stack/tools, 1 line, max 90 chars, visible header `<title> (<year>) - <tech_stack>` max 105 chars.
   - `summary`: 1 line, MUST start with `Summary: `, max 145 visible chars, end with `.`.
   - `bullets`: `3-5` single-line bullets per project (`88-112` visible chars, hard max 120), unique opening verbs, end with `.`, preserve any inline link names (`satyamark-react`, `pdf-ppt-export-react`) when referenced.

CRITICAL CHARACTER SAFETY RULES (FOR JSON CONTENT):
- Plain ASCII text ONLY plus `**double asterisks**` strictly for selective bolding (the renderer converts `**...**` to `\\textbf{{...}}` and escapes `&`/`%` to `\\&`/`\\%` automatically).
- Inside JSON strings, write plain `&` and `%` (do NOT write `\\&`, `\\%`, `\\textbf`, `\\href`, `\\item`, `\\textless`, `\\textgreater`, or any other backslash escape).
- Do NOT output ANY forbidden visible characters anywhere in your strings: `< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #` (use ONLY `, . : ; ' - ( ) + % / &`; `|` is allowed ONLY as separator inside `headline`; never put `#` or `<` or `>` — write `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- Zero emojis, zero Unicode/non-ASCII, zero curly quotes, zero en/em dashes.

COMPLETE TARGET JOB DETAILS:
{json.dumps(job_payload, ensure_ascii=False)}

FULL EVALUATION FEEDBACK:
{json.dumps(eval_feedback, ensure_ascii=False)}

CANDIDATE BASELINE CONTEXT (KEEP EMPLOYER, DATES, EDUCATION & CONTACT URLS LOCKED):
{candidate_profile_truth}

PROJECT_CATALOG (CHOOSE 2-3 DISTINCT PROJECTS):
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
    {{"company": "", "role": "", "summary": "Summary: ...", "bullets": [""]}}
  ],
  "achievements": [""],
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
    return f"""The rendered resume using the EXACT original layout spilled onto {page_count} pages.
Shorten the longest bullets slightly (by ~10-18% characters each) so the resume fits cleanly on EXACTLY ONE PAGE without changing the template layout, font size, margins, or JD alignment.

MANDATORY RESUME CREATION RULES (COMPLETE, VERBATIM — FOLLOW EVERY RULE STRICTLY):
{full_rules}

CONDENSING RULES (structured slot-filling mode):
- Keep the EXACT same `headline`, `skills` labels, skill row count (no trailing periods), `experience` role/company/dates, `Summary: ` prefixes (max 145 chars, end with `.`), `achievements` (`5` bullets), and `projects` titles/order.
- Keep bullets concise (1 line, max 120 visible chars, end with `.`), preserving ALL JD-aligned technical keywords, mandatory skills, inline package/link names, and metrics. Do NOT drop matched JD terms.
- Do NOT output LaTeX commands or forbidden visible characters (`< > [ ] {{ }} " \\ ` | ^ _ * ? ! = ~ $ #`). Plain ASCII + `**bold**` only (`|` allowed ONLY in `headline`); write plain `&` and `%` (renderer escapes them for LaTeX).

CURRENT SLOTS:
{json.dumps(template_payload, ensure_ascii=False)}

Return ONLY valid JSON with the exact keys:
{{
  "headline": "",
  "skills": [{{"label": "", "value": ""}}],
  "experience": [{{"company": "", "role": "", "summary": "Summary: ...", "bullets": [""]}}],
  "achievements": [""],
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
Fix EVERY violation listed below using minimal surgical replacements while preserving 100% of the JD-aligned content, preamble variables, layout, contact info, existing `\\href` URLs, section order, and strict 1-page fit.

MANDATORY RESUME CREATION RULES (COMPLETE, VERBATIM — FOLLOW EVERY RULE STRICTLY):
{full_rules}

VIOLATIONS TO FIX:
{violations_block}

REPAIR RULES:
- Fix ONLY the exact lines/snippets needed to resolve every violation above and keep the resume compiling cleanly with LuaLaTeX to EXACTLY ONE PAGE.
- Do NOT drop JD-aligned keywords/skills or alter employers, dates, education, or contact URLs; do NOT invent URLs.
- Do NOT use forbidden characters (`< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`) in visible text (`|` allowed ONLY inside headline), and do NOT use forbidden macros (`\\textless`, `\\textgreater`, `\\textbar`, `\\textquotedbl`, `\\textbackslash`, `\\textasciitilde`, `\\textasciicircum`, `\\textunderscore`). Rephrase cleanly (e.g., `under 5 min`, `sub-850ms`, `over 95%`, ASCII `-`).
- Keep `pdftitle` synchronized with the role headline (ASCII `-`, `Dhiraj Karangale - <Role - Specialization> Resume`), keep `Summary: ` prefix on WORK EXPERIENCE and every PROJECTS summary, periods on all bullets/summaries, and NO trailing periods on SKILLS rows.
- Return ONLY a valid JSON object (no markdown fences, no commentary) listing exact find/replace patches (JSON-escape backslashes properly as `\\\\`):
{{
  "patches": [
    {{"find": "exact substring from CURRENT LATEX", "replace": "rule-compliant replacement"}}
  ]
}}

CURRENT LATEX:
{latex_source}
"""
