from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.request

from agents.coordinator.coordinator import AgentCoordinator, get_default_coordinator
from agents.core.messages import ResumeCreationRequest
from llm import AllTokensExhaustedException
from profile_store import load_profile_bundle
from shared.job_parsing import VALID_RESUMES
from shared.scoring_config import (
    PROBABILITY_CALIBRATION_STATUS,
    PROBABILITY_MODEL_VERSION,
    SCORING_VERSION,
)
from shared.resume_models import MAX_OPTIMIZATION_ATTEMPTS, ResumeCreationResult

logger = logging.getLogger(__name__)

_AGENT_MESSAGE_LABELS: Dict[Tuple[str, str, str], Tuple[str, str]] = {
    ("coordinator", "eligibility", "eligibility.check"): (
        "eligibility",
        "Coordinator → JobEligibilityAgent: cleaning JD & checking eligibility...",
    ),
    ("coordinator", "resume_selection", "resume.select"): (
        "resume_selection",
        "Coordinator → ResumeSelectionAgent: selecting best resume profile...",
    ),
    ("coordinator", "resume_selection", "resume.select_fallback"): (
        "resume_selection",
        "Coordinator → ResumeSelectionAgent: finding closest fallback resume profile...",
    ),
    ("resume_evaluation", "resume_matching", "matching.evaluate"): (
        "resume_matching",
        "ResumeEvaluationAgent → ResumeMatchingAgent: computing JD match & dimension scores...",
    ),
    ("resume_evaluation", "selection_probability", "probability.calculate"): (
        "selection_probability",
        "ResumeEvaluationAgent → SelectionProbabilityAgent: calculating selection probability...",
    ),
    ("resume_evaluation", "resume_optimization", "optimization.optimize"): (
        "resume_optimization",
        "ResumeEvaluationAgent → ResumeOptimizationAgent: tailoring resume from structured feedback...",
    ),
    ("coordinator", "resume_optimization", "optimization.compile_baseline"): (
        "resume_optimization",
        "Coordinator → ResumeOptimizationAgent: compiling baseline 1-page PDF...",
    ),
    ("coordinator", "resume_optimization", "optimization.save"): (
        "resume_optimization",
        "Coordinator → ResumeOptimizationAgent: persisting final tailored PDF...",
    ),
}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat()


def _infer_company_from_jd(jd_text: str) -> Optional[str]:
    """Best-effort deterministic extraction of company name from raw JD text header."""
    if not jd_text:
        return None
    lines = [ln.strip() for ln in jd_text.splitlines()[:20] if ln.strip()]
    for line in lines:
        m = re.match(r"^(?:company(?:\s+name)?|organization|employer)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip(" .|,-")
            if 2 <= len(candidate) <= 80:
                return candidate
        m2 = re.match(r"^about\s+([A-Z][A-Za-z0-9&.\- ]{1,50})(?:[:\s]|$)", line)
        if m2:
            candidate = m2.group(1).strip(" .|,-")
            if candidate.lower() not in ("the role", "the job", "this role", "this position", "us", "the team"):
                return candidate
    return None


def _infer_role_from_jd(jd_text: str) -> Optional[str]:
    if not jd_text:
        return None
    lines = [ln.strip() for ln in jd_text.splitlines()[:15] if ln.strip()]
    for line in lines:
        m = re.match(r"^(?:job\s*title|role|position(?:\s+title)?|title)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip(" .|,-")
            if 2 <= len(candidate) <= 100:
                return candidate
    return None


def serialize_workflow_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Serialize a PostgreSQL `resume_creation_workflows` row into camelCase JSON for API/SSE."""
    def _iso(val: Any) -> Optional[str]:
        if val is None:
            return None
        if isinstance(val, datetime):
            return val.astimezone(timezone.utc).isoformat()
        return str(val)

    def _num(val: Any) -> Optional[float]:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    return {
        "id": str(row["id"]),
        "title": row.get("title") or "External Job Opportunity",
        "company": row.get("company"),
        "role": row.get("role"),
        "jdText": row.get("jd_text") or "",
        "status": row.get("status") or "queued",
        "currentStage": row.get("current_stage") or "queued",
        "currentAgent": row.get("current_agent") or "coordinator",
        "currentActivity": row.get("current_activity") or "",
        "progressPercent": int(row.get("progress_percent") or 0),
        "progressEvents": row.get("progress_events") or [],
        "isEligible": row.get("is_eligible"),
        "eligibilityReasoning": row.get("eligibility_reasoning"),
        "matchTier": row.get("match_tier"),
        "roleCategory": row.get("role_category"),
        "selectedProfile": row.get("selected_profile"),
        "secondaryProfile": row.get("secondary_profile"),
        "selectionReasoning": row.get("selection_reasoning"),
        "suitableResumeFound": row.get("suitable_resume_found"),
        "requiresApproval": bool(row.get("requires_approval")),
        "approvalReason": row.get("approval_reason"),
        "userApproved": row.get("user_approved"),
        "resumePath": row.get("resume_path"),
        "matchedRole": row.get("matched_role"),
        "baselineMatchScore": _num(row.get("baseline_match_score")),
        "baselineSelectionProbability": _num(row.get("baseline_selection_probability")),
        "finalMatchScore": _num(row.get("final_match_score")),
        "finalSelectionProbability": _num(row.get("final_selection_probability")),
        "shortlistingChances": row.get("shortlisting_chances"),
        "optimizationAttempts": int(row.get("optimization_attempts") or 0),
        "bestAttempt": int(row.get("best_attempt") or 0),
        "pageCount": int(row.get("page_count") or 0),
        "attemptHistory": row.get("attempt_history") or [],
        "evaluationSummary": row.get("evaluation_summary"),
        "matchedKeywords": row.get("matched_keywords") or [],
        "missingKeywords": row.get("missing_keywords") or [],
        "gapAnalysis": row.get("gap_analysis"),
        "dimensionScores": row.get("dimension_scores"),
        "scoreExplanation": row.get("score_explanation"),
        "jdMatchVersion": row.get("jd_match_version"),
        "probabilityModelVersion": row.get("probability_model_version"),
        "probabilityCalibrationStatus": row.get("probability_calibration_status"),
        "jobStatus": row.get("job_status"),
        "jobUrl": row.get("job_url"),
        "externalJobId": row.get("external_job_id"),
        "jobRecordId": str(row["job_record_id"]) if row.get("job_record_id") else None,
        "clientRequestId": str(row["client_request_id"]) if row.get("client_request_id") else None,
        "errorMessage": row.get("error_message"),
        "createdAt": _iso(row.get("created_at")),
        "startedAt": _iso(row.get("started_at")),
        "pausedAt": _iso(row.get("paused_at")),
        "resumedAt": _iso(row.get("resumed_at")),
        "completedAt": _iso(row.get("completed_at")),
        "activeProcessingMs": int(row.get("active_processing_ms") or 0),
        "queueTimeMs": int(row.get("queue_time_ms") or 0),
        "approvalWaitMs": int(row.get("approval_wait_ms") or 0),
        "totalDurationMs": int(row.get("total_duration_ms") or 0),
        "updatedAt": _iso(row.get("updated_at")),
    }


class ExternalResumeWorkflowRunner:
    """
    Orchestrates concurrent external resume creation workflows using the existing
    JobEligibilityAgent, ResumeSelectionAgent, ResumeEvaluationAgent,
    ResumeOptimizationAgent, and ResumeCreationAgent via AgentCoordinator.
    """

    def __init__(
        self,
        repository,
        *,
        coordinator: Optional[AgentCoordinator] = None,
        callback_url: Optional[str] = None,
    ) -> None:
        self._repo = repository
        self._coordinator = coordinator or get_default_coordinator()
        self._callback_url = (callback_url or os.getenv("NODE_CALLBACK_URL") or "").strip()

    def _push_sse(self, event_name: str, workflow_row: Optional[Dict[str, Any]]) -> None:
        if not self._callback_url or not workflow_row:
            return
        payload = json.dumps(
            {
                "event": event_name,
                "workflow": serialize_workflow_row(workflow_row),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            self._callback_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0):
                pass
        except Exception:
            # Non-fatal: PostgreSQL already holds authoritative persisted state.
            pass

    def _make_context(self, workflow_id: str, initial_stage_ref: Dict[str, Any]):
        emit_lock = threading.Lock()

        def _on_event(evt: Dict[str, Any]) -> None:
            evt_type = evt.get("type")
            with emit_lock:
                if evt_type == "agent_message":
                    key = (
                        str(evt.get("sender") or ""),
                        str(evt.get("recipient") or ""),
                        str(evt.get("message_type") or ""),
                    )
                    mapped = _AGENT_MESSAGE_LABELS.get(key)
                    if not mapped:
                        return
                    agent_name, activity_msg = mapped
                    event_obj = {
                        "timestamp": _now_iso(),
                        "stage": initial_stage_ref.get("stage", "running"),
                        "agent": agent_name,
                        "message": activity_msg,
                        "kind": "agent_communication",
                    }
                    row = self._repo.append_progress_event(
                        workflow_id,
                        event_obj,
                        fields={
                            "current_agent": agent_name,
                            "current_activity": activity_msg,
                        },
                    )
                    self._push_sse("workflow_progress", row)
                    return

                if evt_type == "stage":
                    stage = str(evt.get("stage") or initial_stage_ref.get("stage", "running"))
                    agent_name = str(evt.get("agent") or "coordinator")
                    message = str(evt.get("message") or stage)
                    initial_stage_ref["stage"] = stage
                    data = evt.get("data") if isinstance(evt.get("data"), dict) else {}

                    update_fields: Dict[str, Any] = {
                        "current_stage": stage,
                        "current_agent": agent_name,
                        "current_activity": message,
                    }
                    if evt.get("progress_percent") is not None:
                        update_fields["progress_percent"] = int(evt["progress_percent"])
                    if "baseline_match_score" in data:
                        update_fields["baseline_match_score"] = data["baseline_match_score"]
                    if "baseline_selection_probability" in data:
                        update_fields["baseline_selection_probability"] = data["baseline_selection_probability"]
                    if "shortlisting_chances" in data:
                        update_fields["shortlisting_chances"] = data["shortlisting_chances"]
                    if "matched_role" in data:
                        update_fields["matched_role"] = data["matched_role"]
                    if "attempt_history" in data:
                        update_fields["attempt_history"] = data["attempt_history"]

                    event_obj = {
                        "timestamp": _now_iso(),
                        "stage": stage,
                        "agent": agent_name,
                        "message": message,
                        "kind": "stage",
                    }
                    if data:
                        event_obj["data"] = {
                            k: v
                            for k, v in data.items()
                            if k != "attempt_history"
                        }
                    row = self._repo.append_progress_event(
                        workflow_id,
                        event_obj,
                        fields=update_fields,
                    )
                    self._push_sse("workflow_progress", row)

        return self._coordinator.create_context(job_id=workflow_id, on_event=_on_event)

    def _emit_direct_stage(
        self,
        workflow_id: str,
        stage_ref: Dict[str, Any],
        *,
        stage: str,
        agent: str,
        message: str,
        progress_percent: int,
        fields: Optional[Dict[str, Any]] = None,
        event_name: str = "workflow_progress",
    ) -> Optional[Dict[str, Any]]:
        stage_ref["stage"] = stage
        merged_fields: Dict[str, Any] = {
            "current_stage": stage,
            "current_agent": agent,
            "current_activity": message,
            "progress_percent": progress_percent,
        }
        if fields:
            merged_fields.update(fields)
        event_obj = {
            "timestamp": _now_iso(),
            "stage": stage,
            "agent": agent,
            "message": message,
            "kind": "stage",
        }
        row = self._repo.append_progress_event(workflow_id, event_obj, fields=merged_fields)
        self._push_sse(event_name, row)
        return row

    def _execute_phase_2(
        self,
        *,
        workflow_id: str,
        row: Dict[str, Any],
        ctx,
        stage_ref: Dict[str, Any],
        job_input: Dict[str, Any],
        profile_name: str,
        structured_data: Dict[str, Any],
        cleaned_description: str,
        phase_active_start_mono: float,
        prior_active_ms: int,
        total_queue_ms: int,
        approval_wait_ms: int,
    ) -> None:
        req = ResumeCreationRequest(
            job=job_input,
            profile_name=profile_name,
            structured_data=structured_data,
            cleaned_text=cleaned_description,
            max_attempts=MAX_OPTIMIZATION_ATTEMPTS,
            conn=None,
            persist_path=False,
            require_direct_link=False,
            reuse_existing=None,
        )

        payload = self._coordinator.run_iterative_resume_workflow(req, context=ctx)
        res: ResumeCreationResult = payload.result
        attempt_history = ctx.get_artifact("attempt_history") or []

        phase2_elapsed_ms = max(0, round((time.monotonic() - phase_active_start_mono) * 1000))
        final_active_ms = prior_active_ms + phase2_elapsed_ms
        completed_at = _now_utc()
        created_at = row.get("created_at")
        if isinstance(created_at, datetime):
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            wall_ms = max(final_active_ms, round((completed_at - created_at).total_seconds() * 1000))
        else:
            wall_ms = final_active_ms + total_queue_ms + approval_wait_ms

        if res.success and res.resume_path:
            final_fields: Dict[str, Any] = {
                "status": "completed",
                "resume_path": res.resume_path,
                "matched_role": res.matched_role or None,
                "baseline_match_score": round(float(res.baseline_match_score if res.baseline_match_score is not None else res.matching_score), 2),
                "baseline_selection_probability": round(
                    float(res.baseline_selection_probability if res.baseline_selection_probability is not None else res.selection_probability),
                    2,
                ),
                "final_match_score": round(float(res.matching_score), 2),
                "final_selection_probability": round(float(res.selection_probability), 2),
                "shortlisting_chances": res.shortlisting_chances,
                "optimization_attempts": int(res.optimization_attempts or 0),
                "best_attempt": int(res.best_attempt or 0),
                "page_count": int(res.page_count or 1),
                "attempt_history": attempt_history,
                "evaluation_summary": res.summary or "",
                "matched_keywords": list(res.matched_keywords or []),
                "missing_keywords": list(res.missing_keywords or []),
                "gap_analysis": dict(res.gap_analysis or {}),
                "dimension_scores": dict(res.dimension_scores or {}),
                "score_explanation": dict(res.score_explanation or {}),
                "jd_match_version": (res.score_explanation or {}).get("scoring_version", SCORING_VERSION),
                "probability_model_version": (res.score_explanation or {}).get("probability_model_version", PROBABILITY_MODEL_VERSION),
                "probability_calibration_status": (res.score_explanation or {}).get(
                    "probability_calibration_status", PROBABILITY_CALIBRATION_STATUS
                ),
                "completed_at": completed_at,
                "active_processing_ms": final_active_ms,
                "queue_time_ms": total_queue_ms,
                "approval_wait_ms": approval_wait_ms,
                "total_duration_ms": wall_ms,
            }
            self._emit_direct_stage(
                workflow_id,
                stage_ref,
                stage="completed",
                agent="resume_creation",
                message=(
                    f"Resume generated successfully (Attempt {res.best_attempt}): "
                    f"{res.matching_score:.1f}% JD match, ~{res.selection_probability:.1f}% est. selection fit (uncalibrated)."
                ),
                progress_percent=100,
                fields=final_fields,
                event_name="workflow_updated",
            )
        else:
            err_msg = res.error or "Failed to generate a valid 1-page tailored resume."
            fail_fields: Dict[str, Any] = {
                "status": "failed",
                "error_message": err_msg,
                "matched_role": res.matched_role or None,
                "baseline_match_score": round(float(res.baseline_match_score), 2) if res.baseline_match_score is not None else None,
                "baseline_selection_probability": round(float(res.baseline_selection_probability), 2) if res.baseline_selection_probability is not None else None,
                "final_match_score": round(float(res.matching_score), 2) if res.matching_score else None,
                "final_selection_probability": round(float(res.selection_probability), 2) if res.selection_probability else None,
                "shortlisting_chances": res.shortlisting_chances or None,
                "optimization_attempts": int(res.optimization_attempts or 0),
                "best_attempt": int(res.best_attempt or 0),
                "attempt_history": attempt_history,
                "evaluation_summary": res.summary or "",
                "completed_at": completed_at,
                "active_processing_ms": final_active_ms,
                "queue_time_ms": total_queue_ms,
                "approval_wait_ms": approval_wait_ms,
                "total_duration_ms": wall_ms,
            }
            self._emit_direct_stage(
                workflow_id,
                stage_ref,
                stage="failed",
                agent="resume_creation",
                message=f"Resume generation failed: {err_msg}",
                progress_percent=100,
                fields=fail_fields,
                event_name="workflow_updated",
            )

    def run_start_workflow(self, workflow_id: str, enqueued_mono: float) -> None:
        """Execute Phase 1 (Eligibility + Resume Selection) and auto-proceed if requirements are met."""
        row = self._repo.get_workflow(workflow_id)
        if not row or row.get("status") in ("cancelled", "completed"):
            return

        worker_start_mono = time.monotonic()
        started_at = _now_utc()
        created_at = row.get("created_at")
        if isinstance(created_at, datetime):
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            queue_wait_ms = max(
                round((worker_start_mono - enqueued_mono) * 1000),
                round((started_at - created_at).total_seconds() * 1000),
            )
        else:
            queue_wait_ms = max(0, round((worker_start_mono - enqueued_mono) * 1000))

        stage_ref: Dict[str, Any] = {"stage": "eligibility_check"}
        ctx = self._make_context(workflow_id, stage_ref)

        try:
            jd_text = str(row.get("jd_text") or "").strip()
            given_company = str(row.get("company") or "").strip()
            given_role = str(row.get("role") or "").strip()
            inferred_company = given_company or _infer_company_from_jd(jd_text) or "External Opportunity"
            inferred_role = given_role or _infer_role_from_jd(jd_text) or ""

            self._emit_direct_stage(
                workflow_id,
                stage_ref,
                stage="eligibility_check",
                agent="eligibility",
                message="Analyzing job description & evaluating candidate eligibility...",
                progress_percent=10,
                fields={
                    "status": "running",
                    "started_at": started_at,
                    "queue_time_ms": queue_wait_ms,
                },
            )

            job_input = {
                "id": workflow_id,
                "role": inferred_role,
                "company": inferred_company,
                "description": jd_text,
            }
            assessment = self._coordinator.evaluate_eligibility(job_input, job_id=workflow_id, context=ctx)

            structured_data = dict(assessment.structured_data or {})
            resolved_role = (
                given_role
                or str(structured_data.get("role") or "").strip()
                or inferred_role
                or "External Role"
            )
            resolved_company = given_company or _infer_company_from_jd(jd_text) or "External Opportunity"
            display_title = (
                f"{resolved_role} — {resolved_company}"
                if resolved_company and resolved_company != "External Opportunity"
                else resolved_role
            )

            job_input["role"] = resolved_role
            job_input["company"] = resolved_company

            self._emit_direct_stage(
                workflow_id,
                stage_ref,
                stage="resume_selection",
                agent="resume_selection",
                message=(
                    f"Eligibility evaluated ({'Eligible' if assessment.is_eligible else 'Not Eligible'} · "
                    f"{assessment.match_tier} · {assessment.role_category}). Selecting best resume..."
                ),
                progress_percent=28,
                fields={
                    "title": display_title,
                    "role": resolved_role,
                    "company": resolved_company,
                    "is_eligible": bool(assessment.is_eligible),
                    "eligibility_reasoning": assessment.reasoning,
                    "match_tier": assessment.match_tier,
                    "role_category": assessment.role_category,
                    "structured_data": structured_data,
                    "cleaned_description": assessment.cleaned_description or "",
                },
            )

            suitable_resume_found = False
            selected_profile: Optional[str] = None
            secondary_profile: Optional[str] = None
            selection_reasoning = ""

            if assessment.is_eligible:
                selection = self._coordinator.select_resume(
                    structured_data,
                    job_role=resolved_role,
                    raw_text=assessment.cleaned_description or jd_text,
                    role_category=assessment.role_category if assessment.role_category in VALID_RESUMES else None,
                    is_eligible=True,
                    context=ctx,
                )
                selection_reasoning = selection.reasoning or ""
                if selection.fit_resume in VALID_RESUMES:
                    suitable_resume_found = True
                    selected_profile = selection.fit_resume
                    secondary_profile = (
                        selection.secondary_resume
                        if selection.secondary_resume in VALID_RESUMES and selection.secondary_resume != selected_profile
                        else None
                    )
                else:
                    fb = self._coordinator.select_fallback_resume(
                        structured_data,
                        job_role=resolved_role,
                        raw_text=assessment.cleaned_description or jd_text,
                        role_category=assessment.role_category if assessment.role_category in VALID_RESUMES else None,
                        context=ctx,
                    )
                    fb_track = load_profile_bundle().tracks.fallback_track
                    selected_profile = fb.fit_resume or fb_track
                    secondary_profile = fb.secondary_resume
                    selection_reasoning = (selection_reasoning or fb.reasoning or "").strip()
            else:
                fb = self._coordinator.select_fallback_resume(
                    structured_data,
                    job_role=resolved_role,
                    raw_text=assessment.cleaned_description or jd_text,
                    role_category=assessment.role_category if assessment.role_category in VALID_RESUMES else None,
                    context=ctx,
                )
                selected_profile = fb.fit_resume or load_profile_bundle().tracks.fallback_track
                secondary_profile = fb.secondary_resume
                selection_reasoning = fb.reasoning or "Closest fallback resume track identified."

            if not assessment.is_eligible or not suitable_resume_found:
                reasons: List[str] = []
                if not assessment.is_eligible:
                    reasons.append(
                        f"Candidate marked ineligible ({assessment.match_tier} / {assessment.role_category}): "
                        f"{assessment.reasoning or 'Requirements do not meet eligibility criteria.'}"
                    )
                if not suitable_resume_found:
                    reasons.append(
                        f"No primary suitable resume track matched directly; closest fallback profile is '{selected_profile}'."
                    )
                approval_reason = " ".join(reasons).strip()
                phase1_ms = max(0, round((time.monotonic() - worker_start_mono) * 1000))
                paused_at = _now_utc()

                self._emit_direct_stage(
                    workflow_id,
                    stage_ref,
                    stage="awaiting_user_approval",
                    agent="coordinator",
                    message="Eligibility or resume match requirements not met. Awaiting user confirmation to proceed.",
                    progress_percent=35,
                    fields={
                        "status": "awaiting_approval",
                        "selected_profile": selected_profile,
                        "secondary_profile": secondary_profile,
                        "selection_reasoning": selection_reasoning,
                        "suitable_resume_found": suitable_resume_found,
                        "requires_approval": True,
                        "approval_reason": approval_reason,
                        "paused_at": paused_at,
                        "active_processing_ms": phase1_ms,
                    },
                    event_name="workflow_updated",
                )
                return

            # Candidate is eligible AND suitable resume found -> proceed automatically!
            self._emit_direct_stage(
                workflow_id,
                stage_ref,
                stage="auto_proceeding",
                agent="resume_creation",
                message=(
                    f"Candidate eligible & '{selected_profile}' resume selected. "
                    "Proceeding automatically to evaluation and optimization..."
                ),
                progress_percent=38,
                fields={
                    "selected_profile": selected_profile,
                    "secondary_profile": secondary_profile,
                    "selection_reasoning": selection_reasoning,
                    "suitable_resume_found": True,
                    "requires_approval": False,
                },
            )

            self._execute_phase_2(
                workflow_id=workflow_id,
                row=row,
                ctx=ctx,
                stage_ref=stage_ref,
                job_input=job_input,
                profile_name=selected_profile or load_profile_bundle().tracks.fallback_track,
                structured_data=structured_data,
                cleaned_description=assessment.cleaned_description or "",
                phase_active_start_mono=worker_start_mono,
                prior_active_ms=0,
                total_queue_ms=queue_wait_ms,
                approval_wait_ms=0,
            )

        except AllTokensExhaustedException:
            self._handle_failure(
                workflow_id,
                stage_ref,
                row=row,
                error_msg="All LLM provider tokens exhausted. Please retry later.",
                phase_start_mono=worker_start_mono,
                prior_active_ms=0,
                queue_time_ms=queue_wait_ms,
                approval_wait_ms=0,
            )
        except Exception as err:
            logger.exception("[ExternalResume] Workflow %s failed in Phase 1/2: %s", workflow_id, err)
            self._handle_failure(
                workflow_id,
                stage_ref,
                row=row,
                error_msg=str(err),
                phase_start_mono=worker_start_mono,
                prior_active_ms=0,
                queue_time_ms=queue_wait_ms,
                approval_wait_ms=0,
            )

    def run_resume_after_approval(
        self,
        workflow_id: str,
        enqueued_mono: float,
        override_profile: Optional[str] = None,
    ) -> None:
        """Execute Phase 2 after user explicitly approved proceeding on an ineligible/fallback job."""
        row = self._repo.get_workflow(workflow_id)
        if not row or row.get("status") in ("cancelled", "completed"):
            return

        worker_start_mono = time.monotonic()
        requeue_wait_ms = max(0, round((worker_start_mono - enqueued_mono) * 1000))
        resumed_at = row.get("resumed_at")
        if isinstance(resumed_at, datetime):
            if resumed_at.tzinfo is None:
                resumed_at = resumed_at.replace(tzinfo=timezone.utc)
            db_requeue_ms = max(0, round((_now_utc() - resumed_at).total_seconds() * 1000))
            requeue_wait_ms = max(requeue_wait_ms, db_requeue_ms)

        prior_active_ms = int(row.get("active_processing_ms") or 0)
        prior_queue_ms = int(row.get("queue_time_ms") or 0) + requeue_wait_ms
        approval_wait_ms = int(row.get("approval_wait_ms") or 0)

        profile_name = (
            override_profile
            if override_profile in VALID_RESUMES
            else (row.get("selected_profile") if row.get("selected_profile") in VALID_RESUMES else load_profile_bundle().tracks.fallback_track)
        )

        stage_ref: Dict[str, Any] = {"stage": "resumed_after_approval"}
        ctx = self._make_context(workflow_id, stage_ref)

        try:
            self._emit_direct_stage(
                workflow_id,
                stage_ref,
                stage="resumed_after_approval",
                agent="resume_creation",
                message=f"User approved proceeding with '{profile_name}' profile. Starting evaluation & optimization...",
                progress_percent=40,
                fields={
                    "status": "running",
                    "selected_profile": profile_name,
                    "queue_time_ms": prior_queue_ms,
                },
            )

            structured_data = row.get("structured_data")
            if isinstance(structured_data, str):
                structured_data = json.loads(structured_data)
            if not isinstance(structured_data, dict):
                structured_data = {}

            job_input = {
                "id": workflow_id,
                "role": row.get("role") or structured_data.get("role") or "External Role",
                "company": row.get("company") or "External Opportunity",
                "description": row.get("jd_text") or "",
            }

            self._execute_phase_2(
                workflow_id=workflow_id,
                row=row,
                ctx=ctx,
                stage_ref=stage_ref,
                job_input=job_input,
                profile_name=profile_name,
                structured_data=structured_data,
                cleaned_description=str(row.get("cleaned_description") or ""),
                phase_active_start_mono=worker_start_mono,
                prior_active_ms=prior_active_ms,
                total_queue_ms=prior_queue_ms,
                approval_wait_ms=approval_wait_ms,
            )

        except AllTokensExhaustedException:
            self._handle_failure(
                workflow_id,
                stage_ref,
                row=row,
                error_msg="All LLM provider tokens exhausted. Please retry later.",
                phase_start_mono=worker_start_mono,
                prior_active_ms=prior_active_ms,
                queue_time_ms=prior_queue_ms,
                approval_wait_ms=approval_wait_ms,
            )
        except Exception as err:
            logger.exception("[ExternalResume] Workflow %s failed after approval: %s", workflow_id, err)
            self._handle_failure(
                workflow_id,
                stage_ref,
                row=row,
                error_msg=str(err),
                phase_start_mono=worker_start_mono,
                prior_active_ms=prior_active_ms,
                queue_time_ms=prior_queue_ms,
                approval_wait_ms=approval_wait_ms,
            )

    def _handle_failure(
        self,
        workflow_id: str,
        stage_ref: Dict[str, Any],
        *,
        row: Dict[str, Any],
        error_msg: str,
        phase_start_mono: float,
        prior_active_ms: int,
        queue_time_ms: int,
        approval_wait_ms: int,
    ) -> None:
        elapsed_ms = max(0, round((time.monotonic() - phase_start_mono) * 1000))
        final_active_ms = prior_active_ms + elapsed_ms
        completed_at = _now_utc()
        created_at = row.get("created_at")
        if isinstance(created_at, datetime):
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            wall_ms = max(final_active_ms, round((completed_at - created_at).total_seconds() * 1000))
        else:
            wall_ms = final_active_ms + queue_time_ms + approval_wait_ms

        self._emit_direct_stage(
            workflow_id,
            stage_ref,
            stage="failed",
            agent="coordinator",
            message=f"Workflow failed: {error_msg}",
            progress_percent=100,
            fields={
                "status": "failed",
                "error_message": error_msg,
                "completed_at": completed_at,
                "active_processing_ms": final_active_ms,
                "queue_time_ms": queue_time_ms,
                "approval_wait_ms": approval_wait_ms,
                "total_duration_ms": wall_ms,
            },
            event_name="workflow_updated",
        )
