import json
from typing import Any, Dict, List, Optional

from shared.resume_models import ResumeMatchEvaluation
from shared.resume_analysis import _build_full_job_payload
from agents.resume_optimization.projects_catalog import build_project_catalog_prompt_payload


def get_resume_slot_optimization_prompt(
    profile_name: str,
    template_payload: Dict[str, Any],
    job_info: Dict[str, Any],
    evaluation: ResumeMatchEvaluation,
    candidate_profile_truth: str,
    attempt: int = 1,
    project_catalog: Optional[List[Dict[str, Any]]] = None,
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
            "summary": str(p.get("summary", ""))[:140],
            "highlights": [str(h)[:115] for h in list(p.get("highlights") or [])[:2]],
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
        "score": evaluation.matching_score,
        "chances": evaluation.shortlisting_chances,
        "matched_role": evaluation.matched_role,
        "dims": evaluation.dimension_scores,
        "missing_mandatory": evaluation.missing_mandatory[:12],
        "missing_keywords": evaluation.missing_keywords[:12],
        "partial": evaluation.partial_matches[:8],
        "unproven_in_bullets": gap_dict.get("skills_without_bullet_proof", [])[:8],
        "missing_preferred": gap_dict.get("missing_preferred_skills", [])[:8],
        "missing_concepts": gap_dict.get("missing_concepts", [])[:6],
        "blockers": evaluation.critical_blockers[:5],
        "notes": list(attempt_notes or [])[-2:],
    }
    attempt_guidance = (
        f"\nREFINEMENT (Attempt {attempt}): Keep matched terms, resolve every item in `notes`, move `unproven_in_bullets` into concrete EXPERIENCE/PROJECTS bullets, and address `missing_mandatory` truthfully."
        if attempt > 1
        else ""
    )

    # Static instructions + factual profile FIRST for provider prompt-prefix caching.
    return f"""You are a technical resume architect tailoring a 1-page resume for the target job (Attempt {attempt}, JSON slot mode).

GOALS & FACTUALITY:
- Maximize truthful JD alignment across `headline`, `skills`, `experience`, `achievements`, `projects`, and `section_order` using exact JD terminology ONLY where supported by the candidate's real work.
- Do NOT invent fake employers, job titles/dates, degrees, certifications, metrics, or unverified skills. Preserve employers (`Infosys`, `Aug 2024 - Present`; optional `Saral Group`, `Jan 2024 - Jun 2024`), degree (`B.E. Computer Engineering, SPPU, CGPA 8.18`), and verified project URLs.{attempt_guidance}

1-PAGE BUDGET (~520-580 words total):
- `section_order`: permutation of `["SKILLS","WORK EXPERIENCE","EDUCATION","ACHIEVEMENTS","PROJECTS"]` (`SKILLS` first).
- `headline`: `<Role> | <Specialization> | Pune, India` (<=80 chars).
- `skills`: 3-6 rows `{{"label":"","value":""}}` (no trailing `.`).
- `experience`: `Infosys` (`Specialist Programmer (<Role>)`, `Summary: ...` <=180 chars ending `.`, 6-8 bullets ~85-125 chars ending `.`, `**bold**` key terms/metrics). Optional `Saral Group` (`Full-Stack Developer Intern`, 2-3 bullets) when helpful.
- `achievements`: 3-5 bullets (<=140 chars ending `.`), preserving verified metrics & link phrases (`LeetCode Knight`, `open-source npm libraries`, `satyamark-react`) when used.
- `projects`: 2-3 relevant projects from PROJECT_CATALOG (exact `title`); `tech_stack` <=105 chars, `Summary: ...` <=180 chars ending `.`, 3-4 bullets ~85-120 chars.

SAFETY: Plain ASCII + `**bold**` only (`|` ONLY in `headline`); plain `&`/`%` (never `\\&`/`\\%`). Forbid `< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`, emojis, curly quotes, en/em dashes. Return ONLY valid JSON (no fences, no double quotes inside strings).

CANDIDATE FACTUAL PROFILE:
{candidate_profile_truth}

PROJECT_CATALOG:
{json.dumps(compact_catalog, separators=(",", ":"), ensure_ascii=False)}

TARGET JOB:
{json.dumps(job_payload, separators=(",", ":"), ensure_ascii=False)}

EVALUATION FEEDBACK:
{json.dumps(eval_feedback, separators=(",", ":"), ensure_ascii=False)}

CURRENT_RESUME_SLOTS:
{json.dumps(compact_template, separators=(",", ":"), ensure_ascii=False)}

OUTPUT SCHEMA:
{{"section_order":["SKILLS","WORK EXPERIENCE","EDUCATION","ACHIEVEMENTS","PROJECTS"],"headline":"","skills":[{{"label":"","value":""}}],"experience":[{{"company":"Infosys","role":"","summary":"Summary: ...","bullets":[""]}}],"achievements":[""],"projects":[{{"title":"","tech_stack":"","summary":"Summary: ...","bullets":[""]}}]}}"""


def get_one_page_content_condense_prompt(
    template_payload: Dict[str, Any],
    page_count: int,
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
Tighten wording across the longest bullets/summaries (by ~15-25% characters) so it fits on EXACTLY 1 PAGE without dropping JD-aligned keywords, metrics, or inline link names.
Preserve `section_order`, `headline`, `skills` labels (no trailing period), `experience` companies/roles/dates, `Summary: ` prefixes (end `.`), `achievements`, and `projects` titles. Aim 80-112 chars per bullet ending `.`. Plain ASCII + `**bold**` only (`|` ONLY in `headline`); plain `&`/`%`. Never emit `< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`.

CURRENT SLOTS:
{json.dumps(compact_slots, separators=(",", ":"), ensure_ascii=False)}

Return ONLY valid JSON:
{{"section_order":["SKILLS","WORK EXPERIENCE","EDUCATION","ACHIEVEMENTS","PROJECTS"],"headline":"","skills":[{{"label":"","value":""}}],"experience":[{{"company":"","role":"","summary":"Summary: ...","bullets":[""]}}],"achievements":[""],"projects":[{{"title":"","tech_stack":"","summary":"Summary: ...","bullets":[""]}}]}}"""


def get_resume_rules_repair_prompt(
    latex_source: str,
    violations: List[str],
) -> str:
    violations_block = "\n".join(f"- {v}" for v in violations)
    return f"""You are a strict LuaLaTeX resume repair editor. Fix EVERY violation below using minimal surgical find/replace patches while preserving JD-aligned content, employers, dates, education, existing `\\href` URLs, and 1-page fit.
Do NOT use forbidden chars (`< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`) in visible text (`|` ONLY in headline) or forbidden macros (`\\textless`, `\\textgreater`, `\\textbar`, `\\textquotedbl`, `\\textbackslash`, `\\textasciitilde`, `\\textasciicircum`, `\\textunderscore`).
Return ONLY valid JSON (no fences; escape backslashes as `\\\\`):
{{"patches":[{{"find":"exact substring from CURRENT LATEX","replace":"rule-compliant replacement"}}]}}

VIOLATIONS:
{violations_block}

CURRENT LATEX:
{latex_source}"""
