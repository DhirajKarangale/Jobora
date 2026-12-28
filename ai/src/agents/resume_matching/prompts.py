import json
from typing import Any, Dict

from shared.resume_analysis import _build_full_job_payload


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

STRICT EVIDENCE & CALIBRATION RULES:
1. Read EVERY requirement in the job description (not just the skill lists). Ignore generic soft/HR boilerplate (e.g., "communication", "leadership", "attention to consistency", "interest in X domain") when evaluating technical skill coverage.
2. Incomplete JD Handling: If the job description lacks explicit technical skills AND responsibilities AND experience details (genuinely empty/vague JD), score conservatively (overall_recruiter_score <= 55, selection_probability <= 35, shortlisting_chances = "LOW").
3. Distinguish clearly between:
   - EXACT: Requirement explicitly present OR directly demonstrated through synonymous/equivalent engineering work in EXPERIENCE or PROJECTS (e.g., FastAPI/Spring Boot/Node.js + REST APIs = "Backend development"; LLMs/Prompt Engineering/RAG/LangGraph = "LLM fundamentals" / "Reasoning techniques"; Docker/K8s/Cloud Run/AWS = "Cloud-native deployment"; LangSmith/Langfuse/Evals = "LLMOps"). Skills listed ONLY in SKILLS without bullet proof receive ~75% credit rather than 100%.
   - PARTIAL: Adjacent/transferable technology only (e.g., React vs Next.js; Qdrant/FAISS vs Pinecone; Jenkins vs GitHub Actions; Jest vs JUnit).
   - MISSING: Neither directly supported nor equivalently demonstrated anywhere in the resume.
4. Years of experience MUST be computed from the WORK EXPERIENCE dates shown on the resume as of {keyword_telemetry.get("reference_date", "today")}. Do NOT count college years as work experience.
5. Score EACH dimension INDEPENDENTLY and FAIRLY based on its own evidence — do NOT cascade a YOE or domain gap into unrelated dimensions.
6. Set "preferred_applicable" to false if the job description has zero concrete technical preferred/nice-to-have/bonus requirements (or only soft-skill/non-technical preferences).

SCORING DIMENSIONS (each an integer 0-100; Python computes the final weighted score):
- mandatory_skills (35%): Proportional strictly to mandatory technical requirements coverage (EXACT with work/project proof = 100%, EXACT skills-list-only = 75%, PARTIAL/adjacent = 50%, MISSING = 0%). If all mandatory technical skills are evidenced in experience/projects, score 98-100.
- experience_years (15%): Relevant professional work experience vs job requirement (using resume dates). Anchors: ratio >= 1.0 = 92-100; ratio 0.75-0.99 = 74-90; ratio 0.55-0.74 = 52-74; ratio < 0.55 = 15-50.
- responsibilities_alignment (15%): Overlap between duties/ownership in WORK EXPERIENCE + PROJECTS and the job's core responsibilities + target role headline alignment. Score 95-100 when core engineering duties are clearly demonstrated.
- projects_practical_depth (10%): Hands-on production/project depth, architecture, scale, testing, and measurable outcomes aligned to the JD (92-100 when strong & directly aligned).
- domain_knowledge (10%): Explicit industry/technical domain overlap (e.g., GenAI/Agents, Document AI, FinTech, Privacy/Compliance, Full-Stack SaaS, Enterprise Microservices). Score 90-100 when aligned; 45-75 for general software transferability into a specialized vertical; 10-40 if completely unrelated.
- preferred_qualifications (10%): Proportional to concrete technical preferred/secondary coverage (95-100 when all concrete technical preferred items are covered).
- required_qualifications (5%): Education/degree level and mandatory certifications. If candidate holds a relevant B.E. in Computer Engineering and meets degree requirements (or only Bachelor's is required / Master's is only preferred), score 96-100. Score 0-40 only if a strictly mandatory degree/cert is missing.

CRITICAL BLOCKERS & REJECTION REASONS:
- critical_blockers: ONLY genuine dealbreakers (completely wrong primary stack with 0-30% overlap, severe YOE deficit < 55% of required minimum, or strictly mandatory missing degree/cert). Do NOT put minor gaps, borderline experience (e.g. 2.5y vs 3y), or missing preferred items in critical_blockers. Empty [] if none.
- rejection_reasons: Concrete, prioritized risks (empty [] if minimal/no risks).

SHORTLISTING CHANCES GUIDE:
- VERY_HIGH: >=92% match AND >=75% selection probability AND zero critical blockers / missing mandatory items.
- HIGH: >=78% match AND >=58% selection probability AND zero critical blockers.
- MEDIUM: >=55% match AND >=35% selection probability.
- LOW: <55% match OR <35% selection probability OR severe blocker.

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


