import os
import sys
import tempfile
import unittest
from unittest.mock import patch

AI_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if AI_SRC_DIR not in sys.path:
    sys.path.insert(0, AI_SRC_DIR)

from resume_creation.matching import (
    _classify_skill_expression,
    estimate_resume_experience_years,
    fetch_job_information,
)
from resume_creation.models import PdfBuildResult, ResumeMatchEvaluation
from resume_creation.old_resume_checker import (
    DIRECT_REUSE_THRESHOLD,
    LLM_SHORTLIST_THRESHOLD,
    extract_jd_keywords,
    find_matching_existing_resume,
    is_llm_suitable_match,
    normalize_pdf_resume_text,
    score_resume_against_jd,
)
from resume_creation.pipeline import run_resume_creation_pipeline
from utils.generic_llm import AllTokensExhaustedException


SAMPLE_AI_RAW_PDF_TEXT = """Dhiraj Karangale
AI Engineer - Python - Generative AI
7620320595 dakarangale02@gmail.com linkedin.com/in/dhiraj-karangale-464ab91bb github.com/dhirajkarangale
SKILLS
Agentic AI: Generative AI, Large Language Models (LLMs), Multi-Agent Orchestration, LangGraph, LangChain, Model Context
Protocol (MCP), ReAct, Function Calling
RAG & Models: Hybrid RAG, Qdrant, FAISS, Cross-Encoder Reranking, BM25, PyTorch, Hugging Face
Evals & Guardrails: LLM Evaluation, LLM-as-a-Judge, LangSmith, Ragas, Prompt Engineering, Structured Outputs
Full-Stack & Cloud: Python (AsyncIO), FastAPI, TypeScript, React, Node.js, PostgreSQL, REST APIs, Redis, Docker, AWS, GCP
WORK EXPERIENCE
Specialist Programmer - Software Development Engineer Aug 2024 - Present
Infosys Pune, Maharashtra, India
Summary: Built enterprise agentic AI platforms, hybrid RAG pipelines, and FastAPI services in Python.
• Orchestrated multi-agent LangGraph pipelines with Model Context Protocol (MCP) and ReAct tools in Python.
• Implemented Hybrid RAG using Qdrant, FAISS, BM25, and Cross-Encoder Reranking for real‐time retrieval.
• Built LLM evaluation harnesses with LangSmith, Ragas, and LLM-as-a-Judge achieving 92% faithfulness.
• Scaled FastAPI REST APIs, Redis Streams workers, and PostgreSQL databases on AWS and GCP using Docker.
EDUCATION
Bachelor of Engineering in Computer Engineering, Sinhgad College of Engineering, Pune (SPPU), CGPA: 8.18/10 2021 - 2024
ACHIEVEMENTS
• Claude Certified Architect (Professional) and Claude Certified Developer (Professional) (Anthropic).
PROJECTS
Customer 360 (2026) - Python, LangGraph, MCP, Hybrid RAG, FAISS, PostgreSQL
Summary: Enterprise multi-agent AI copilot unifying customer records and semantic search.
• Built a FastAPI and LangGraph multi-agent copilot backed by PostgreSQL and FAISS Hybrid RAG.
"""


SAMPLE_JAVA_RAW_PDF_TEXT = """Dhiraj Karangale Java Backend Developer
7620320595 dakarangale02@gmail.com linkedin.com/in/dhiraj-karangale-464ab91bb
SKILLS
Java & Spring: Java (17/21), Spring Boot, Spring Security, Spring Data JPA, Hibernate, JUnit 5, Mockito
Backend & DB: Microservices, REST APIs, gRPC, PostgreSQL, MySQL, Redis, Docker, Jenkins, AWS, Git
WORK EXPERIENCE
Infosys, Specialist Programmer - Software Development Engineer (Aug 2024 - Present)
Summary: Built Java 17/21 Spring Boot microservices, REST APIs, and distributed backend systems.
• Developed Java and Spring Boot microservices with Spring Security, Hibernate, and Spring Data JPA.
• Optimized PostgreSQL queries with B-Tree indexing and HikariCP connection pooling (+25% throughput).
Saral Group, Full-Stack Developer Intern (Jan 2024 - Jun 2024)
• Engineered backend REST APIs with JWT authentication and PostgreSQL persistence.
EDUCATION
Bachelor of Engineering in Computer Engineering, Sinhgad College of Engineering, Pune (SPPU), CGPA: 8.18/10 2021 - 2024
ACHIEVEMENTS
• LeetCode Knight (2,012 Rating): 1,100+ DSA problems solved.
PROJECTS
Consent Management (2025) - Java 17/21, Spring Boot, Spring Security, PostgreSQL
Summary: DPDP Act compliance backend built with Java Spring Boot and ACID transactions.
• Built modular Java Spring Boot services with Spring Data JPA, RBAC, and JUnit 5 tests.
"""


def _make_sample_ai_job(req_skills=None, min_exp=0, role="AI Engineer", domain="AI / LLM Engineering"):
    return {
        "id": "job-ai-1",
        "company": "AcmeAI",
        "role": role,
        "apply_link": "https://boards.greenhouse.io/acmeai/jobs/123",
        "portal_link": "https://www.linkedin.com/jobs/view/123",
        "description": {
            "role": role,
            "domain": domain,
            "experience": f"{min_exp} - {min_exp + 2} years",
            "required_min_exp_years": min_exp,
            "required_max_exp_years": min_exp + 2,
            "education": "Bachelor's degree in Computer Science or Computer Engineering",
            "required_core_skills": req_skills
            or [
                "Python",
                "FastAPI",
                "LangGraph",
                "RAG",
                "Qdrant",
                "Model Context Protocol (MCP)",
                "PostgreSQL",
                "RESTful API design",
            ],
            "preferred_skills": ["LangSmith", "Docker", "AWS"],
            "secondary_skills": ["Redis"],
            "responsibilities": [
                "Build multi-agent LangGraph pipelines with MCP tools in Python and FastAPI.",
                "Design Hybrid RAG retrieval pipelines with Qdrant and cross-encoder reranking.",
                "Evaluate LLM outputs using LangSmith and Ragas harnesses.",
            ],
        },
    }


class TestOldResumeNormalizationAndKeywords(unittest.TestCase):
    def test_pdf_normalization_unwraps_lines_and_parses_experience(self):
        norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)
        self.assertIn("Headline: AI Engineer - Python - Generative AI", norm)
        self.assertIn("## SKILLS", norm)
        self.assertIn("Model Context Protocol (MCP)", norm)
        self.assertIn("real-time retrieval", norm)

        exp = estimate_resume_experience_years(norm)
        self.assertGreaterEqual(exp["full_time_years"], 2.0)

        java_norm = normalize_pdf_resume_text(SAMPLE_JAVA_RAW_PDF_TEXT)
        self.assertIn("Headline: Java Backend Developer", java_norm)
        java_exp = estimate_resume_experience_years(java_norm)
        self.assertGreater(java_exp["internship_years"], 0.0)
        self.assertGreater(java_exp["effective_years"], java_exp["full_time_years"])

    def test_descriptor_suffix_fallback_matches_restful_api_and_multi_agent(self):
        norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)
        low = norm.lower()
        st_rest, _ = _classify_skill_expression("RESTful API design", low, low, low, norm, norm, norm)
        st_agent, _ = _classify_skill_expression("Multi-agent systems", low, low, low, norm, norm, norm)
        self.assertEqual(st_rest, "EXACT_EXP")
        self.assertEqual(st_agent, "EXACT_EXP")

    def test_extract_jd_keywords_separates_mandatory_preferred_and_negated(self):
        job = {
            "role": "Senior FastAPI AI Engineer",
            "company": "TestCo",
            "description": (
                "Required: Python, LangGraph, PostgreSQL.\n"
                "Must have hands-on Docker experience. No PHP required.\n"
                "Nice to have: Kubernetes and Terraform.\n"
            ),
        }
        ji = fetch_job_information(job)
        jd_kw = extract_jd_keywords(ji)
        mand_low = " ".join(jd_kw.mandatory_keywords).lower()
        pref_low = " ".join(jd_kw.preferred_keywords).lower()
        self.assertIn("python", mand_low)
        self.assertIn("fastapi", mand_low)
        self.assertIn("langgraph", mand_low)
        self.assertIn("postgresql", mand_low)
        self.assertIn("docker", mand_low)
        self.assertNotIn("php", mand_low)
        self.assertIn("kubernetes", pref_low)
        self.assertIn("terraform", pref_low)


class TestOldResumeScoringAndThresholds(unittest.TestCase):
    def test_high_match_scores_above_95_and_wrong_track_rejected(self):
        job_info = fetch_job_information(_make_sample_ai_job())
        jd_kw = extract_jd_keywords(job_info)

        ai_norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)
        java_norm = normalize_pdf_resume_text(SAMPLE_JAVA_RAW_PDF_TEXT)

        ai_score = score_resume_against_jd(ai_norm, "ai.pdf", 1, job_info, jd_kw)
        java_score = score_resume_against_jd(java_norm, "java.pdf", 1, job_info, jd_kw)

        self.assertGreaterEqual(ai_score.keyword_match_score, DIRECT_REUSE_THRESHOLD)
        self.assertLessEqual(java_score.keyword_match_score, LLM_SHORTLIST_THRESHOLD)

    def test_skills_only_keyword_stuffing_cannot_reach_95(self):
        stuffed_raw = """Dhiraj Karangale
Software Engineer
7620320595 dakarangale02@gmail.com
SKILLS
Core: Python, FastAPI, LangGraph, RAG, Qdrant, Model Context Protocol (MCP), PostgreSQL, REST APIs, LangSmith, Docker, AWS, Redis
WORK EXPERIENCE
Specialist Programmer - Software Development Engineer Aug 2024 - Present
Infosys Pune, Maharashtra, India
Summary: Maintained legacy internal tools and enterprise reporting portals.
• Built internal reporting scripts and automated database backups in shell.
• Supported legacy enterprise portals and documented operational runbooks.
EDUCATION
Bachelor of Engineering in Computer Engineering, Pune, CGPA: 8.18/10 2021 - 2024
PROJECTS
Reporting Tool (2025) - SQL, CSV
Summary: Internal spreadsheet exporter for monthly team reports.
• Exported monthly CSV metrics into formatted dashboards.
"""
        job_info = fetch_job_information(_make_sample_ai_job())
        norm = normalize_pdf_resume_text(stuffed_raw)
        scored = score_resume_against_jd(norm, "stuffed.pdf", 1, job_info)
        self.assertLess(scored.keyword_match_score, DIRECT_REUSE_THRESHOLD)
        self.assertLessEqual(scored.keyword_match_score, LLM_SHORTLIST_THRESHOLD)

    def test_adjacent_mandatory_tech_caps_into_shortlist_instead_of_auto_95(self):
        # Pinecone is ADJACENT to Qdrant/FAISS (not exact) -> capped <= 94.0 so LLM checks
        job = _make_sample_ai_job(
            req_skills=[
                "Python",
                "FastAPI",
                "LangGraph",
                "RAG",
                "Pinecone",
                "Model Context Protocol (MCP)",
                "PostgreSQL",
                "RESTful API design",
            ]
        )
        job_info = fetch_job_information(job)
        ai_norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)
        scored = score_resume_against_jd(ai_norm, "ai.pdf", 1, job_info)
        self.assertGreater(scored.keyword_match_score, LLM_SHORTLIST_THRESHOLD)
        self.assertLess(scored.keyword_match_score, DIRECT_REUSE_THRESHOLD)

    def test_evaluates_all_resumes_and_picks_95_plus_without_llm(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p1 = os.path.join(tmpdir, "a_borderline.pdf")
            p2 = os.path.join(tmpdir, "b_exact_ai.pdf")
            p3 = os.path.join(tmpdir, "c_java.pdf")
            for p in (p1, p2, p3):
                with open(p, "wb") as f:
                    f.write(b"%PDF-1.4")

            # Borderline AI resume missing LangSmith and using slightly weaker skills-only wording
            borderline_ai = SAMPLE_AI_RAW_PDF_TEXT.replace("LangSmith", "Metrics").replace("Qdrant", "Pinecone")
            mapping = {
                os.path.abspath(p1): (1, normalize_pdf_resume_text(borderline_ai)),
                os.path.abspath(p2): (1, normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)),
                os.path.abspath(p3): (1, normalize_pdf_resume_text(SAMPLE_JAVA_RAW_PDF_TEXT)),
            }

            job_info = fetch_job_information(_make_sample_ai_job())
            with patch(
                "resume_creation.old_resume_checker.load_pdf_resume_text",
                side_effect=lambda p: mapping[os.path.abspath(p)],
            ), patch("resume_creation.old_resume_checker.evaluate_resume_match") as mock_llm:
                result = find_matching_existing_resume(job_info=job_info, profile_name="AI", resumes_dir=tmpdir)

            self.assertTrue(result.found)
            self.assertEqual(result.selection_mode, "DIRECT_HIGH_MATCH")
            self.assertEqual(os.path.abspath(result.selected_resume_path), os.path.abspath(p2))
            self.assertEqual(result.candidates_evaluated, 3)
            mock_llm.assert_not_called()

    def test_shortlist_90_to_95_calls_llm_and_falls_back_to_next_shortlisted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p1 = os.path.join(tmpdir, "a_cand1.pdf")
            p2 = os.path.join(tmpdir, "b_cand2.pdf")
            for p in (p1, p2):
                with open(p, "wb") as f:
                    f.write(b"%PDF-1.4")

            # Both candidates score in (90, 95) due to Pinecone (adjacent) instead of Qdrant
            job = _make_sample_ai_job(
                req_skills=[
                    "Python",
                    "FastAPI",
                    "LangGraph",
                    "RAG",
                    "Pinecone",
                    "Model Context Protocol (MCP)",
                    "PostgreSQL",
                    "RESTful API design",
                ]
            )
            job_info = fetch_job_information(job)
            norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)

            eval_reject = ResumeMatchEvaluation(
                matching_score=82.0,
                shortlisting_chances="MEDIUM",
                matched_role="AI Engineer",
                critical_blockers=["Missing Pinecone production depth"],
            )
            eval_accept = ResumeMatchEvaluation(
                matching_score=93.5,
                shortlisting_chances="HIGH",
                matched_role="AI Engineer",
                critical_blockers=[],
                llm_missing_mandatory=[],
                summary="Strong fit.",
            )

            with patch(
                "resume_creation.old_resume_checker.load_pdf_resume_text",
                return_value=(1, norm),
            ), patch(
                "resume_creation.old_resume_checker.evaluate_resume_match",
                side_effect=[eval_reject, eval_accept],
            ) as mock_llm:
                result = find_matching_existing_resume(job_info=job_info, profile_name="AI", resumes_dir=tmpdir)

            self.assertTrue(result.found)
            self.assertEqual(result.selection_mode, "LLM_CONFIRMED")
            self.assertEqual(os.path.abspath(result.selected_resume_path), os.path.abspath(p2))
            self.assertEqual(result.llm_checked_count, 2)
            self.assertEqual(mock_llm.call_count, 2)

    def test_llm_suitable_match_rejects_fallback_and_blockers(self):
        self.assertFalse(
            is_llm_suitable_match(
                ResumeMatchEvaluation(
                    matching_score=92.0,
                    shortlisting_chances="HIGH",
                    applied_caps=["deterministic_fallback"],
                )
            )[0]
        )
        self.assertFalse(
            is_llm_suitable_match(
                ResumeMatchEvaluation(
                    matching_score=91.0,
                    shortlisting_chances="HIGH",
                    llm_missing_mandatory=["Kafka"],
                )
            )[0]
        )
        self.assertTrue(
            is_llm_suitable_match(
                ResumeMatchEvaluation(
                    matching_score=91.5,
                    shortlisting_chances="HIGH",
                )
            )[0]
        )

    def test_all_tokens_exhausted_propagates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p1 = os.path.join(tmpdir, "cand1.pdf")
            with open(p1, "wb") as f:
                f.write(b"%PDF-1.4")

            job = _make_sample_ai_job(
                req_skills=["Python", "FastAPI", "LangGraph", "RAG", "Pinecone", "PostgreSQL", "REST APIs"]
            )
            job_info = fetch_job_information(job)
            norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)

            with patch(
                "resume_creation.old_resume_checker.load_pdf_resume_text",
                return_value=(1, norm),
            ), patch(
                "resume_creation.old_resume_checker.evaluate_resume_match",
                side_effect=AllTokensExhaustedException("exhausted"),
            ):
                with self.assertRaises(AllTokensExhaustedException):
                    find_matching_existing_resume(job_info=job_info, profile_name="AI", resumes_dir=tmpdir)


class TestPipelineIntegration(unittest.TestCase):
    def test_step1_meets_threshold_skips_old_resume_check_and_optimization(self):
        job = _make_sample_ai_job()
        job_info = fetch_job_information(job)
        high_eval = ResumeMatchEvaluation(
            matching_score=99.0,
            shortlisting_chances="VERY_HIGH",
            matched_role="AI Engineer",
        )
        fake_pdf = PdfBuildResult(success=True, pdf_bytes=b"%PDF-1.4 fake", page_count=1, latex_source="TEX")

        with tempfile.TemporaryDirectory() as tmpdir, patch(
            "resume_creation.pipeline.select_and_match_resume",
            return_value=("TEX", "PLAIN", job_info, high_eval),
        ), patch(
            "resume_creation.reevaluation.compile_latex_to_pdf",
            return_value=fake_pdf,
        ), patch(
            "resume_creation.pipeline.find_matching_existing_resume",
        ) as mock_old_check, patch(
            "resume_creation.reevaluation.optimize_resume_latex",
        ) as mock_opt:
            res = run_resume_creation_pipeline(job=job, profile_name="AI", output_dir=tmpdir)

            self.assertTrue(res.success)
            self.assertFalse(res.reused_existing)
            self.assertEqual(res.optimization_attempts, 0)
            self.assertTrue(os.path.isfile(res.resume_path))
            mock_old_check.assert_not_called()
            mock_opt.assert_not_called()

    def test_step2_reuses_old_resume_without_duplicate_generation(self):
        job = _make_sample_ai_job()
        job_info = fetch_job_information(job)
        low_eval = ResumeMatchEvaluation(
            matching_score=84.0,
            shortlisting_chances="HIGH",
            matched_role="AI Engineer",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            existing_pdf = os.path.join(tmpdir, "resume_prev_ai.pdf")
            with open(existing_pdf, "wb") as f:
                f.write(b"%PDF-1.4 prev")

            norm = normalize_pdf_resume_text(SAMPLE_AI_RAW_PDF_TEXT)
            with patch(
                "resume_creation.pipeline.select_and_match_resume",
                return_value=("TEX", "PLAIN", job_info, low_eval),
            ), patch(
                "resume_creation.old_resume_checker.load_pdf_resume_text",
                return_value=(1, norm),
            ), patch(
                "resume_creation.pipeline.optimize_and_reevaluate",
            ) as mock_opt_reeval, patch(
                "resume_creation.pipeline.save_generated_resume",
            ) as mock_save:
                res = run_resume_creation_pipeline(job=job, profile_name="AI", output_dir=tmpdir)

            self.assertTrue(res.success)
            self.assertTrue(res.reused_existing)
            self.assertEqual(res.reuse_mode, "DIRECT_HIGH_MATCH")
            self.assertEqual(os.path.abspath(res.resume_path), os.path.abspath(existing_pdf))
            self.assertEqual(res.optimization_attempts, 0)
            mock_opt_reeval.assert_not_called()
            mock_save.assert_not_called()

    def test_step3_creates_new_resume_when_no_old_resume_matches(self):
        job = _make_sample_ai_job()
        job_info = fetch_job_information(job)
        low_eval = ResumeMatchEvaluation(
            matching_score=80.0,
            shortlisting_chances="MEDIUM",
            matched_role="AI Engineer",
        )
        base_pdf = PdfBuildResult(success=True, pdf_bytes=b"%PDF-1.4 base", page_count=1, latex_source="BASE_TEX")
        opt_pdf = PdfBuildResult(success=True, pdf_bytes=b"%PDF-1.4 opt", page_count=1, latex_source="OPT_TEX")
        opt_eval = ResumeMatchEvaluation(
            matching_score=98.6,
            shortlisting_chances="VERY_HIGH",
            matched_role="AI Engineer",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            existing_pdf = os.path.join(tmpdir, "resume_java_only.pdf")
            with open(existing_pdf, "wb") as f:
                f.write(b"%PDF-1.4 java")

            java_norm = normalize_pdf_resume_text(SAMPLE_JAVA_RAW_PDF_TEXT)
            with patch(
                "resume_creation.pipeline.select_and_match_resume",
                return_value=("BASE_TEX", "BASE_PLAIN", job_info, low_eval),
            ) as mock_select, patch(
                "resume_creation.old_resume_checker.load_pdf_resume_text",
                return_value=(1, java_norm),
            ), patch(
                "resume_creation.reevaluation.compile_latex_to_pdf",
                side_effect=[base_pdf, opt_pdf],
            ), patch(
                "resume_creation.reevaluation.optimize_resume_latex",
                return_value="OPT_TEX",
            ), patch(
                "resume_creation.reevaluation.evaluate_resume_match",
                return_value=opt_eval,
            ):
                res = run_resume_creation_pipeline(job=job, profile_name="AI", output_dir=tmpdir)

            self.assertTrue(res.success)
            self.assertFalse(res.reused_existing)
            self.assertEqual(res.optimization_attempts, 1)
            self.assertEqual(res.matching_score, 98.6)
            self.assertTrue(os.path.isfile(res.resume_path))
            self.assertNotEqual(os.path.abspath(res.resume_path), os.path.abspath(existing_pdf))
            # Step 1 select_and_match_resume is called only ONCE (no duplicate evaluation!)
            mock_select.assert_called_once()

    def test_real_resumes_directory_smoke_match_and_reject(self):
        real_resumes_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "resumes"))
        if not os.path.isdir(real_resumes_dir):
            self.skipTest("ai/resumes directory not present.")

        ai_job = _make_sample_ai_job(
            req_skills=["Python", "FastAPI", "LangGraph", "LangChain", "RAG", "Qdrant", "PostgreSQL", "LLM Evaluation"],
            min_exp=0,
        )
        ai_info = fetch_job_information(ai_job)
        with patch("resume_creation.old_resume_checker.evaluate_resume_match") as mock_llm:
            ai_res = find_matching_existing_resume(job_info=ai_info, profile_name="AI", resumes_dir=real_resumes_dir)
        self.assertGreater(ai_res.candidates_evaluated, 10)
        self.assertTrue(ai_res.found)
        self.assertEqual(ai_res.selection_mode, "DIRECT_HIGH_MATCH")
        self.assertGreaterEqual(ai_res.keyword_match_score, DIRECT_REUSE_THRESHOLD)
        self.assertTrue(os.path.isfile(ai_res.selected_resume_path))
        mock_llm.assert_not_called()

        off_stack_job = {
            "id": "job-off-1",
            "company": "AdvCo",
            "role": "Python Django Engineer",
            "apply_link": "https://boards.greenhouse.io/advco/jobs/999",
            "description": {
                "role": "Python Django Engineer",
                "domain": "Backend Development",
                "experience": "2 - 4 years",
                "required_min_exp_years": 2,
                "required_core_skills": ["Python", "Django", "Celery", "Terraform", "PostgreSQL", "Redis"],
                "responsibilities": ["Build Django REST APIs, Celery task queues, and Terraform IaC modules."],
            },
        }
        off_info = fetch_job_information(off_stack_job)
        with patch("resume_creation.old_resume_checker.evaluate_resume_match") as mock_llm2:
            off_res = find_matching_existing_resume(job_info=off_info, profile_name="MERN", resumes_dir=real_resumes_dir)
        self.assertEqual(off_res.candidates_evaluated, ai_res.candidates_evaluated)
        self.assertFalse(off_res.found)
        self.assertLessEqual(off_res.best_rejected_score, LLM_SHORTLIST_THRESHOLD)
        mock_llm2.assert_not_called()


class TestResumeRulesAndTemplateSlots(unittest.TestCase):
    def test_all_three_base_resumes_pass_latex_rules(self):
        from resume_creation.optimizer import _get_allowed_catalog_urls
        from resume_creation.rules_validator import validate_latex_against_rules

        profile_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "profile"))
        allowed_urls = _get_allowed_catalog_urls()
        for fn in (
            "Resume_DhirajKarangale_AI.txt",
            "Resume_DhirajKarangale_JAVA.txt",
            "Resume_DhirajKarangale_MERN.txt",
        ):
            fp = os.path.join(profile_dir, fn)
            with open(fp, "r", encoding="utf-8") as f:
                raw = f.read()
            ok, viols = validate_latex_against_rules(
                raw, reference_latex=raw, allowed_urls=allowed_urls
            )
            self.assertTrue(ok, f"{fn} failed rules check: {viols}")

    def test_slot_coercion_updates_role_skills_infy_achievements_and_project_count(self):
        from resume_creation.optimizer import _coerce_slots_strictly, _get_allowed_catalog_urls
        from resume_creation.rules_validator import validate_latex_against_rules
        from resume_creation.template import (
            parse_resume_template,
            render_template_latex,
            template_to_prompt_payload,
        )

        profile_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "profile"))
        with open(os.path.join(profile_dir, "Resume_DhirajKarangale_AI.txt"), "r", encoding="utf-8") as f:
            base_latex = f.read()

        tpl = parse_resume_template("AI", base_latex)
        payload = template_to_prompt_payload(tpl)
        allowed_urls = _get_allowed_catalog_urls()

        # Customize headline, skill label & values, Infosys role + summary, achievements, and add a 3rd project
        skills_mod = [{"label": s["label"], "value": s["value"]} for s in payload["skills"]]
        skills_mod[0]["label"] = "Core Languages:"
        exp_mod = dict(payload["experience"][0])
        exp_mod["role"] = "Specialist Programmer (Agentic AI Engineer)"
        exp_mod["summary"] = "Summary: Built production agentic AI systems, NL2SQL engines, IDP pipelines, and FastAPI microservices."
        exp_mod["bullets"] = [b["text"] for b in exp_mod["bullets"]]
        ach_mod = [a["text"] for a in payload["achievements"]]
        ach_mod[0] = "Certified **Claude Certified Architect & Developer (Professional)** by Anthropic for production LLM systems."
        projs_3 = [
            {
                "title": p["title"],
                "tech_stack": p["tech_stack"],
                "summary": p["summary"],
                "bullets": [b["text"] for b in p["bullets"][:4]],
            }
            for p in payload["projects"]
        ]
        projs_3.append(
            {
                "title": "SatyaMark",
                "tech_stack": "Python, LangGraph, Claude Agent SDK, RAG, Redis Streams, WebSockets",
                "summary": "Summary: Multi-modal verification engine auditing text claims and images via live search and forensics.",
                "bullets": [
                    "Built **LangGraph** and **Claude Agent SDK** pipelines running **Map-Reduce** fact checks over live search.",
                    "Engineered **Redis Streams** workers with exponential backoff, **DLQ**, and WebSockets streaming.",
                    "Published **satyamark-react** npm SDK (**4K+ downloads**) with **90%+ faithfulness** verification scoring.",
                ],
            }
        )
        raw_slots = {
            "headline": "Agentic AI Engineer | Multi-Agent Systems | Pune, India",
            "skills": skills_mod,
            "experience": [exp_mod],
            "achievements": ach_mod,
            "projects": projs_3,
        }
        rendered_3 = render_template_latex(tpl, _coerce_slots_strictly(tpl, raw_slots))
        ok3, viols3 = validate_latex_against_rules(
            rendered_3, reference_latex=base_latex, allowed_urls=allowed_urls
        )
        self.assertTrue(ok3, f"3-project rendered resume failed rules check: {viols3}")
        self.assertIn(r"\textbf{Core Languages:}", rendered_3)
        self.assertIn(r"\subsection{Specialist Programmer (Agentic AI Engineer)", rendered_3)
        self.assertIn("https://www.npmjs.com/package/satyamark-react", rendered_3)
        self.assertIn("https://leetcode.com/u/DhirajKarangale/", rendered_3)

        # Also verify removing back from a 3-project template down to 2 projects passes cleanly
        tpl_3 = parse_resume_template("AI", rendered_3)
        raw_slots_2 = dict(raw_slots, projects=projs_3[:2])
        rendered_2 = render_template_latex(tpl_3, _coerce_slots_strictly(tpl_3, raw_slots_2))
        ok2, viols2 = validate_latex_against_rules(
            rendered_2, reference_latex=base_latex, allowed_urls=allowed_urls
        )
        self.assertTrue(ok2, f"2-project reduced resume failed rules check: {viols2}")


if __name__ == "__main__":
    unittest.main()
