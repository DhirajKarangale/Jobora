from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import MagicMock

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.core.messages import (
    EligibilityAssessment,
    ResumeSelectionResult,
)
from external_resume.job_validator import evaluate_job_for_validation
from shared.resume_models import ResumeMatchEvaluation


class TestJobValidationService(unittest.TestCase):
    def _make_mock_coordinator(self, *, eligible: bool = True, match_score: float = 84.5):
        coord = MagicMock()
        coord.create_context.return_value = MagicMock()
        coord.evaluate_eligibility.return_value = EligibilityAssessment(
            id="job-123",
            eligible="YES" if eligible else "NO",
            is_eligible=eligible,
            match_tier="HIGH" if eligible else "NO",
            role_category="AI" if eligible else "OTHER",
            role_priority=1 if eligible else 4,
            reasoning="Strong fit" if eligible else "Requires 12+ years kernel experience",
            cleaned_description="Clean JD",
            structured_data={"role": "AI Engineer" if eligible else "Kernel Architect"},
            validation_flags=[] if eligible else ["pre_llm_triage"],
        )
        coord.select_resume.return_value = ResumeSelectionResult(
            fit_resume="AI",
            secondary_resume="MERN",
            role_category="AI",
            role_priority=1,
            reasoning="AI track matches best.",
        )
        coord.select_fallback_resume.return_value = ResumeSelectionResult(
            fit_resume="MERN",
            secondary_resume="AI",
            role_category="MERN",
            role_priority=2,
            reasoning="Fallback MERN track.",
            used_fallback=True,
        )
        coord.evaluate_resume_match_and_probability.return_value = ResumeMatchEvaluation(
            matching_score=match_score,
            selection_probability=61.0 if eligible else 18.0,
            shortlisting_chances="HIGH" if eligible else "LOW",
            matched_role="AI Engineer",
            matched_keywords=["Python", "FastAPI"],
            missing_keywords=["Kubernetes"],
            missing_mandatory=[] if eligible else ["Linux Kernel"],
            critical_blockers=[] if eligible else ["Experience shortfall"],
            applied_caps=[] if eligible else ["ineligible_match_cap"],
            dimension_scores={"mandatory_skills": match_score},
            score_explanation={
                "scoring_version": "v2.1",
                "probability_calibration_status": "heuristic_uncalibrated",
            },
        )
        return coord

    def test_empty_jd_returns_unchecked_without_fabricating_score(self):
        coord = self._make_mock_coordinator()
        res = evaluate_job_for_validation(coord, jd_text="   ")
        self.assertFalse(res["checked"])
        self.assertIsNone(res["jdMatchScore"])
        self.assertIsNone(res["isEligible"])
        coord.evaluate_eligibility.assert_not_called()

    def test_eligible_job_uses_existing_coordinator_pipeline(self):
        coord = self._make_mock_coordinator(eligible=True, match_score=87.0)
        res = evaluate_job_for_validation(
            coord,
            jd_text="Company: Acme\nRole: AI Engineer\nBuild Python FastAPI LangGraph services.",
            portal_name="Instahyre",
            external_job_id="345678",
        )
        self.assertTrue(res["checked"])
        self.assertTrue(res["isEligible"])
        self.assertEqual(res["selectedProfile"], "AI")
        self.assertEqual(res["jdMatchScore"], 87.0)
        self.assertEqual(res["scoringVersion"], "v2.1")
        self.assertEqual(res["probabilityCalibrationStatus"], "heuristic_uncalibrated")
        coord.evaluate_eligibility.assert_called_once()
        coord.select_resume.assert_called_once()
        _, kwargs = coord.evaluate_resume_match_and_probability.call_args
        self.assertTrue(kwargs["deterministic_only"])
        self.assertTrue(kwargs["is_eligible"])

    def test_ineligible_job_uses_fallback_and_passes_rejection_reason(self):
        coord = self._make_mock_coordinator(eligible=False, match_score=24.0)
        res = evaluate_job_for_validation(
            coord,
            jd_text="Principal Linux Kernel Architect requiring 12+ years C experience.",
            portal_name="LinkedIn",
        )
        self.assertTrue(res["checked"])
        self.assertFalse(res["isEligible"])
        self.assertEqual(res["selectedProfile"], "MERN")
        self.assertEqual(res["jdMatchScore"], 24.0)
        coord.select_fallback_resume.assert_called_once()
        _, kwargs = coord.evaluate_resume_match_and_probability.call_args
        self.assertFalse(kwargs["is_eligible"])
        self.assertTrue(kwargs["extra_rejection_reasons"])


if __name__ == "__main__":
    unittest.main()
