import json
from typing import Any, Dict, List, Optional

from shared.resume_models import ResumeMatchEvaluation
from shared.resume_analysis import _build_full_job_payload
from agents.resume_optimization.projects_catalog import build_project_catalog_prompt_payload
from agents.resume_optimization.rules_validator import load_resume_creation_rules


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
