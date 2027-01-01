from __future__ import annotations

import datetime
import os
import sys
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.core.messages import MatchEvaluationRequest
from agents.resume_matching.agent import ResumeMatchingAgent
from agents.resume_optimization.old_resume_checker import (
    OldResumeScore,
    _build_direct_reuse_evaluation,
    score_resume_against_jd,
)
from agents.selection_probability.agent import SelectionProbabilityAgent
from agents.selection_probability.calculator import compute_selection_probability_breakdown
from shared.resume_analysis import (
    _compute_semantic_similarity,
    _evaluate_domain_fit,
    _evaluate_education_fit,
    _evaluate_experience_fit,
    _is_candidate_resume_text,
    compute_deterministic_keyword_overlap,
    compute_resume_completeness,
    extract_resume_text_for_matching,
    load_resume_latex,
)
from shared.scoring_config import (
    EVIDENCE_CREDIT,
    INCOMPLETE_JD_MATCH_CAP,
    INCOMPLETE_JD_PROBABILITY_CAP,
    MISSING_DEGREE_MATCH_CAP,
    MISSING_PHD_MATCH_CAP,
    NO_EXPERIENCE_OR_PROJECTS_MATCH_CAP,
    NO_EXPERIENCE_OR_PROJECTS_PROBABILITY_CAP,
    PROBABILITY_CALIBRATION_STATUS,
    PROBABILITY_MODEL_VERSION,
    SCORING_VERSION,
    STUB_RESUME_MATCH_CAP,
    STUB_RESUME_PROBABILITY_CAP,
    THIN_RESUME_MATCH_CAP,
    ZERO_OVERLAP_MATCH_CAP,
    ZERO_OVERLAP_PROBABILITY_CAP,
)


class _FakeLLM:
    def __init__(self, response_text: str) -> None:
        self._text = response_text

    def generate_text(self, prompt: str, **kwargs) -> str:
        return self._text


REF_DATE = datetime.date(2026, 12, 31)

AI_JD = {
    "role": "Agentic AI Engineer",
    "company": "Helios AI",
    "domain": "Generative AI / Agentic AI",
    "experience": "2+ years",
    "required_min_exp_years": 2,
    "education": "Bachelor's degree in Computer Science or related field",
    "location": "Bangalore, India",
    "required_core_skills": ["Python", "FastAPI", "LangGraph", "RAG", "PostgreSQL"],
    "preferred_skills": ["Docker", "AWS"],
    "secondary_skills": [],
    "responsibilities": [
        "Design and build multi-agent LLM orchestration workflows with LangGraph.",
        "Develop scalable FastAPI services with PostgreSQL and retrieval-augmented generation.",
    ],
}

JAVA_JD = {
    "role": "Java Backend Software Engineer",
    "company": "FinLedger",
    "domain": "Java Backend Engineering",
    "experience": "2+ years",
    "required_min_exp_years": 2,
    "education": "Bachelor's degree in Computer Science",
    "location": "Pune, India",
    "required_core_skills": ["Java", "Spring Boot", "REST APIs", "PostgreSQL", "Hibernate"],
    "preferred_skills": ["Docker", "Redis"],
    "secondary_skills": [],
    "responsibilities": [
        "Build scalable Spring Boot microservices and REST APIs in Java.",
        "Optimize PostgreSQL queries and ORM mappings using Hibernate / JPA.",
    ],
}

IOS_JD = {
    "role": "Senior iOS Engineer",
    "company": "MobileCorp",
    "domain": "Mobile Engineering",
    "experience": "5+ years",
    "required_min_exp_years": 5,
    "education": "Bachelor's degree in Computer Science",
    "location": "Bangalore, India",
    "required_core_skills": ["Swift", "UIKit", "SwiftUI", "Objective-C", "CoreData"],
    "preferred_skills": ["Combine", "Xcode Cloud"],
    "secondary_skills": [],
    "responsibilities": [
        "Build and maintain native iOS applications using Swift and UIKit.",
        "Optimize CoreData persistence and SwiftUI animations.",
    ],
}

NURSE_JD = {
    "role": "Registered Nurse",
    "company": "City Hospital",
    "domain": "Healthcare Clinical Care",
    "experience": "3+ years",
    "required_min_exp_years": 3,
    "education": "Bachelor's degree in Nursing",
    "location": "Mumbai, India",
    "required_core_skills": [],
    "preferred_skills": [],
    "secondary_skills": [],
    "responsibilities": [
        "Administer medications, monitor patient vital signs, and update clinical charts.",
        "Coordinate bedside care with physicians and triage emergency admissions.",
    ],
}

VAGUE_FLUFF_JD = {
    "role": "Software Engineer",
    "company": "Stealth Startup",
    "domain": "Not provided",
    "experience": "Not provided",
    "education": "Not provided",
    "location": "Not provided",
    "required_core_skills": [],
    "preferred_skills": [],
    "secondary_skills": [],
    "responsibilities": [],
    "description_text": (
        "We are looking for a passionate rockstar team player to join our fast-paced environment "
        "and help us build amazing, scalable solutions for customers across the globe with great attitude."
    ),
}

EMPTY_STUB_RESUME = "John Doe\nPython React"

KEYWORD_STUFFED_RESUME = (
    "Headline: Agentic AI Engineer\n"
    "## SKILLS\n"
    "- Languages: Python, SQL\n"
    "- AI: LangGraph, RAG, LLMs, FastAPI, PostgreSQL, Docker, AWS\n"
)

THIN_RESUME = (
    "Headline: AI Engineer\n"
    "## EXPERIENCE\n"
    "- Built a small Python FastAPI script using LangGraph and PostgreSQL for an internal team.\n"
    "## SKILLS\n"
    "- Python, FastAPI, LangGraph, RAG, PostgreSQL, Docker, AWS\n"
)

BAKER_RESUME = (
    "Headline: Head Artisan Baker\n"
    "## EXPERIENCE\n"
    "### Head Baker | Flour & Crumb Bakery | Jan 2020 - Dec 2026\n"
    "- Managed daily sourdough fermentation schedules and wood-fired oven production for 400+ loaves.\n"
    "- Trained 6 apprentice bakers on pastry lamination, hydration ratios, and food safety audits.\n"
    "## EDUCATION\n"
    "Diploma in Culinary Arts, 2019\n"
    "## SKILLS\n"
    "- Sourdough, Pastry Lamination, Inventory Planning, Food Safety\n"
)


def _eval_det(resume_text: str, job_info: dict, profile: str = "AI", is_eligible: bool = True):
    match_agent = ResumeMatchingAgent()
    prob_agent = SelectionProbabilityAgent()
    m = match_agent.run(
        MatchEvaluationRequest(
            profile_name=profile,
            job_info=job_info,
            resume_text=resume_text,
            deterministic_only=True,
            is_eligible=is_eligible,
            reference_date=REF_DATE,
        )
    )
    p = prob_agent.run(m)
    return m, p


class TestScoringAuditValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ai_text = extract_resume_text_for_matching(load_resume_latex("AI"))
        cls.java_text = extract_resume_text_for_matching(load_resume_latex("Java"))
        cls.mern_text = extract_resume_text_for_matching(load_resume_latex("MERN"))

    def test_ranking_orders_strong_above_weak_unrelated_and_incomplete(self):
        m_ai, p_ai = _eval_det(self.ai_text, AI_JD, "AI")
        m_mern, p_mern = _eval_det(self.mern_text, AI_JD, "MERN")
        m_kw, p_kw = _eval_det(KEYWORD_STUFFED_RESUME, AI_JD, "AI")
        m_thin, p_thin = _eval_det(THIN_RESUME, AI_JD, "AI")
        m_stub, p_stub = _eval_det(EMPTY_STUB_RESUME, AI_JD, "AI")
        m_baker, p_baker = _eval_det(BAKER_RESUME, AI_JD, "AI")
        m_ios, p_ios = _eval_det(self.ai_text, IOS_JD, "AI")
        m_nurse, p_nurse = _eval_det(self.ai_text, NURSE_JD, "AI")

        self.assertGreater(m_ai.matching_score, 75.0)
        self.assertGreater(m_ai.matching_score, m_mern.matching_score)
        self.assertGreater(m_ai.matching_score, m_thin.matching_score)
        self.assertGreater(m_ai.matching_score, m_kw.matching_score)
        self.assertGreater(m_ai.matching_score, m_baker.matching_score)
        self.assertGreater(m_ai.matching_score, m_ios.matching_score)
        self.assertGreater(m_ai.matching_score, m_nurse.matching_score)
        self.assertGreater(m_ai.matching_score, m_stub.matching_score)

        # Shortlist fit ordering must also hold
        self.assertGreater(p_ai.selection_probability, p_kw.selection_probability)
        self.assertGreater(p_ai.selection_probability, p_ios.selection_probability)
        self.assertGreater(p_ai.selection_probability, p_nurse.selection_probability)
        self.assertGreater(p_ai.selection_probability, p_stub.selection_probability)

        # Hard anti-inflation assertions
        self.assertLessEqual(m_stub.matching_score, STUB_RESUME_MATCH_CAP)
        self.assertLessEqual(p_stub.selection_probability, STUB_RESUME_PROBABILITY_CAP)
        self.assertLessEqual(m_kw.matching_score, NO_EXPERIENCE_OR_PROJECTS_MATCH_CAP)
        self.assertLessEqual(p_kw.selection_probability, NO_EXPERIENCE_OR_PROJECTS_PROBABILITY_CAP)
        self.assertEqual(m_kw.dimension_scores["projects_practical_depth"], 0.0)
        self.assertLessEqual(m_thin.matching_score, THIN_RESUME_MATCH_CAP)
        self.assertLessEqual(m_ios.matching_score, ZERO_OVERLAP_MATCH_CAP)
        self.assertLessEqual(p_ios.selection_probability, ZERO_OVERLAP_PROBABILITY_CAP)
        self.assertLessEqual(m_nurse.matching_score, 25.0)
        self.assertLessEqual(m_baker.matching_score, ZERO_OVERLAP_MATCH_CAP)

        # Java JD prefers Java resume over AI & unrelated resumes
        m_java_j, _ = _eval_det(self.java_text, JAVA_JD, "Java")
        m_ai_j, _ = _eval_det(self.ai_text, JAVA_JD, "AI")
        self.assertGreater(m_java_j.matching_score, m_ai_j.matching_score)

    def test_missing_mandatory_skills_progressively_reduce_scores(self):
        # Swap owned mandatory skills out for unowned tools one by one
        unowned_seq = ["Rust", "Elixir", "Haskell", "Erlang", "COBOL"]
        base_skills = ["Python", "FastAPI", "LangGraph", "RAG", "PostgreSQL"]
        scores = []
        for k in range(len(base_skills) + 1):
            skills = base_skills[: len(base_skills) - k] + unowned_seq[:k]
            jd = {**AI_JD, "required_core_skills": skills}
            m, p = _eval_det(self.ai_text, jd, "AI")
            scores.append((k, m.matching_score, p.selection_probability))

        for i in range(len(scores) - 1):
            self.assertGreaterEqual(
                scores[i][1],
                scores[i + 1][1],
                f"Expected score to drop or stay <= when missing mandatory grows: {scores}",
            )
        self.assertGreater(scores[0][1] - scores[-1][1], 60.0)
        self.assertLessEqual(scores[-1][1], ZERO_OVERLAP_MATCH_CAP)

    def test_zero_relevant_stack_gets_zero_relevant_years(self):
        exp_fit = _evaluate_experience_fit(BAKER_RESUME, AI_JD, REF_DATE)
        self.assertGreater(exp_fit["candidate_effective_years"], 5.0)
        self.assertEqual(exp_fit["relevant_years_estimate"], 0.0)

    def test_stub_resume_with_name_and_company_does_not_inherit_profile_yoe(self):
        from profile_store import load_profile_bundle

        b = load_profile_bundle()
        stub = f"{b.identity.display_name}\nInfosys\nPython FastAPI LangGraph RAG PostgreSQL"
        exp_fit = _evaluate_experience_fit(stub, AI_JD, REF_DATE)
        self.assertEqual(exp_fit["candidate_effective_years"], 0.0)
        m, p = _eval_det(stub, AI_JD, "AI")
        self.assertLessEqual(m.matching_score, STUB_RESUME_MATCH_CAP)
        self.assertLessEqual(p.selection_probability, STUB_RESUME_PROBABILITY_CAP)

    def test_external_candidate_sharing_employer_is_not_cross_contaminated(self):
        ext_resume = (
            "Headline: Principal Engineer\n"
            "## EXPERIENCE\n"
            "### Principal Engineer | Infosys | Jan 2020 - Dec 2026\n"
            "- Deployed Terraform, Kubernetes, and Kafka pipelines.\n"
        )
        self.assertFalse(_is_candidate_resume_text(ext_resume.lower()))

    def test_semantic_similarity_empty_evidence_and_no_clusters_never_inflate(self):
        empty = _compute_semantic_similarity("Build RAG pipelines", "Python FastAPI RAG", "")
        self.assertEqual(empty["similarity"], 0.0)
        unrelated = _compute_semantic_similarity(
            "Administer medication and monitor patient vitals",
            "Baked sourdough loaves and managed pastry ovens",
            "Baked sourdough loaves and managed pastry ovens",
        )
        self.assertLess(unrelated["similarity"], 0.15)

    def test_incomplete_fluff_jd_capped_and_flagged(self):
        m, p = _eval_det(self.ai_text, VAGUE_FLUFF_JD, "AI")
        self.assertTrue(m.is_incomplete_jd)
        self.assertLessEqual(m.matching_score, INCOMPLETE_JD_MATCH_CAP)
        self.assertLessEqual(p.selection_probability, INCOMPLETE_JD_PROBABILITY_CAP)

    def test_education_and_mandatory_cert_gaps(self):
        phd_jd = {**AI_JD, "education": "PhD required", "description_text": "Mandatory: PhD in Computer Science."}
        m_phd, _ = _eval_det(self.ai_text, phd_jd, "AI")
        self.assertLessEqual(m_phd.matching_score, MISSING_PHD_MATCH_CAP)
        self.assertIn("edu_cap(missing_phd)", m_phd.applied_caps)

        # Resume without Bachelor's against Master's JD must NOT claim candidate holds Bachelor's
        edu_no_deg = _evaluate_education_fit(
            "## SKILLS\n- Python\n",
            {"education": "Master's degree required", "description_text": "Mandatory: Master's degree in CS."},
        )
        self.assertFalse(edu_no_deg["meets_education"])
        self.assertNotIn("candidate holds Bachelor's", edu_no_deg["missing_requirement"])

        # Mandatory cert missing
        cert_jd = {
            **AI_JD,
            "description_text": "Required: AWS Certified Solutions Architect certification is mandatory.",
        }
        edu_cert = _evaluate_education_fit(self.ai_text, cert_jd)
        self.assertFalse(edu_cert["meets_education"])
        self.assertIn("certification", edu_cert["missing_requirement"].lower())

    def test_llm_hallucinated_exact_tools_even_below_40pct_gap_are_demoted(self):
        # 2 of 5 mandatory skills not owned (Kafka has adjacent Redis Streams/pub-sub; Terraform is MISSING).
        # Previously 2/5 = 0.40 exact delta escaped the '> 0.40' guard completely!
        jd = {
            **AI_JD,
            "required_core_skills": ["Python", "FastAPI", "LangGraph", "Kafka", "Terraform"],
        }
        llm_json = """{
            "matched_role": "Agentic AI Engineer",
            "mandatory_requirements": [
                {"req": "Python", "status": "EXACT", "evidence": "Transcript-to-PDD Python"},
                {"req": "FastAPI", "status": "EXACT", "evidence": "Transcript-to-PDD FastAPI"},
                {"req": "LangGraph", "status": "EXACT", "evidence": "DB Wiki LangGraph"},
                {"req": "Kafka", "status": "EXACT", "evidence": "Event streaming pipelines"},
                {"req": "Terraform", "status": "EXACT", "evidence": "NONE"}
            ],
            "preferred_applicable": false,
            "dimension_scores": {
                "mandatory_skills": 100,
                "experience_years": 95,
                "responsibilities_alignment": 95,
                "projects_practical_depth": 95,
                "domain_knowledge": 95,
                "preferred_qualifications": 0,
                "required_qualifications": 100
            },
            "matched_keywords": ["Python", "FastAPI", "LangGraph", "Kafka", "Terraform"],
            "missing_keywords": [],
            "missing_mandatory": [],
            "critical_blockers": [],
            "shortlisting_chances": "VERY_HIGH",
            "overall_recruiter_score": 96,
            "selection_probability": 85
        }"""
        res = ResumeMatchingAgent(llm_provider=_FakeLLM(llm_json)).run(
            MatchEvaluationRequest(
                profile_name="AI",
                job_info=jd,
                resume_text=self.ai_text,
                reference_date=REF_DATE,
            )
        )
        self.assertIn("Terraform", res.missing_mandatory)
        self.assertNotIn("Kafka", res.matched_keywords)
        self.assertNotIn("Terraform", res.matched_keywords)
        self.assertTrue(any("kafka" in p.lower() for p in res.partial_matches))
        self.assertLessEqual(res.matching_score, 70.0)
        self.assertTrue(any(c.startswith("demoted_exact_to_adjacent(Kafka)") for c in res.applied_caps))
        self.assertTrue(any(c.startswith("demoted_unverified_exact(Terraform)") for c in res.applied_caps))

    def test_llm_broad_phrase_without_grounded_evidence_is_demoted(self):
        jd = {
            **AI_JD,
            "required_core_skills": ["Python", "FastAPI", "Enterprise mainframe migration workflows"],
        }
        llm_json = """{
            "matched_role": "Agentic AI Engineer",
            "mandatory_requirements": [
                {"req": "Python", "status": "EXACT", "evidence": "FastAPI Python"},
                {"req": "FastAPI", "status": "EXACT", "evidence": "Transcript-to-PDD FastAPI"},
                {"req": "Enterprise mainframe migration workflows", "status": "EXACT", "evidence": "NONE"}
            ],
            "preferred_applicable": false,
            "dimension_scores": {
                "mandatory_skills": 100,
                "experience_years": 95,
                "responsibilities_alignment": 95,
                "projects_practical_depth": 95,
                "domain_knowledge": 95,
                "preferred_qualifications": 0,
                "required_qualifications": 100
            },
            "shortlisting_chances": "VERY_HIGH",
            "overall_recruiter_score": 95
        }"""
        res = ResumeMatchingAgent(llm_provider=_FakeLLM(llm_json)).run(
            MatchEvaluationRequest(
                profile_name="AI",
                job_info=jd,
                resume_text=self.ai_text,
                reference_date=REF_DATE,
            )
        )
        self.assertIn("Enterprise mainframe migration workflows", res.missing_mandatory)
        self.assertLess(res.matching_score, 80.0)

    def test_selection_probability_honesty_reproducibility_and_bullet_penalty(self):
        m1, p1 = _eval_det(self.ai_text, AI_JD, "AI")
        m2, p2 = _eval_det(self.ai_text, AI_JD, "AI")
        self.assertEqual(m1.matching_score, m2.matching_score)
        self.assertEqual(p1.selection_probability, p2.selection_probability)
        self.assertLess(p1.selection_probability, m1.matching_score)

        expl = p1.evaluation.score_explanation
        self.assertEqual(expl["scoring_version"], SCORING_VERSION)
        self.assertEqual(expl["probability_model_version"], PROBABILITY_MODEL_VERSION)
        self.assertEqual(expl["probability_calibration_status"], PROBABILITY_CALIBRATION_STATUS)
        self.assertFalse(expl["is_calibrated"])
        self.assertFalse(expl["calibrated_probability_available"])
        self.assertEqual(expl["observed_outcome_count"], 0)
        self.assertIsNone(expl["display_probability"])

        # Skills-only proven_skill_ratio=0.0 gets sharp 0.55x multiplier
        b_skills_only = compute_selection_probability_breakdown(
            matching_score=80.0,
            exp_fit={"exp_ratio": 1.0, "candidate_effective_years": 2.67, "proven_skill_ratio": 0.0, "concrete_req_count": 5},
            domain_fit={"domain_fit_ratio": 1.0, "domain_specified": True},
            education_fit={"meets_education": True},
            missing_mandatory=[],
            critical_blockers=[],
            effective_mand_ratio=0.8,
            job_info=AI_JD,
            dimension_scores={
                "mandatory_skills": 80.0,
                "experience_years": 100.0,
                "responsibilities_alignment": 70.0,
                "projects_practical_depth": 50.0,
                "domain_knowledge": 100.0,
                "preferred_qualifications": 80.0,
                "required_qualifications": 100.0,
            },
        )
        self.assertEqual(b_skills_only["factors"]["work_exp_proof_multiplier"], 0.55)
        self.assertFalse(b_skills_only["factors"]["is_calibrated"])
        self.assertIsNone(b_skills_only["factors"]["display_probability"])

    def test_old_resume_checker_aligns_caps_and_honest_labels(self):
        kw_score = score_resume_against_jd(KEYWORD_STUFFED_RESUME, "kw.pdf", 1, AI_JD, reference_date=REF_DATE)
        self.assertLessEqual(kw_score.keyword_match_score, NO_EXPERIENCE_OR_PROJECTS_MATCH_CAP)

        fluff_score = score_resume_against_jd(self.ai_text, "ai.pdf", 1, VAGUE_FLUFF_JD, reference_date=REF_DATE)
        self.assertLessEqual(fluff_score.keyword_match_score, INCOMPLETE_JD_MATCH_CAP)

        ai_score = score_resume_against_jd(self.ai_text, "ai.pdf", 1, AI_JD, reference_date=REF_DATE)
        ev = _build_direct_reuse_evaluation(ai_score, "AI", AI_JD)
        self.assertIn("Shortlist Fit", ev.summary)
        self.assertNotIn("Est. Selection Probability", ev.summary)
        self.assertFalse(ev.score_explanation["is_calibrated"])
        self.assertIsNone(ev.score_explanation["display_probability"])

    def test_unified_partial_credit_constant(self):
        self.assertEqual(EVIDENCE_CREDIT["PARTIAL"], 0.50)

    def test_domain_unspecified_returns_false_not_fake_50(self):
        dom = _evaluate_domain_fit("Write clean unit tested code.", self.ai_text, {"role": "Engineer"})
        self.assertFalse(dom["domain_specified"])
        self.assertEqual(dom["domain_fit_ratio"], 0.0)

    def test_layout_tightened_latex_preserves_headline_and_extracted_text(self):
        from agents.resume_optimization.latex_to_pdf import apply_layout_tightening
        from agents.resume_optimization.template import parse_resume_template
        from shared.resume_analysis import _extract_headline_from_latex

        for track in ("AI", "MERN", "Java"):
            raw = load_resume_latex(track)
            h0 = _extract_headline_from_latex(raw)
            t0 = extract_resume_text_for_matching(raw)
            for lvl in (1, 2, 3):
                tight = apply_layout_tightening(raw, lvl)
                self.assertEqual(_extract_headline_from_latex(tight), h0, f"{track} L{lvl} headline corrupted")
                self.assertEqual(extract_resume_text_for_matching(tight), t0, f"{track} L{lvl} text changed")
                self.assertEqual(parse_resume_template(track, tight).headline, h0, f"{track} L{lvl} template headline corrupted")


if __name__ == "__main__":
    unittest.main()
