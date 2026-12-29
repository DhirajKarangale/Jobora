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
    evidence_map: Optional[Dict[str, Any]] = None,
    evidence_selection: Optional[Dict[str, Any]] = None,
) -> str:
    job_payload = _build_full_job_payload(job_info, include_eligibility_hints=False)
    all_catalog = build_project_catalog_prompt_payload()
    raw_catalog = project_catalog if project_catalog is not None else all_catalog
    detailed_titles = {str(p.get("title") or "").strip().lower() for p in raw_catalog}

    compact_catalog = [
        {
            "title": p.get("title", ""),
            "year": p.get("year", ""),
            "tech": p.get("default_tech_stack", ""),
            "summary": str(p.get("summary", ""))[:260],
            "highlights": [str(h)[:200] for h in list(p.get("highlights") or [])[:6]],
        }
        for p in raw_catalog
    ]
    other_projects_index = [
        f"{p.get('title', '')} ({p.get('year', '')}): {str(p.get('default_tech_stack', ''))[:90]}"
        for p in all_catalog
        if str(p.get("title") or "").strip().lower() not in detailed_titles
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
    surface_from_profile = list(gap_dict.get("skills_to_surface_from_profile") or [])

    eval_feedback = {
        "score": evaluation.matching_score,
        "chances": evaluation.shortlisting_chances,
        "matched_role": evaluation.matched_role,
        "dims": evaluation.dimension_scores,
        "SURFACE_FROM_PROFILE_MUST_ADD": surface_from_profile[:12],
        "unproven_in_bullets": gap_dict.get("skills_without_bullet_proof", [])[:10],
        "missing_mandatory_verify_if_in_profile": evaluation.missing_mandatory[:12],
        "missing_keywords": evaluation.missing_keywords[:12],
        "partial": evaluation.partial_matches[:10],
        "missing_preferred": gap_dict.get("missing_preferred_skills", [])[:8],
        "missing_concepts": gap_dict.get("missing_concepts", [])[:6],
        "blockers": evaluation.critical_blockers[:5],
        "improvement_suggestions": list(evaluation.resume_improvements or evaluation.improvement_suggestions or [])[:8],
        "LOCKED_MATCHED_ITEMS_MUST_PRESERVE": list(evaluation.matched_keywords or [])[:18] if attempt > 1 else [],
        "notes": list(attempt_notes or [])[-3:],
    }
    attempt_guidance = (
        f"\nREFINEMENT (Attempt {attempt}): Build on the strongest version so far! Keep EVERY item in `LOCKED_MATCHED_ITEMS_MUST_PRESERVE`, "
        f"fix every item in `notes`, move every verified skill in `unproven_in_bullets` and `SURFACE_FROM_PROFILE_MUST_ADD` into concrete "
        f"WORK EXPERIENCE or PROJECTS bullets with real metrics/tools, and swap projects/section_order if it materially increases selection potential."
        if attempt > 1
        else ""
    )

    ev_map_block = (
        f"\nJD-TO-PROFILE EVIDENCE MAP (ground-truth citations from candidate's complete profile — use to maximize truthful fit):\n"
        f"{json.dumps(evidence_map, separators=(',', ':'), ensure_ascii=False)}\n"
        if evidence_map
        else ""
    )
    sel_block = ""
    if evidence_selection:
        compact_sel = {
            "recommended_section_order": evidence_selection.get("recommended_section_order"),
            "include_saral_internship": bool(evidence_selection.get("include_saral")),
            "verified_infosys_bullets": [
                b.get("text", "") for b in (evidence_selection.get("selected_infosys_blocks") or [])
            ],
            "verified_saral_bullets": [
                b.get("text", "") for b in (evidence_selection.get("saral_blocks") or [])
            ],
        }
        sel_block = (
            "\nSELECTED_VERIFIED_EVIDENCE_BLOCKS (PRIMARY bullet source — preserve bold system names & quantified metrics!):\n"
            f"{json.dumps(compact_sel, separators=(',', ':'), ensure_ascii=False)}\n"
        )
    other_proj_block = (
        "\nOTHER VERIFIED PROJECTS (available by exact title):\n- " + "\n- ".join(other_projects_index)
        if other_projects_index
        else ""
    )

    # Static instructions + complete factual profile FIRST for provider prompt-prefix caching.
    return f"""You are an autonomous Principal Technical Resume Architect and Hiring Manager Coach.
Your mission is to engineer the **strongest, highest-credibility, highest-ATS, highest-selection-potential 1-page tailored resume** possible for the target role — pulling freely from the candidate's COMPLETE factual profile across ALL tracks (AI/Agentic, Full-Stack/MERN, Java/Spring Boot, Cloud, Databases, Distributed Systems).

AUTONOMY & JD-MATCH-FIRST STRATEGY:
- **PRIMARY OBJECTIVE — Highest Possible Truthful ATS / JD Match:** Prioritize exact job-description alignment above brevity or aesthetic trimming to maximize selection chances. Cover every verified JD skill, responsibility theme, and domain keyword across `headline`, `SKILLS`, `WORK EXPERIENCE`, `PROJECTS`, and `ACHIEVEMENTS` using the JD's exact terminology wherever truthfully supported.
- You are NOT locked into the starting template's track! For hybrid/cross-stack roles (e.g., Full-Stack AI, Java + GenAI, Python + React, Frontend + LLMs), actively combine the candidate's strongest verified evidence from ANY Infosys system (DB Wiki, Universal Document Extraction, Transcript-to-PDD, Dashboard Export Library, Java/Spring Boot/gRPC/HikariCP/B-Tree, React 18 MFEs/Module Federation/Jenkins), optional Saral Group internship, and ANY project in PROJECT_CATALOG.
- Start with `SELECTED_VERIFIED_EVIDENCE_BLOCKS` for `WORK EXPERIENCE`: preserve bold system lead-ins (`**DB Wiki (NL2SQL):**`, `**Universal Document Extraction (IDP):**`, etc.) and **keep real quantified metrics** (`2,500+`, `-40%`, `-50%`, `-80%`, `-95%+`, `under 5 min`, `+25%`, `1.1K+`, `7+ projects`, `92%+`, `sub-850ms`) while weaving in verified JD keywords.
- First formulate a concise `strategy` plan: identify the exact positioning angle, which verified profile skills were under-represented or missing from the current draft, which 2-3 projects create the maximum JD proof, and how any unowned JD requirement will be addressed with verified transferable evidence instead of unverified claims.
- Mirror the JD's EXACT technical terminology wherever truthfully supported (e.g., if JD says "OOPs", "DBMS", "ORM", "REST implementation", "AI orchestration", "agent memory", "embedding models", "server-side JavaScript", "Redux.js", "multi-threading", "AWS Cloud Services", write those exact high-signal terms in SKILLS + bullets backed by real work!).
- **Grounding Conflict Resolution (Zero Fabrication):** NEVER mention ANY tool, framework, platform, or metric absent from the candidate's factual profile (NOT even if it appears in JD responsibilities/prose — e.g., never claim Kafka, TensorFlow, Terraform, Angular, Vue, PowerShell, Artifactory, VDI, SSDLC, IAM, Container Hardening, Airflow, Databricks, Prometheus, Grafana, Datadog, or Playwright unless present in the profile). Whenever the JD requests an unowned item, **resolve it using the closest accurate, verified fact from the candidate profile** (e.g., `Redis Streams (consumer groups, DLQ, exponential backoff)` for message-queue roles; `RBAC, prompt-injection defense, SQLCipher, Docker, AWS Parameter Store` for security/platform roles; `React 18/19, TypeScript, Module Federation` for modern frontend framework roles).
- Maximize proof inside WORK EXPERIENCE & PROJECTS bullets (not just the SKILLS row!), because recruiters & ATS score bullet-evidenced skills higher than skills-list-only mentions.
- NEVER fabricate fake employers, job titles/dates, degrees, certifications, metrics, or unverified tools. Preserve exact employers (`Infosys`, `Aug 2024 - Present`; `Saral Group`, `Jan 2024 - Jun 2024` whenever `include_saral_internship` is true), degree (`B.E. Computer Engineering, SPPU, CGPA 8.18`), and verified URLs.{attempt_guidance}

1-PAGE BUDGET (~520-620 words total — dense with verified JD match, crisp, zero fluff):
- `section_order`: permutation of `["SKILLS","WORK EXPERIENCE","EDUCATION","ACHIEVEMENTS","PROJECTS"]`. Default to `["SKILLS","WORK EXPERIENCE","PROJECTS","ACHIEVEMENTS","EDUCATION"]` so shipped engineering + credentials lead above degree.
- `headline`: `<Role> | <Specialization> | Pune, India` (<=80 chars, aligned to exact target role title without inflating seniority to Senior/Staff).
- `skills`: **3-6 full, JD-prioritized rows** `{{"label":"","value":""}}` (**~55-95 words total**, no trailing `.`). Put exact JD-matching verified skills FIRST and include every truthful JD-relevant skill from the candidate profile so ATS coverage is maximized.
- `experience`: `Infosys` (`Specialist Programmer (<Role>)`, `Summary: ...` <=185 chars ending `.`, **6-8 sharp system-grouped, metric-anchored bullets** ~85-135 chars ending `.`, `**bold**` key terms/metrics). Include `Saral Group` (`Full-Stack Developer Intern`, `Jan 2024 - Jun 2024`, 2 bullets) whenever `include_saral_internship` is true so external ATS & recruiters see full ~2.7y timeline!
- `achievements`: 3-5 bullets (<=145 chars ending `.`), putting the credentials most valued by THIS JD first (`Anthropic Push to Prod 2026`, `Claude Certified Architect`, `Google Buildathon Winner`, `LeetCode Knight`, `npm`/`Play Store` metrics) while preserving verified links (`LeetCode Knight`, `open-source npm libraries`, `satyamark-react`).
- `projects`: 2-3 distinct, highest-impact projects from PROJECT_CATALOG (exact `title`); `tech_stack` <=105 chars, `Summary: ...` <=185 chars ending `.`, 3-4 sharp bullets ~85-130 chars ending `.`.

SAFETY: Plain ASCII + `**bold**` only (`|` ONLY in `headline`); plain `&`/`%` (never `\\&`/`\\%`). Forbid `< > [ ] {{ }} " \\ ` ^ _ * ? ! = ~ $ #`, emojis, curly quotes, en/em dashes. Return ONLY valid JSON (no fences, no double quotes inside strings).

CANDIDATE COMPLETE FACTUAL PROFILE:
{candidate_profile_truth}

PROJECT_CATALOG (full highlights for top JD-matching projects):
{json.dumps(compact_catalog, separators=(",", ":"), ensure_ascii=False)}{other_proj_block}
{ev_map_block}{sel_block}
TARGET JOB:
{json.dumps(job_payload, separators=(",", ":"), ensure_ascii=False)}

EVALUATION FEEDBACK ON CURRENT DRAFT:
{json.dumps(eval_feedback, separators=(",", ":"), ensure_ascii=False)}

CURRENT_RESUME_SLOTS:
{json.dumps(compact_template, separators=(",", ":"), ensure_ascii=False)}

OUTPUT SCHEMA:
{{"strategy":{{"target_positioning":"","selected_projects_reason":"","profile_skills_added":[],"genuine_gaps_left_unfabricated":[]}},"section_order":["SKILLS","WORK EXPERIENCE","EDUCATION","ACHIEVEMENTS","PROJECTS"],"headline":"","skills":[{{"label":"","value":""}}],"experience":[{{"company":"Infosys","role":"","summary":"Summary: ...","bullets":[""]}}],"achievements":[""],"projects":[{{"title":"","tech_stack":"","summary":"Summary: ...","bullets":[""]}}]}}"""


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
