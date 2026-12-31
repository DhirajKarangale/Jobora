from __future__ import annotations

import os
import sys
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.core.messages import MatchEvaluationRequest
from agents.resume_matching.agent import ResumeMatchingAgent
from agents.resume_optimization.optimizer import _build_factual_profile_truth
from agents.resume_optimization.prompts import get_resume_slot_optimization_prompt
from agents.resume_optimization.template import parse_resume_template, template_to_prompt_payload
from agents.resume_selection.selector import select_resume_deterministically
from resume.grounding_verifier import verify_tailored_resume_grounding
from shared.resume_analysis import (
    build_jd_evidence_map,
    check_term_against_profile_corpus,
    compute_deterministic_keyword_overlap,
    extract_resume_text_for_matching,
    load_resume_latex,
)
from shared.resume_models import ResumeMatchEvaluation


class _FakeLLM:
    def __init__(self, response_text: str) -> None:
        self._text = response_text
        self.calls = 0

    def generate_text(self, prompt: str, **kwargs) -> str:
        self.calls += 1
        return self._text


class TestSkillMatchingAndPipeline(unittest.TestCase):
    def test_false_skill_gaps_eliminated_against_profile_corpus(self):
        """Every skill that was wrongly flagged missing in production DB must be recognized."""
        should_exist = [
            "OOPs",
            "Object-Oriented Design Principles",
            "DBMS",
            "ORM frameworks",
            "REST implementation",
            "Rest Api's",
            "RESTful Requests",
            "API Connectors",
            "JSON Parsing",
            "Multi-thread application development",
            "Server-side JavaScript",
            "Modern UI frameworks",
            "Front-End Development",
            "Basic JavaScript",
            "Redux.js",
            "Server-side logic",
            "Full-stack application development",
            "AI orchestration frameworks",
            "Agentic design patterns",
            "AI Memory Architectures",
            "Embedding models",
            "Embedding Architectures",
            "Conversational APIs",
            "AI agents evaluation",
            "LLM-based systems",
            "AI/ML platform components",
            "AWS Cloud Services",
            "GCP Cloud Services",
            "Python programming",
            "Python 3.11+",
            "Java 17+",
            "Java 21",
            "Experience building scalable REST APIs",
            "Proficiency in Python and FastAPI",
            "Familiarity with vector databases (Pinecone, Qdrant, FAISS)",
            "Exception Handling",
            "Data validation",
        ]
        failures = []
        for skill in should_exist:
            status, adj, credit = check_term_against_profile_corpus(skill)
            if status not in ("EXACT_EXP", "EXACT_SKILLS") or credit < 0.6:
                failures.append((skill, status, adj, credit))
        self.assertEqual(failures, [], f"Skills falsely flagged missing/partial: {failures}")

    def test_genuine_gaps_never_falsely_claimed(self):
        """Skills genuinely absent from Dhiraj's profile must NEVER be marked EXACT."""
        should_be_missing_or_adj = [
            "SAP",
            "Salesforce",
            "ServiceNow",
            "ASP.NET Blazor",
            "Siemens SIMATIC",
            "TIA Portal",
            "n8n",
            "Microsoft Copilot Studio",
            "Power Automate",
            "Terraform",
            "Angular",
            "VueJS",
            "PrimeNG",
            "Entra ID (Azure AD)",
        ]
        false_positives = []
        for skill in should_be_missing_or_adj:
            status, adj, credit = check_term_against_profile_corpus(skill)
            if status in ("EXACT_EXP", "EXACT_SKILLS"):
                false_positives.append((skill, status, credit))
        self.assertEqual(false_positives, [], f"Genuine gaps falsely marked EXACT: {false_positives}")

    def test_profile_backed_missing_detected_on_wrong_track_draft(self):
        """When a MERN draft is evaluated against a Python/FastAPI JD, Python & FastAPI
        must appear in required_profile_backed_missing instead of being indistinguishable from real gaps."""
        mern_text = extract_resume_text_for_matching(load_resume_latex("MERN"))
        job_info = {
            "role": "Full-Stack AI Engineer",
            "company": "Acme",
            "required_core_skills": ["Python", "FastAPI", "React", "TypeScript", "Terraform"],
            "preferred_skills": ["LangGraph"],
            "secondary_skills": [],
            "responsibilities": ["Build full-stack AI features with Python, FastAPI, and React."],
        }
        tel = compute_deterministic_keyword_overlap(mern_text, job_info)
        self.assertIn("Python", tel["required_profile_backed_missing"])
        self.assertIn("FastAPI", tel["required_profile_backed_missing"])
        self.assertIn("LangGraph", tel["preferred_profile_backed_missing"])
        self.assertNotIn("Terraform", tel["required_profile_backed_missing"])
        self.assertIn("Terraform", tel["required_missing"])

    def test_matching_agent_does_not_let_regex_veto_evidence_verified_llm(self):
        """When the LLM verifies mandatory requirements with resume citations,
        a broad phrase missing from regex must NOT trigger concrete_tech_dim_cap."""
        ai_latex = load_resume_latex("AI")
        ai_text = extract_resume_text_for_matching(ai_latex)
        job_info = {
            "role": "Agentic AI Engineer",
            "company": "Nova AI",
            "domain": "Agentic AI Engineering",
            "experience": "2+ years",
            "required_min_exp_years": 2,
            "required_core_skills": [
                "Python",
                "LangGraph",
                "Agentic design patterns",
                "AI Memory Architectures",
                "Embedding models",
                "Novel phrasing for tool execution loops",
                "Production LLM evaluation workflows",
                "RAG",
            ],
            "preferred_skills": ["Docker"],
            "secondary_skills": [],
            "responsibilities": ["Architect multi-agent LLM systems with memory, RAG, and evals."],
        }
        llm_json = """{
            "matched_role": "Agentic AI Engineer",
            "mandatory_requirements": [
                {"req": "Python", "status": "EXACT", "evidence": "Skills & Transcript-to-PDD FastAPI"},
                {"req": "LangGraph", "status": "EXACT", "evidence": "DB Wiki & Customer 360 LangGraph"},
                {"req": "Agentic design patterns", "status": "EXACT", "evidence": "ReAct, Map-Reduce, HITL checkpointing"},
                {"req": "AI Memory Architectures", "status": "EXACT", "evidence": "Customer 360 multi-tier agent memory"},
                {"req": "Embedding models", "status": "EXACT", "evidence": "MIRA Qwen & Arctic Embed"},
                {"req": "Novel phrasing for tool execution loops", "status": "EXACT", "evidence": "Customer 360 MCP & ReAct tools"},
                {"req": "Production LLM evaluation workflows", "status": "EXACT", "evidence": "UDE LLM-as-a-Judge & LangSmith 92%+"},
                {"req": "RAG", "status": "EXACT", "evidence": "MIRA Hybrid & Multimodal RAG"}
            ],
            "preferred_requirements": [{"req": "Docker", "status": "EXACT"}],
            "preferred_applicable": true,
            "dimension_scores": {
                "mandatory_skills": 98,
                "experience_years": 95,
                "responsibilities_alignment": 97,
                "projects_practical_depth": 96,
                "domain_knowledge": 95,
                "preferred_qualifications": 100,
                "required_qualifications": 100
            },
            "matched_keywords": ["Python", "LangGraph", "RAG", "MCP", "Agent Memory"],
            "missing_keywords": [],
            "missing_mandatory": [],
            "critical_blockers": [],
            "shortlisting_chances": "VERY_HIGH",
            "overall_recruiter_score": 97,
            "selection_probability": 84,
            "summary": "Strong evidence-backed match across all requirements."
        }"""
        agent = ResumeMatchingAgent(llm_provider=_FakeLLM(llm_json))
        res = agent.run(
            MatchEvaluationRequest(
                profile_name="AI",
                job_info=job_info,
                resume_text=ai_text,
                latex_source=ai_latex,
            )
        )
        self.assertGreaterEqual(res.matching_score, 93.0)
        self.assertEqual(res.missing_mandatory, [])
        self.assertFalse(any(c.startswith("concrete_tech_dim_cap") for c in res.applied_caps))

    def test_matching_agent_rescues_false_llm_missing_when_evidenced(self):
        """If the LLM falsely flags OOPs or DBMS as missing when both resume AND profile prove them,
        reconciliation rescues them out of missing_mandatory."""
        java_latex = load_resume_latex("Java")
        java_text = extract_resume_text_for_matching(java_latex)
        job_info = {
            "role": "Java Backend Developer",
            "company": "FinCore",
            "domain": "Java Backend Engineering",
            "experience": "2+ years",
            "required_min_exp_years": 2,
            "required_core_skills": ["Java", "Spring Boot", "OOPs", "DBMS"],
            "preferred_skills": [],
            "secondary_skills": [],
            "responsibilities": ["Build Java Spring Boot REST APIs backed by PostgreSQL."],
        }
        llm_json = """{
            "matched_role": "Java Backend Developer",
            "mandatory_requirements": [
                {"req": "Java", "status": "EXACT", "evidence": "Infosys Java 17/21"},
                {"req": "Spring Boot", "status": "EXACT", "evidence": "Infosys Spring Boot"},
                {"req": "OOPs", "status": "MISSING", "evidence": "NONE"},
                {"req": "DBMS", "status": "MISSING", "evidence": "NONE"}
            ],
            "preferred_applicable": false,
            "dimension_scores": {
                "mandatory_skills": 55,
                "experience_years": 95,
                "responsibilities_alignment": 90,
                "projects_practical_depth": 90,
                "domain_knowledge": 90,
                "preferred_qualifications": 0,
                "required_qualifications": 100
            },
            "missing_mandatory": ["OOPs", "DBMS"],
            "shortlisting_chances": "MEDIUM",
            "overall_recruiter_score": 72,
            "selection_probability": 50,
            "summary": "Missing OOPs and DBMS."
        }"""
        agent = ResumeMatchingAgent(llm_provider=_FakeLLM(llm_json))
        res = agent.run(
            MatchEvaluationRequest(
                profile_name="Java",
                job_info=job_info,
                resume_text=java_text,
                latex_source=java_latex,
            )
        )
        self.assertEqual(res.missing_mandatory, [])
        # Java/Spring Boot/DBMS are EXACT_EXP (1.0) and OOPs is EXACT_SKILLS (0.80) -> avg 95%, floor 87%
        self.assertGreaterEqual(res.dimension_scores["mandatory_skills"], 87.0)

    def test_optimizer_receives_full_profile_and_evidence_map(self):
        """Optimizer prompt must expose full Infosys work systems, Saral Group, and ground-truth JD evidence map."""
        truth = _build_factual_profile_truth()
        self.assertGreater(len(truth), 7000)
        for marker in ("DB Wiki", "Universal Document Extraction", "Transcript-to-PDD", "Saral Group", "Consent", "HikariCP"):
            if marker != "Consent":
                self.assertIn(marker, truth, f"Missing '{marker}' from optimizer factual profile truth!")

        job_info = {
            "role": "Full-Stack AI Engineer",
            "company": "Helios AI",
            "required_core_skills": ["Python", "FastAPI", "React", "LangGraph", "Spring Boot", "Terraform"],
            "preferred_skills": ["Qdrant"],
            "secondary_skills": [],
            "responsibilities": ["Build full-stack AI copilots."],
        }
        ev_map = build_jd_evidence_map(job_info)
        self.assertIn("Python", ev_map["evidenced_skills"])
        self.assertIn("Spring Boot", ev_map["evidenced_skills"])
        self.assertIn("Terraform", ev_map["genuine_gaps_do_not_fabricate"])
        self.assertTrue(len(ev_map["top_matching_projects"]) >= 2)

        ai_latex = load_resume_latex("AI")
        tpl = parse_resume_template("AI", ai_latex)
        eval_obj = ResumeMatchEvaluation(
            matching_score=78.0,
            shortlisting_chances="HIGH",
            gap_analysis={"skills_to_surface_from_profile": ["Spring Boot", "React"]},
        )
        prompt = get_resume_slot_optimization_prompt(
            profile_name="AI",
            template_payload=template_to_prompt_payload(tpl),
            job_info=job_info,
            evaluation=eval_obj,
            candidate_profile_truth=truth,
            evidence_map=ev_map,
        )
        self.assertIn("JD-TO-PROFILE EVIDENCE MAP", prompt)
        self.assertIn("SURFACE_FROM_PROFILE_MUST_ADD", prompt)
        self.assertIn("Terraform", prompt)

    def test_grounding_verifier_catches_missing_degree_and_tampered_cgpa(self):
        ai_latex = load_resume_latex("AI")
        ai_text = extract_resume_text_for_matching(ai_latex)
        good = verify_tailored_resume_grounding(latex_source=ai_latex, baseline_latex=ai_latex, plain_text=ai_text)
        self.assertTrue(good.grounded)
        self.assertEqual(good.hard_issues, [])

        bad_text = ai_text.replace("8.18", "9.60")
        bad = verify_tailored_resume_grounding(latex_source=ai_latex, baseline_latex=ai_latex, plain_text=bad_text)
        self.assertFalse(bad.grounded)
        self.assertTrue(any("CGPA" in i for i in bad.hard_issues))

    def test_python_fastapi_role_routes_to_ai_template_not_mern(self):
        primary, _ = select_resume_deterministically(
            {
                "role": "Backend Software Engineer",
                "required_core_skills": ["Python", "FastAPI", "PostgreSQL", "Docker"],
                "preferred_skills": [],
                "responsibilities": ["Build FastAPI microservices in Python."],
            },
            job_role="Backend Software Engineer",
        )
        self.assertEqual(primary, "AI")


if __name__ == "__main__":
    unittest.main()
