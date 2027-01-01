from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.resume_optimization.evidence_library import select_evidence_blocks
from agents.resume_optimization.jd_tailoring import (
    analyze_jd_requirements,
    audit_generated_resume_quality,
    build_project_evidence_payload,
    build_resume_tailoring_profile_digest,
    find_cross_entity_misattributions,
    map_jd_to_verified_profile,
)
from agents.resume_optimization.latex_to_pdf import (
    apply_layout_tightening,
    compile_latex_to_pdf,
    measure_pdf_vertical_fill,
    strip_layout_tightening,
)
from agents.resume_optimization.optimizer import (
    _check_balanced_braces,
    _coerce_slots_strictly,
    _get_allowed_catalog_urls,
    _repair_grounding_before_pdf,
    _shorten_summary_to_limit,
    _smart_trim_bullet_to_limit,
    condense_latex_for_one_page,
    optimize_resume_latex,
)
from agents.resume_optimization.projects_catalog import (
    build_project_catalog_prompt_payload,
    get_project_catalog,
)
from agents.resume_optimization.prompts import get_resume_slot_optimization_prompt
from agents.resume_optimization.rules_validator import validate_latex_against_rules
from agents.resume_optimization.template import (
    markdown_inline_to_latex,
    parse_resume_template,
    render_template_latex,
    template_to_prompt_payload,
)
from profile_store import build_full_evidence_profile, load_profile_bundle
from resume.grounding_verifier import find_unowned_tech_tokens, verify_tailored_resume_grounding
from shared.resume_analysis import extract_resume_text_for_matching, load_resume_latex
from shared.resume_models import ResumeMatchEvaluation
from utils.profile_parser import parse_candidate_profile


DIVERSE_JDS = [
    {
        "name": "Agentic AI / Forward Deployed Engineer",
        "track": "AI",
        "job_info": {
            "role": "Forward Deployed AI Engineer",
            "company": "Helios AI",
            "domain": "Agentic AI & Enterprise Automation",
            "required_core_skills": [
                "Python", "LangGraph", "RAG", "Model Context Protocol (MCP)",
                "FastAPI", "PostgreSQL", "Docker", "LLM Evaluation",
            ],
            "preferred_skills": ["Snowflake Cortex", "Qdrant", "Redis Streams", "Prompt Caching"],
            "secondary_skills": ["TypeScript", "React"],
            "responsibilities": [
                "Architect multi-agent LLM workflows with human-in-the-loop checkpoints and guardrails.",
                "Build hybrid RAG retrieval systems with evaluation harnesses and latency optimization.",
                "Deploy production AI microservices with real-time streaming UIs.",
            ],
            "experience": "1-3 years",
            "required_min_exp_years": 1.0,
        },
    },
    {
        "name": "Java Backend Engineer",
        "track": "Java",
        "job_info": {
            "role": "Java Backend Engineer",
            "company": "FinCore Systems",
            "domain": "Distributed Backend Systems",
            "required_core_skills": [
                "Java", "Spring Boot", "Spring Security", "Spring Data JPA",
                "PostgreSQL", "REST APIs", "Microservices", "SQL",
            ],
            "preferred_skills": ["gRPC", "Redis Streams", "HikariCP", "Docker", "Jenkins", "CI/CD"],
            "secondary_skills": ["AWS", "JUnit 5"],
            "responsibilities": [
                "Design high-throughput Java 17/21 Spring Boot microservices with ACID transactions.",
                "Optimize relational database query plans, B-Tree indexes, and connection pooling.",
                "Implement role-based access control (RBAC) and fault-tolerant asynchronous workers.",
            ],
            "experience": "2-4 years",
            "required_min_exp_years": 2.0,
        },
    },
    {
        "name": "Full-Stack MERN Engineer",
        "track": "MERN",
        "job_info": {
            "role": "Full Stack Engineer",
            "company": "PulseGrid",
            "domain": "SaaS Product Engineering",
            "required_core_skills": [
                "React", "TypeScript", "Node.js", "Express.js",
                "PostgreSQL", "REST APIs", "WebSockets", "Redis",
            ],
            "preferred_skills": ["Redux Toolkit", "Zustand", "Module Federation", "Tailwind CSS", "Jest", "OAuth 2.0"],
            "secondary_skills": ["Docker", "CI/CD"],
            "responsibilities": [
                "Build modular React micro-frontends and reusable TypeScript component libraries.",
                "Develop Node.js REST APIs with JWT session auth and Google OAuth 2.0 login.",
                "Implement real-time WebSockets updates and resilient Redis Streams job queues.",
            ],
            "experience": "2-4 years",
            "required_min_exp_years": 2.0,
        },
    },
    {
        "name": "Hybrid AI + Full-Stack (with Unowned JD Gaps)",
        "track": "AI",
        "job_info": {
            "role": "Full-Stack AI Engineer",
            "company": "NovaStack",
            "domain": "Enterprise AI Platforms",
            "required_core_skills": [
                "Python", "FastAPI", "React", "TypeScript", "LangGraph",
                "RAG", "PostgreSQL", "Kafka", "AWS EC2", "Webhooks",
            ],
            "preferred_skills": ["Bitbucket", "Pandas", "Oracle PL/SQL", "MCP", "LangSmith", "Docker"],
            "secondary_skills": ["Redis Streams", "SSE"],
            "responsibilities": [
                "Ship full-stack AI copilots with React/TypeScript frontends and FastAPI backends.",
                "Build reliable event-driven pipelines, observability, and prompt-injection defense.",
                "Integrate enterprise webhooks and Kafka streams.",
            ],
            "experience": "2-4 years",
            "required_min_exp_years": 2.0,
        },
    },
]


class TestResumeGenerationImprovements(unittest.TestCase):
    def test_base_templates_pass_rules_grounding_and_cross_entity_checks(self):
        for track in ("AI", "Java", "MERN"):
            latex = load_resume_latex(track)
            ok, issues = validate_latex_against_rules(latex)
            self.assertTrue(ok, f"{track} failed rules_validator: {issues}")
            plain = extract_resume_text_for_matching(latex)
            rep = verify_tailored_resume_grounding(latex_source=latex, baseline_latex=latex, plain_text=plain)
            self.assertTrue(rep.grounded, f"{track} failed grounding: {rep.hard_issues}")
            cross = find_cross_entity_misattributions(plain)
            self.assertEqual(cross, [], f"{track} had cross-entity false positives: {cross}")

    def test_compact_profile_digest_preserves_facts_and_shrinks_bloat(self):
        raw_full = build_full_evidence_profile()
        digest = build_resume_tailoring_profile_digest()
        self.assertLess(len(digest), len(raw_full), "Expected compact digest to be smaller than raw profile.")
        for required_fact in (
            "Infosys", "Saral Group", "DB Wiki", "Universal Document Extraction",
            "Transcript-to-PDD", "2,500+", "95%+", "80%", "40%", "50%", "25%",
            "pdf-ppt-export-react", "1.1K+", "4K+", "1.5M+", "8.18/10",
            "Claude Certified Architect", "Google Buildathon Winner", "LeetCode Knight",
        ):
            self.assertIn(required_fact, digest, f"Digest dropped verified fact: {required_fact}")

    def test_project_catalog_and_evidence_payload_do_not_truncate_highlights(self):
        all_cat = build_project_catalog_prompt_payload()
        raw_cat = get_project_catalog()
        jda = analyze_jd_requirements(DIVERSE_JDS[0]["job_info"])
        mapped = map_jd_to_verified_profile(jda, DIVERSE_JDS[0]["job_info"])
        detailed, _others = build_project_evidence_payload(
            all_cat,
            mapped["ranked_projects"],
            jda,
            max_detailed=6,
        )
        by_title = {p["title"]: p for p in detailed}
        for title in ("MIRA", "Customer 360", "Jobora", "SatyaMark"):
            if title in by_title:
                expected_count = len(raw_cat[title.lower()].highlights)
                self.assertEqual(
                    len(by_title[title]["highlights"]),
                    expected_count,
                    f"{title} highlights were truncated!",
                )
                self.assertGreater(
                    len(by_title[title]["verified_tech_only"]),
                    0,
                    f"{title} missing verified_tech_only list!",
                )
        if "MIRA" in by_title:
            mira_blob = " ".join(by_title["MIRA"]["highlights"])
            self.assertIn("sub-850ms", mira_blob)
            self.assertIn("SQLCipher", mira_blob)
        if "Customer 360" in by_title:
            c360_blob = " ".join(by_title["Customer 360"]["highlights"])
            self.assertIn("92%+ faithfulness", c360_blob)
            self.assertIn("LLM Gateway", c360_blob)

    def test_grounding_blocks_real_live_pdf_hallucinations(self):
        profile_text = str(parse_candidate_profile().get("profile_text") or "")
        leak_text = (
            "Deployed AWS EC2 and RDS instances, tracked code in Bitbucket, "
            "built Webhooks consumers with Kafka, Pandas, NumPy, Oracle PL/SQL, "
            "Azure AI Foundry, OpenTelemetry, WinML, and ONNXRT."
        )
        found = find_unowned_tech_tokens(leak_text, profile_text)
        found_low = " ".join(found).lower()
        for expected in (
            "ec2", "rds", "bitbucket", "webhooks", "kafka",
            "pandas", "numpy", "pl/sql", "azure", "opentelemetry", "winml", "onnxrt",
        ):
            self.assertIn(expected, found_low, f"Expected grounding to block '{expected}', got {found}")

        # Generic database phrasing supported by PostgreSQL/MySQL/MSSQL/SQLite must NOT false-positive
        rel_rep = verify_tailored_resume_grounding(
            latex_source=load_resume_latex("Java"),
            baseline_latex=load_resume_latex("Java"),
            plain_text=extract_resume_text_for_matching(load_resume_latex("Java")) + "\n- Tuned relational database queries and RDBMS indexing.",
            forbidden_terms=["relational database", "RDBMS"],
        )
        self.assertTrue(rel_rep.grounded, f"False positive on relational database/RDBMS: {rel_rep.hard_issues}")

    def test_cross_entity_misattribution_detector(self):
        bad_resume = """## WORK EXPERIENCE
- Built DB Wiki using PostgreSQL and AWS S3 with MongoDB integration.

## PROJECTS
### Jobora (2026) - React, Node.js, MongoDB
- Built dashboard using MongoDB and Spring Boot.

### Customer 360 (2026) - LangGraph, Snowflake Cortex
Summary: Copilot running on AWS/Snowflake cloud infrastructure.
- Deployed copilot with AWS integration.
"""
        issues = find_cross_entity_misattributions(bad_resume)
        joined = " | ".join(issues).lower()
        self.assertIn("db wiki", joined)
        self.assertIn("mongodb", joined)
        self.assertIn("jobora", joined)
        self.assertIn("customer 360", joined)
        self.assertIn("aws", joined)

    def test_restore_links_prevents_substring_collision(self):
        links = {
            "npm": r"\href{https://www.npmjs.com/~dhirajkarangale}{\textbf{\underLine{npm}}}",
            "open-source npm libraries": r"\href{https://www.npmjs.com/~dhirajkarangale}{\textbf{\underLine{open-source npm libraries}}}",
            "satyamark-react": r"\href{https://www.npmjs.com/package/satyamark-react}{\textbf{\underLine{satyamark-react}}}",
        }
        rendered = markdown_inline_to_latex(
            "Published **open-source npm libraries** (5K+ downloads; **satyamark-react**, 4K+).",
            restore_links=links,
            allow_bold=True,
        )
        self.assertIn(r"\underLine{open-source npm libraries}", rendered)
        self.assertIn(r"\underLine{satyamark-react}", rendered)
        self.assertTrue(_check_balanced_braces(rendered))
        self.assertEqual(rendered.count(r"\href{"), 2)

    def test_summary_limit_default_and_smart_trim_dangling_connectors(self):
        text_165 = "Summary: Architected enterprise multi-agent AI platforms, intelligent document extraction pipelines, Text-to-SQL analytics engines, and scalable cloud microservices."
        shortened = _shorten_summary_to_limit(text_165)
        self.assertGreater(len(shortened), 145, "Expected default summary limit to use summary_max_chars (185), not 145!")
        self.assertLessEqual(len(shortened), load_profile_bundle().resume_layout_rules.bounds.summary_max_chars)

        trimmed = _smart_trim_bullet_to_limit(
            "Built **end-to-end multi-agent pipeline (Navigator, ReAct Planner, CTE Writer, Validator)** over **2,500+ enterprise tables**.",
            95,
        )
        self.assertFalse(trimmed.lower().endswith(" over."), f"Dangling 'over.' was not stripped: {trimmed}")
        self.assertFalse(trimmed.lower().endswith(" with."), f"Dangling 'with.' was not stripped: {trimmed}")

    def test_coerce_preserves_internship_and_dynamic_bounds(self):
        src = load_resume_latex("AI")
        tpl = parse_resume_template("AI", src)
        raw_omitting_saral = {
            "headline": "Full-Stack AI Engineer | LangGraph & React | Pune, India",
            "skills": [{"label": s.label, "value": s.value} for s in tpl.skills],
            "experience": [
                {
                    "company": "Infosys",
                    "role": "Specialist Programmer (AI & Full-Stack)",
                    "summary": "Summary: Built enterprise AI agents, LLM orchestration, IDP, Text-to-SQL, and React MFEs.",
                    "bullets": tpl.experiences[0].bullets[:10],
                }
            ],
            "achievements": tpl.achievement_plain_items[:3],  # intentionally sparse -> should pad to >= 4!
            "projects": [
                {"title": "Customer 360", "tech_stack": "LangGraph, MCP, FAISS, Snowflake Cortex", "summary": "Summary: Enterprise copilot.", "bullets": ["Built multi-agent copilot with LangGraph."]},
                {"title": "Jobora", "tech_stack": "React, TypeScript, Node.js, PostgreSQL, Redis Streams", "summary": "Summary: Automation platform.", "bullets": ["Built Node.js REST APIs with PostgreSQL."]},
            ],
        }
        jda = analyze_jd_requirements(DIVERSE_JDS[3]["job_info"])
        coerced = _coerce_slots_strictly(tpl, raw_omitting_saral, include_saral=True, jd_analysis=jda)
        self.assertEqual(len(coerced.experiences), 2, "Expected Saral Group internship to be preserved when include_saral=True!")
        self.assertGreaterEqual(len(coerced.achievements or []), 4, "Expected sparse achievements to pad to bounds.achievements_min (4)!")
        self.assertGreaterEqual(len(coerced.projects[0]["bullets"]), 3, "Expected sparse project bullets to fill from JD-ranked highlights!")

        rendered = render_template_latex(tpl, coerced)
        allowed_urls = _get_allowed_catalog_urls()
        ok, issues = validate_latex_against_rules(rendered, reference_latex=src, allowed_urls=allowed_urls)
        self.assertTrue(ok, f"Rendered LaTeX failed rules_validator: {issues}")

        # Verify multi-attempt re-parse after layout tightening levels 1..4 + relax back to default
        for lvl in (1, 2, 3, 4):
            tight = apply_layout_tightening(rendered, lvl)
            tp2 = parse_resume_template("AI", tight)
            self.assertEqual(tp2.headline, coerced.headline)
            self.assertEqual(len(tp2.experiences), 2)
            relaxed = strip_layout_tightening(tight)
            ok_rel, rel_issues = validate_latex_against_rules(relaxed, reference_latex=src, allowed_urls=allowed_urls)
            self.assertTrue(ok_rel, f"Relaxed L{lvl} failed rules_validator: {rel_issues}")

        # Verify sparse primary-role bullets (5) automatically top up to primary_role_bullets_min (8)
        raw_sparse_exp = dict(raw_omitting_saral)
        raw_sparse_exp["experience"] = [{
            "company": "Infosys",
            "role": "Specialist Programmer (Full-Stack SDE)",
            "summary": "Summary: Built React MFEs and backend services.",
            "bullets": tpl.experiences[0].bullets[:5],
        }]
        coerced_sparse = _coerce_slots_strictly(
            tpl,
            raw_sparse_exp,
            include_saral=True,
            jd_analysis=jda,
            fallback_primary_blocks=tpl.experiences[0].bullets[5:10],
        )
        self.assertGreaterEqual(len(coerced_sparse.experiences[0]), load_profile_bundle().resume_layout_rules.bounds.primary_role_bullets_min)

    def test_pre_pdf_grounding_repair_removes_unowned_and_cross_entity_leaks(self):
        src = load_resume_latex("AI")
        tpl = parse_resume_template("AI", src)
        bad_raw = {
            "headline": "Full-Stack AI Engineer | LangGraph & FastAPI | Pune, India",
            "skills": [
                {"label": "Languages & Core:", "value": "Python (AsyncIO), TypeScript, JavaScript, SQL, Kafka, Bitbucket"},
                *[{"label": s.label, "value": s.value} for s in tpl.skills[1:]],
            ],
            "experience": [
                {
                    "company": "Infosys",
                    "role": "Specialist Programmer (AI Engineer)",
                    "summary": "Summary: Built enterprise AI agents, IDP, Text-to-SQL, and cloud microservices.",
                    "bullets": [
                        "Built **DB Wiki** NL2SQL over **2,500+ tables** using **PostgreSQL** and **AWS S3** with MD5 drift tracking.",
                        *tpl.experiences[0].bullets[1:10],
                    ],
                }
            ],
            "achievements": tpl.achievement_plain_items,
            "projects": [
                {"title": "Jobora", "tech_stack": "React, TypeScript, Node.js, Express.js, PostgreSQL, Redis Streams", "summary": "Summary: Full-stack job automation platform.", "bullets": ["Built dashboard with **MongoDB** and **PostgreSQL** B-Tree indexes.", "Engineered **Redis Streams** worker pools with **DLQ** and retries.", "Added **Node.js/Express.js** REST APIs and **Webhooks** dispatch."]},
                {"title": "Customer 360", "tech_stack": "LangGraph, MCP, Google ADK, Snowflake Cortex, FAISS", "summary": "Summary: Multi-agent AI copilot on Snowpark Container Services.", "bullets": ["Implemented **Hybrid RAG** with **FAISS** and **Snowflake Arctic Embed**.", "Built **LLM Gateway** with multi-provider failover (**-35%** cost).", "Verified via **LangSmith** evals (**92%+ faithfulness**)."]},
            ],
        }
        bad_tex = render_template_latex(tpl, _coerce_slots_strictly(tpl, bad_raw))
        repair_calls = []

        def fake_repair_llm(prompt: str, _temp: float) -> str:
            repair_calls.append(prompt)
            fixed = {
                "section_order": ["SKILLS", "WORK EXPERIENCE", "PROJECTS", "ACHIEVEMENTS", "EDUCATION"],
                "headline": bad_raw["headline"],
                "skills": [
                    {"label": "Languages & Core:", "value": "Python (AsyncIO), TypeScript, JavaScript, SQL, Git"},
                    *[{"label": s.label, "value": s.value} for s in tpl.skills[1:]],
                ],
                "experience": [
                    {
                        "company": "Infosys",
                        "role": "Specialist Programmer (AI Engineer)",
                        "summary": bad_raw["experience"][0]["summary"],
                        "bullets": [
                            "Built **DB Wiki** NL2SQL over **2,500+ tables** using **PostgreSQL system catalogs** with MD5 drift tracking.",
                            *tpl.experiences[0].bullets[1:10],
                        ],
                    }
                ],
                "achievements": tpl.achievement_plain_items,
                "projects": [
                    {"title": "Jobora", "tech_stack": "React, TypeScript, Node.js, Express.js, PostgreSQL, Redis Streams", "summary": "Summary: Full-stack job automation platform.", "bullets": ["Built dashboard with **React/TypeScript** and **PostgreSQL** B-Tree indexes.", "Engineered **Redis Streams** worker pools with **DLQ** and retries.", "Added **Node.js/Express.js** REST APIs with **API failover** and recovery."]},
                    bad_raw["projects"][1],
                ],
            }
            return json.dumps(fixed)

        repaired_tex = _repair_grounding_before_pdf(
            bad_tex,
            baseline_latex=src,
            profile_name="AI",
            truth=build_resume_tailoring_profile_digest(),
            forbidden_gaps=["Webhooks", "Kafka"],
            include_saral=False,
            jd_analysis=analyze_jd_requirements(DIVERSE_JDS[3]["job_info"]),
            llm_text_fn=fake_repair_llm,
        )
        self.assertEqual(len(repair_calls), 1)
        self.assertIn("webhooks", repair_calls[0].lower())
        self.assertIn("bitbucket", repair_calls[0].lower())
        self.assertIn("mongodb", repair_calls[0].lower())
        plain_rep = extract_resume_text_for_matching(repaired_tex)
        gv = verify_tailored_resume_grounding(
            latex_source=repaired_tex,
            baseline_latex=src,
            plain_text=plain_rep,
            forbidden_terms=["Webhooks", "Kafka"],
        )
        self.assertTrue(gv.grounded, f"Expected repaired resume to be grounded: {gv.hard_issues}")
        self.assertEqual(find_cross_entity_misattributions(plain_rep), [])

    def test_diverse_jds_select_distinct_projects_and_pass_e2e_pipeline(self):
        top_projects_seen = []
        for case in DIVERSE_JDS:
            job_info = case["job_info"]
            jda = analyze_jd_requirements(job_info)
            mapped = map_jd_to_verified_profile(jda, job_info)
            ev_sel = select_evidence_blocks(job_info)
            top_projects_seen.append(tuple(mapped["top_matching_projects"][:2]))

            # Verify AI -> Customer 360/MIRA, Java -> Consent Management, MERN -> Jobora/FUSE
            if case["track"] == "Java":
                self.assertIn("Consent Management", mapped["top_matching_projects"][:2])
            elif case["track"] == "MERN":
                self.assertIn("Jobora", mapped["top_matching_projects"][:2])
                self.assertTrue(ev_sel["include_saral"])
            elif case["name"].startswith("Agentic AI"):
                self.assertTrue(
                    any(t in ("Customer 360", "MIRA") for t in mapped["top_matching_projects"][:2])
                )

            # Verify diversity across Infosys systems in evidence_library
            systems = {b["system"] for b in ev_sel["selected_infosys_blocks"]}
            self.assertGreaterEqual(len(systems), 4, f"{case['name']} lacked system diversity: {systems}")

        # Verify genuinely distinct project rankings across AI vs Java vs MERN
        self.assertGreaterEqual(len(set(top_projects_seen)), 3, f"Expected distinct project selections: {top_projects_seen}")


if __name__ == "__main__":
    unittest.main()
