import json
from typing import Any, Dict

from resume_creation.models import ResumeMatchEvaluation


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
3. "matched_role": concise role title this resume genuinely matches best for this job (e.g. "Full-Stack Engineer", "AI Engineer", "Java Backend Developer", or the job's exact aligned role).

RUBRIC (strict, calibrated):
- Required core skills & stack alignment: 45 pts
- Experience & project alignment to responsibilities: 25 pts
- ATS keyword phrasing & role title alignment: 15 pts
- Preferred / secondary skills coverage: 10 pts
- Clarity, grammar, impact metrics & readability: 5 pts

SHORTLISTING GUIDE:
- VERY_HIGH: score > 95 AND virtually all mandatory skills and core responsibilities are clearly evidenced with zero fabricated buzzwords.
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
) -> str:
    job_payload = _build_full_job_payload(job_info)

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

    return f"""You are an expert technical resume editor tailoring CONTENT ONLY inside a locked resume template (Attempt {attempt}).

CRITICAL FORMAT-LOCK RULES:
- You are NOT editing LaTeX layout. Return JSON content slots matching the EXACT counts in CURRENT_TEMPLATE_SLOTS:
  * "headline": 1 short truthful role title (e.g. matching target role title).
  * "skills": EXACT same number of items ({len(template_payload.get("skills", []))}). Keep each item's "label" intact (or very close if strictly needed) and reorder/emphasize ONLY truthful skills to mirror the JD terminology.
  * "experience": EXACT same number of companies and EXACT same number of bullets per company.
  * "projects": EXACT same number of projects and EXACT same number of bullets per project.
- LENGTH LOCK (CRITICAL FOR EXACT ONE PAGE WITH ORIGINAL FORMAT):
  * For every skill line and every bullet, keep plain character length between 85% and 105% of its "target_chars". Do NOT bloat bullets or shrink them dramatically.
- PLAIN TEXT + BOLD ONLY:
  * Do NOT output LaTeX commands (no \\textbf, no \\href, no \\item, no \\%, no \\&).
  * Use plain characters (&, %, <, >, +, #) and wrap key terms in **double asterisks** for bold emphasis, matching the original resume's balanced bold style.
  * Keep exact project links/names (e.g. **DB Wiki**, **Transcript-to-PDD**, satyamark-react) and exact verified metrics.

STRICT ZERO-HALLUCINATION RULES:
- NEVER add ANY language, framework, cloud service, database, tool, certification, employer, date, or metric that is NOT explicitly present in either CURRENT_TEMPLATE_SLOTS OR CANDIDATE_FACTUAL_PROFILE.
- For example, NEVER invent C#, .NET, Angular, Vue, Cypress, Playwright, Selenium, Kafka, Django, Flask, AWS Lambda, EC2, ECS, EKS, Fargate, RDS, or Terraform unless literally in the candidate's factual profile.
- If the JD asks for an unowned skill, DO NOT add it — instead emphasize the closest truthful strength (e.g., React, Java/Spring Boot, Node.js, FastAPI, PostgreSQL, Redis Streams, Jest, Docker, AWS S3/Bedrock, GCP Cloud Run).
- Simple, clear, human-readable language with strong active verbs and ZERO grammatical mistakes.

COMPLETE TARGET JOB DETAILS:
{json.dumps(job_payload, ensure_ascii=False)}

FULL EVALUATION FEEDBACK:
{json.dumps(eval_feedback, ensure_ascii=False)}

CANDIDATE FACTUAL PROFILE (ONLY ALLOWED SOURCE OF ADDITIONAL SKILLS/FACTS):
{candidate_profile_truth}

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
- Keep the EXACT same number of skills items, companies, bullets per company, projects, and bullets per project.
- Preserve EVERY factual skill, metric, company, date, and core keyword. Do NOT invent anything.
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
