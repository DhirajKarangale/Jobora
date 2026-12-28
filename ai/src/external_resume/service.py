from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import signal
import sys
import threading
import time
from dotenv import load_dotenv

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
from external_resume.repository import WorkflowRepository
from external_resume.workflow_runner import ExternalResumeWorkflowRunner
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


class ExternalResumeServiceState:
    def __init__(self, max_workers: int) -> None:
        self.repo = WorkflowRepository()
        self.repo.ensure_table()
        interrupted = self.repo.mark_interrupted_running_workflows()
        if interrupted:
            logger.warning("Marked %d stale running workflow(s) as failed after restart.", interrupted)

        # Warm shared caches once on startup before concurrent tasks arrive.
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
            if q.get("user_approved"):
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

    def submit_resume(self, workflow_id: str, profile_name: str | None = None) -> None:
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


def make_handler(state: ExternalResumeServiceState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            logger.debug("HTTP %s", format % args)

        def _send_json(self, status_code: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw) if raw else {}

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(200, state.stats())
                return
            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            try:
                data = self._read_json()
            except Exception as err:
                self._send_json(400, {"error": f"Invalid JSON body: {err}"})
                return

            workflow_id = str(data.get("workflow_id") or data.get("workflowId") or "").strip()
            if not workflow_id:
                self._send_json(400, {"error": "Missing workflow_id"})
                return

            if self.path == "/workflows/start":
                state.submit_start(workflow_id)
                self._send_json(202, {"accepted": True, "workflowId": workflow_id})
                return

            if self.path == "/workflows/resume":
                profile_name = data.get("profile_name") or data.get("profileName")
                state.submit_resume(workflow_id, profile_name=profile_name)
                self._send_json(202, {"accepted": True, "workflowId": workflow_id})
                return

            self._send_json(404, {"error": "Not found"})

    return Handler


def main() -> None:
    port = _parse_int_env("EXTERNAL_RESUME_SERVICE_PORT", 2405, minimum=1024)
    max_workers = _parse_int_env("EXTERNAL_RESUME_MAX_WORKERS", 4, minimum=1)

    state = ExternalResumeServiceState(max_workers=max_workers)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    server.daemon_threads = True

    def _shutdown(signum, frame):
        logger.info("Shutting down external resume service (signal %s)...", signum)
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info("External resume service listening on http://127.0.0.1:%d (max_workers=%d)", port, max_workers)
    sys.stdout.flush()
    try:
        server.serve_forever()
    finally:
        server.server_close()
        state.executor.shutdown(wait=False)


if __name__ == "__main__":
    main()
