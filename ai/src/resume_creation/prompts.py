import json
from typing import Any, Dict, List, Optional

from resume_creation.models import ResumeMatchEvaluation
from resume_creation.projects_catalog import build_project_catalog_prompt_payload


def _build_full_job_payload(job_info: Dict[str, Any]) -> Dict[str, Any]:
    """Build the complete, untrimmed job details payload sent to LLMs."""
    structured = dict(job_info.get("structured_data") or {})
    description_text = str(job_info.get("description_text") or "")
    cleaned_description = str(job_info.get("cleaned_description") or "")
    raw_description = str(job_info.get("raw_description") or "")

    payload: Dict[str, Any] = {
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
    job_payload = _build_full_job_payload(job_info)

    return f"""You are a strict technical recruiter and ATS resume evaluator.
Compare the candidate's "{profile_name}" resume against the complete job details below and return:
1. "matching_score": honest number 0-100.
2. "shortlisting_chances": "VERY_HIGH", "HIGH", "MEDIUM", or "LOW".
3. "matched_role": concise role title this resume genuinely aligns with best for this target job.

RUBRIC (strict, calibrated):
- Required core skills, prioritization & semantic categorization: 45 pts
- Experience & project alignment + ordering of most relevant projects first: 25 pts
- ATS keyword phrasing & clean role/headline alignment: 15 pts
- Preferred / secondary skills coverage: 10 pts
- Clarity, grammar, impact metrics & readability: 5 pts

EVALUATION CHECKS:
- Reward concise, natural headline alignment with the target role; penalize awkward or duplicated titles.
- Reward keeping technical skills grouped under their matching category labels; penalize misplaced generic process terms inside specialized technical categories.
- Reward crisp, active, impact-driven experience and project bullets with preserved quantitative metrics; penalize passive filler phrasing or grammatical errors.
- Reward placing the most job-relevant projects first.

SHORTLISTING GUIDE:
- VERY_HIGH: score > 95 AND virtually all mandatory skills and core responsibilities are clearly evidenced.
- HIGH: score 85-95 (strong fit with minor phrasing/secondary gaps).
- MEDIUM: score 70-84 (partial match or weak phrasing alignment).
- LOW: score < 70 (major core skill gaps).

KEYWORD TELEMETRY (sanity check):
{json.dumps(keyword_telemetry, ensure_ascii=False)}

COMPLETE JOB DETAILS:
{json.dumps(job_payload, ensure_ascii=False)}

FULL RESUME ({profile_name}):
{resume_text}

STRICT JSON RULES:
- Return ONLY a valid JSON object (no markdown fences, no commentary).
- Do NOT put double quotes inside string values (use single quotes if needed).
- Keep arrays concise (max 8 short items per array).

JSON SCHEMA:
{{
  "matching_score": 0,
  "shortlisting_chances": "HIGH",
  "matched_role": "",
  "matched_keywords": [],
  "missing_keywords": [],
  "strengths": [],
  "gaps": [],
  "improvement_suggestions": [],
  "summary": "2 concise sentences explaining score and shortlisting chances."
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
