import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

AI_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if AI_SRC_DIR not in sys.path:
    sys.path.insert(0, AI_SRC_DIR)

from graphs.experience import _extract_exp_years_range
from resume_creation.matching import (
    _classify_skill_expression,
    _is_concrete_tech_requirement,
    compute_deterministic_keyword_overlap,
    compute_deterministic_match_report,
    estimate_resume_experience_years,
    evaluate_resume_match,
    fetch_job_information,
)
from resume_creation.old_resume_checker import (
    DIRECT_REUSE_THRESHOLD,
    extract_jd_keywords,
    find_matching_existing_resume,
    normalize_pdf_resume_text,
    scan_generated_resumes,
    score_resume_against_jd,
)
from resume_creation.optimizer import _coerce_slots_strictly, detect_unverified_claims
from resume_creation.template import parse_resume_template


SAMPLE_RESUME_MD = """Headline: AI Backend Engineer | Python, FastAPI & LangGraph
## SKILLS
Core: Python (AsyncIO), FastAPI, LangGraph, Qdrant, Node.js, Jenkins, HTML, React, Docker, PyTorch, Redis
## WORK EXPERIENCE
### Specialist Programmer | Infosys (Aug 2024 - Present)
- Architected RESTful APIs and microservices using Python, FastAPI, LangGraph, Qdrant, PostgreSQL, and distributed systems with Redis Streams.
### Software Intern | Saral (Jan 2024 - Jun 2024)
- Built Node.js and React services backed by MongoDB and Redis.
## PROJECTS
### Consent Management (2025) - Java, Spring Boot, PostgreSQL, React
- Built modular RBAC and consent governance auditing flows aligned with compliance requirements.
## EDUCATION
Bachelor of Engineering in Computer Engineering, Pune, CGPA: 8.18/10 2021 - 2024
"""


class TestMatchingParsersAndSemantics(unittest.TestCase):
    def test_parenthetical_compound_version_and_paired_slash_clauses(self):
        low = SAMPLE_RESUME_MD.lower()
        cases = {
            "Cloud (AWS or GCP)": "MISSING",  # neither AWS nor GCP in SAMPLE_RESUME_MD
            "Experience with LLM orchestration (LangGraph / CrewAI)": "EXACT_EXP",
            "Vector Databases (Pinecone, Weaviate, Qdrant)": "EXACT_EXP",
            "RESTful APIs and microservices": "EXACT_EXP",
            "Knowledge of distributed systems & Kafka": "PARTIAL",
            "Strong problem solving and React": "EXACT_EXP",
            "CI/CD": "ADJACENT",
            "HTML/CSS": "PARTIAL",
            "AI/ML": "EXACT_EXP",  # PyTorch + GenAI/LangGraph both in resume when passed full context
            "Python 3.10+": "EXACT_EXP",
            "Node 18+": "EXACT_EXP",
            "PyTorch": "EXACT_EXP",
            "Redis": "EXACT_EXP",
        }
        for expr, expected in cases.items():
            status, adj = _classify_skill_expression(
                expr, low, low, low, SAMPLE_RESUME_MD, SAMPLE_RESUME_MD, SAMPLE_RESUME_MD
            )
            self.assertEqual(status, expected, f"Unexpected status for {expr!r}: got {status} (adj={adj})")
            if expr == "Vector Databases (Pinecone, Weaviate, Qdrant)":
                self.assertEqual(adj, [], "Exact-matched item 'qdrant' must not appear in adjacent hints.")

        # Section separation check: PyTorch listed only in SKILLS (not WORK EXPERIENCE/PROJECTS) -> EXACT_SKILLS
        overlap = compute_deterministic_keyword_overlap(
            SAMPLE_RESUME_MD,
            fetch_job_information(
                {"role": "ML Eng", "company": "Test"},
                structured_data={"required_core_skills": ["PyTorch", "Redis"]},
            ),
        )
        self.assertIn("Redis", overlap["required_matched_in_experience"])
        self.assertIn("PyTorch", overlap["required_matched_skills_only"])

        # AWS present inside parens -> EXACT
        with_aws = SAMPLE_RESUME_MD.replace("Docker, PyTorch", "Docker, AWS, PyTorch")
        st_aws, _ = _classify_skill_expression(
            "Cloud (AWS or GCP)", with_aws.lower(), with_aws.lower(), with_aws.lower(), with_aws, with_aws, with_aws
        )
        self.assertIn(st_aws, ("EXACT_SKILLS", "EXACT_EXP"))

        # Concrete tech classification retains hybrid skill phrases and ignores pure soft fluff
        self.assertTrue(_is_concrete_tech_requirement("Strong problem solving and React"))
        self.assertFalse(_is_concrete_tech_requirement("Strong communication and teamwork skills"))

    def test_java_lower_version_not_exact_and_experience_range_parsing(self):
        java8_resume = "## WORK EXPERIENCE\n### Java Dev (Jan 2023 - Dec 2025)\n- Maintained Java 8 and Spring Boot services.\n"
        st, _ = _classify_skill_expression(
            "Java 17+", java8_resume.lower(), java8_resume.lower(), "", java8_resume, java8_resume, ""
        )
        self.assertEqual(st, "PARTIAL")

        req_min, req_max, _ = _extract_exp_years_range(
            {"experience": "Not provided"},
            raw_text="We are hiring a backend engineer with 3-5 years in distributed systems development.",
        )
        self.assertEqual(req_min, 3.0)
        self.assertEqual(req_max, 5.0)

        exp = estimate_resume_experience_years(SAMPLE_RESUME_MD, reference_date=datetime.date(2026, 12, 1))
        # Jan 2024 - Jun 2024 is strictly 6 inclusive calendar months (0.50 yrs)
        self.assertAlmostEqual(exp["internship_years"], 0.5, places=2)
        self.assertGreater(exp["full_time_years"], 2.3)


class TestOldResumeCheckerFixes(unittest.TestCase):
    def test_extract_jd_keywords_multiline_headings_and_atomic_cicd(self):
        jd_text = (
            "Required: Python, FastAPI, Kubernetes, Terraform, Redis, PyTorch, and CI/CD.\n"
            "Preferred:\n"
            "- Docker, AWS\n"
            "Must hold a Master's degree in Computer Science.\n"
        )
        ji = fetch_job_information({"role": "AI Platform Engineer", "company": "TestCorp", "description": jd_text})
        kw = extract_jd_keywords(ji)
        mand_low = {s.lower() for s in kw.mandatory_keywords}
        pref_low = {s.lower() for s in kw.preferred_keywords}
        for req in ("python", "fastapi", "kubernetes", "terraform", "redis", "pytorch", "ci/cd"):
            self.assertIn(req, mand_low)
        self.assertIn("docker", pref_low)
        self.assertIn("aws", pref_low)
        self.assertIn("master", kw.education_requirements)

    def test_specialized_domain_cannot_auto_reuse_without_domain_proof(self):
        fintech_job = fetch_job_information(
            {
                "role": "Senior FinTech Payments AI Engineer",
                "company": "StripePay",
                "description": "Build FinTech lending, payment gateway, KYC, AML, and underwriting workflows.",
            },
            structured_data={
                "role": "Senior FinTech Payments AI Engineer",
                "domain": "FinTech",
                "required_core_skills": ["Python", "FastAPI", "LangGraph", "PostgreSQL"],
            },
        )
        scored = score_resume_against_jd(SAMPLE_RESUME_MD, "ai_sample.pdf", 1, fintech_job)
        self.assertLess(scored.keyword_match_score, DIRECT_REUSE_THRESHOLD)
        self.assertLess(scored.domain_score, 55.0)

    def test_scan_skips_dict_leak_corrupted_pdfs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_pdf = os.path.join(tmpdir, "bad_resume.pdf")
            with open(bad_pdf, "wb") as f:
                f.write(b"%PDF-1.4")

            bad_text = (
                normalize_pdf_resume_text(SAMPLE_RESUME_MD)
                + "\n- {'text': 'Leaked dict bullet in WORK EXPERIENCE section for padding text length.' * 5}\n"
                + ("Extra valid looking resume filler line for length requirement.\n" * 10)
            )
            with patch(
                "resume_creation.old_resume_checker.load_pdf_resume_text",
                return_value=(1, bad_text),
            ):
                records = scan_generated_resumes(tmpdir)
                res = find_matching_existing_resume(
                    job_info=fetch_job_information({"role": "AI Engineer", "company": "Test"}),
                    profile_name="AI",
                    resumes_dir=tmpdir,
                )
            self.assertEqual(records, [])
            self.assertFalse(res.found)


class TestDecoupledScoreAndDiagnostics(unittest.TestCase):
    def test_decoupled_score_vs_selection_probability_and_5_outputs(self):
        job = {
            "role": "Staff FinTech AI Engineer",
            "company": "BankAI",
            "domain": "FinTech",
            "required_core_skills": ["Python", "FastAPI", "Kafka", "Kubernetes"],
            "description": (
                "Requires 6+ years of production FinTech payment gateway experience, "
                "Python, FastAPI, Kafka, Kubernetes, and Master's degree in CS."
            ),
        }
        mocked_llm = {
            "matched_role": "AI Backend Engineer",
            "mandatory_requirements": [
                {"req": "Python", "status": "EXACT", "evidence": "Infosys FastAPI APIs"},
                {"req": "FastAPI", "status": "EXACT", "evidence": "Production APIs"},
                {"req": "Kafka", "status": "MISSING", "evidence": "NONE"},
                {"req": "Kubernetes", "status": "MISSING", "evidence": "NONE"},
            ],
            "preferred_requirements": [],
            "preferred_applicable": False,
            "dimension_scores": {
                "mandatory_skills": 55,
                "experience_years": 90,  # should be capped deterministically below 45
                "responsibilities_alignment": 70,
                "projects_practical_depth": 75,
                "domain_knowledge": 85,  # should be capped by FinTech domain gap
                "preferred_qualifications": 50,
                "required_qualifications": 95,  # should be capped by Master's degree gap
            },
            "matched_keywords": ["Python", "FastAPI"],
            "partial_matches": ["Kafka (adjacent: Redis Streams)"],
            "missing_keywords": ["Kafka", "Kubernetes"],
            "missing_mandatory": ["Kafka", "Kubernetes"],
            "critical_blockers": ["Requires 6+ years vs ~2.5y evidenced"],
            "rejection_reasons": ["YOE below 6+ bar", "Missing FinTech compliance experience"],
            "strengths": ["Strong Python & FastAPI backend delivery"],
            "gaps": ["Missing Kafka & Kubernetes experience"],
            "improvement_suggestions": ["Gain Kafka & Kubernetes production experience"],
            "shortlisting_chances": "HIGH",  # should be downgraded cleanly
            "overall_recruiter_score": 68,
            "selection_probability": 32,
            "summary": "Matches Python/FastAPI but blocked by 6+ YOE, FinTech domain, Kafka, Kubernetes, and Master's.",
        }
        with patch("resume_creation.matching._invoke_json_with_retry", return_value=mocked_llm):
            ev = evaluate_resume_match(
                "AI",
                SAMPLE_RESUME_MD,
                fetch_job_information(
                    job,
                    structured_data={
                        "role": job["role"],
                        "domain": job["domain"],
                        "required_core_skills": job["required_core_skills"],
                    },
                ),
                reference_date=datetime.date(2026, 12, 1),
            )

        # 1. Accurate JD Match Score vs 2. Lower Selection Probability
        self.assertLess(ev.matching_score, 62.0)
        self.assertLess(ev.selection_probability, ev.matching_score - 10.0)
        self.assertEqual(ev.shortlisting_chances, "LOW")

        # 3. Detailed Gap Analysis
        self.assertIn("missing_mandatory_skills", ev.gap_analysis)
        self.assertEqual(ev.gap_analysis["domain_gaps"], ["fintech_payments"])
        self.assertTrue(ev.gap_analysis["qualification_gap"])
        self.assertFalse(ev.gap_analysis["experience_gap"]["meets_experience"])

        # 4. Rejection Reasons & 5. Resume Improvement
        self.assertTrue(len(ev.rejection_reasons) >= 2)
        self.assertTrue(len(ev.resume_improvements) >= 1)

    def test_deterministic_report_for_ineligible_jobs(self):
        ev = compute_deterministic_match_report(
            "MERN",
            {
                "role": "Senior iOS Engineer",
                "company": "MobileCo",
                "description": "Requires 5+ years of Swift and SwiftUI iOS development.",
            },
            structured_data={
                "role": "Senior iOS Engineer",
                "required_core_skills": ["Swift", "Xcode", "CoreData"],
            },
            extra_rejection_reasons=["Unsupported primary iOS mobile stack and 5+ YOE requirement"],
            is_eligible=False,
        )
        self.assertLessEqual(ev.selection_probability, 22.0)
        self.assertEqual(ev.shortlisting_chances, "LOW")
        self.assertTrue(any("[Eligibility Gate]" in r for r in ev.rejection_reasons))
        self.assertTrue(ev.resume_improvements)


class TestOptimizerSanitizationAndWorkflow(unittest.TestCase):
    def test_optimizer_rejects_dict_leaks_and_flags_unverified_claims(self):
        from resume_creation.matching import load_resume_latex

        ai_tex = load_resume_latex("AI")
        tpl = parse_resume_template("AI", ai_tex)
        orig_first_bullet = tpl.experiences[0].bullets[0]

        malformed_slots = {
            "headline": "{'text': 'Injected Bad Headline'}",
            "experience": [
                {
                    "role": "Specialist Programmer (AI Engineer)",
                    "summary": {"text": "Built distributed RAG systems and low-latency LLM orchestration APIs across enterprise workflows."},
                    "bullets": [
                        "{'text': 'Should be sanitized or reverted'}",
                        {"text": "Developed Python microservices and FastAPI endpoints serving production RAG pipelines under low latency."},
                    ],
                }
            ],
            "achievements": [
                "{'text': 'Malicious dict leak in achievements'}",
            ] * len(tpl.achievement_items),
        }
        coerced = _coerce_slots_strictly(tpl, malformed_slots)
        self.assertNotIn("'text'", coerced.headline)
        # Bullet 0 had malformed/short dict text -> reverted cleanly to verified bullet
        self.assertEqual(coerced.experiences[0][0].rstrip("."), orig_first_bullet.rstrip("."))
        # Bullet 1 had valid dict-wrapped text -> cleanly unwrapped without `'text':`
        self.assertNotIn("'text'", coerced.experiences[0][1])
        self.assertIn("FastAPI", coerced.experiences[0][1])
        for ach in (coerced.achievements or []):
            self.assertNotIn("'text'", ach)

        claims = detect_unverified_claims(
            "Built enterprise mobile apps using Ruby on Rails and Flutter in production."
        )
        self.assertIn("ruby on rails", claims)
        self.assertIn("flutter", claims)
        self.assertNotIn("python", claims)

    def test_workflow_populates_diagnostics_for_ineligible_jobs(self):
        import workflow

        sample_job = {
            "id": "job-rej-1",
            "company": "FinBank",
            "role": "Senior Staff Java Architect",
            "description": "Requires 8+ years in FinTech Java banking ledgers.",
            "apply_link": "https://finbank.example.com/jobs/1",
        }
        mock_graph_res = {
            "eligible": "NO",
            "match_tier": "NO",
            "role_category": "Java",
            "fit_resume": "NONE",
            "reasoning": "Requires 8+ years experience vs 2.4y evidenced.",
            "structured_data": {
                "role": "Senior Staff Java Architect",
                "domain": "FinTech",
                "required_core_skills": ["Java", "Spring Boot", "Kafka"],
                "experience": "8+ years",
            },
            "cleaned_description": "Requires 8+ years in FinTech Java banking ledgers.",
        }

        captured_update = {}

        def _fake_update(_conn, _jid, fields):
            captured_update.update(fields)
            return {"id": _jid, **fields}

        class _DummyConn:
            def close(self):
                pass

        with patch("workflow.init_db", return_value=_DummyConn()), patch(
            "workflow.ensure_resume_path_column"
        ), patch("workflow.get_job", return_value=sample_job), patch(
            "workflow.process_job_description", return_value=mock_graph_res
        ), patch("workflow.update_job", side_effect=_fake_update):
            updated, is_elig, fit = workflow.manage_job_workflow("job-rej-1")

        self.assertFalse(is_elig)
        self.assertEqual(fit, "NONE")
        self.assertIsNotNone(captured_update.get("resume_match_score"))
        self.assertIsNotNone(captured_update.get("selection_probability"))
        self.assertEqual(captured_update.get("shortlisting_chances"), "LOW")
        parsed_desc = json.loads(captured_update["description"])
        self.assertIn("gap_analysis", parsed_desc)
        self.assertIn("rejection_reasons", parsed_desc)
        self.assertIn("resume_improvements", parsed_desc)
        self.assertLess(parsed_desc["selection_probability"], parsed_desc["resume_match_score"])

    def test_97_target_factual_guard_incomplete_jd_and_consistency(self):
        from resume_creation.matching import _clamp_score, _evaluate_education_fit, load_resume_latex
        from resume_creation.models import TARGET_MATCH_SCORE, ResumeMatchEvaluation, PdfBuildResult
        from resume_creation.pipeline import run_resume_creation_pipeline

        # 1. Target score calibrated to 97.0 and permits strategic JD additions without blocking target
        self.assertEqual(TARGET_MATCH_SCORE, 97.0)
        clean_97 = ResumeMatchEvaluation(matching_score=97.0, shortlisting_chances="VERY_HIGH")
        self.assertTrue(clean_97.meets_target())
        jd_tailored_99 = ResumeMatchEvaluation(
            matching_score=99.0, shortlisting_chances="VERY_HIGH", unverified_claims=["terraform"]
        )
        self.assertTrue(jd_tailored_99.meets_target())
        self.assertGreater(jd_tailored_99.rank_key(), clean_97.rank_key())

        # 2. _clamp_score guards NaN / Inf safely
        import math
        self.assertEqual(_clamp_score(float("nan"), 42.0), 42.0)
        self.assertEqual(_clamp_score(float("inf"), 42.0), 42.0)

        # 3. Spaced slash compound "AI / ML" & BS/MS vs PhD education rules
        low = SAMPLE_RESUME_MD.lower()
        st_spaced, _ = _classify_skill_expression(
            "AI / ML", low, low, low, SAMPLE_RESUME_MD, SAMPLE_RESUME_MD, SAMPLE_RESUME_MD
        )
        self.assertIn(st_spaced, ("EXACT_EXP", "EXACT_SKILLS"))
        bs_or_ms = _evaluate_education_fit(
            SAMPLE_RESUME_MD, fetch_job_information({"role": "SWE", "description": "BS or MS in Computer Science required."})
        )
        self.assertTrue(bs_or_ms["meets_education"])
        phd_req = _evaluate_education_fit(
            SAMPLE_RESUME_MD, fetch_job_information({"role": "Research Scientist", "description": "- Ph.D. in Machine Learning"})
        )
        self.assertFalse(phd_req["meets_education"])

        # 4. Incomplete/empty JD cannot inflate matching score or auto-reuse existing PDFs
        empty_ji = fetch_job_information({"role": "Software Engineer", "company": "MysteryCo", "description": "Hiring Engineer."})
        empty_rep = compute_deterministic_match_report("AI", {"role": "Software Engineer", "company": "MysteryCo", "description": "Hiring Engineer."})
        self.assertLessEqual(empty_rep.matching_score, 50.0)
        self.assertLessEqual(empty_rep.selection_probability, 28.0)
        self.assertEqual(empty_rep.shortlisting_chances, "LOW")
        self.assertIn("incomplete_jd", empty_rep.applied_caps)
        scored_empty = score_resume_against_jd(SAMPLE_RESUME_MD, "ai.pdf", 1, empty_ji)
        self.assertLessEqual(scored_empty.keyword_match_score, 65.0)
        self.assertIn("incomplete_jd", scored_empty.applied_caps)

        # 5. Zero mandatory skill overlap caps match <= 35%
        ios_rep = compute_deterministic_match_report(
            "AI",
            {"role": "iOS Engineer", "company": "AppCo", "description": "Build iOS apps using Swift, UIKit, CoreData, Xcode."},
            structured_data={"role": "iOS Engineer", "required_core_skills": ["Swift", "UIKit", "CoreData", "Xcode"]},
        )
        self.assertLessEqual(ios_rep.matching_score, 35.0)
        self.assertIn("zero_mandatory_overlap", ios_rep.applied_caps)

        # 6. Default optimization preserves strategic JD-added skills across slots; opt-in enforce_factual=True reverts them
        ai_tex = load_resume_latex("AI")
        tpl = parse_resume_template("AI", ai_tex)
        orig_bullet0 = tpl.experiences[0].bullets[0]
        tailored_slots = {
            "headline": "Principal Platform AI & Terraform Architect | Pune, India",
            "skills": [
                {"label": "Cloud & AI", "value": "Python (Asyncio), SQL, TypeScript, FastAPI, LangGraph, Qdrant, PostgreSQL, Terraform, Kafka, Prometheus"}
            ],
            "experience": [
                {
                    "role": "Specialist Programmer (Platform AI Engineer)",
                    "summary": "Summary: Built production LLM systems, Agentic workflows, and distributed Terraform/Kafka orchestration at enterprise scale.",
                    "bullets": [
                        "Engineered distributed Terraform and Kafka microservices powering fault-tolerant AI automation with 99.9% SLA uptime.",
                    ],
                }
            ],
        }
        coerced_default = _coerce_slots_strictly(tpl, tailored_slots)
        self.assertIn("Terraform", coerced_default.headline)
        self.assertIn("Terraform", coerced_default.skills[0][1])
        self.assertIn("Kafka", coerced_default.skills[0][1])
        self.assertIn("Terraform", coerced_default.experiences[0][0])

        coerced_strict = _coerce_slots_strictly(tpl, tailored_slots, enforce_factual=True)
        self.assertNotIn("Terraform", coerced_strict.headline)
        self.assertNotIn("Terraform", coerced_strict.skills[0][1])
        self.assertNotIn("Kafka", coerced_strict.skills[0][1])
        self.assertIn("FastAPI", coerced_strict.skills[0][1])
        self.assertEqual(coerced_strict.experiences[0][0].rstrip("."), orig_bullet0.rstrip("."))

        # 7. Consistency: Pipeline uses final candidate's gaps (<97% ceiling note + honest gap_analysis)
        base_ev = ResumeMatchEvaluation(
            matching_score=74.0,
            shortlisting_chances="MEDIUM",
            matched_role="AI Engineer",
            gap_analysis={"missing_mandatory_skills": ["Docker", "Kubernetes"], "summary_items": ["Missing Docker, Kubernetes"]},
        )
        final_ev = ResumeMatchEvaluation(
            matching_score=91.5,
            selection_probability=78.0,
            shortlisting_chances="HIGH",
            matched_role="AI Engineer",
            missing_mandatory=["Terraform"],
            gap_analysis={"missing_mandatory_skills": ["Terraform"], "summary_items": ["[Mandatory Skills] Missing required skills: Terraform"]},
            resume_improvements=["Genuine gap — do not fabricate: build verifiable proof for Terraform."],
        )
        ok_pdf = PdfBuildResult(success=True, pdf_bytes=b"%PDF-1.4 ok", page_count=1, latex_source="TEX")
        with tempfile.TemporaryDirectory() as tmpdir, patch(
            "resume_creation.pipeline.select_and_match_resume",
            return_value=("BASE_TEX", "BASE_PLAIN", empty_ji, base_ev),
        ), patch(
            "resume_creation.pipeline.find_matching_existing_resume",
            return_value=type("R", (), {"found": False, "selected_resume_path": None, "evaluation": None})(),
        ), patch(
            "resume_creation.pipeline.optimize_and_reevaluate",
            return_value=(
                type(
                    "C",
                    (),
                    {
                        "attempt": 3,
                        "profile_name": "AI",
                        "latex_source": "TEX",
                        "plain_text": "Python FastAPI LangGraph",
                        "evaluation": final_ev,
                        "pdf_result": ok_pdf,
                        "is_valid_one_page_pdf": True,
                    },
                )(),
                3,
            ),
        ):
            res = run_resume_creation_pipeline(
                job={"id": "j-honest-91", "company": "CloudAI", "role": "AI Engineer", "apply_link": "https://cloudai.example.com/jobs/1"},
                profile_name="AI",
                output_dir=tmpdir,
            )
        self.assertTrue(res.success)
        self.assertEqual(res.matching_score, 91.5)
        self.assertEqual(res.baseline_match_score, 74.0)
        self.assertEqual(res.gap_analysis["missing_mandatory_skills"], ["Terraform"])
        self.assertIn("< 97% target", res.summary)


if __name__ == "__main__":
    unittest.main()
