from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import psycopg2
from psycopg2.extras import RealDictCursor

from utils.db import init_db, safe_close, safe_rollback

logger = logging.getLogger(__name__)

CREATE_WORKFLOWS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS resume_creation_workflows (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'External Job Opportunity',
  company TEXT,
  role TEXT,
  jd_text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  current_stage TEXT NOT NULL DEFAULT 'queued',
  current_agent TEXT NOT NULL DEFAULT 'coordinator',
  current_activity TEXT NOT NULL DEFAULT 'Queued for processing...',
  progress_percent INTEGER NOT NULL DEFAULT 0,
  progress_events JSONB NOT NULL DEFAULT '[]'::jsonb,
  is_eligible BOOLEAN,
  eligibility_reasoning TEXT,
  match_tier TEXT,
  role_category TEXT,
  selected_profile TEXT,
  secondary_profile TEXT,
  selection_reasoning TEXT,
  suitable_resume_found BOOLEAN,
  requires_approval BOOLEAN NOT NULL DEFAULT false,
  approval_reason TEXT,
  user_approved BOOLEAN,
  structured_data JSONB,
  cleaned_description TEXT,
  resume_path TEXT,
  matched_role TEXT,
  baseline_match_score NUMERIC(5,2),
  baseline_selection_probability NUMERIC(5,2),
  final_match_score NUMERIC(5,2),
  final_selection_probability NUMERIC(5,2),
  shortlisting_chances TEXT,
  optimization_attempts INTEGER NOT NULL DEFAULT 0,
  best_attempt INTEGER NOT NULL DEFAULT 0,
  page_count INTEGER NOT NULL DEFAULT 0,
  attempt_history JSONB NOT NULL DEFAULT '[]'::jsonb,
  evaluation_summary TEXT,
  matched_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
  missing_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
  gap_analysis JSONB,
  job_status TEXT,
  job_url TEXT,
  external_job_id TEXT,
  job_record_id UUID,
  error_message TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  started_at TIMESTAMPTZ,
  paused_at TIMESTAMPTZ,
  resumed_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  active_processing_ms INTEGER NOT NULL DEFAULT 0,
  queue_time_ms INTEGER NOT NULL DEFAULT 0,
  approval_wait_ms INTEGER NOT NULL DEFAULT 0,
  total_duration_ms INTEGER NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rcw_created_at ON resume_creation_workflows (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_rcw_status ON resume_creation_workflows (status);
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_status TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_url TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS external_job_id TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_record_id UUID;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS dimension_scores JSONB;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS score_explanation JSONB;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS jd_match_version TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS probability_model_version TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS probability_calibration_status TEXT;
"""

_JSONB_COLUMNS = frozenset({
    "progress_events",
    "structured_data",
    "attempt_history",
    "matched_keywords",
    "missing_keywords",
    "gap_analysis",
    "dimension_scores",
    "score_explanation",
})


class WorkflowRepository:
    """Thread-safe PostgreSQL repository for `resume_creation_workflows`."""

    @staticmethod
    def _run_with_conn(fn):
        last_err: Optional[Exception] = None
        for attempt in range(2):
            conn = None
            try:
                conn = init_db()
                result = fn(conn)
                return result
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as err:
                last_err = err
                safe_close(conn)
                conn = None
                if attempt == 1:
                    raise
                logger.warning("Transient DB connection error (%s); retrying once.", err)
            finally:
                safe_close(conn)
        if last_err:
            raise last_err

    def ensure_table(self) -> None:
        def _op(conn):
            try:
                with conn.cursor() as cur:
                    cur.execute(CREATE_WORKFLOWS_TABLE_SQL)
                conn.commit()
            except Exception:
                safe_rollback(conn)
                raise

        self._run_with_conn(_op)

    def mark_interrupted_running_workflows(self) -> int:
        """Mark any workflows left in `running` state from a prior process crash as `failed`."""
        def _op(conn):
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE resume_creation_workflows
                        SET status = 'failed',
                            current_stage = 'failed',
                            current_activity = 'Workflow interrupted by server restart.',
                            error_message = COALESCE(error_message, 'Workflow interrupted by server restart.'),
                            completed_at = COALESCE(completed_at, NOW()),
                            total_duration_ms = GREATEST(
                                active_processing_ms,
                                ROUND(EXTRACT(EPOCH FROM (NOW() - created_at)) * 1000)::integer
                            ),
                            updated_at = NOW()
                        WHERE status = 'running';
                        """
                    )
                    count = cur.rowcount or 0
                conn.commit()
                return count
            except Exception:
                safe_rollback(conn)
                raise

        return int(self._run_with_conn(_op) or 0)

    def get_queued_workflows(self) -> List[Dict[str, Any]]:
        """Fetch workflows still in `queued` status so a restarted service can process them."""
        def _op(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT id, user_approved, selected_profile, is_eligible
                    FROM resume_creation_workflows
                    WHERE status = 'queued'
                    ORDER BY created_at ASC;
                    """
                )
                return [dict(r) for r in cur.fetchall()]

        return self._run_with_conn(_op) or []

    def get_workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        def _op(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM resume_creation_workflows WHERE id = %s::uuid;", (workflow_id,))
                row = cur.fetchone()
                return dict(row) if row else None

        return self._run_with_conn(_op)

    def update_workflow(self, workflow_id: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not fields:
            return self.get_workflow(workflow_id)

        def _op(conn):
            assignments: List[str] = []
            values: List[Any] = []
            for key, val in fields.items():
                if key in _JSONB_COLUMNS:
                    assignments.append(f"{key} = %s::jsonb")
                    values.append(json.dumps(val, ensure_ascii=False) if val is not None else None)
                else:
                    assignments.append(f"{key} = %s")
                    values.append(val)
            assignments.append("updated_at = NOW()")
            values.append(workflow_id)

            query = (
                f"UPDATE resume_creation_workflows SET {', '.join(assignments)} "
                f"WHERE id = %s::uuid RETURNING *;"
            )
            try:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(query, values)
                    row = cur.fetchone()
                conn.commit()
                return dict(row) if row else None
            except Exception:
                safe_rollback(conn)
                raise

        return self._run_with_conn(_op)

    def append_progress_event(
        self,
        workflow_id: str,
        event: Dict[str, Any],
        *,
        fields: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically append a progress event to `progress_events` and update optional scalar columns."""
        def _op(conn):
            assignments: List[str] = [
                "progress_events = COALESCE(progress_events, '[]'::jsonb) || %s::jsonb"
            ]
            values: List[Any] = [json.dumps([event], ensure_ascii=False)]

            if fields:
                for key, val in fields.items():
                    if key in _JSONB_COLUMNS:
                        assignments.append(f"{key} = %s::jsonb")
                        values.append(json.dumps(val, ensure_ascii=False) if val is not None else None)
                    else:
                        assignments.append(f"{key} = %s")
                        values.append(val)

            assignments.append("updated_at = NOW()")
            values.append(workflow_id)
            query = (
                f"UPDATE resume_creation_workflows SET {', '.join(assignments)} "
                f"WHERE id = %s::uuid RETURNING *;"
            )
            try:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(query, values)
                    row = cur.fetchone()
                conn.commit()
                return dict(row) if row else None
            except Exception:
                safe_rollback(conn)
                raise

        return self._run_with_conn(_op)
