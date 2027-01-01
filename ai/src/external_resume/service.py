"""FastAPI service replacing stdlib ThreadingHTTPServer for concurrent external resume workflows."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import hmac
import logging
import os
import sys
import threading
import time
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
import uvicorn

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

_ENV_PATH = os.path.abspath(os.path.join(SRC_DIR, "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")

from agents.coordinator.coordinator import get_default_coordinator
from external_resume.job_validator import evaluate_job_for_validation
from external_resume.repository import WorkflowRepository
from external_resume.workflow_runner import ExternalResumeWorkflowRunner
from question_answering.router import router as qa_router
from email_generator.router import router as email_router
from profile_chat.router import router as profile_chat_router
from utils.db import close_db_pool
from utils.profile_parser import parse_candidate_profile

logger = logging.getLogger(__name__)


def _parse_int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


class StartWorkflowRequest(BaseModel):
    workflow_id: Optional[str] = None
    workflowId: Optional[str] = None

    def resolved_id(self) -> str:
        return str(self.workflow_id or self.workflowId or "").strip()


class ResumeWorkflowRequest(StartWorkflowRequest):
    profile_name: Optional[str] = Field(default=None)
    profileName: Optional[str] = Field(default=None)

    def resolved_profile(self) -> Optional[str]:
        val = self.profile_name or self.profileName
        return str(val).strip() if val else None


class ValidateJobRequest(BaseModel):
    jd_text: str = Field(default="")
    company: Optional[str] = Field(default=None)
    role: Optional[str] = Field(default=None)
    job_url: Optional[str] = Field(default=None)
    external_job_id: Optional[str] = Field(default=None)
    portal_name: Optional[str] = Field(default=None)
    deterministic_only: bool = Field(default=True)


class ExternalResumeServiceState:
    def __init__(self, max_workers: int) -> None:
        # Ensure the external resume service never loads the local embedding model into GPU/RAM.
        os.environ["JOBORA_EMBEDDING_WORKER"] = "0"
        self.repo = WorkflowRepository()
        self.repo.ensure_table()
        interrupted = self.repo.mark_interrupted_running_workflows()
        if interrupted:
            logger.warning("Marked %d stale running workflow(s) as failed after restart.", interrupted)

        parse_candidate_profile()
        self.coordinator = get_default_coordinator()
        self.runner = ExternalResumeWorkflowRunner(self.repo, coordinator=self.coordinator)
        self.max_workers = max_workers
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ext-resume")
        self._lock = threading.Lock()
        self._active_count = 0
        self._queued_count = 0

        for q in self.repo.get_queued_workflows():
            wf_id = str(q["id"])
            if q.get("user_approved") and q.get("is_eligible") is not None:
                self.submit_resume(wf_id, profile_name=q.get("selected_profile"))
            else:
                self.submit_start(wf_id)

    def submit_start(self, workflow_id: str) -> None:
        enqueued_mono = time.monotonic()
        with self._lock:
            self._queued_count += 1

        def _task():
            with self._lock:
                self._queued_count = max(0, self._queued_count - 1)
                self._active_count += 1
            try:
                self.runner.run_start_workflow(workflow_id, enqueued_mono)
            finally:
                with self._lock:
                    self._active_count = max(0, self._active_count - 1)

        self.executor.submit(_task)

    def submit_resume(self, workflow_id: str, profile_name: Optional[str] = None) -> None:
        enqueued_mono = time.monotonic()
        with self._lock:
            self._queued_count += 1

        def _task():
            with self._lock:
                self._queued_count = max(0, self._queued_count - 1)
                self._active_count += 1
            try:
                self.runner.run_resume_after_approval(workflow_id, enqueued_mono, override_profile=profile_name)
            finally:
                with self._lock:
                    self._active_count = max(0, self._active_count - 1)

        self.executor.submit(_task)

    def stats(self) -> dict:
        with self._lock:
            return {
                "status": "ok",
                "maxWorkers": self.max_workers,
                "activeWorkers": self._active_count,
                "queuedTasks": self._queued_count,
            }

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False)
        close_db_pool()


def _verify_token(x_internal_token: Optional[str]) -> None:
    expected = os.getenv("EXTERNAL_RESUME_AUTH_TOKEN", "").strip()
    if not expected:
        return
    if not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Unauthorized internal request")


def create_app() -> FastAPI:
    state_holder: dict[str, ExternalResumeServiceState] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        max_workers = _parse_int_env("EXTERNAL_RESUME_MAX_WORKERS", 4, minimum=1)
        state = ExternalResumeServiceState(max_workers=max_workers)
        state_holder["state"] = state
        logger.info("External resume FastAPI service ready (max_workers=%d)", max_workers)
        try:
            yield
        finally:
            state.shutdown()

    app = FastAPI(title="Jobora External Resume Service", lifespan=lifespan)
    app.include_router(qa_router)
    app.include_router(email_router)
    app.include_router(profile_chat_router)

    @app.get("/health")
    def health():
        return state_holder["state"].stats()

    @app.post("/workflows/start", status_code=202)
    def start_workflow(
        body: StartWorkflowRequest,
        x_internal_token: Optional[str] = Header(default=None),
    ):
        _verify_token(x_internal_token)
        wf_id = body.resolved_id()
        if not wf_id:
            raise HTTPException(status_code=400, detail="Missing workflow_id")
        state_holder["state"].submit_start(wf_id)
        return {"accepted": True, "workflowId": wf_id}

    @app.post("/workflows/resume", status_code=202)
    def resume_workflow(
        body: ResumeWorkflowRequest,
        x_internal_token: Optional[str] = Header(default=None),
    ):
        _verify_token(x_internal_token)
        wf_id = body.resolved_id()
        if not wf_id:
            raise HTTPException(status_code=400, detail="Missing workflow_id")
        state_holder["state"].submit_resume(wf_id, profile_name=body.resolved_profile())
        return {"accepted": True, "workflowId": wf_id}

    @app.post("/jobs/validate")
    def validate_job(
        body: ValidateJobRequest,
        x_internal_token: Optional[str] = Header(default=None),
    ):
        _verify_token(x_internal_token)
        try:
            return evaluate_job_for_validation(
                state_holder["state"].coordinator,
                jd_text=body.jd_text,
                company=body.company,
                role=body.role,
                job_url=body.job_url,
                external_job_id=body.external_job_id,
                portal_name=body.portal_name,
                deterministic_only=body.deterministic_only,
            )
        except Exception as exc:
            logger.exception("Job validation evaluation failed: %s", exc)
            raise HTTPException(status_code=500, detail=f"Job validation evaluation failed: {exc}")

    return app


app = create_app()


def main() -> None:
    port = _parse_int_env("EXTERNAL_RESUME_SERVICE_PORT", 2405, minimum=1024)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
