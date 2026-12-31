"""Centralized job validation using Jobora's existing discovery agents and scoring logic."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

from agents.coordinator.coordinator import AgentCoordinator
from profile_store import load_profile_bundle
from shared.job_parsing import get_valid_resumes, get_valid_role_categories

logger = logging.getLogger(__name__)


def _infer_company(jd_text: str) -> Optional[str]:
    if not jd_text:
        return None
    for line in [ln.strip() for ln in jd_text.splitlines()[:20] if ln.strip()]:
        m = re.match(r"^(?:company(?:\s+name)?|organization|employer)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if m:
            val = m.group(1).strip(" .|,-")
            if 2 <= len(val) <= 80:
                return val
    return None


def _infer_role(jd_text: str) -> Optional[str]:
    if not jd_text:
        return None
    for line in [ln.strip() for ln in jd_text.splitlines()[:15] if ln.strip()]:
        m = re.match(r"^(?:job\s*title|role|position(?:\s+title)?|title)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if m:
            val = m.group(1).strip(" .|,-")
            if 2 <= len(val) <= 100:
                return val
    return None


def evaluate_job_for_validation(
    coordinator: AgentCoordinator,
    *,
    jd_text: str,
    company: Optional[str] = None,
    role: Optional[str] = None,
    job_url: Optional[str] = None,
    external_job_id: Optional[str] = None,
    portal_name: Optional[str] = None,
    deterministic_only: bool = True,
) -> Dict[str, Any]:
    """
    Validate a job opened from any external portal using the exact same
    `JobEligibilityAgent`, `ResumeSelectionAgent`, `ResumeMatchingAgent`, and
    `SelectionProbabilityAgent` logic used by the job discovery workflow.
    """
    clean_jd = (jd_text or "").strip()
    if not clean_jd:
        return {
            "checked": False,
            "error": "Job description is required for eligibility and JD match scoring.",
            "isEligible": None,
            "matchTier": None,
            "roleCategory": None,
            "selectedProfile": None,
            "secondaryProfile": None,
            "eligibilityReasoning": None,
            "selectionReasoning": None,
            "jdMatchScore": None,
            "selectionProbability": None,
            "shortlistingChances": None,
            "matchedRole": None,
            "matchedKeywords": [],
            "missingKeywords": [],
            "missingMandatory": [],
            "criticalBlockers": [],
            "appliedCaps": [],
            "dimensionScores": None,
            "scoreExplanation": None,
            "validationFlags": [],
            "scoringVersion": None,
            "probabilityCalibrationStatus": None,
        }

    resolved_company = (company or "").strip() or _infer_company(clean_jd) or ""
    resolved_role = (role or "").strip() or _infer_role(clean_jd) or ""

    job_input: Dict[str, Any] = {
        "id": external_job_id or "external-validation",
        "source": portal_name or "External",
        "company": resolved_company,
        "role": resolved_role,
        "description": clean_jd,
        "portal_link": job_url,
        "apply_link": job_url,
    }

    ctx = coordinator.create_context(job_id=str(job_input["id"]))

    # 1. Exact same eligibility pipeline (pre-LLM triage -> structuring -> role classifier -> hard filters -> skill overlap -> LLM -> post-LLM checks)
    assessment = coordinator.evaluate_eligibility(job_input, job_id=str(job_input["id"]), context=ctx)
    is_eligible = bool(assessment.is_eligible)
    structured_data = dict(assessment.structured_data or {})

    valid_resumes = get_valid_resumes()
    valid_cats = get_valid_role_categories()
    role_category = str(assessment.role_category or ("OTHER" if not is_eligible else "")).strip()
    if role_category not in valid_cats:
        role_category = "OTHER"

    match_tier = str(assessment.match_tier or ("HIGH" if is_eligible else "NO")).strip().upper()
    if is_eligible and match_tier not in ("HIGH", "STRETCH"):
        match_tier = "HIGH"
    elif not is_eligible:
        match_tier = "NO"

    reasoning = str(assessment.reasoning or "").strip()
    effective_role = resolved_role or str(structured_data.get("role") or "").strip()

    # 2. Exact same resume track selection (or fallback track for ineligible / score diagnostics)
    selected_profile: Optional[str] = None
    secondary_profile: Optional[str] = None
    selection_reasoning = ""
    fallback_track = load_profile_bundle().tracks.fallback_track

    if is_eligible:
        sel = coordinator.select_resume(
            structured_data,
            job_role=effective_role,
            raw_text=assessment.cleaned_description or clean_jd,
            role_category=role_category if role_category in valid_resumes else None,
            is_eligible=True,
            context=ctx,
        )
        selected_profile = sel.fit_resume
        secondary_profile = sel.secondary_resume if sel.secondary_resume != sel.fit_resume else None
        selection_reasoning = str(sel.reasoning or "").strip()
        if selected_profile not in valid_resumes:
            fb = coordinator.select_fallback_resume(
                structured_data,
                job_role=effective_role,
                raw_text=assessment.cleaned_description or clean_jd,
                role_category=role_category if role_category in valid_resumes else None,
                context=ctx,
            )
            selected_profile = fb.fit_resume or fallback_track
            if not secondary_profile and fb.secondary_resume and fb.secondary_resume != selected_profile:
                secondary_profile = fb.secondary_resume
            selection_reasoning = (selection_reasoning or str(fb.reasoning or "")).strip()
    else:
        fb = coordinator.select_fallback_resume(
            structured_data,
            job_role=effective_role,
            raw_text=assessment.cleaned_description or clean_jd,
            role_category=role_category if role_category in valid_resumes else None,
            context=ctx,
        )
        selected_profile = fb.fit_resume or fallback_track
        secondary_profile = fb.secondary_resume if fb.secondary_resume != selected_profile else None
        selection_reasoning = str(fb.reasoning or "").strip()

    target_profile = selected_profile if selected_profile in valid_resumes else fallback_track

    # 3. Exact same JD Match Score & Selection Probability evaluation used by job discovery
    score_report = coordinator.evaluate_resume_match_and_probability(
        profile_name=target_profile,
        job=job_input,
        structured_data=structured_data,
        cleaned_text=str(assessment.cleaned_description or ""),
        deterministic_only=deterministic_only,
        is_eligible=is_eligible,
        extra_rejection_reasons=[reasoning] if (not is_eligible and reasoning) else None,
        context=ctx,
    )

    score_expl = dict(score_report.score_explanation or {})

    return {
        "checked": True,
        "error": None,
        "isEligible": is_eligible,
        "matchTier": match_tier,
        "roleCategory": role_category,
        "selectedProfile": selected_profile,
        "secondaryProfile": secondary_profile,
        "eligibilityReasoning": reasoning or None,
        "selectionReasoning": selection_reasoning or None,
        "jdMatchScore": round(float(score_report.matching_score), 1),
        "selectionProbability": (
            round(float(score_report.selection_probability), 1)
            if score_report.selection_probability is not None
            else None
        ),
        "shortlistingChances": score_report.shortlisting_chances or None,
        "matchedRole": score_report.matched_role or None,
        "matchedKeywords": list(score_report.matched_keywords or []),
        "missingKeywords": list(score_report.missing_keywords or []),
        "missingMandatory": list(score_report.missing_mandatory or []),
        "criticalBlockers": list(score_report.critical_blockers or []),
        "appliedCaps": list(score_report.applied_caps or []),
        "dimensionScores": dict(score_report.dimension_scores or {}),
        "scoreExplanation": score_expl,
        "validationFlags": list(assessment.validation_flags or []),
        "scoringVersion": score_expl.get("scoring_version"),
        "probabilityCalibrationStatus": score_expl.get("probability_calibration_status"),
    }
