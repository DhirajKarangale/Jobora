from __future__ import annotations

import datetime
import os
import sys
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.core.messages import MatchEvaluationRequest, ResumeEvaluationFeedback
from agents.resume_matching.agent import ResumeMatchingAgent
from agents.resume_optimization.old_resume_checker import (
    OldResumeScore,
    _build_direct_reuse_evaluation,
    _status_credit,
)
from agents.selection_probability.calculator import compute_selection_probability_breakdown
from resume.grounding_verifier import verify_tailored_resume_grounding
from scripts.calibrate_probability import evaluate_calibration_records
from shared.resume_analysis import (
    _STATUS_CREDIT,
    build_jd_evidence_map,
    extract_resume_text_for_matching,
    get_canonical_profile_experience_summary,
    load_resume_latex,
)
from shared.resume_models import ResumeMatchEvaluation
from shared.scoring_config import (
    DIMENSION_WEIGHTS,
    EVIDENCE_CREDIT,
    INELIGIBLE_MATCH_CAP,
    MISSING_DEGREE_MATCH_CAP,
    PROBABILITY_CALIBRATION_STATUS,
    interpolate_mandatory_cap,
)


class _FakeLLM:
    def __init__(self, response_text: str) -> None:
        self._text = response_text

    def generate_text(self, prompt: str, **kwargs) -> str:
        return self._text


class TestScoringV2(unittest.TestCase):
    def test_single_source_of_truth_credits_and_weights(self):
        self.assertAlmostEqual(sum(DIMENSION_WEIGHTS.values()), 1.0, places=6)
        self.assertIs(_STATUS_CREDIT, EVIDENCE_CREDIT)
        for status, expected in EVIDENCE_CREDIT.items():
            self.assertEqual(_status_credit(status), expected)

    def test_mandatory_cap_is_smooth_and_monotonic(self):
        self.assertLessEqual(
            abs(interpolate_mandatory_cap(0.90) - interpolate_mandatory_cap(0.89)),
            2.0,
            "No discontinuity allowed at 0.89 -> 0.90 boundary",
        )
        prev = 0.0
        for step in range(0, 101):
            val = interpolate_mandatory_cap(step / 100.0)
            self.assertGreaterEqual(val, prev)
            prev = val

    def test_no_llm_blend_and_honest_calibration_status(self):
        common = dict(
            matching_score=96.0,
            exp_fit={"exp_ratio": 1.0, "candidate_effective_years": 2.67, "required_min_years": 2.0, "required_max_years": 4.0, "proven_skill_ratio": 0.85, "concrete_req_count": 6},
            domain_fit={"domain_fit_ratio": 1.0},
            education_fit={"meets_education": True},
            missing_mandatory=[],
            critical_blockers=[],
            effective_mand_ratio=1.0,
            is_eligible=True,
            job_info={"role": "Senior AI Engineer", "location": "Bangalore", "role_category": "AI"},
            dimension_scores={
                "mandatory_skills": 96.0,
                "experience_years": 95.0,
                "responsibilities_alignment": 96.0,
                "projects_practical_depth": 95.0,
                "domain_knowledge": 95.0,
                "preferred_qualifications": 95.0,
                "required_qualifications": 100.0,
            },
        )
        r_none = compute_selection_probability_breakdown(**common, llm_selection_prob=None)
        r_low = compute_selection_probability_breakdown(**common, llm_selection_prob=15.0)
        self.assertEqual(r_none["selection_probability"], r_low["selection_probability"])
        self.assertFalse(r_low["factors"]["llm_blended"])
        self.assertEqual(r_low["factors"]["llm_subjective_prob"], 15.0)
        self.assertEqual(r_low["factors"]["probability_calibration_status"], PROBABILITY_CALIBRATION_STATUS)
        # Candidate meets stated req_min=2.0 -> Senior title multiplier must NOT trigger
        self.assertEqual(r_low["factors"]["seniority_multiplier"], 1.0)

    def test_project_proof_reduces_unfair_penalty(self):
        base = dict(
            matching_score=96.0,
            domain_fit={"domain_fit_ratio": 1.0},
            education_fit={"meets_education": True},
            missing_mandatory=[],
            critical_blockers=[],
            effective_mand_ratio=1.0,
            is_eligible=True,
            job_info={"role": "AI Engineer", "location": "Bangalore", "role_category": "AI"},
            dimension_scores={
                "mandatory_skills": 96.0,
                "experience_years": 95.0,
                "responsibilities_alignment": 96.0,
                "projects_practical_depth": 96.0,
                "domain_knowledge": 95.0,
                "preferred_qualifications": 95.0,
                "required_qualifications": 100.0,
            },
        )
        # Project-heavy AI role: proven_skill_ratio=0.75 (projects weighted 0.75x) vs old work_exp_skill_ratio=0.25
        res = compute_selection_probability_breakdown(
            **base,
            exp_fit={
                "exp_ratio": 1.0,
                "candidate_effective_years": 2.67,
                "work_exp_skill_ratio": 0.25,
                "proven_skill_ratio": 0.75,
                "concrete_req_count": 6,
            },
        )
        self.assertEqual(res["factors"]["work_exp_proof_multiplier"], 1.0)

    def test_llm_path_enforces_missing_degree_and_ineligible_caps(self):
        ai_latex = load_resume_latex("AI")
        ai_text = extract_resume_text_for_matching(ai_latex)
        llm_json = """{
            "matched_role": "AI Scientist",
            "mandatory_requirements": [
                {"req": "Python", "status": "EXACT", "evidence": "Skills"},
                {"req": "RAG", "status": "EXACT", "evidence": "MIRA"}
            ],
            "preferred_applicable": false,
            "dimension_scores": {
                "mandatory_skills": 100,
                "experience_years": 100,
                "responsibilities_alignment": 100,
                "projects_practical_depth": 100,
                "domain_knowledge": 100,
                "preferred_qualifications": 0,
                "required_qualifications": 100
            },
            "shortlisting_chances": "VERY_HIGH",
            "overall_recruiter_score": 98,
            "selection_probability": 90
        }"""
        job_phd = {
            "role": "AI Scientist",
            "company": "Lab",
            "education": "PhD required",
            "description_text": "Mandatory requirement: PhD in Computer Science.",
            "required_core_skills": ["Python", "RAG"],
            "preferred_skills": [],
            "secondary_skills": [],
            "responsibilities": ["Research RAG systems."],
        }
        agent = ResumeMatchingAgent(llm_provider=_FakeLLM(llm_json))
        res_phd = agent.run(
            MatchEvaluationRequest(
                profile_name="AI",
                job_info=job_phd,
                resume_text=ai_text,
                latex_source=ai_latex,
                is_eligible=True,
            )
        )
        self.assertLessEqual(res_phd.matching_score, MISSING_DEGREE_MATCH_CAP)
        self.assertIn("edu_cap(missing_degree)", res_phd.applied_caps)

        res_inelig = agent.run(
            MatchEvaluationRequest(
                profile_name="AI",
                job_info={**job_phd, "education": "Bachelor's", "description_text": "Build RAG APIs in Python."},
                resume_text=ai_text,
                latex_source=ai_latex,
                is_eligible=False,
            )
        )
        self.assertLessEqual(res_inelig.matching_score, INELIGIBLE_MATCH_CAP)
        self.assertEqual(res_inelig.max_tier, "LOW")

    def test_direct_reuse_respects_job_info_and_tier_reconciliation(self):
        best = OldResumeScore(
            resume_path="fake.pdf",
            filename="fake.pdf",
            headline="Senior Full-Stack Engineer",
            keyword_match_score=96.0,
            mandatory_score=96.0,
            experience_score=95.0,
            responsibilities_score=96.0,
            domain_score=95.0,
            preferred_score=95.0,
            telemetry={
                "experience_fit": {"exp_ratio": 0.90, "candidate_effective_years": 2.67, "required_min_years": 3.0},
                "domain_fit": {"domain_fit_ratio": 1.0},
                "education_fit": {"meets_education": True},
            },
        )
        india_job = {"role": "Full-Stack Engineer", "location": "Bangalore", "role_category": "MERN", "preferred_skills": ["Docker"]}
        us_job = {"role": "Senior Full-Stack Engineer", "location": "San Francisco, US", "role_category": "MERN", "preferred_skills": ["Docker"]}
        ev_india = _build_direct_reuse_evaluation(best, "MERN", india_job)
        ev_us = _build_direct_reuse_evaluation(best, "MERN", us_job)
        self.assertGreater(ev_india.selection_probability, ev_us.selection_probability)
        # Non-India MERN Senior role must reconcile BELOW HIGH (no inline VERY_HIGH/HIGH-only bug)
        self.assertIn(ev_us.shortlisting_chances, ("LOW", "MEDIUM"))
        self.assertTrue(ev_us.score_explanation.get("applied_factors"))

    def test_resume_match_evaluation_fallback_uses_unified_calculator(self):
        ev = ResumeMatchEvaluation(
            matching_score=90.0,
            shortlisting_chances="HIGH",
            dimension_scores={
                "mandatory_skills": 92.0,
                "experience_years": 85.0,
                "responsibilities_alignment": 90.0,
                "projects_practical_depth": 90.0,
                "domain_knowledge": 90.0,
                "preferred_qualifications": 90.0,
                "required_qualifications": 100.0,
            },
        )
        self.assertEqual(ev.score_explanation.get("probability_calibration_status"), PROBABILITY_CALIBRATION_STATUS)
        self.assertGreater(ev.selection_probability, 60.0)
        self.assertLessEqual(ev.selection_probability, 88.0)

    def test_fixable_headroom_and_achievable_ceiling(self):
        ev = ResumeMatchEvaluation(
            matching_score=84.0,
            selection_probability=52.0,
            shortlisting_chances="MEDIUM",
            dimension_scores={
                "mandatory_skills": 98.0,
                "experience_years": 50.0,  # immutable
                "responsibilities_alignment": 97.0,
                "projects_practical_depth": 98.0,
                "domain_knowledge": 40.0,  # immutable
                "preferred_qualifications": 96.0,
                "required_qualifications": 100.0,
            },
            gap_analysis={
                "skills_to_surface_from_profile": [],
                "skills_without_bullet_proof": [],
            },
        )
        fb = ResumeEvaluationFeedback.from_evaluation(ev)
        self.assertTrue(fb.is_at_achievable_ceiling)
        self.assertLessEqual(fb.fixable_headroom, 2.0)

    def test_grounding_verifier_hard_blocks_invented_metrics_and_leaked_gaps(self):
        ai_latex = load_resume_latex("AI")
        ai_text = extract_resume_text_for_matching(ai_latex)

        fake_metric_text = ai_text + "\n- Boosted enterprise throughput by 47% using custom cache."
        rep_metric = verify_tailored_resume_grounding(
            latex_source=ai_latex,
            baseline_latex=ai_latex,
            plain_text=fake_metric_text,
        )
        self.assertFalse(rep_metric.grounded)
        self.assertTrue(any("47%" in h for h in rep_metric.hard_issues))

        leaked_gap_text = ai_text + "\n- Deployed SAP S/4HANA ERP integrations."
        rep_gap = verify_tailored_resume_grounding(
            latex_source=ai_latex,
            baseline_latex=ai_latex,
            plain_text=leaked_gap_text,
            forbidden_terms=["SAP"],
        )
        self.assertFalse(rep_gap.grounded)
        self.assertTrue(any("SAP" in h for h in rep_gap.hard_issues))

    def test_canonical_yoe_and_expanded_evidence_map(self):
        canon = get_canonical_profile_experience_summary(datetime.date(2026, 12, 29))
        self.assertAlmostEqual(canon["effective_years"], 2.67, places=2)
        self.assertIn("2.67y effective", canon["summary_text"])

        ev_map = build_jd_evidence_map({
            "role": "AI Engineer",
            "domain": "Agentic AI",
            "required_core_skills": ["Python"],
            "preferred_skills": [],
            "secondary_skills": [],
            "responsibilities": ["Design LangGraph multi-agent workflows backed by PostgreSQL and Docker."],
        })
        self.assertIn("Python", ev_map["evidenced_skills"])
        self.assertTrue(
            any(k.lower() == "langgraph" for k in ev_map["evidenced_skills"]),
            "Expanded evidence map should pick up tech terms from responsibilities",
        )

    def test_calibration_script_respects_sample_gates(self):
        small_rows = [
            {"outcome_status": "shortlisted", "snapshot_selection_probability": 78.0},
            {"outcome_status": "rejected", "snapshot_selection_probability": 42.0},
        ] * 5
        rep_small = evaluate_calibration_records(small_rows)
        self.assertEqual(rep_small["status"], "insufficient_data")
        self.assertEqual(rep_small["recommended_calibration_status"], "heuristic_uncalibrated")

        large_rows = (
            [{"outcome_status": "shortlisted", "snapshot_selection_probability": 78.0}] * 25
            + [{"outcome_status": "rejected", "snapshot_selection_probability": 68.0}] * 25
            + [{"outcome_status": "shortlisted", "snapshot_selection_probability": 45.0}] * 5
            + [{"outcome_status": "rejected", "snapshot_selection_probability": 30.0}] * 55
        )
        rep_large = evaluate_calibration_records(large_rows)
        self.assertIn("platt_oof_metrics", rep_large)
        self.assertIn("brier", rep_large["baseline_metrics"])

    def test_auto_accept_at_95_percent_regardless_of_tier(self):
        from shared.scoring_config import AUTO_ACCEPT_MATCH_SCORE
        from shared.resume_models import PdfBuildResult, ResumeCandidate

        self.assertEqual(AUTO_ACCEPT_MATCH_SCORE, 95.0)
        ev_95 = ResumeMatchEvaluation(
            matching_score=95.0,
            selection_probability=62.0,
            shortlisting_chances="HIGH",
        )
        self.assertTrue(ev_95.meets_target())

        ev_94_high = ResumeMatchEvaluation(
            matching_score=94.9,
            selection_probability=72.0,
            shortlisting_chances="HIGH",
        )
        self.assertFalse(ev_94_high.meets_target())

        # Ungrounded candidate MUST stay invalid even at 96% match
        pdf = PdfBuildResult(success=True, pdf_bytes=b"%PDF-1.4\n", page_count=1, latex_source="x")
        ungrounded_cand = ResumeCandidate(
            attempt=1,
            profile_name="AI",
            latex_source="x",
            plain_text="x",
            evaluation=ResumeMatchEvaluation(matching_score=96.0, selection_probability=80.0, shortlisting_chances="VERY_HIGH"),
            pdf_result=pdf,
            is_grounded=False,
        )
        self.assertFalse(ungrounded_cand.is_valid_one_page_pdf)

    def test_target_roles_and_generic_nouns_not_falsely_evidenced(self):
        from shared.resume_analysis import check_term_against_profile_corpus

        st_founding, _, cr_founding = check_term_against_profile_corpus(
            "Founding engineer, technical founder or early-stage product engineer experience"
        )
        self.assertEqual(st_founding, "MISSING")
        self.assertEqual(cr_founding, 0.0)

        st_ent, _, cr_ent = check_term_against_profile_corpus("Enterprise integrations")
        self.assertEqual(st_ent, "MISSING")
        self.assertEqual(cr_ent, 0.0)

    def test_grounding_allows_strict_synonyms_but_blocks_unowned_tools(self):
        from resume.grounding_verifier import find_unowned_tech_tokens
        from utils.profile_parser import parse_candidate_profile

        profile_text = str(parse_candidate_profile().get("profile_text") or "")
        valid_prose = (
            "Built RESTful APIs using design patterns, event-driven architectures, semantic search, "
            "multi-turn chat, vector DBs, database optimization, memory architectures, "
            "AI orchestration frameworks, and agentic frameworks."
        )
        self.assertEqual(find_unowned_tech_tokens(valid_prose, profile_text), [])

        invalid_prose = (
            "Deployed Kafka, Terraform, TensorFlow, AutoGen, LlamaIndex, OpenTelemetry, Kotlin, and Webhooks."
        )
        flagged = set(find_unowned_tech_tokens(invalid_prose, profile_text))
        for expected in ("kafka", "terraform", "tensorflow", "autogen", "llamaindex", "opentelemetry", "kotlin"):
            self.assertIn(expected, flagged)

    def test_skills_only_credit_and_matched_keywords_filtering(self):
        from agents.selection_probability.agent import SelectionProbabilityAgent

        ai_latex = load_resume_latex("AI")
        ai_text = extract_resume_text_for_matching(ai_latex)
        # LLM marks OR-group exact and lists unowned "BigQuery" in matched_keywords,
        # and marks one item as evidenced only in Skills section -> must get 0.80 credit (not 1.0)
        # and must filter out BigQuery from final matched_keywords.
        llm_json = """{
            "matched_role": "AI Backend Engineer",
            "mandatory_requirements": [
                {"req": "Python", "status": "EXACT", "evidence": "Skills"},
                {"req": "BigQuery / PostgreSQL", "status": "EXACT", "evidence": "DB Wiki PostgreSQL"}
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
            "matched_keywords": ["Python", "PostgreSQL", "BigQuery"],
            "missing_keywords": [],
            "missing_mandatory": [],
            "critical_blockers": [],
            "shortlisting_chances": "VERY_HIGH",
            "overall_recruiter_score": 96,
            "selection_probability": 85
        }"""
        job_info = {
            "role": "AI Backend Engineer",
            "company": "Acme",
            "domain": "AI",
            "experience": "Not provided",
            "location": "Not provided",
            "education": "Not provided",
            "required_core_skills": ["Python", "BigQuery / PostgreSQL"],
            "preferred_skills": [],
            "secondary_skills": [],
            "responsibilities": ["Build Python APIs with PostgreSQL."],
        }
        m_res = ResumeMatchingAgent(llm_provider=_FakeLLM(llm_json)).run(
            MatchEvaluationRequest(profile_name="AI", job_info=job_info, resume_text=ai_text, latex_source=ai_latex)
        )
        # Unowned OR-alternative "BigQuery" must be stripped from matched_keywords
        self.assertNotIn("BigQuery", m_res.matched_keywords)
        self.assertIn("PostgreSQL", m_res.matched_keywords)
        self.assertIn("raw_weighted_score", m_res.telemetry)
        self.assertIn("dimension_weights", m_res.telemetry)

        p_res = SelectionProbabilityAgent().run(m_res)
        expl = p_res.evaluation.score_explanation
        self.assertEqual(expl.get("estimate_type"), "heuristic_indicator")
        self.assertTrue(expl.get("limitations"))
        self.assertIn("experience_years", expl.get("unknown_jd_fields", []))
        self.assertIn("location", expl.get("unknown_jd_fields", []))
        self.assertIn("raw_weighted_score", expl)
        self.assertIn("dimension_weights", expl)

    def test_partial_domain_gap_friction(self):
        res = compute_selection_probability_breakdown(
            matching_score=88.0,
            exp_fit={"exp_ratio": 1.0, "candidate_effective_years": 2.67, "required_min_years": 2.0},
            domain_fit={"required_domains": ["fintech", "ai"], "matched_domains": ["ai"], "missing_domains": ["fintech"], "domain_fit_ratio": 0.5},
            education_fit={"meets_education": True},
            missing_mandatory=[],
            critical_blockers=[],
            effective_mand_ratio=1.0,
            is_eligible=True,
            job_info={"role": "AI Engineer", "location": "Pune, India", "role_category": "AI"},
            dimension_scores={
                "mandatory_skills": 92.0,
                "experience_years": 95.0,
                "responsibilities_alignment": 90.0,
                "projects_practical_depth": 90.0,
                "domain_knowledge": 65.0,
                "preferred_qualifications": 85.0,
                "required_qualifications": 100.0,
            },
        )
        self.assertAlmostEqual(res["factors"]["domain_multiplier"], 0.94, places=3)
        self.assertTrue(any(f["factor"] == "partial_domain_gap" for f in res["factors"]["applied_factors"]))


if __name__ == "__main__":
    unittest.main()
