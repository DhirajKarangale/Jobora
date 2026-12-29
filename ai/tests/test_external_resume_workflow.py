from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.coordinator.coordinator import AgentCoordinator
from agents.core.messages import (
    EligibilityAssessment,
    ResumeEvaluationFeedback,
    ResumeEvaluationResult,
    ResumeOptimizationResult,
    ResumeSelectionResult,
)
from external_resume.workflow_runner import ExternalResumeWorkflowRunner
from shared.resume_models import PdfBuildResult, ResumeMatchEvaluation


class InMemoryWorkflowRepo:
    """Thread-safe in-memory stand-in for `WorkflowRepository` for deterministic unit/concurrency tests."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.rows: dict[str, dict] = {}

    def insert(self, workflow_id: str, jd_text: str, *, created_at: datetime | None = None) -> dict:
        with self._lock:
            now = created_at or datetime.now(timezone.utc)
            row = {
                "id": workflow_id,
                "title": "Analyzing Job Description...",
                "company": None,
                "role": None,
                "jd_text": jd_text,
                "status": "queued",
                "current_stage": "queued",
                "current_agent": "coordinator",
                "current_activity": "Queued...",
                "progress_percent": 0,
                "progress_events": [],
                "is_eligible": None,
                "eligibility_reasoning": None,
                "match_tier": None,
                "role_category": None,
                "selected_profile": None,
                "secondary_profile": None,
                "selection_reasoning": None,
                "suitable_resume_found": None,
                "requires_approval": False,
                "approval_reason": None,
                "user_approved": None,
                "structured_data": None,
                "cleaned_description": None,
                "resume_path": None,
                "matched_role": None,
                "baseline_match_score": None,
                "baseline_selection_probability": None,
                "final_match_score": None,
                "final_selection_probability": None,
                "shortlisting_chances": None,
                "optimization_attempts": 0,
                "best_attempt": 0,
                "page_count": 0,
                "attempt_history": [],
                "evaluation_summary": None,
                "matched_keywords": [],
                "missing_keywords": [],
                "gap_analysis": None,
                "error_message": None,
                "created_at": now,
                "started_at": None,
                "paused_at": None,
                "resumed_at": None,
                "completed_at": None,
                "active_processing_ms": 0,
                "queue_time_ms": 0,
                "approval_wait_ms": 0,
                "total_duration_ms": 0,
                "updated_at": now,
            }
            self.rows[workflow_id] = row
            return dict(row)

    def get_workflow(self, workflow_id: str) -> dict | None:
        with self._lock:
            row = self.rows.get(workflow_id)
            return dict(row) if row else None

    def update_workflow(self, workflow_id: str, fields: dict) -> dict | None:
        with self._lock:
            row = self.rows.get(workflow_id)
            if not row:
                return None
            row.update(fields)
            row["updated_at"] = datetime.now(timezone.utc)
            return dict(row)

    def append_progress_event(self, workflow_id: str, event: dict, *, fields: dict | None = None) -> dict | None:
        with self._lock:
            row = self.rows.get(workflow_id)
            if not row:
                return None
            events = list(row.get("progress_events") or [])
            events.append(event)
            row["progress_events"] = events
            if fields:
                row.update(fields)
            row["updated_at"] = datetime.now(timezone.utc)
            return dict(row)


class TestExternalResumeWorkflow(unittest.TestCase):
    def _make_mocked_coordinator(self, *, eligible: bool = True, suitable: bool = True) -> AgentCoordinator:
        coord = AgentCoordinator(register_defaults=True)

        def fake_evaluate_eligibility(job_input, *, job_id="", source_job_id="", structured_data=None, skip_structuring=False, context=None):
            role = "AI Engineer" if eligible else "Principal Kernel Architect"
            return EligibilityAssessment(
                id=job_id,
                eligible="YES" if eligible else "NO",
                is_eligible=eligible,
                match_tier="HIGH" if eligible else "NO",
                role_category="AI" if eligible else "OTHER",
                role_priority=1 if eligible else 4,
                reasoning="Strong AI/LLM match" if eligible else "Requires 12+ years kernel experience",
                cleaned_description=str(job_input.get("description") or ""),
                structured_data={
                    "role": role,
                    "required_core_skills": ["Python", "LangGraph", "FastAPI"],
                    "preferred_skills": ["Redis"],
                    "secondary_skills": ["Docker"],
                    "responsibilities": ["Build agentic AI systems"],
                    "experience": "2+ years",
                    "domain": "Agentic AI Engineering",
                },
            )

        def fake_select_resume(structured_data, *, job_role="", raw_text="", role_category=None, is_eligible=True, allow_llm=True, context=None):
            if not suitable:
                return ResumeSelectionResult(fit_resume=None, reasoning="No exact profile match")
            return ResumeSelectionResult(
                fit_resume="AI",
                secondary_resume="MERN",
                role_category="AI",
                role_priority=1,
                reasoning="AI track matches LangGraph and FastAPI.",
            )

        def fake_select_fallback(structured_data, *, job_role="", raw_text="", role_category=None, context=None):
            return ResumeSelectionResult(
                fit_resume="MERN",
                secondary_resume="AI",
                role_category="MERN",
                role_priority=2,
                reasoning="Closest fallback track is MERN.",
                used_fallback=True,
            )

        # Simulate baseline -> 3 optimization attempts where attempt 2 is best (95.5% > 94.0%)
        scores_by_call: dict[str, int] = {}

        def fake_evaluate_resume(request, *, reassess=False, context=None):
            jid = context.job_id if context else "default"
            idx = scores_by_call.get(jid, 0)
            scores_by_call[jid] = idx + 1
            table = [
                (74.0, 56.0, "MEDIUM"),
                (89.0, 71.0, "HIGH"),
                (95.5, 81.5, "HIGH"),
                (92.0, 76.0, "HIGH"),
            ]
            score, sel_prob, tier = table[min(idx, len(table) - 1)]
            ev = ResumeMatchEvaluation(
                matching_score=score,
                selection_probability=sel_prob,
                shortlisting_chances=tier,
                matched_role=f"AI Engineer ({jid[:6]})",
                matched_keywords=["Python", "LangGraph"],
                missing_keywords=["FastAPI"] if idx == 0 else [],
                summary=f"Evaluation round {idx}",
            )
            fb = ResumeEvaluationFeedback.from_evaluation(ev)
            return ResumeEvaluationResult(
                profile_name=request.profile_name,
                matching_score=score,
                selection_probability=sel_prob,
                shortlisting_chances=tier,
                matched_role=ev.matched_role,
                meets_target=False,
                feedback=fb,
                evaluation=ev,
                job_info=request.job_info or {},
                latex_source=request.latex_source or "",
                resume_text=request.resume_text or "",
            )

        def fake_optimize_resume(request, *, context=None):
            time.sleep(0.02)
            pdf = PdfBuildResult(
                success=True,
                pdf_bytes=b"%PDF-1.4\n%mock pdf\n",
                page_count=1,
                latex_source=f"% attempt {request.attempt}\n\\documentclass{{article}}",
            )
            return ResumeOptimizationResult(
                attempt=request.attempt,
                profile_name=request.profile_name,
                latex_source=pdf.latex_source,
                plain_text=f"Optimized resume attempt {request.attempt}",
                pdf_result=pdf,
                is_valid_one_page_pdf=True,
                page_count=1,
                success=True,
            )

        def fake_send(sender, recipient, message_type, payload, context=None, metadata=None):
            if recipient == "resume_optimization" and message_type == "optimization.compile_baseline":
                pdf = PdfBuildResult(
                    success=True,
                    pdf_bytes=b"%PDF-1.4\n%baseline\n",
                    page_count=1,
                    latex_source=payload["latex_source"],
                )
                opt = ResumeOptimizationResult(
                    attempt=0,
                    profile_name=payload["profile_name"],
                    latex_source=payload["latex_source"],
                    plain_text="Baseline text",
                    pdf_result=pdf,
                    is_valid_one_page_pdf=True,
                    page_count=1,
                    success=True,
                )
                return type("Msg", (), {"payload": opt})()
            if recipient == "resume_optimization" and message_type == "optimization.save":
                from agents.resume_optimization.storage import save_generated_resume

                saved = save_generated_resume(
                    pdf_bytes=payload["pdf_bytes"],
                    company=payload["company"],
                    role=payload["role"],
                    output_dir=payload["output_dir"],
                    job_id=payload.get("job_id"),
                )
                return type("Msg", (), {"payload": saved})()
            return AgentCoordinator.send(coord, sender, recipient, message_type, payload, context=context, metadata=metadata)

        coord.evaluate_eligibility = fake_evaluate_eligibility  # type: ignore[method-assign]
        coord.select_resume = fake_select_resume  # type: ignore[method-assign]
        coord.select_fallback_resume = fake_select_fallback  # type: ignore[method-assign]
        coord.evaluate_resume = fake_evaluate_resume  # type: ignore[method-assign]
        coord.optimize_resume = fake_optimize_resume  # type: ignore[method-assign]
        coord.send = fake_send  # type: ignore[method-assign]
        return coord

    def test_eligible_auto_proceeds_and_retains_best_attempt(self):
        repo = InMemoryWorkflowRepo()
        wf_id = str(uuid.uuid4())
        repo.insert(
            wf_id,
            "Company: Acme AI\nRole: AI Engineer\nBuild LangGraph & FastAPI systems with Python and Redis.",
            created_at=datetime.now(timezone.utc) - timedelta(milliseconds=120),
        )
        coord = self._make_mocked_coordinator(eligible=True, suitable=True)
        pushed: list[tuple[str, str]] = []

        with tempfile.TemporaryDirectory() as tmpdir, patch(
            "agents.resume_optimization.storage.DEFAULT_GENERATED_RESUMES_DIR", tmpdir
        ), patch.dict(os.environ, {"GENERATED_RESUMES_DIR": "", "REUSE_EXISTING_RESUMES": "false"}):
            runner = ExternalResumeWorkflowRunner(repo, coordinator=coord)
            runner._push_sse = lambda name, row: pushed.append((name, row["status"]))  # type: ignore[method-assign]

            runner.run_start_workflow(wf_id, time.monotonic() - 0.05)

            final = repo.get_workflow(wf_id)
            assert final is not None
            self.assertEqual(final["status"], "completed")
            self.assertTrue(final["is_eligible"])
            self.assertTrue(final["suitable_resume_found"])
            self.assertFalse(final["requires_approval"])
            self.assertEqual(final["selected_profile"], "AI")
            self.assertEqual(final["optimization_attempts"], 2)
            self.assertEqual(final["best_attempt"], 2)
            self.assertEqual(final["final_match_score"], 95.5)
            self.assertEqual(final["final_selection_probability"], 81.5)
            self.assertEqual(final["baseline_match_score"], 74.0)
            self.assertTrue(final["resume_path"] and os.path.exists(final["resume_path"]))
            self.assertEqual(
                os.path.dirname(os.path.abspath(final["resume_path"])),
                os.path.abspath(tmpdir),
            )
            self.assertRegex(
                os.path.basename(final["resume_path"]),
                rf"^resume_acme_ai_ai_engineer_{wf_id[:8]}\.pdf$",
            )
            self.assertGreater(final["active_processing_ms"], 0)
            self.assertGreaterEqual(final["total_duration_ms"], final["active_processing_ms"])
            self.assertEqual(len(final["attempt_history"]), 3)
            self.assertTrue(any(e == "workflow_updated" and s == "completed" for e, s in pushed))

    def test_ineligible_pauses_then_resumes_after_approval_excluding_wait_time(self):
        repo = InMemoryWorkflowRepo()
        wf_id = str(uuid.uuid4())
        repo.insert(
            wf_id,
            "Principal Kernel Architect requiring 12+ years Linux C kernel engineering.",
            created_at=datetime.now(timezone.utc) - timedelta(milliseconds=80),
        )
        coord = self._make_mocked_coordinator(eligible=False, suitable=False)

        with tempfile.TemporaryDirectory() as tmpdir, patch(
            "agents.resume_optimization.storage.DEFAULT_GENERATED_RESUMES_DIR", tmpdir
        ), patch.dict(os.environ, {"GENERATED_RESUMES_DIR": "", "REUSE_EXISTING_RESUMES": "false"}):
            runner = ExternalResumeWorkflowRunner(repo, coordinator=coord)
            runner.run_start_workflow(wf_id, time.monotonic() - 0.03)

            paused = repo.get_workflow(wf_id)
            assert paused is not None
            self.assertEqual(paused["status"], "awaiting_approval")
            self.assertTrue(paused["requires_approval"])
            self.assertFalse(paused["is_eligible"])
            self.assertEqual(paused["selected_profile"], "MERN")
            phase1_active = paused["active_processing_ms"]

            # Simulate user waiting 300ms before clicking "Proceed Anyway"
            time.sleep(0.30)
            resumed_at = datetime.now(timezone.utc)
            approval_wait_ms = round((resumed_at - paused["paused_at"]).total_seconds() * 1000)
            repo.update_workflow(
                wf_id,
                {
                    "status": "queued",
                    "user_approved": True,
                    "resumed_at": resumed_at,
                    "approval_wait_ms": approval_wait_ms,
                },
            )

            runner.run_resume_after_approval(wf_id, time.monotonic() - 0.02, override_profile="Java")
            final = repo.get_workflow(wf_id)
            assert final is not None
            self.assertEqual(final["status"], "completed")
            self.assertEqual(final["selected_profile"], "Java")
            self.assertGreaterEqual(final["active_processing_ms"], phase1_active)
            self.assertGreaterEqual(final["approval_wait_ms"], 250)
            self.assertGreater(final["total_duration_ms"], final["active_processing_ms"] + 200)
            self.assertTrue(final["resume_path"] and os.path.exists(final["resume_path"]))

    def test_concurrent_workflows_remain_isolated(self):
        repo = InMemoryWorkflowRepo()
        coord = self._make_mocked_coordinator(eligible=True, suitable=True)
        wf_ids = [str(uuid.uuid4()) for _ in range(4)]
        for i, wf_id in enumerate(wf_ids):
            repo.insert(
                wf_id,
                f"Company: Org{i}\nRole: AI Engineer {i}\nBuild Python LangGraph FastAPI services.",
            )

        with tempfile.TemporaryDirectory() as tmpdir, patch(
            "agents.resume_optimization.storage.DEFAULT_GENERATED_RESUMES_DIR", tmpdir
        ), patch.dict(os.environ, {"GENERATED_RESUMES_DIR": "", "REUSE_EXISTING_RESUMES": "false"}):
            runner = ExternalResumeWorkflowRunner(repo, coordinator=coord)
            enq = time.monotonic()
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(runner.run_start_workflow, wf_id, enq) for wf_id in wf_ids]
                for fut in futures:
                    fut.result()

            paths = set()
            for wf_id in wf_ids:
                row = repo.get_workflow(wf_id)
                assert row is not None
                self.assertEqual(row["status"], "completed")
                self.assertEqual(row["final_match_score"], 95.5)
                self.assertEqual(len(row["attempt_history"]), 3)
                self.assertIn(wf_id[:6], row["matched_role"])
                self.assertTrue(row["resume_path"] and os.path.exists(row["resume_path"]))
                paths.add(row["resume_path"])
            self.assertEqual(len(paths), 4)


if __name__ == "__main__":
    unittest.main()
