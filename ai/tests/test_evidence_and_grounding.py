from __future__ import annotations

import os
import sys
import unittest

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.resume_optimization.evidence_library import (
    build_outreach_pitch,
    load_evidence_library,
    select_evidence_blocks,
)
from agents.resume_optimization.rules_validator import validate_latex_against_rules
from resume.grounding_verifier import (
    count_signature_anchor_metrics,
    find_unowned_tech_tokens,
    verify_tailored_resume_grounding,
)
from shared.resume_analysis import extract_resume_text_for_matching, load_resume_latex
from utils.profile_parser import parse_candidate_profile


class TestEvidenceLibraryAndGrounding(unittest.TestCase):
    def test_base_resumes_pass_rules_and_have_zero_unowned_tech(self):
        profile_text = str(parse_candidate_profile().get("profile_text") or "")
        for track in ("AI", "MERN", "Java"):
            latex = load_resume_latex(track)
            ok, issues = validate_latex_against_rules(latex)
            self.assertTrue(ok, f"{track} base resume failed rules_validator: {issues}")
            plain = extract_resume_text_for_matching(latex)
            unowned = find_unowned_tech_tokens(plain, f"{profile_text}\n{plain}")
            self.assertEqual(unowned, [], f"{track} false-positive unowned tokens: {unowned}")
            rep = verify_tailored_resume_grounding(
                latex_source=latex,
                baseline_latex=latex,
                plain_text=plain,
            )
            self.assertTrue(rep.grounded, f"{track} failed grounding: {rep.hard_issues}")
            self.assertGreaterEqual(rep.anchor_metrics_retained, 3)

    def test_allowlist_blocks_hallucinated_tools_from_jd_prose(self):
        ai_latex = load_resume_latex("AI")
        ai_text = extract_resume_text_for_matching(ai_latex)
        bad_text = (
            ai_text
            + "\n- Deployed Kafka consumers, TensorFlow pipelines, Terraform IaC, and Artifactory CI with VDI Debugging."
        )
        rep = verify_tailored_resume_grounding(
            latex_source=ai_latex,
            baseline_latex=ai_latex,
            plain_text=bad_text,
            forbidden_terms=[],  # Even with empty forbidden_terms, allowlist must block them!
        )
        self.assertFalse(rep.grounded)
        found_low = " ".join(rep.unowned_tech_found).lower()
        for expected in ("kafka", "tensorflow", "terraform", "artifactory", "vdi"):
            self.assertIn(expected, found_low, f"Expected allowlist to catch '{expected}', got {rep.unowned_tech_found}")

        # Real-world synonym phrases from live PDFs must NOT false-positive
        valid_phrases = (
            ai_text
            + "\n- Built Core Java (Java 17/21) multi-threaded services with automated testing, "
            "React 18/19 UI, Data Structures and Algorithms, agentic systems, and VLMs."
        )
        valid_unowned = find_unowned_tech_tokens(valid_phrases, str(parse_candidate_profile().get("profile_text") or ""))
        self.assertEqual(valid_unowned, [], f"False-positive synonyms flagged: {valid_unowned}")

    def test_metric_anchor_warning_triggers_when_proof_stripped(self):
        ai_latex = load_resume_latex("AI")
        stripped = (
            "Dhiraj Karangale\nInfosys Aug 2024 - Present\n"
            "Bachelor of Engineering, Sinhgad College of Engineering, SPPU, CGPA: 8.18/10\n"
            "- Built scalable AI services and APIs using Python and FastAPI.\n"
        )
        self.assertEqual(count_signature_anchor_metrics(stripped), 0)
        rep = verify_tailored_resume_grounding(
            latex_source=ai_latex,
            baseline_latex=ai_latex,
            plain_text=stripped,
        )
        self.assertTrue(any("quantified proof density" in w.lower() for w in rep.warnings))

    def test_evidence_library_blocks_are_all_grounded(self):
        lib = load_evidence_library()
        profile_text = str(parse_candidate_profile().get("profile_text") or "")
        all_blocks = list(lib.get("infosys_blocks") or []) + list(lib.get("saral_blocks") or [])
        self.assertGreaterEqual(len(all_blocks), 10)
        for blk in all_blocks:
            text = str(blk.get("text") or "").replace("**", "")
            unowned = find_unowned_tech_tokens(text, profile_text)
            self.assertEqual(unowned, [], f"Evidence block '{blk['id']}' has unowned tech: {unowned}")

    def test_evidence_selector_and_outreach_pitch_adapt_to_jd(self):
        ai_job = {
            "role": "Agentic AI Engineer",
            "company": "Helios AI",
            "role_category": "AI",
            "required_min_exp_years": 2.0,
            "required_core_skills": ["LangGraph", "RAG", "MCP", "Python"],
            "preferred_skills": ["Snowflake"],
            "responsibilities": ["Build multi-agent copilots with evals."],
        }
        sel = select_evidence_blocks(ai_job)
        self.assertTrue(sel["include_saral"])
        self.assertEqual(sel["recommended_section_order"][0], "SKILLS")
        self.assertEqual(sel["recommended_section_order"][-1], "EDUCATION")
        self.assertTrue(any(b["system"] == "DB Wiki" for b in sel["selected_infosys_blocks"][:4]))
        self.assertEqual(sel["top_proof_links"][0]["name"], "Customer 360 (Live Demo)")

        pitch = build_outreach_pitch(ai_job, evidence_selection=sel)
        self.assertIn("Helios AI", pitch)
        self.assertIn("DB Wiki", pitch)
        self.assertIn("https://customer360-theta.vercel.app/", pitch)

        fe_job = {
            "role": "Frontend Engineer",
            "company": "PixelCo",
            "role_category": "MERN",
            "required_min_exp_years": 1.5,
            "required_core_skills": ["React", "TypeScript", "Module Federation"],
            "preferred_skills": [],
            "responsibilities": ["Build micro-frontends and reusable npm libraries."],
        }
        sel_fe = select_evidence_blocks(fe_job)
        self.assertTrue(sel_fe["include_saral"])
        self.assertTrue(any(b["system"] in ("React Micro-Frontends", "pdf-ppt-export-react") for b in sel_fe["selected_infosys_blocks"][:3]))


if __name__ == "__main__":
    unittest.main()
