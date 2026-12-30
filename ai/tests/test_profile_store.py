"""Comprehensive tests for Jobora's centralized `profile/` architecture."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from profile_store import (
    MISSING_FIELD,
    build_public_snapshot,
    build_qa_sharing_slice,
    clear_profile_cache,
    compute_experience_summary,
    format_email_signature,
    get_profile_root,
    is_blacklisted_company,
    load_profile_bundle,
    resolve_ref,
    verify_text_grounding,
)
from profile_store.exporter import export_profile_summary
from profile_store.validator import validate_profile


class TestCentralizedProfileStore(unittest.TestCase):
    def test_validate_live_profile_passes_with_zero_errors(self):
        result = validate_profile(as_of=datetime.date(2026, 12, 29))
        self.assertTrue(result["ok"], f"Validation errors: {result['errors']}")
        self.assertEqual(result["warnings"], [])
        self.assertIsNotNone(result["profile_hash"])

    def test_experience_yoe_matches_canonical_invariant(self):
        exp = compute_experience_summary(as_of=datetime.date(2026, 12, 29))
        self.assertEqual(exp["effective_years"], 2.67)
        self.assertEqual(exp["full_time_years_int"], 2)
        self.assertEqual(exp["internship_months"], 6)

    def test_a1_education_canonical_values(self):
        bundle = load_profile_bundle()
        edu = bundle.education.entries[0]
        self.assertEqual(edu.start_date, "2021-03")
        self.assertEqual(edu.end_date, "2024-06")
        self.assertEqual(edu.field_of_study, "Computer Engineering")
        self.assertEqual(edu.grade.display, "8.18/10")

    def test_a4_availability_and_immediate_joiner_consistency(self):
        bundle = load_profile_bundle()
        avail = bundle.private.availability
        self.assertFalse(avail.is_immediate_joiner)
        self.assertTrue(avail.serving_notice)
        self.assertEqual(avail.notice_period_days, 30)
        self.assertEqual(avail.last_working_day, "2027-02-03")
        self.assertEqual(resolve_ref("private.availability.last_working_day.ddmmyyyy", bundle), "03/02/2027")
        self.assertEqual(resolve_ref("private.availability.last_working_day.mmddyyyy", bundle), "02/03/2027")
        self.assertIs(resolve_ref("private.nonexistent.field", bundle), MISSING_FIELD)

    def test_a5_qa_sharing_policy_redacts_private_fields(self):
        qa = build_qa_sharing_slice()
        self.assertEqual(qa["allowed_fields"], {"expected_ctc": "16 to 18 LPA", "current_city": "Pune"})
        for blocked in ("current_ctc", "notice_period", "last_working_day", "address", "date_of_birth", "eeo_demographics"):
            self.assertIn(blocked, qa["restricted_or_missing"])

    def test_a6_auto_apply_has_no_blind_yes_catch_alls(self):
        bundle = load_profile_bundle()
        by_id = {r.id: r for r in bundle.auto_apply_rules.rules}
        self.assertEqual(by_id["skill_claim_ai_ml_check"].verification_policy, "computed_skill_check")
        self.assertEqual(by_id["generic_experience_claim_check"].verification_policy, "computed_skill_check")
        self.assertEqual(by_id["generic_worked_with_check"].verification_policy, "computed_skill_check")
        self.assertEqual(by_id["availability_immediate_joiner"].value_ref, "private.availability.is_immediate_joiner")
        self.assertEqual(by_id["geo_explicit_no_cities"].text_value, "No")
        self.assertEqual(by_id["geo_explicit_no_states"].text_value, "No")

    def test_a7_canonical_urls_and_phone_in_signature(self):
        sig = format_email_signature()
        self.assertIn("+91 7620320595", sig)
        self.assertIn("https://dhirajkarangale.vercel.app)", sig)
        self.assertIn("https://www.linkedin.com/in/dhirajkarangale/)", sig)
        self.assertIn("https://github.com/DhirajKarangale)", sig)

    def test_public_snapshot_excludes_private_pii(self):
        snap = build_public_snapshot()
        raw = json.dumps(snap)
        bundle = load_profile_bundle()
        for secret in (
            bundle.private.date_of_birth,
            bundle.private.address.line1,
            bundle.private.address.postal_code,
            bundle.private.legal_name,
            bundle.private.portal_accounts.cutshort_matches_for_id,
            bundle.identity.email,
        ):
            if secret:
                self.assertNotIn(secret, raw)

    def test_grounding_verifier_catches_pii_leaks_stale_metrics_and_unowned_skills(self):
        res_leak = verify_text_grounding("My current CTC is 10.48 LPA and I live in Hinjewadi phase 1.", channel="qa")
        self.assertFalse(res_leak["is_grounded"])
        self.assertIn("current_ctc", res_leak["pii_leaks"])
        self.assertIn("address", res_leak["pii_leaks"])

        res_stale = verify_text_grounding("I have 4.6K+ npm downloads and 1.4M+ Play Store downloads.", channel="email")
        self.assertFalse(res_stale["is_grounded"])
        self.assertIn("4.6k+", res_stale["stale_metrics"])
        self.assertIn("1.4m+", res_stale["stale_metrics"])

        res_negated = verify_text_grounding("I haven't used Laravel or Ruby on Rails yet, though I use FastAPI.", channel="qa")
        self.assertTrue(res_negated["is_grounded"], f"Unexpected grounding flags: {res_negated}")

    def test_blacklisted_company_check(self):
        self.assertTrue(is_blacklisted_company("Infosys Limited"))
        self.assertTrue(is_blacklisted_company("TCS"))
        self.assertTrue(is_blacklisted_company("Flexiple"))
        self.assertTrue(is_blacklisted_company("Headout"))
        self.assertFalse(is_blacklisted_company("Anthropic"))

    def test_exported_summary_contains_no_private_pii(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = export_profile_summary(Path(tmp) / "summary.md")
            text = out.read_text(encoding="utf-8")
            bundle = load_profile_bundle()
            self.assertIn("5K+", text)
            self.assertIn("1.5M+", text)
            for secret in (
                bundle.private.date_of_birth,
                bundle.private.address.line1,
                bundle.private.address.postal_code,
                bundle.private.legal_name,
                bundle.private.availability.last_working_day,
                "10.48",
                "69000",
            ):
                if secret:
                    self.assertNotIn(secret, text)

    def test_schema_validator_catches_invalid_json_against_draft_2020_12(self):
        from profile_store.schema_check import validate_against_schema
        schema = json.loads((get_profile_root() / "schemas" / "identity.schema.json").read_text(encoding="utf-8"))
        errs = validate_against_schema({"bad": True}, schema, label="identity")
        self.assertTrue(len(errs) > 0)

    def test_no_duplicated_rule_keys_across_profile_files(self):
        root = get_profile_root()
        comm = json.loads((root / "rules" / "communication_rules.json").read_text(encoding="utf-8"))
        jr = json.loads((root / "rules" / "job_rules.json").read_text(encoding="utf-8"))
        rl = json.loads((root / "rules" / "resume_layout_rules.json").read_text(encoding="utf-8"))
        self.assertNotIn("tech_families", comm)
        self.assertNotIn("unrelated_family_labels", comm)
        self.assertNotIn("generic_supporting_skills", jr)
        self.assertNotIn("auto_accept_match_score", rl["bounds"])

    def test_relational_skill_and_metric_links_populated(self):
        bundle = load_profile_bundle()
        linked_bullets = sum(1 for r in bundle.experience.roles for s in r.systems for b in s.bullets if b.skill_ids)
        linked_highlights = sum(1 for p in bundle.projects.projects for h in p.highlights if h.skill_ids)
        self.assertGreaterEqual(linked_bullets, 30)
        self.assertGreaterEqual(linked_highlights, 50)

    def test_auto_apply_honesty_policies_fixed(self):
        bundle = load_profile_bundle()
        by_id = {r.id: r for r in bundle.auto_apply_rules.rules}
        self.assertEqual(by_id["availability_notice_lte_30_days"].verification_policy, "computed_availability_check")
        self.assertEqual(by_id["availability_start_date"].value_ref, "private.availability.last_working_day.ddmmyyyy")
        self.assertEqual(by_id["pref_comfortable_generic"].verification_policy, "computed_comfort_check")
        self.assertEqual(by_id["pref_flexible_schedule_terms"].verification_policy, "manual_review")
        self.assertEqual(by_id["pref_assessment_interview_link"].verification_policy, "manual_review")
        ids = [r.id for r in bundle.auto_apply_rules.rules]
        c_idx = ids.index("pref_comfortable_generic")
        for must_precede in ("geo_explicit_no_cities", "geo_explicit_no_states", "geo_willing_to_relocate", "ctc_within_budget_range"):
            self.assertGreater(c_idx, ids.index(must_precede), f"pref_comfortable_generic must follow {must_precede}")
        notice_opts = by_id["availability_notice_period_days"].preferred_options or []
        self.assertFalse(any("immediate" in o.lower() for o in notice_opts))

    def test_grounding_blocks_notice_eeo_rounded_ctc_and_unowned_popular_tech(self):
        self.assertFalse(verify_text_grounding("My notice period is 30 days.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("I have a 1 month notice period.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("I am a male heterosexual Asian candidate.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("I expect 110000 per month.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("My current CTC is 10.5 LPA.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("I leave on 03/02/2027.", channel="email")["is_grounded"])
        self.assertFalse(verify_text_grounding("My fixed salary is 8.02 LPA.", channel="email")["is_grounded"])
        self.assertFalse(verify_text_grounding("I earn 69000 monthly in-hand.", channel="email")["is_grounded"])
        # Alternate human-formatted date, compact LPA/d, EEO alias/colon, and locality bypass probes
        for leak_msg in (
            "My last working day is 3 Feb 2027.",
            "I can join on February 3, 2027.",
            "I will leave on 3rd Feb 2027.",
            "My CTC is 10.48L.",
            "Currently at 10.5LPA.",
            "My notice is 30d.",
            "I expect 1.1L per month.",
            "I identify as Straight.",
            "Gender: Male",
            "I live in Hinjewadi.",
        ):
            res = verify_text_grounding(leak_msg, channel="qa")
            self.assertFalse(res["is_grounded"], f"Expected PII leak caught for {leak_msg!r}, got {res}")
        for msg in (
            "I have built Kafka pipelines.",
            "I built apps in Angular.",
            "I manage infra with Terraform.",
            "I write services in Go.",
        ):
            r = verify_text_grounding(msg, channel="qa")
            self.assertFalse(r["is_grounded"], f"Expected ungrounded for {msg!r}, got {r}")
        # Ensure benign phrases are NOT falsely flagged
        self.assertTrue(verify_text_grounding("Happy to go through the architecture in the next round.", channel="qa")["is_grounded"])
        self.assertTrue(verify_text_grounding("I can deliver an MVP in 30 days.", channel="qa")["is_grounded"])
        self.assertTrue(verify_text_grounding("I built a male/female classifier.", channel="qa")["is_grounded"])
        self.assertTrue(verify_text_grounding("I upgraded Python to 10.5 or Node 20.", channel="qa")["is_grounded"])
        self.assertTrue(verify_text_grounding("I gave a straight answer to the product team.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("I have 1 month left at my current company.", channel="qa")["is_grounded"])
        self.assertFalse(verify_text_grounding("Looking for 110k/month.", channel="qa")["is_grounded"])

    def test_email_generator_wraps_only_untrusted_input_in_xml(self):
        from unittest.mock import patch
        from llm.models import LLMResponse
        from email_generator.generator import generate_email

        captured: list[str] = []

        def _fake_complete(req):
            captured.append(req.prompt)
            return LLMResponse(
                text='{"company":"Acme","role":"AI Engineer","recruiter_name":null,"has_jd":true,"subject":"Application for AI Engineer","body":"I built LangGraph workflows at Infosys."}',
                provider="mock",
                model="mock",
                key_index=0,
                latency_ms=1.0,
            )

        with patch("email_generator.generator.complete_llm", side_effect=_fake_complete):
            generate_email(raw_input="Role: AI Engineer\nCompany: Acme\nPython, LangGraph, FastAPI.")

        self.assertEqual(len(captured), 1)
        prompt = captured[0]
        self.assertIn("<pasted_input>", prompt)
        before_tag = prompt.split("<pasted_input>")[0]
        self.assertIn("RELEVANT CANDIDATE PROFILE", before_tag)
        self.assertIn("TARGET ROLE TRACK", before_tag)

    def test_example_templates_and_forbidden_primary_signals(self):
        import re
        from profile_store.schema_check import validate_against_schema
        from utils.profile_parser import get_resume_track_specs

        root = get_profile_root()
        bundle = load_profile_bundle()
        # ALL 8 core *.example.json + job_rules.example.json must pass their Draft 2020-12 schema with 0 errors
        example_files = [(p, p.name.replace(".example.json", "")) for p in sorted((root / "core").glob("*.example.json"))]
        example_files.append((root / "rules" / "job_rules.example.json", "job_rules"))
        for ex_path, schema_key in example_files:
            schema = json.loads((root / "schemas" / f"{schema_key}.schema.json").read_text(encoding="utf-8"))
            data = json.loads(ex_path.read_text(encoding="utf-8"))
            errs = validate_against_schema(data, schema, label=ex_path.name)
            self.assertEqual(errs, [], f"Schema errors in {ex_path.name}: {errs}")
            raw = ex_path.read_text(encoding="utf-8")
            self.assertNotIn(bundle.identity.email, raw)
            self.assertNotIn(bundle.identity.phone.national, raw)
            if bundle.private.date_of_birth:
                self.assertNotIn(bundle.private.date_of_birth, raw)

        jr_ex = json.loads((root / "rules" / "job_rules.example.json").read_text(encoding="utf-8"))
        self.assertNotIn("Infosys", json.dumps(jr_ex))
        self.assertNotIn("110000", json.dumps(jr_ex))

        # Auto-apply current-location routing (expand dynamic regex templates from profile!)
        from profile_store.validator import _expand_rule_pattern_for_check
        def _first_match(q: str) -> str | None:
            for r in bundle.auto_apply_rules.rules:
                if re.search(_expand_rule_pattern_for_check(r.pattern, bundle), q, re.IGNORECASE):
                    return r.id
            return None

        self.assertEqual(_first_match("Are you currently located in Pune?"), "geo_current_city_state")
        self.assertEqual(_first_match("Are you currently located in Delhi?"), "geo_current_other_location")
        self.assertEqual(_first_match("Are you based in Bangalore?"), "geo_current_other_location")
        self.assertEqual(_first_match("Do you reside in Mumbai?"), "geo_current_other_location")
        self.assertNotEqual(_first_match("Are you based in India?"), "geo_current_other_location")
        self.assertNotEqual(_first_match("Where are you currently located?"), "generic_experience_claim_check")
        self.assertEqual(_first_match("Have you ever worked with us before?"), "decl_former_employee")

        specs = get_resume_track_specs()
        self.assertIn("spring boot", specs["AI"]["forbidden_primary_signals"])
        self.assertIn("langgraph", specs["MERN"]["forbidden_primary_signals"])
        self.assertIn("fastapi", specs["Java"]["forbidden_primary_signals"])

        self.assertIsNotNone(bundle.job_rules.location_catalog)
        self.assertIn("pune", bundle.job_rules.location_catalog.india_cities)

    def test_role_classifier_and_selector_hot_reload(self):
        from shared.role_classifier import _sync_classifier_profile, evaluate_location_fit
        from agents.resume_selection.selector import _sync_selector_profile

        real_root = get_profile_root()
        old_env = os.environ.get("JOBORA_PROFILE_DIR")
        with tempfile.TemporaryDirectory() as tmp:
            cloned = Path(tmp) / "profile"
            shutil.copytree(real_root, cloned)
            try:
                os.environ["JOBORA_PROFILE_DIR"] = str(cloned)
                clear_profile_cache()
                _sync_classifier_profile()
                _sync_selector_profile()
                # Change preferred_cities to only ["chennai"] and verify role_classifier updates live
                pref_path = cloned / "core" / "preferences.json"
                pdata = json.loads(pref_path.read_text(encoding="utf-8"))
                pdata["locations"]["preferred_cities"] = ["chennai"]
                pref_path.write_text(json.dumps(pdata, indent=2), encoding="utf-8")
                res = evaluate_location_fit("Chennai", category="Java")
                self.assertEqual(res["status"], "PREFERRED")
                res_pune = evaluate_location_fit("Pune", category="Java")
                self.assertEqual(res_pune["status"], "STRETCH")
            finally:
                if old_env is None:
                    os.environ.pop("JOBORA_PROFILE_DIR", None)
                else:
                    os.environ["JOBORA_PROFILE_DIR"] = old_env
                clear_profile_cache()
                _sync_classifier_profile()
                _sync_selector_profile()

    def test_prompt_builders_render_without_attribute_errors(self):
        from agents.eligibility.prompts import get_eligibility_prompt, get_structuring_prompt
        from agents.resume_matching.prompts import get_resume_matching_prompt
        from agents.resume_optimization.prompts import (
            get_one_page_content_condense_prompt,
            get_resume_rules_repair_prompt,
            get_resume_slot_optimization_prompt,
        )
        from agents.resume_selection.prompts import get_resume_selection_prompt
        from shared.resume_models import ResumeMatchEvaluation

        jd = {
            "role": "Software Engineer",
            "required_core_skills": ["Python", "FastAPI"],
            "location": "Pune",
            "employment_type": "Full-time",
        }
        p_struct = get_structuring_prompt("Build APIs in Python and FastAPI.", job_role="Software Engineer", company="Acme")
        self.assertIn("EXTRACTION RULES", p_struct)

        p_elig = get_eligibility_prompt(jd, "Profile text", job_role="Software Engineer", company="Acme")
        self.assertIn("ALLOWED: Full-Time", p_elig)
        self.assertIn("Internship", p_elig)
        self.assertIn("Part-Time", p_elig)
        self.assertIn("Contract", p_elig)
        self.assertIn("Freelance", p_elig)

        p_sel = get_resume_selection_prompt(jd, "AI / MERN / Java summaries", job_role="Software Engineer", role_category="AI")
        self.assertIn("fit_resume", p_sel)

        p_match = get_resume_matching_prompt("AI", "Resume text", jd, {})
        self.assertIn("EVIDENCE & CALIBRATION RULES", p_match)

        ev = ResumeMatchEvaluation(
            matching_score=80.0,
            shortlisting_chances="MEDIUM",
            selection_probability=70.0,
            summary="Solid match.",
        )
        tpl = {"section_order": ["SKILLS", "WORK EXPERIENCE", "PROJECTS", "ACHIEVEMENTS", "EDUCATION"], "headline": "AI Engineer", "skills": [], "experience": [], "achievements": [], "projects": []}
        p_opt = get_resume_slot_optimization_prompt("AI", tpl, jd, ev, "Profile truth")
        self.assertIn("1-PAGE BUDGET", p_opt)

        p_cond = get_one_page_content_condense_prompt(tpl, page_count=2)
        self.assertIn("<= 145 chars", p_cond)
        self.assertIn("<= 185 chars", p_cond)

        p_rep = get_resume_rules_repair_prompt("\\documentclass{article}", ["Sample violation"])
        self.assertIn("Sample violation", p_rep)

    def test_dynamic_employment_type_blacklist_and_work_modes(self):
        from agents.eligibility.filters import apply_hard_filters
        from agents.eligibility.triage import pre_llm_triage
        from shared.role_classifier import evaluate_location_fit

        # Blacklist enforced at BOTH triage and hard filter layers
        self.assertIsNotNone(pre_llm_triage("Software Engineer", "Build APIs in Python", company="Infosys"))
        bf = apply_hard_filters({"role": "Software Engineer", "required_core_skills": ["Python"]}, company="TCS")
        self.assertTrue(bf["override"])
        self.assertEqual(bf["eligible"], "NO")

        # Employment type dynamically follows preferences.employment_types
        self.assertIsNotNone(pre_llm_triage("Software Engineer Intern", "Build React UI"))
        hf_intern = apply_hard_filters({"role": "Software Engineer", "employment_type": "Internship", "required_core_skills": ["React"]})
        self.assertTrue(hf_intern["override"])
        self.assertEqual(hf_intern["eligible"], "NO")

        # Blocked city with hybrid/occasional remote must NOT bypass explicit_no_cities
        loc_kochi = evaluate_location_fit("Kochi (Hybrid, occasional remote)", category="AI")
        self.assertEqual(loc_kochi["status"], "REJECT")

        # Unpaid role rejected when accepts_unpaid=false
        hf_unpaid = apply_hard_filters({"role": "Full Stack Engineer", "salary": "Unpaid", "required_core_skills": ["React", "Node.js"]})
        self.assertTrue(hf_unpaid["override"])
        self.assertEqual(hf_unpaid["eligible"], "NO")

        # Changing preferences.employment_types to include Internship dynamically allows Internship!
        real_root = get_profile_root()
        old_env = os.environ.get("JOBORA_PROFILE_DIR")
        with tempfile.TemporaryDirectory() as tmp:
            cloned = Path(tmp) / "profile"
            shutil.copytree(real_root, cloned)
            try:
                os.environ["JOBORA_PROFILE_DIR"] = str(cloned)
                clear_profile_cache()
                pref_path = cloned / "core" / "preferences.json"
                pdata = json.loads(pref_path.read_text(encoding="utf-8"))
                pdata["employment_types"] = ["Full-Time", "Internship"]
                pref_path.write_text(json.dumps(pdata, indent=2), encoding="utf-8")
                self.assertIsNone(pre_llm_triage("Software Engineer Intern", "Build React UI"))
                hf_allowed = apply_hard_filters({"role": "Software Engineer", "employment_type": "Internship", "required_core_skills": ["React", "Node.js", "TypeScript"]})
                self.assertFalse(hf_allowed["override"])
            finally:
                if old_env is None:
                    os.environ.pop("JOBORA_PROFILE_DIR", None)
                else:
                    os.environ["JOBORA_PROFILE_DIR"] = old_env
                clear_profile_cache()

    def test_hot_reload_detects_profile_change(self):
        real_root = get_profile_root()
        old_env = os.environ.get("JOBORA_PROFILE_DIR")
        with tempfile.TemporaryDirectory() as tmp:
            cloned = Path(tmp) / "profile"
            shutil.copytree(real_root, cloned)
            try:
                os.environ["JOBORA_PROFILE_DIR"] = str(cloned)
                clear_profile_cache()
                b1 = load_profile_bundle()
                id_path = cloned / "core" / "identity.json"
                data = json.loads(id_path.read_text(encoding="utf-8"))
                data["resume_download_filename"] = "UpdatedName.pdf"
                id_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
                b2 = load_profile_bundle()
                self.assertEqual(b2.identity.resume_download_filename, "UpdatedName.pdf")
                self.assertNotEqual(b1.profile_hash, b2.profile_hash)
            finally:
                if old_env is None:
                    os.environ.pop("JOBORA_PROFILE_DIR", None)
                else:
                    os.environ["JOBORA_PROFILE_DIR"] = old_env
                clear_profile_cache()

    def test_master_template_enforcement_and_drift_detection(self):
        from agents.resume_optimization.rules_validator import (
            extract_formatting_skeleton,
            validate_latex_against_rules,
        )
        from agents.resume_optimization.template import apply_master_template_shell
        from profile_store import get_all_resume_template_paths, get_master_resume_template_path

        master_path = get_master_resume_template_path()
        self.assertTrue(master_path.is_file(), f"Missing master template: {master_path}")
        master_tex = master_path.read_text(encoding="utf-8")
        master_skel = extract_formatting_skeleton(master_tex)

        tpl_paths = get_all_resume_template_paths()
        self.assertGreaterEqual(len(tpl_paths), 1)
        for tid, p in tpl_paths.items():
            tex = p.read_text(encoding="utf-8")
            self.assertEqual(extract_formatting_skeleton(tex), master_skel, f"Track '{tid}' preamble drifted from master_template.tex")
            ok, issues = validate_latex_against_rules(tex)
            self.assertTrue(ok, f"Track '{tid}' failed validation: {issues}")

        # Mutate a cloned track template's margin and verify validator + rules_validator catch drift,
        # and apply_master_template_shell() restores parity cleanly.
        real_root = get_profile_root()
        old_env = os.environ.get("JOBORA_PROFILE_DIR")
        with tempfile.TemporaryDirectory() as tmp:
            cloned = Path(tmp) / "profile"
            shutil.copytree(real_root, cloned)
            try:
                os.environ["JOBORA_PROFILE_DIR"] = str(cloned)
                clear_profile_cache()
                first_tid, first_tpl = next(iter(get_all_resume_template_paths().items()))
                orig_tex = first_tpl.read_text(encoding="utf-8")
                drifted_tex = orig_tex.replace("0.35in", "0.55in", 1)
                first_tpl.write_text(drifted_tex, encoding="utf-8")

                v_res = validate_profile()
                self.assertFalse(v_res["ok"])
                self.assertTrue(
                    any("master template" in e.lower() for e in v_res["errors"]),
                    f"Expected master template drift error, got {v_res['errors']}",
                )
                r_ok, r_issues = validate_latex_against_rules(drifted_tex)
                self.assertFalse(r_ok)
                self.assertTrue(
                    any("master template" in e.lower() for e in r_issues),
                    f"Expected rules_validator master template error, got {r_issues}",
                )

                # Restoring via apply_master_template_shell brings it back into full parity
                restored_tex = apply_master_template_shell(drifted_tex)
                self.assertEqual(extract_formatting_skeleton(restored_tex), master_skel)
                r_ok2, r_issues2 = validate_latex_against_rules(restored_tex)
                self.assertTrue(r_ok2, f"Restored resume still failed rules: {r_issues2}")
            finally:
                if old_env is None:
                    os.environ.pop("JOBORA_PROFILE_DIR", None)
                else:
                    os.environ["JOBORA_PROFILE_DIR"] = old_env
                clear_profile_cache()

    def test_dynamic_resume_count_and_custom_track(self):
        from agents.resume_selection.prompts import get_resume_selection_prompt
        from agents.resume_selection.selector import _sync_selector_profile, select_resume_deterministically
        from profile_store import get_all_resume_template_paths, get_master_resume_template_path
        from question_answering.jd_processor import _infer_domain_from_skills
        from shared.job_parsing import (
            get_role_category_priority,
            get_valid_resumes,
            get_valid_role_categories,
        )
        from shared.role_classifier import _sync_classifier_profile, classify_job_role

        real_root = get_profile_root()
        old_env = os.environ.get("JOBORA_PROFILE_DIR")
        with tempfile.TemporaryDirectory() as tmp:
            cloned = Path(tmp) / "profile"
            shutil.copytree(real_root, cloned)
            try:
                os.environ["JOBORA_PROFILE_DIR"] = str(cloned)
                clear_profile_cache()

                # Copy an existing valid track template (which matches master_template.tex) as a 4th resume track
                ai_tpl = cloned / "templates" / "resume" / "ai.tex"
                py_tpl = cloned / "templates" / "resume" / "python.tex"
                py_tpl.write_text(ai_tpl.read_text(encoding="utf-8"), encoding="utf-8")

                tracks_file = cloned / "rules" / "tracks.json"
                tdata = json.loads(tracks_file.read_text(encoding="utf-8"))
                tdata["tracks"]["Python"] = {
                    **json.loads(json.dumps(tdata["tracks"]["Java"])),
                    "id": "Python",
                    "display_name": "Python Backend",
                    "priority": 4,
                    "resume_template": "templates/resume/python.tex",
                    "default_headline": "Python Backend Engineer | FastAPI | Pune, India",
                    "target_roles": ["Python Backend Engineer", "Django Developer", "FastAPI Engineer"],
                    "tech_family_keywords": ["python", "django", "fastapi", "celery", "sqlalchemy"],
                    "signals": {
                        "title_regex": "\\b(?:python|django|fastapi)\\s+(?:backend\\s+)?(?:engineer|developer)\\b",
                        "resp_regex": "\\b(?:build|design|develop)\\s+[^.;\\n]{0,40}(?:django|fastapi|celery)\\b",
                        "core_keywords": ["python", "django", "fastapi", "celery", "sqlalchemy"],
                        "support_keywords": ["pytest", "pydantic"],
                    },
                }
                tracks_file.write_text(json.dumps(tdata, indent=2), encoding="utf-8")
                clear_profile_cache()
                _sync_classifier_profile()
                _sync_selector_profile()

                self.assertTrue(get_master_resume_template_path().is_file())
                v_res = validate_profile()
                self.assertTrue(v_res["ok"], f"4-track profile failed validation: {v_res['errors']}")

                valid_resumes = get_valid_resumes()
                self.assertEqual(len(valid_resumes), 4)
                self.assertIn("Python", valid_resumes)
                self.assertIn("Python", get_valid_role_categories())
                self.assertEqual(get_role_category_priority()["Python"], 4)
                self.assertEqual(len(get_all_resume_template_paths()), 4)

                py_jd = {
                    "role": "Python Backend Engineer",
                    "domain": "Python Backend",
                    "required_core_skills": ["Python", "Django", "FastAPI", "Celery", "PostgreSQL"],
                    "responsibilities": ["Build REST APIs with Django and FastAPI"],
                    "location": "Pune",
                }
                prompt = get_resume_selection_prompt(py_jd, "Summaries", job_role="Python Backend Engineer", role_category="Python")
                self.assertIn("4", prompt)
                self.assertIn("Python Backend", prompt)
                self.assertIn('"Python"', prompt)

                sel_primary, sel_secondary = select_resume_deterministically(py_jd, role_category="Python")
                self.assertEqual(sel_primary, "Python")
                self.assertNotEqual(sel_secondary, "Python")

                cls_res = classify_job_role(py_jd, job_role="Python Backend Engineer")
                self.assertEqual(cls_res["category"], "Python")
                self.assertIn("Python", cls_res["scores"])

                inferred = _infer_domain_from_skills("Python Backend Engineer", ["Python", "Django", "Celery"], "django fastapi")
                self.assertEqual(inferred, "Python Backend")
            finally:
                if old_env is None:
                    os.environ.pop("JOBORA_PROFILE_DIR", None)
                else:
                    os.environ["JOBORA_PROFILE_DIR"] = old_env
                clear_profile_cache()
                _sync_classifier_profile()
                _sync_selector_profile()


if __name__ == "__main__":
    unittest.main()
