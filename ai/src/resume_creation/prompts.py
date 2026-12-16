import json
from typing import Any, Dict, List, Optional

from resume_creation.models import ResumeMatchEvaluation
from resume_creation.projects_catalog import build_project_catalog_prompt_payload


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
) -> str:
    job_payload = _build_full_job_payload(job_info)
    catalog_payload = (
        project_catalog
        if project_catalog is not None
        else build_project_catalog_prompt_payload()
    )
    proj_slots = template_payload.get("projects", [])
    slot_bullet_counts = [len(p.get("bullets", [])) for p in proj_slots]

    eval_feedback = {
        "current_score": evaluation.matching_score,
        "current_shortlisting_chances": evaluation.shortlisting_chances,
        "matched_role": evaluation.matched_role,
        "matched_keywords": evaluation.matched_keywords,
        "missing_keywords": evaluation.missing_keywords,
        "strengths": evaluation.strengths,
        "gaps": evaluation.gaps,
        "improvement_suggestions": evaluation.improvement_suggestions,
        "summary": evaluation.summary,
    }

    return f"""You are an expert technical resume editor dynamically tailoring CONTENT ONLY inside a locked resume template (Attempt {attempt}).

DYNAMIC 4-SECTION OPTIMIZATION WORKFLOW:
Analyze the complete target job details (description, required/preferred skills, responsibilities, experience requirements) and update ONLY these four sections. Contact Details, Company Names, Job Titles/Dates, Achievements, Education, and LaTeX formatting are locked outside your JSON.

1. **ROLE (`headline`):**
   - Dynamically align the professional headline cleanly with the target job's actual role/title and focus.
   - Keep it concise, natural, and recruiter-friendly (max ~56 characters, no duplicated or awkward mashups).

2. **SKILLS (`skills`):**
   - EXACT same number of rows ({len(template_payload.get("skills", []))}).
   - **LOCK CATEGORY LABELS:** Copy each row's exact original `label` verbatim.
   - Dynamically reorder and prioritize the most job-relevant skills first in each matching category.
   - Add missing required or preferred keywords from the target job details into their semantically matching skill category so the resume tightly fits the job requirements and maximizes ATS match.
   - Keep skills cleanly categorized; avoid dumping unrelated soft-skills into technical rows.

3. **EXPERIENCE (`experience`):**
   - EXACT same number of companies and EXACT same number of bullets per company.
   - Dynamically tailor each bullet to highlight the responsibilities, technologies, architecture patterns, and achievements that matter most for this target job.
   - Integrate missing job-description keywords naturally using clear, active, human-readable engineering language with zero grammatical mistakes.
   - Preserve existing quantitative impact metrics where they fit; do not invent fake employers, dates, certifications, or fabricated numeric metrics.
   - Avoid passive or weak boilerplate wording; write strong ownership-driven bullets.

4. **PROJECTS (`projects`):**
   - EXACT same number of project slots ({len(proj_slots)}) and EXACT bullet count per slot: {slot_bullet_counts}.
   - Dynamically choose and order the top {len(proj_slots)} **distinct** projects from PROJECT_CATALOG that align best with the target job requirements (most relevant project first).
   - Use each chosen project's exact `title` from PROJECT_CATALOG.
   - Dynamically tailor each selected project's `tech_stack` and bullets to emphasize job-aligned technologies and integrate missing relevant job keywords naturally while keeping each project's core concept coherent.
   - Preserve any inline package/link names listed in that project's `inline_links` field when relevant so existing hyperlinks remain intact.

DYNAMIC KEYWORD & ATS POLICY:
- Goal: achieve >95% matching score and VERY_HIGH shortlisting chances with natural, readable phrasing and zero grammar errors.
- If important technical keywords, tools, frameworks, or domain phrases from COMPLETE TARGET JOB DETAILS are missing from the current resume, add them dynamically into the most appropriate section (`skills`, `experience`, or `projects`) while keeping descriptions realistic and coherent.

CRITICAL LENGTH & FORMAT-LOCK RULES:
- For every skill row and every bullet, aim for plain character length between 85% and 105% of that slot's `target_chars` so the resume fits strictly on ONE PAGE using the exact original template layout.
- Plain text + `**double asterisks**` bold emphasis ONLY. Do NOT output LaTeX commands (no \\textbf, no \\href, no \\item, no \\%, no \\&). Use plain characters (&, %, <, >, +, #).
- Keep each project `tech_stack` concise enough for a single line (roughly <= 95 chars).

COMPLETE TARGET JOB DETAILS:
{json.dumps(job_payload, ensure_ascii=False)}

FULL EVALUATION FEEDBACK:
{json.dumps(eval_feedback, ensure_ascii=False)}

CANDIDATE PROFILE CONTEXT:
{candidate_profile_truth}

PROJECT_CATALOG (LOADED DYNAMICALLY FROM CANDIDATE PROFILE — CHOOSE & ORDER {len(proj_slots)} DISTINCT PROJECTS):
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
    {{"company": "", "bullets": [""]}}
  ],
  "projects": [
    {{"title": "", "tech_stack": "", "bullets": [""]}}
  ]
}}
"""


def get_one_page_content_condense_prompt(
    template_payload: Dict[str, Any],
    page_count: int,
) -> str:
    return f"""The rendered resume using the EXACT original layout spilled onto {page_count} pages.
Shorten the longest bullets slightly (by ~10-18% characters each) so the resume fits cleanly on EXACTLY ONE PAGE without changing the template layout, font size, or margins.

RULES:
- Keep the EXACT same headline, exact skill category labels, exact number of skills items, exact companies, exact bullets per company, exact project titles and order, exact project tech_stack, and exact bullets per project.
- Preserve key technical keywords, inline package/link names, quantitative metrics, companies, and dates.
- Do NOT output LaTeX commands — use plain text and **double asterisks** for bold.
- Zero grammatical mistakes, crisp active phrasing.

CURRENT SLOTS:
{json.dumps(template_payload, ensure_ascii=False)}

Return ONLY valid JSON with the exact keys:
{{
  "headline": "",
  "skills": [{{"label": "", "value": ""}}],
  "experience": [{{"company": "", "bullets": [""]}}],
  "projects": [{{"title": "", "tech_stack": "", "bullets": [""]}}]
}}
"""
