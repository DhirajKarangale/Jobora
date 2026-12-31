from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from llm.models import LLMResponse
from question_answering.answerer import generate_answer
from question_answering.jd_processor import (
    clean_jd_text,
    extract_jd_deterministic,
    process_jd,
)
from question_answering.profile_context import (
    MAX_PROFILE_CHARS,
    build_qa_profile_context,
    classify_question_type,
)


JAVA_JD = """
<p>Apply now</p>
<p>Role: Java Backend Engineer</p>
<p>Company: Acme Corp</p>
<p>We are looking for a Java Backend Engineer with 2-4 years of experience.</p>
<ul>
  <li>Strong proficiency in Java, Spring Boot, Spring Security, and Spring Data JPA.</li>
  <li>Experience building REST APIs and microservices with PostgreSQL and Hibernate.</li>
  <li>Familiarity with RBAC, JUnit, Mockito, and Apache Kafka.</li>
</ul>
<p>Equal Opportunity Employer. We hire without regard to race, gender, or protected veteran status.</p>
<p>Cookie Policy</p>
<p>200+ applicants</p>
"""

AI_JD = """
Role: Agentic AI Engineer
Company: Neural Labs
We need an AI engineer experienced in Python, FastAPI, LangGraph, LangChain, Hybrid RAG,
Vector Databases (Qdrant/FAISS), MCP, and LLM evaluation (LangSmith, LLM-as-a-Judge).
Build multi-agent workflows and conversational AI copilots with Redis Streams.
"""

MERN_JD = """
Role: Full-Stack MERN Developer
Company: WebScale Inc
Looking for a full-stack developer skilled in React, TypeScript, Node.js, Express.js,
PostgreSQL, Redux Toolkit, Tailwind CSS, and WebSockets for real-time collaboration apps.
"""


def _section(ctx: str, heading: str) -> str:
    marker = f"## {heading}"
    idx = ctx.find(marker)
    if idx == -1:
        return ""
    rest = ctx[idx:]
    next_idx = rest.find("\n## ", len(marker))
    return rest if next_idx == -1 else rest[:next_idx]


class TestQuestionAnswering(unittest.TestCase):
    def test_clean_jd_text_strips_html_and_boilerplate(self):
        cleaned = clean_jd_text(JAVA_JD)
        self.assertIn("Java Backend Engineer", cleaned)
        self.assertIn("Spring Boot", cleaned)
        self.assertNotIn("<p>", cleaned)
        self.assertNotIn("Apply now", cleaned)
        self.assertNotIn("Equal Opportunity Employer", cleaned)
        self.assertNotIn("Cookie Policy", cleaned)
        self.assertNotIn("200+ applicants", cleaned)

    def test_extract_jd_deterministic_distinguishes_java_from_javascript(self):
        cleaned = clean_jd_text(JAVA_JD)
        info = extract_jd_deterministic(cleaned)
        self.assertEqual(info["role"], "Java Backend Engineer")
        self.assertEqual(info["company"], "Acme Corp")
        self.assertEqual(info["domain"], "Java Backend")
        self.assertIn("Java", info["requiredSkills"])
        self.assertIn("Spring Boot", info["requiredSkills"])
        self.assertIn("Kafka", info["requiredSkills"])
        self.assertNotIn("JavaScript", info["requiredSkills"])

    def test_java_jd_selects_java_project_first_and_never_truncates_projects(self):
        cleaned = clean_jd_text(JAVA_JD)
        processed = extract_jd_deterministic(cleaned)
        ctx = build_qa_profile_context(
            "Tell me about a relevant project you built.",
            jd_text=cleaned,
            processed_jd=processed,
        )
        self.assertLessEqual(len(ctx), MAX_PROFILE_CHARS)
        projects_sec = _section(ctx, "Projects (ranked by relevance)")
        self.assertTrue(projects_sec, "Projects section must never be truncated off!")
        first_project_line = next(
            ln for ln in projects_sec.splitlines() if ln.startswith("### ")
        )
        self.assertIn("Consent Management", first_project_line)
        self.assertIn("java", first_project_line.lower())
        self.assertIn("spring boot", first_project_line.lower())

    def test_java_jd_selects_java_experience_first(self):
        cleaned = clean_jd_text(JAVA_JD)
        processed = extract_jd_deterministic(cleaned)
        ctx = build_qa_profile_context(
            "Tell me about your relevant work experience.",
            jd_text=cleaned,
            processed_jd=processed,
        )
        exp_sec = _section(ctx, "Experience (ranked by relevance)")
        self.assertTrue(exp_sec)
        infosys_subs = [ln for ln in exp_sec.splitlines() if ln.startswith("#### ")]
        # Note: Infosys subsystems use ### inside Experience; find the first after Infosys intro.
        after_infosys = exp_sec[exp_sec.find("Infosys"):]
        sub_headers = [
            ln for ln in after_infosys.splitlines()
            if ln.startswith("### ") and "Infosys" not in ln and "Saral" not in ln
        ]
        self.assertTrue(sub_headers or infosys_subs)
        first_sub = sub_headers[0] if sub_headers else infosys_subs[0]
        self.assertIn("Additional Enterprise Contributions", first_sub)
        self.assertIn("Java (17/21)", exp_sec)
        self.assertIn("HikariCP", exp_sec)

    def test_java_jd_skills_alignment_flags_missing_skills(self):
        cleaned = clean_jd_text(JAVA_JD)
        processed = extract_jd_deterministic(cleaned)
        ctx = build_qa_profile_context(
            "What are your technical skills?",
            jd_text=cleaned,
            processed_jd=processed,
        )
        align_sec = _section(ctx, "JD Skill Alignment")
        self.assertIn("Verified in profile", align_sec)
        self.assertIn("Java", align_sec)
        self.assertIn("Spring Boot", align_sec)
        self.assertIn("NOT found in profile", align_sec)
        self.assertIn("Kafka", align_sec)

    def test_ai_jd_selects_ai_projects_and_experience(self):
        cleaned = clean_jd_text(AI_JD)
        processed = extract_jd_deterministic(cleaned)
        self.assertEqual(processed["domain"], "AI / GenAI")
        ctx = build_qa_profile_context(
            "Describe your most relevant project.",
            jd_text=cleaned,
            processed_jd=processed,
        )
        projects_sec = _section(ctx, "Projects (ranked by relevance)")
        first_proj = next(ln for ln in projects_sec.splitlines() if ln.startswith("### "))
        self.assertTrue(
            "Customer 360" in first_proj or "MIRA" in first_proj or "SatyaMark" in first_proj,
            f"Expected an AI project first for AI JD, got: {first_proj}",
        )

    def test_mern_jd_selects_mern_project_before_java(self):
        cleaned = clean_jd_text(MERN_JD)
        processed = extract_jd_deterministic(cleaned)
        ctx = build_qa_profile_context(
            "Tell me about a project you worked on.",
            jd_text=cleaned,
            processed_jd=processed,
        )
        projects_sec = _section(ctx, "Projects (ranked by relevance)")
        first_proj = next(ln for ln in projects_sec.splitlines() if ln.startswith("### "))
        self.assertTrue(
            any(name in first_proj for name in ("FUSE", "Jobora", "PuzzleChallenge")),
            f"Expected a MERN/React+Node project first for MERN JD, got: {first_proj}",
        )

    def test_explicit_question_overrides_jd_project_focus(self):
        cleaned = clean_jd_text(JAVA_JD)
        processed = extract_jd_deterministic(cleaned)
        ctx = build_qa_profile_context(
            "Tell me about your MIRA voice AI project.",
            jd_text=cleaned,
            processed_jd=processed,
        )
        projects_sec = _section(ctx, "Projects (ranked by relevance)")
        first_proj = next(ln for ln in projects_sec.splitlines() if ln.startswith("### "))
        self.assertIn("MIRA", first_proj)

    def test_no_jd_mode_omits_jd_annotations(self):
        ctx = build_qa_profile_context("What are your technical skills?")
        self.assertNotIn("JD Skill Alignment", ctx)
        self.assertNotIn("[Matches JD:", ctx)
        self.assertIn("## Projects", ctx)

    def test_classify_question_type(self):
        self.assertEqual(classify_question_type("Tell me about a project you built"), "projects")
        self.assertEqual(classify_question_type("What are your core skills?"), "skills")
        self.assertEqual(classify_question_type("Describe your experience at Infosys"), "experience")
        self.assertEqual(classify_question_type("What is your expected CTC?"), "factual")
        self.assertEqual(classify_question_type("Why are you a good fit for this role?"), "fit")
        self.assertEqual(classify_question_type("totel experiance"), "factual")
        self.assertEqual(
            classify_question_type("Which AI coding tools have you used, such as Cursor, Claude Code, GitHub Copilot, or Windsurf?"),
            "skills",
        )
        self.assertEqual(
            classify_question_type("What is your experience with vibe coding, and how do you validate AI-generated code?"),
            "skills",
        )
        self.assertEqual(
            classify_question_type("Please select the Artificial Intelligence and Machine Learning libraries that you have worked on"),
            "skills",
        )

    def test_ai_tools_libraries_familiar_only_and_experience_hierarchy(self):
        tools_ctx = build_qa_profile_context(
            "Which AI coding tools have you used, such as Cursor, Claude Code, GitHub Copilot, or Windsurf?"
        )
        self.assertIn("Claude Code", tools_ctx)
        self.assertIn("GitHub Copilot", tools_ctx)
        self.assertNotIn("Windsurf", tools_ctx)

        libs_ctx = build_qa_profile_context(
            "Please select the Artificial Intelligence and Machine Learning libraries that you have worked on"
        )
        for lib in ("LangChain", "LangGraph", "PyTorch", "Hugging Face", "Faster-Whisper", "FAISS", "Qdrant"):
            self.assertIn(lib, libs_ctx, f"Missing AI/ML library in context: {lib}")

        tech_ctx = build_qa_profile_context("Please specify the AI techniques that you have worked on")
        fam_sec = _section(tech_ctx, "Familiar-Only Skills (conceptual / listed only — do NOT claim production project experience with these)")
        self.assertIn("Fine-Tuning", fam_sec)
        self.assertIn("Model Distillation", fam_sec)
        self.assertIn("Quantization", fam_sec)

        proj_ctx = build_qa_profile_context("one project")
        exp_sec = _section(proj_ctx, "Experience (ranked by relevance)")
        self.assertIn("#### ", exp_sec)
        self.assertIn("## Verified Experience Summary", proj_ctx)

    def test_process_jd_with_llm_response_and_manual_override(self):
        fake_resp = LLMResponse(
            text='{"company":"Extracted Co","role":"Java Engineer","domain":"Java Backend","experience":"2-4 years","required_skills":["Java","Spring Boot","Kafka"],"preferred_skills":["Docker"],"responsibilities":["Build REST APIs"],"summary":"Backend Java role."}',
            provider="mock",
            model="mock-model",
            key_index=1,
            latency_ms=12.0,
        )
        with patch("question_answering.jd_processor.complete_llm", return_value=fake_resp):
            result = process_jd(JAVA_JD, company="Override Corp")
        self.assertEqual(result["company"], "Override Corp")
        self.assertEqual(result["role"], "Java Engineer")
        self.assertEqual(result["processedJd"]["domain"], "Java Backend")
        self.assertIn("Spring Boot", result["processedJd"]["requiredSkills"])
        self.assertNotIn("Cookie Policy", result["cleanedJd"])

    def test_process_jd_falls_back_deterministically_on_llm_error(self):
        with patch("question_answering.jd_processor.complete_llm", side_effect=RuntimeError("offline")):
            result = process_jd(JAVA_JD)
        self.assertIn("Java", result["processedJd"]["requiredSkills"])
        self.assertIn("Spring Boot", result["processedJd"]["requiredSkills"])
        self.assertNotIn("Apply now", result["cleanedJd"])

    def test_generate_answer_includes_processed_jd_and_falls_back_when_no_jd(self):
        captured = {}

        def _fake_llm(req):
            captured["prompt"] = req.prompt
            captured["tier"] = req.tier
            return LLMResponse(
                text="I built Consent Management with Java, Spring Boot, and PostgreSQL.",
                provider="mock",
                model="mock-model",
                key_index=1,
                latency_ms=10.0,
            )

        with patch("question_answering.answerer.complete_llm", side_effect=_fake_llm):
            out = generate_answer(
                "Tell me about a relevant project.",
                jd_text=clean_jd_text(JAVA_JD),
                processed_jd=extract_jd_deterministic(clean_jd_text(JAVA_JD)),
            )
        self.assertIn("Consent Management", out["answer"])
        self.assertEqual(captured["tier"], "quality")
        self.assertIn("Required Skills:", captured["prompt"])
        self.assertIn("Consent Management", captured["prompt"])

        with patch("question_answering.answerer.complete_llm", side_effect=_fake_llm):
            generate_answer("What is your expected CTC?")
        self.assertIn("None provided. Answer using only the candidate profile above.", captured["prompt"])

    def test_generate_answer_enforces_character_limit(self):
        long_answer = (
            "I built Customer 360, an enterprise multi-agent AI copilot. "
            "I used LangGraph, FAISS, and Snowflake Arctic Embed for hybrid RAG and "
            "Snowflake Snowpark Container Services for deployment, adding semantic caching to cut inference costs by 35%."
        )
        short_answer = (
            "I built Customer 360 using LangGraph, FAISS, and Snowflake Arctic Embed for hybrid RAG on Snowpark, "
            "cutting inference costs by 35% with semantic caching."
        )
        calls = []

        def _fake_llm(req):
            calls.append(req.metadata.get("module"))
            text = long_answer if len(calls) == 1 else short_answer
            return LLMResponse(
                text=text,
                provider="mock",
                model="mock-model",
                key_index=1,
                latency_ms=10.0,
            )

        with patch("question_answering.answerer.complete_llm", side_effect=_fake_llm):
            out = generate_answer(
                "Describe one AI solution you built.\nAnswer size should be 200 characters or less."
            )
        self.assertEqual(calls, ["question_answering", "question_answering_shorten"])
        self.assertLessEqual(len(out["answer"]), 200)
        self.assertIn("Customer 360", out["answer"])

    def test_generate_answer_trims_when_llm_still_exceeds_limit(self):
        still_too_long = "A" * 120 + " " + "B" * 120
        with patch(
            "question_answering.answerer.complete_llm",
            return_value=LLMResponse(
                text=still_too_long,
                provider="mock",
                model="mock-model",
                key_index=1,
                latency_ms=5.0,
            ),
        ):
            out = generate_answer("Summarize your work.\nAnswer size should be 200 characters or less.")
        self.assertLessEqual(len(out["answer"]), 200)


if __name__ == "__main__":
    unittest.main()
