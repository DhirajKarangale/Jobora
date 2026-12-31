"""Comprehensive scenario tests for the chat-based Profile Management engine (isolated tmp profile)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

AI_SRC = Path(__file__).resolve().parents[1] / "src"
if str(AI_SRC) not in sys.path:
    sys.path.insert(0, str(AI_SRC))

from profile_chat.agent import (
    _CANCEL_RE,
    _CONFIRM_RE,
    _FAKE_COMPLETION_RE,
    _find_latest_pending_proposal,
    process_profile_chat_message,
)
from profile_chat.context import build_profile_chat_context
from profile_chat.executor import apply_change_plan
from profile_chat.impact import expand_and_sync_operations
from profile_chat.operations import (
    PlannedLLMOutput,
    ProfileOperation,
    classify_operation_sensitivity,
    compute_confirmation_requirement,
    is_allowed_profile_path,
    is_allowed_resume_path,
)
from profile_store.loader import load_profile_bundle


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@pytest.fixture()
def temp_profile_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "profile"
    meta = {"id": "test", "status": "verified", "last_verified": "2026-01-01", "source": "unit_test"}

    _write_json(
        root / "manifest.json",
        {
            "schema_version": "1.0.0",
            "profile_id": "test",
            "files": {
                "core": {
                    "identity": "core/identity.json",
                    "private": "core/private.json",
                    "experience": "core/experience.json",
                    "projects": "core/projects.json",
                    "skills": "core/skills.json",
                    "education": "core/education.json",
                    "achievements": "core/achievements.json",
                    "preferences": "core/preferences.json",
                },
                "rules": {
                    "job_rules": "rules/job_rules.json",
                    "tracks": "rules/tracks.json",
                    "auto_apply_rules": "rules/auto_apply_rules.json",
                    "communication_rules": "rules/communication_rules.json",
                    "resume_layout_rules": "rules/resume_layout_rules.json",
                    "resume_creation_rules_md": "rules/resume_creation_rules.md",
                    "workflow_policies": "rules/workflow_policies.json",
                },
                "templates": {"master_template": "templates/resume/master_template.tex"},
                "generated": {"profile_summary_md": "generated/profile_summary.md"},
            },
            "schemas": {},
        },
    )

    _write_json(
        root / "core/identity.json",
        {
            "meta": meta,
            "display_name": "Alex Example",
            "preferred_first_name": "Alex",
            "initials": "AE",
            "email": "old@example.test",
            "secondary_email": None,
            "phone": {
                "country_code": "+91",
                "national": "9000000001",
                "e164": "+919000000001",
                "display_hyphenated": "+91-9000000001",
                "display_spaced": "+91 9000000001",
            },
            "links": {
                "linkedin": {
                    "url": "https://www.linkedin.com/in/alex-example/",
                    "display": "linkedin.com/in/alex-example",
                    "label": "LinkedIn",
                    "include_in_resume_header": True,
                    "include_in_email_signature": True,
                },
                "portfolio": {
                    "url": "https://alex.example.test",
                    "display": "alex.example.test",
                    "label": "Portfolio",
                    "include_in_resume_header": True,
                    "include_in_email_signature": True,
                },
            },
            "current_location": {
                "city": "Pune",
                "state": "Maharashtra",
                "country": "India",
                "display": "Pune, India",
                "region_display": "Pune, Maharashtra, India",
            },
            "resume_download_filename": "Alex_Resume.pdf",
            "summary": {"master": "Engineer.", "short_neutral": "Engineer."},
        },
    )

    eeo_field = {"value": None, "default_action": "prefer_not_to_say", "preferred_options": []}
    _write_json(
        root / "core/private.json",
        {
            "meta": meta,
            "legal_name": "Alex Example",
            "date_of_birth": None,
            "address": {"line1": None, "city": "Pune", "state": "Maharashtra", "postal_code": None, "country": "India"},
            "compensation_current": {
                "currency": "INR",
                "annual_ctc_inr": 1000000,
                "fixed_inr": 900000,
                "variable_inr": 100000,
                "monthly_in_hand_inr": 70000,
            },
            "availability": {
                "currently_employed": True,
                "serving_notice": True,
                "notice_period_days": 30,
                "is_immediate_joiner": False,
                "last_working_day": "2027-02-01",
            },
            "eeo_demographics": {
                "gender": eeo_field,
                "pronouns": eeo_field,
                "race_ethnicity": eeo_field,
                "sexual_orientation": eeo_field,
                "veteran_status": eeo_field,
                "disability_status": eeo_field,
                "hispanic_latino": eeo_field,
            },
            "declarations": {"work_authorized_countries": ["India"]},
            "portal_accounts": {"cutshort_matches_for_id": None, "default_application_source": None},
            "sharing_policy": {
                "expose_to_qa": {
                    "expected_ctc": True,
                    "current_city": True,
                    "current_ctc": False,
                    "notice_period": False,
                    "last_working_day": False,
                    "address": False,
                    "date_of_birth": False,
                    "eeo_demographics": False,
                },
                "expose_to_email": False,
                "expose_to_frontend": False,
            },
        },
    )

    _write_json(
        root / "core/experience.json",
        {
            "meta": meta,
            "roles": [
                {
                    "id": "role_current",
                    "company": "Acme Corp",
                    "base_title": "Software Engineer",
                    "role_variants_allowed": ["Software Engineer"],
                    "employment_type": "full_time",
                    "is_internship": False,
                    "yoe_weight": 1.0,
                    "start_date": "2024-01",
                    "end_date": None,
                    "is_current": True,
                    "location": "Pune",
                    "resume_location": "Pune, India",
                    "summary_default": "Built backend services.",
                    "track_specializations": [],
                    "track_tags": ["main"],
                    "status": "verified",
                    "last_verified": "2026-01-01",
                    "source": "unit_test",
                    "systems": [
                        {
                            "id": "sys_api",
                            "name": "API Gateway",
                            "overview": "Core API",
                            "tech_stack_labels": ["Python"],
                            "skill_ids": ["sk_python", "sk_legacy"],
                            "track_tags": ["main"],
                            "bullets": [
                                {
                                    "id": "b1",
                                    "text": "Reduced latency by 30%.",
                                    "skill_ids": ["sk_legacy"],
                                    "metric_refs": ["latency_cut"],
                                }
                            ],
                            "evidence_blocks": [],
                        }
                    ],
                }
            ],
        },
    )
    _write_json(
        root / "core/projects.json",
        {
            "meta": meta,
            "projects": [
                {
                    "id": "proj_alpha",
                    "title": "Alpha App",
                    "subtitle": "Web app",
                    "date_label": "2025",
                    "year": "2025",
                    "urls": {"github": "https://github.com/example/alpha"},
                    "primary_url_key": "github",
                    "inline_links": [],
                    "summary": "Demo project.",
                    "default_tech_stack": "React, Python",
                    "highlights": [{"id": "hl1", "text": "Fast search.", "skill_ids": ["sk_legacy"], "metric_refs": []}],
                    "tech_labels": ["React"],
                    "skill_ids": ["sk_python", "sk_legacy"],
                    "metric_refs": [],
                    "track_tags": ["main"],
                    "priority": 1,
                    "status": "verified",
                    "last_verified": "2026-01-01",
                    "source": "unit_test",
                }
            ],
        },
    )
    _write_json(
        root / "core/skills.json",
        {
            "meta": meta,
            "categories": [{"id": "lang", "title": "Languages", "lines": ["Python"]}],
            "owned_skills": [
                {
                    "id": "sk_python",
                    "canonical": "Python",
                    "category": "lang",
                    "aliases": ["py"],
                    "evidence_level": "production",
                    "evidence_refs": [],
                    "track_tags": ["main"],
                },
                {
                    "id": "sk_legacy",
                    "canonical": "LegacyLib",
                    "category": "lang",
                    "aliases": [],
                    "evidence_level": "project",
                    "evidence_refs": [],
                    "track_tags": ["main"],
                },
            ],
            "known_non_owned_skills": ["Rust", "Go"],
            "skill_aliases": {},
            "strict_synonyms": {},
            "adjacent_tech_groups": [],
            "umbrella_evidence_map": {},
            "semantic_concept_clusters": {},
            "industry_domain_terms": {},
            "tech_families": {},
            "generic_supporting_skills": [],
            "jd_skill_catalog": [],
        },
    )
    _write_json(
        root / "core/education.json",
        {
            "meta": meta,
            "entries": [
                {
                    "id": "edu1",
                    "degree_full": "B.Tech in Computer Science",
                    "degree_short": "B.Tech",
                    "degree_level": "bachelor",
                    "field_of_study": "Computer Science",
                    "field_options": ["CS"],
                    "institution": "Test Institute",
                    "university": "Test University",
                    "university_aliases": [],
                    "location": "Pune",
                    "start_date": "2020-08",
                    "end_date": "2024-06",
                    "grade": {"scale": 10.0, "value": 8.5, "display": "8.5/10"},
                    "is_premier_institute": False,
                    "degree_options": ["B.Tech"],
                    "status": "verified",
                    "last_verified": "2026-01-01",
                    "source": "unit_test",
                }
            ],
        },
    )
    _write_json(
        root / "core/achievements.json",
        {
            "meta": meta,
            "superseded_metrics": [],
            "metrics": {
                "latency_cut": {
                    "value": 30,
                    "display": "30%",
                    "anchor_tokens": ["30%"],
                    "last_verified": "2026-01-01",
                    "source": "unit_test",
                }
            },
            "signature_highlights": [],
            "items": [
                {
                    "id": "ach_1",
                    "kind": "award",
                    "title": "Demo Award",
                    "issuer": "Org",
                    "year": "2025",
                    "participation_level": "winner",
                    "text": "Won R&D prize with 30% speedup.",
                    "metric_refs": ["latency_cut"],
                    "track_tags": ["main"],
                    "links": [],
                    "highlight_priority": 1,
                    "resume_include": True,
                    "email_include": True,
                    "status": "verified",
                    "last_verified": "2026-01-01",
                    "source": "unit_test",
                }
            ],
        },
    )
    _write_json(
        root / "core/preferences.json",
        {
            "meta": meta,
            "employment_types": ["full_time"],
            "work_modes": {"preferred": "hybrid", "remote_india": True, "remote_international": False, "hybrid": True, "onsite": True},
            "locations": {
                "preferred_cities": ["pune"],
                "open_to_anywhere_in_india": True,
                "willing_to_relocate_india": True,
                "allowed_non_india_remote": False,
                "explicit_no_cities": ["chennai"],
                "explicit_no_states": [],
            },
            "compensation_preference": {"accepts_unpaid": False, "note": "Paid only"},
            "likes": [],
            "dislikes": [],
        },
    )
    _write_json(
        root / "rules/job_rules.json",
        {
            "meta": meta,
            "experience_policy": {"hard_ceiling_years": 4, "buffer_years": 1, "pre_llm_yoe_cutoff": 4, "pre_llm_yoe_max": 5},
            "seniority_hard_reject": [],
            "ai_relaxable_seniority_titles": [],
            "compatible_domains": [],
            "incompatible_domains": [],
            "incompatible_primary_stacks": [],
            "core_skill_match_min_ratio": 0.4,
            "employment_type_catalog": {"full_time": {"category": "permanent", "aliases": ["full-time"]}},
            "blacklisted_companies": [],
            "pre_llm_triage": {"hard_skip_title_patterns": []},
            "classifier_rules": {
                "non_target_title_patterns": [],
                "off_target_stacks": [],
                "hard_discipline_override_stacks": [],
                "non_mern_java_py_stacks": [],
                "override_guards": {},
            },
            "portal_search": {
                "expected_ctc": {
                    "currency": "INR",
                    "lpa_min": 12,
                    "lpa_max": 16,
                    "annual_min_inr": 1200000,
                    "annual_max_inr": 1600000,
                    "display_range_qa": "12 to 16 LPA",
                },
                "cutshort": {"min_salary_inr": 1500000, "salary_currency": "INR", "min_exp": 1, "max_exp": 4, "role_type": "full_time"},
            },
        },
    )
    _write_json(
        root / "rules/tracks.json",
        {
            "meta": meta,
            "fallback_track": "main",
            "tracks": {
                "main": {
                    "id": "main",
                    "display_name": "Main Track",
                    "priority": 1,
                    "resume_template": "templates/resume/main.tex",
                    "default_headline": "Software Engineer",
                    "experience_policy": {
                        "experience_hard_ceiling_years": 4,
                        "experience_senior_range_min": 2,
                        "experience_senior_range_max": 4,
                        "stretch_exp_threshold": 3,
                        "core_skill_match_min_ratio": 0.4,
                        "single_incompatible_min_ratio": 0.5,
                    },
                    "location_policy": {
                        "allow_non_india_location": False,
                        "allow_other_india_cities": True,
                        "other_india_city_is_stretch": False,
                    },
                    "allow_contract": False,
                    "allow_stretch_seniority_titles": False,
                    "flexible_adjacent_stacks": [],
                    "flexible_domains": [],
                    "target_roles": [],
                    "signals": {},
                    "preferred_subsystems": [],
                    "preferred_projects": ["proj_alpha"],
                    "preferred_achievements": ["ach_1"],
                    "tech_family_label": "Fullstack",
                    "tech_family_keywords": [],
                    "default_proof_link_ids": ["proj_alpha"],
                    "forbidden_primary_signals": [],
                }
            },
        },
    )
    _write_json(
        root / "rules/auto_apply_rules.json",
        {
            "meta": meta,
            "unmatched_policy": "manual_review",
            "rules": [
                {
                    "id": "availability_notice_period_days",
                    "category": "availability",
                    "pattern": "notice\\s*period",
                    "verification_policy": "verified_fact",
                    "value_ref": "private.availability.notice_period_days",
                    "preferred_options": ["Immediate", "30 days"],
                },
                {
                    "id": "availability_serving_notice",
                    "category": "availability",
                    "pattern": "serving\\s*notice",
                    "verification_policy": "verified_fact",
                    "value_ref": "private.availability.serving_notice",
                    "preferred_options": ["Yes", "Currently serving notice period", "Serving notice period", "Yes, serving notice period"],
                },
            ],
        },
    )
    _write_json(
        root / "rules/communication_rules.json",
        {
            "meta": meta,
            "email": {
                "signature_template": "Best,\nAlex",
                "signature_link_order": ["linkedin"],
                "banned_phrases": [],
                "max_profile_chars": 4000,
                "max_jd_chars": 4000,
                "word_range": [60, 140],
                "max_bold_phrases": 3,
                "max_achievements": 2,
                "subject_word_range": [4, 10],
            },
            "qa": {
                "banned_phrases": [],
                "expected_ctc_format": "{lpa_min} to {lpa_max} LPA",
                "missing_field_fallback": "N/A",
                "restricted_field_fallback": "N/A",
                "max_history_turns": 6,
            },
            "sharing_policy": {
                "expose_to_qa": [],
                "expose_to_email": [],
                "expose_to_resume": [],
                "expose_to_frontend": [],
                "expose_to_auto_apply": [],
                "never_expose_to_llm": [],
            },
            "plain_english_replacements": [],
        },
    )
    _write_json(
        root / "rules/resume_layout_rules.json",
        {
            "meta": meta,
            "template_style": "default",
            "master_template": "templates/resume/master_template.tex",
            "required_section_order": [],
            "recommended_section_order": [],
            "bounds": {
                "headline_max_chars": 100,
                "pdftitle_max_chars": 100,
                "summary_max_chars": 300,
                "achievement_max_chars": 200,
                "tech_stack_max_chars": 120,
                "skill_rows_min": 1,
                "skill_rows_max": 6,
                "skill_words_min": 1,
                "skill_words_max": 30,
                "primary_role_bullets_min": 1,
                "primary_role_bullets_max": 8,
                "internship_bullets_count": 2,
                "achievements_min": 0,
                "achievements_max": 6,
                "projects_min": 1,
                "projects_max": 4,
                "project_bullets_min": 1,
                "project_bullets_max": 4,
                "target_pages": 1,
            },
            "safety": {"forbidden_visible_chars": "", "forbidden_macros": []},
            "layout_tightening_levels": [],
            "condensation_order": [],
            "internship_inclusion_policy": {"min_jd_years": 0, "keywords": []},
            "section_rules": {},
            "default_lengths": {"PageMarginX": "0.35in"},
        },
    )
    (root / "rules/resume_creation_rules.md").write_text("# Rules\n", encoding="utf-8")
    _write_json(
        root / "rules/workflow_policies.json",
        {
            "meta": meta,
            "resume_creation": {
                "enable_resume_creation": True,
                "require_direct_apply_link": False,
                "reuse_existing_resumes": True,
                "process_ineligible_resumes": False,
                "ignored_resume_apply_domains": [],
                "auto_accept_match_score": 85.0,
            },
            "reuse_thresholds": {
                "direct_reuse_threshold": 0.9,
                "llm_shortlist_threshold": 0.8,
                "llm_suitable_min_score": 80.0,
            },
            "portal_automation": {
                "instahyre_apply_limit": 10,
                "linkedin_auto_apply_enabled": False,
                "naukri_skip_external_apply": True,
                "job_portal_pagination": 2,
                "max_concurrent_portals": 2,
                "wait_time_ms": 1000,
                "wait_time_auto_apply_ms": 1000,
                "enabled_portals": [],
                "portal_domains": [],
            },
            "staleness_thresholds": {"max_verified_age_days": 180, "warn_lwd_days_before": 14},
        },
    )

    tpl = (
        r"\documentclass{article}"
        "\n\\newlength{\\PageMarginX} \\setlength{\\PageMarginX}{0.35in}\n"
        r"\begin{document}"
        "\nAlex Example | Pune, India | old@example.test | +91-9000000001\n"
        "https://www.linkedin.com/in/alex-example/ | https://alex.example.test\n"
        "B.Tech in Computer Science | 8.5/10\n"
        r"\subsection{\href{https://github.com/example/alpha}{\underLine{Alpha App}} \normalfont\small (2025) - React, Python}"
        "\nWon R\\&D prize with 30\\% speedup.\n"
        r"\end{document}"
    )
    (root / "templates/resume").mkdir(parents=True, exist_ok=True)
    (root / "generated").mkdir(parents=True, exist_ok=True)
    (root / "templates/resume/master_template.tex").write_text(tpl, encoding="utf-8")
    (root / "templates/resume/main.tex").write_text(tpl, encoding="utf-8")
    (root / "generated/profile_summary.md").write_text("# Old Summary\n", encoding="utf-8")

    monkeypatch.setenv("JOBORA_PROFILE_DIR", str(root))
    load_profile_bundle(force_reload=True)
    return root


def test_path_allowlist_and_traversal_guards():
    assert is_allowed_profile_path("core/private.json") == (True, True, "json")
    assert is_allowed_profile_path("templates/resume/ai.tex") == (True, True, "latex")
    assert is_allowed_profile_path("schemas/identity.schema.json") == (True, False, "json")
    assert is_allowed_profile_path("../backend/.env") == (False, False, "invalid")
    assert is_allowed_resume_path("ai/resumes/external/sample.pdf") is True
    assert is_allowed_resume_path("ai/resumes/../secret.pdf") is False


def test_notice_period_zero_sets_immediate_joiner_and_serving_notice_sync(temp_profile_root: Path):
    bundle = load_profile_bundle(force_reload=True)
    # Scenario 1: notice_period_days = "0" (string normalized to int 0) -> is_immediate_joiner = True
    # AND serving_notice = False -> syncs auto_apply_rules.json preferred_options & warns about last_working_day
    ops = [
        ProfileOperation(op="set", file="core/private.json", path="availability.notice_period_days", value="0"),
        ProfileOperation(op="set", file="core/private.json", path="availability.serving_notice", value=False),
    ]
    expanded, refs = expand_and_sync_operations(ops, bundle, temp_profile_root)
    assert any("last_working_day" in r.location for r in refs)

    res = apply_change_plan(expanded, root=temp_profile_root)
    assert res["applied"] is True
    assert res["verification"]["readback_verified"] is True

    priv = json.loads((temp_profile_root / "core/private.json").read_text(encoding="utf-8"))
    assert priv["availability"]["notice_period_days"] == 0
    assert priv["availability"]["is_immediate_joiner"] is True
    assert priv["availability"]["serving_notice"] is False

    aar = json.loads((temp_profile_root / "rules/auto_apply_rules.json").read_text(encoding="utf-8"))
    srv_rule = next(r for r in aar["rules"] if r["id"] == "availability_serving_notice")
    assert "No" in srv_rule["preferred_options"]

    # Scenario 2: notice_period_days = 60 -> is_immediate_joiner = False & strips "Immediate"
    bundle = load_profile_bundle(force_reload=True)
    ops2 = [ProfileOperation(op="set", file="core/private.json", path="availability.notice_period_days", value=60)]
    expanded2, _ = expand_and_sync_operations(ops2, bundle, temp_profile_root)
    res2 = apply_change_plan(expanded2, root=temp_profile_root)
    assert res2["applied"] is True

    priv2 = json.loads((temp_profile_root / "core/private.json").read_text(encoding="utf-8"))
    assert priv2["availability"]["notice_period_days"] == 60
    assert priv2["availability"]["is_immediate_joiner"] is False

    aar2 = json.loads((temp_profile_root / "rules/auto_apply_rules.json").read_text(encoding="utf-8"))
    notice_rule = next(r for r in aar2["rules"] if r["id"] == "availability_notice_period_days")
    assert "Immediate" not in notice_rule["preferred_options"]


def test_salary_expected_ctc_bidirectional_and_comp_3way_solver(temp_profile_root: Path):
    bundle = load_profile_bundle(force_reload=True)
    # Test INR -> LPA reverse sync + configured format ("{lpa_min} to {lpa_max} LPA")
    ops = [
        ProfileOperation(op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.annual_min_inr", value=2000000),
        ProfileOperation(op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.annual_max_inr", value=2500000),
        ProfileOperation(op="set", file="core/private.json", path="compensation_current.annual_ctc_inr", value=1400000),
        ProfileOperation(op="set", file="core/private.json", path="compensation_current.fixed_inr", value=1200000),
    ]
    expanded, _ = expand_and_sync_operations(ops, bundle, temp_profile_root)
    res = apply_change_plan(expanded, root=temp_profile_root)
    assert res["applied"] is True

    jr = json.loads((temp_profile_root / "rules/job_rules.json").read_text(encoding="utf-8"))
    assert jr["portal_search"]["expected_ctc"]["lpa_min"] == 20
    assert jr["portal_search"]["expected_ctc"]["lpa_max"] == 25
    assert jr["portal_search"]["expected_ctc"]["display_range_qa"] == "20 to 25 LPA"

    priv = json.loads((temp_profile_root / "core/private.json").read_text(encoding="utf-8"))
    assert priv["compensation_current"]["variable_inr"] == 200000

    # Cutshort filter conflict warning when expected max drops below cutshort min_salary_inr (1500000)
    bundle = load_profile_bundle(force_reload=True)
    _, refs = expand_and_sync_operations(
        [ProfileOperation(op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.lpa_max", value=13)],
        bundle,
        temp_profile_root,
    )
    assert any("cutshort.min_salary_inr" in r.location and r.severity == "warning" for r in refs)


def test_project_achievement_latex_escape_sync_and_removal(temp_profile_root: Path):
    bundle = load_profile_bundle(force_reload=True)
    ops = [
        ProfileOperation(
            op="update_by_id",
            file="core/projects.json",
            path="projects",
            match_value="proj_alpha",
            value={"title": "Alpha Pro", "default_tech_stack": "React, FastAPI, Python"},
        ),
        ProfileOperation(op="set", file="core/achievements.json", path="metrics.latency_cut.display", value="45%"),
    ]
    expanded, _ = expand_and_sync_operations(ops, bundle, temp_profile_root)
    res = apply_change_plan(expanded, root=temp_profile_root)
    assert res["applied"] is True
    assert res["verification"]["readback_verified"] is True

    master_tex = (temp_profile_root / "templates/resume/master_template.tex").read_text(encoding="utf-8")
    assert "Alpha Pro" in master_tex
    assert "React, FastAPI, Python" in master_tex
    # LaTeX-escaped 30\% MUST be replaced with 45\%!
    assert r"45\%" in master_tex
    assert r"30\%" not in master_tex

    ach = json.loads((temp_profile_root / "core/achievements.json").read_text(encoding="utf-8"))
    assert "30%" in ach["superseded_metrics"]

    # Remove achievement item & project -> cleans tracks.json automatically
    bundle = load_profile_bundle(force_reload=True)
    ops2 = [
        ProfileOperation(op="remove_by_id", file="core/achievements.json", path="items", match_value="ach_1"),
        ProfileOperation(op="remove_by_id", file="core/projects.json", path="projects", match_value="proj_alpha"),
    ]
    expanded2, _ = expand_and_sync_operations(ops2, bundle, temp_profile_root)
    res2 = apply_change_plan(expanded2, root=temp_profile_root)
    assert res2["applied"] is True

    tracks = json.loads((temp_profile_root / "rules/tracks.json").read_text(encoding="utf-8"))
    assert "ach_1" not in tracks["tracks"]["main"]["preferred_achievements"]
    assert "proj_alpha" not in tracks["tracks"]["main"]["default_proof_link_ids"]
    assert "proj_alpha" not in tracks["tracks"]["main"]["preferred_projects"]


def test_experience_current_flag_and_skill_dangling_id_cleanup(temp_profile_root: Path):
    bundle = load_profile_bundle(force_reload=True)
    ops = [
        ProfileOperation(
            op="update_by_id",
            file="core/experience.json",
            path="roles",
            match_value="role_current",
            value={"is_current": False, "end_date": "2026-12"},
        ),
        ProfileOperation(op="remove_by_id", file="core/skills.json", path="owned_skills", match_value="sk_legacy"),
    ]
    expanded, _ = expand_and_sync_operations(ops, bundle, temp_profile_root)
    res = apply_change_plan(expanded, root=temp_profile_root)
    assert res["applied"] is True

    priv = json.loads((temp_profile_root / "core/private.json").read_text(encoding="utf-8"))
    assert priv["availability"]["currently_employed"] is False

    exp = json.loads((temp_profile_root / "core/experience.json").read_text(encoding="utf-8"))
    assert "sk_legacy" not in exp["roles"][0]["systems"][0]["skill_ids"]
    assert "sk_legacy" not in exp["roles"][0]["systems"][0]["bullets"][0]["skill_ids"]

    proj = json.loads((temp_profile_root / "core/projects.json").read_text(encoding="utf-8"))
    assert "sk_legacy" not in proj["projects"][0]["skill_ids"]
    assert "sk_legacy" not in proj["projects"][0]["highlights"][0]["skill_ids"]


def test_education_deep_merge_and_layout_length_sync_all_templates(temp_profile_root: Path):
    bundle = load_profile_bundle(force_reload=True)
    ops = [
        ProfileOperation(
            op="update_by_id",
            file="core/education.json",
            path="entries",
            match_value="edu1",
            value={"grade": {"display": "9.2/10"}},
        ),
        ProfileOperation(op="set", file="rules/resume_layout_rules.json", path="default_lengths.PageMarginX", value="0.3in"),
    ]
    expanded, _ = expand_and_sync_operations(ops, bundle, temp_profile_root)
    res = apply_change_plan(expanded, root=temp_profile_root)
    assert res["applied"] is True

    edu = json.loads((temp_profile_root / "core/education.json").read_text(encoding="utf-8"))
    assert edu["entries"][0]["grade"] == {"scale": 10.0, "value": 8.5, "display": "9.2/10"}

    for tpl_name in ("master_template.tex", "main.tex"):
        tex = (temp_profile_root / "templates/resume" / tpl_name).read_text(encoding="utf-8")
        assert "9.2/10" in tex
        assert r"\setlength{\PageMarginX}{0.3in}" in tex


def test_truthfulness_guard_and_followup_context(temp_profile_root: Path):
    fake_llm = MagicMock()
    fake_llm.generate_structured.return_value = PlannedLLMOutput(
        intent="answer",
        reply="I have updated your notice period to 0 days.",
        operations=[],
    )
    with patch("profile_chat.agent.get_default_manager", return_value=fake_llm):
        out = process_profile_chat_message("Set my notice period to 0 days")
    assert out["intent"] == "clarify"
    assert "No changes have been saved yet" in out["reply"]
    assert not _FAKE_COMPLETION_RE.search(out["reply"])

    # Follow-up turn without project name still loads Alpha App from recent history
    ctx, _, loaded = build_profile_chat_context(
        "Update its tech stack to include FastAPI",
        history=[{"role": "user", "content": "Tell me about Alpha App"}],
    )
    assert "core/projects.json" in loaded
    assert "Alpha App" in ctx


def test_apply_rolls_back_on_new_validation_error(temp_profile_root: Path):
    before_bytes = (temp_profile_root / "core/private.json").read_bytes()
    ops = [
        ProfileOperation(op="set", file="core/private.json", path="availability.is_immediate_joiner", value=True),
    ]
    res = apply_change_plan(ops, root=temp_profile_root)
    assert res["applied"] is False
    assert res["verification"]["rolled_back"] is True
    assert (temp_profile_root / "core/private.json").read_bytes() == before_bytes


def test_confirm_cancel_regex_and_pending_lookup():
    assert _CONFIRM_RE.match("yes")
    assert _CONFIRM_RE.match("Confirm changes please.")
    assert _CANCEL_RE.match("cancel")
    assert not _CONFIRM_RE.match("yes but change it to 20 LPA")
    assert compute_confirmation_requirement(
        [ProfileOperation(op="set", file="core/private.json", path="availability.notice_period_days", value=0)]
    )[0] is True
    assert classify_operation_sensitivity(
        ProfileOperation(op="remove_by_id", file="core/projects.json", path="projects", match_value="proj_alpha")
    )[0] == "destructive"
    history = [
        {"id": "u1", "role": "user", "content": "delete project"},
        {
            "id": "a1",
            "role": "assistant",
            "content": "confirm?",
            "metadata": {"status": "pending_confirmation", "operations": [{"op": "remove_by_id", "file": "core/projects.json"}]},
        },
    ]
    assert _find_latest_pending_proposal(history)["messageId"] == "a1"
