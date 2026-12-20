import json
from typing import Any, Dict, List, Optional

from resume_creation.models import ResumeMatchEvaluation
from resume_creation.projects_catalog import build_project_catalog_prompt_payload
from resume_creation.rules_validator import load_resume_creation_rules


def _compact_jd_text(text: str, max_chars: int = 4200) -> str:
    clean = str(text or "").strip()
    if len(clean) <= max_chars:
        return clean
    head = int(max_chars * 0.62)
    tail = max_chars - head - 40
    return f"{clean[:head]}\n...[truncated]...\n{clean[-tail:]}"


def _build_full_job_payload(job_info: Dict[str, Any], *, include_eligibility_hints: bool = True) -> Dict[str, Any]:
    """Build a complete yet token-efficient job details payload sent to LLMs without duplicate copies."""
    structured = dict(job_info.get("structured_data") or {})
    description_text = str(job_info.get("description_text") or "").strip()
    cleaned_description = str(job_info.get("cleaned_description") or "").strip()
    raw_description = str(job_info.get("raw_description") or "").strip()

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
        "selection_probability",
        "shortlisting_chances",
        "resume_optimization_attempts",
        "resume_best_attempt",
        "resume_page_count",
        "resume_match_summary",
        "baseline_match_score",
        "baseline_selection_probability",
        "dimension_scores",
        "experience_fit",
        "matched_keywords",
        "partial_matches",
        "missing_keywords",
        "missing_mandatory",
        "critical_blockers",
        "applied_caps",
        "gap_analysis",
        "rejection_reasons",
        "resume_improvements",
    ):
        structured.pop(biased_key, None)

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
    }
    if full_jd:
        payload["job_description"] = _compact_jd_text(full_jd, max_chars=2600)

    known_keys = set(payload.keys()) | {"core_skills", "role", "company", "salary", "resume_reused", "resume_reuse_mode"}
    extra_structured = {k: v for k, v in structured.items() if k not in known_keys and v not in (None, "", [], {})}
    if extra_structured and include_eligibility_hints:
        payload["additional_job_fields"] = extra_structured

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
- VERY_HIGH: >=95% match AND >=85% selection probability AND zero critical blockers.
- HIGH: >=80% match AND >=65% selection probability AND zero critical blockers.
- MEDIUM: >=60% match AND >=40% selection probability.
- LOW: <60% match OR <40% selection probability OR severe blocker.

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
    job_payload = _build_full_job_payload(job_info, include_eligibility_hints=False)
    raw_catalog = (
        project_catalog
        if project_catalog is not None
        else build_project_catalog_prompt_payload()
    )
    compact_catalog = [
        {
            "title": p.get("title", ""),
            "year": p.get("year", ""),
            "tech": p.get("default_tech_stack", ""),
            "summary": str(p.get("summary", ""))[:170],
            "highlights": [str(h)[:130] for h in list(p.get("highlights") or [])[:2]],
        }
        for p in raw_catalog
    ]
    compact_template = {
        "section_order": template_payload.get("section_order", ["SKILLS", "WORK EXPERIENCE", "EDUCATION", "ACHIEVEMENTS", "PROJECTS"]),
        "headline": template_payload.get("headline", ""),
        "skills": [{"label": s.get("label", ""), "value": s.get("value", "")} for s in (template_payload.get("skills") or [])],
        "experience": [
            {
                "company": e.get("company", ""),
                "role": e.get("role", ""),
                "summary": e.get("summary", ""),
                "bullets": [b.get("text", b) if isinstance(b, dict) else b for b in (e.get("bullets") or [])],
            }
            for e in (template_payload.get("experience") or [])
        ],
        "achievements": [a.get("text", a) if isinstance(a, dict) else a for a in (template_payload.get("achievements") or [])],
        "projects": [
            {
                "title": p.get("title", ""),
                "year": p.get("year", ""),
                "tech_stack": p.get("tech_stack", ""),
                "summary": p.get("summary", ""),
                "bullets": [b.get("text", b) if isinstance(b, dict) else b for b in (p.get("bullets") or [])],
            }
            for p in (template_payload.get("projects") or [])
        ],
    }
    gap_dict = evaluation.gap_analysis or {}

    eval_feedback = {
        "current_score": evaluation.matching_score,
        "current_shortlisting_chances": evaluation.shortlisting_chances,
        "matched_role": evaluation.matched_role,
        "dimension_scores": evaluation.dimension_scores,
        "experience_fit": {
            k: evaluation.experience_fit.get(k)
            for k in ("candidate_effective_years", "required_min_years", "required_max_years", "meets_experience")
            if evaluation.experience_fit
        },
        "matched_keywords": evaluation.matched_keywords[:15],
        "partial_matches": evaluation.partial_matches[:10],
        "missing_mandatory": evaluation.missing_mandatory[:15],
        "missing_keywords": evaluation.missing_keywords[:15],
        "skills_without_bullet_proof": gap_dict.get("skills_without_bullet_proof", [])[:10],
        "missing_preferred_skills": gap_dict.get("missing_preferred_skills", [])[:10],
        "missing_concepts": gap_dict.get("missing_concepts", [])[:8],
        "critical_blockers": evaluation.critical_blockers[:6],
        "gaps": evaluation.gaps[:6],
        "attempt_notes": list(attempt_notes or [])[-3:],
    }
    attempt_guidance = (
        f"\nITERATIVE REFINEMENT (Attempt {attempt}): Build directly on CURRENT_RESUME_SLOTS, preserve already-matched JD terms, "
        "fix every item in attempt_notes, move skills_without_bullet_proof into concrete WORK EXPERIENCE & PROJECTS Action->Tech->Impact bullets, "
        "and weave remaining missing_mandatory, missing_preferred_skills, missing_concepts, and partial_matches naturally into summaries, skills, and bullets."
        if attempt > 1
        else ""
    )

    return f"""You are an expert technical resume architect rewriting and restructuring a resume specifically for the target job below (Attempt {attempt}, JSON slot mode).

CORE OPTIMIZATION GOALS & CREATIVE FREEDOM:
- Target **>= 97% JD Match** and **VERY_HIGH** shortlisting probability wherever the candidate's engineering background qualifies, or the highest credible score otherwise.
- You have FULL creative freedom to rewrite, rephrase, reorganize sections, choose the strongest projects, and highlight transferable engineering skills across the ENTIRE resume (`headline`, `skills`, `experience`, `achievements`, `projects`, and `section_order`).
- Rewrite summaries, Infosys/Saral Group experience descriptions, responsibilities, achievement framing, and project bullets using exact JD terminology, domain language, and ATS keywords (e.g., mapping authentic work in FastAPI/Spring/Node/REST to "Backend development", LangGraph/RAG/Evals to "LLMOps" / "LLM fundamentals", Docker/Cloud Run/AWS to "Cloud-native deployment", PostgreSQL/Vector DBs to "Databases").
Do NOT invent fake employers, fake job titles/dates, fake degrees, fake certifications, or fabricated employment history. Keep actual employers (`Infosys`, `Aug 2024 - Present`, Pune; optional `Saral Group`, `Jan 2024 - Jun 2024`, Bangalore Remote), actual degree (`B.E. Computer Engineering, SPPU, CGPA 8.18`), and verified project URLs intact.{attempt_guidance}

SECTION INSTRUCTIONS & 1-PAGE BUDGET (~520-590 visible words total so it fits 1 page on the first pass!):
1. `section_order`: Permutation of `["SKILLS", "WORK EXPERIENCE", "EDUCATION", "ACHIEVEMENTS", "PROJECTS"]`. Keep `SKILLS` first; optionally elevate `PROJECTS` before `ACHIEVEMENTS` or `EDUCATION` if project alignment is key.
2. `headline`: `<Target Role> | <Core Specialization> | Pune, India` (<= 80 chars).
3. `skills`: `3-6` rows, `{{"label": "Category", "value": "Comma-separated JD-aligned skills"}}` (NO trailing period). Freely rename categories and front-load JD keywords.
4. `experience`: Include `Infosys` (`Specialist Programmer (<JD-aligned Role>)`, `Aug 2024 - Present`) with rewritten `Summary: ...` (<= 180 chars, ends `.`) and `6-9` concise Action->Tech->Impact bullets (`**bold**` key terms/metrics, ~85-130 chars, end `.`). Optionally add `Saral Group` (`Full-Stack Developer Intern`, `Jan 2024 - Jun 2024`) with `Summary: ...` and `2-3` bullets (~85-120 chars) when full-stack or extra YOE tenure helps!
5. `achievements`: `3-5` bullets (`<= 140` chars each, end `.`) reordered/reframed for JD fit, preserving verified metrics and link phrases (`LeetCode Knight`, `open-source npm libraries`, `satyamark-react`) when used.
6. `projects`: Choose `2-3` most relevant projects from PROJECT_CATALOG (exact `title` to preserve verified links). Rewrite `tech_stack` (<= 105 chars), `Summary: ...` (<= 180 chars, ends `.`), and `3-4` crisp Action->Tech->Impact bullets (~85-125 chars) per project highlighting transferable architecture & JD stack, keeping total content within **1 page**.

CHARACTER SAFETY (JSON CONTENT):
- Plain ASCII + `**bold**` only (`|` allowed ONLY inside `headline`). Write plain `&` and `%` (never `\\&`, `\\%`, `\\textbf`, `\\textless`).
- Never use `< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #` in text (write `under 5 min`, `sub-850ms`, `over 95%`, `or`, ASCII `-`).
- Zero emojis, non-ASCII, curly quotes, or en/em dashes.

TARGET JOB:
{json.dumps(job_payload, ensure_ascii=False)}

CURRENT EVALUATION FEEDBACK:
{json.dumps(eval_feedback, ensure_ascii=False)}

CANDIDATE FACTUAL PROFILE & WORK HISTORY:
{candidate_profile_truth}

PROJECT_CATALOG:
{json.dumps(compact_catalog, ensure_ascii=False)}

CURRENT_RESUME_SLOTS:
{json.dumps(compact_template, ensure_ascii=False)}

Return ONLY a valid JSON object (no markdown fences, no commentary, no double quotes inside string values):
{{
  "section_order": ["SKILLS", "WORK EXPERIENCE", "EDUCATION", "ACHIEVEMENTS", "PROJECTS"],
  "headline": "",
  "skills": [{{"label": "", "value": ""}}],
  "experience": [{{"company": "Infosys", "role": "", "summary": "Summary: ...", "bullets": [""]}}],
  "achievements": [""],
  "projects": [{{"title": "", "tech_stack": "", "summary": "Summary: ...", "bullets": [""]}}]
}}
"""


def get_one_page_content_condense_prompt(
    template_payload: Dict[str, Any],
    page_count: int,
    rules_text: Optional[str] = None,
) -> str:
    compact_slots = {
        "section_order": template_payload.get("section_order", ["SKILLS", "WORK EXPERIENCE", "EDUCATION", "ACHIEVEMENTS", "PROJECTS"]),
        "headline": template_payload.get("headline", ""),
        "skills": [{"label": s.get("label", ""), "value": s.get("value", "")} for s in (template_payload.get("skills") or [])],
        "experience": [
            {
                "company": e.get("company", ""),
                "role": e.get("role", ""),
                "summary": e.get("summary", ""),
                "bullets": [b.get("text", b) if isinstance(b, dict) else b for b in (e.get("bullets") or [])],
            }
            for e in (template_payload.get("experience") or [])
        ],
        "achievements": [a.get("text", a) if isinstance(a, dict) else a for a in (template_payload.get("achievements") or [])],
        "projects": [
            {
                "title": p.get("title", ""),
                "year": p.get("year", ""),
                "tech_stack": p.get("tech_stack", ""),
                "summary": p.get("summary", ""),
                "bullets": [b.get("text", b) if isinstance(b, dict) else b for b in (p.get("bullets") or [])],
            }
            for p in (template_payload.get("projects") or [])
        ],
    }
    return f"""The rendered resume spilled onto {page_count} pages.
Tighten wording across the longest bullets/summaries (by ~15-25% characters) so the resume fits cleanly on EXACTLY ONE PAGE without losing any JD-aligned keywords, skills, metrics, or inline link names.

CONDENSING RULES:
- Preserve `section_order`, `headline`, `skills` labels (no trailing period on skill values), `experience` companies/roles/dates, `Summary: ` prefixes (end with `.`), `achievements`, and `projects` titles.
- Keep every bullet crisp and ending with `.` (aim 80-112 chars where possible), retaining ALL matched technical keywords and metrics.
- Plain ASCII + `**bold**` only (`|` allowed ONLY inside `headline`); write plain `&` and `%`. Never emit `< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`.

CURRENT SLOTS:
{json.dumps(compact_slots, ensure_ascii=False)}

Return ONLY valid JSON:
{{
  "section_order": ["SKILLS", "WORK EXPERIENCE", "EDUCATION", "ACHIEVEMENTS", "PROJECTS"],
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
    violations_block = "\n".join(f"- {v}" for v in violations)
    return f"""You are a strict LaTeX/LuaLaTeX resume repair editor.
Fix EVERY violation listed below using minimal surgical replacements while preserving 100% of the JD-aligned content, layout, contact info, existing `\\href` URLs, and 1-page fit.

VIOLATIONS TO FIX:
{violations_block}

REPAIR RULES:
- Fix ONLY the exact lines/snippets needed to resolve every violation above and compile cleanly with LuaLaTeX to 1 page.
- Do NOT drop JD-aligned keywords/skills or alter employers, dates, education, or contact URLs; do NOT invent URLs.
- Do NOT use forbidden characters (`< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`) in visible text (`|` allowed ONLY inside headline), and do NOT use forbidden macros (`\\textless`, `\\textgreater`, `\\textbar`, `\\textquotedbl`, `\\textbackslash`, `\\textasciitilde`, `\\textasciicircum`, `\\textunderscore`).
- Return ONLY a valid JSON object (no markdown fences) listing exact find/replace patches (JSON-escape backslashes as `\\\\`):
{{
  "patches": [
    {{"find": "exact substring from CURRENT LATEX", "replace": "rule-compliant replacement"}}
  ]
}}

CURRENT LATEX:
{latex_source}
"""
