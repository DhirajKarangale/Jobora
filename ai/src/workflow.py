import json
import logging
from typing import Optional
import psycopg2

from agents import AgentCoordinator, get_default_coordinator
from agents.resume_optimization.storage import ensure_resume_path_column
from llm import AllTokensExhaustedException
from utils.db import init_db, get_job, update_job, ensure_job_status_column, safe_close

logger = logging.getLogger(__name__)
MAX_JOB_RETRIES = 3
_resume_column_verified = False
_raw_jd_cols_present: Optional[bool] = None


def _check_raw_jd_columns(conn) -> bool:
    global _raw_jd_cols_present
    if _raw_jd_cols_present is not None:
        return _raw_jd_cols_present
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'jobs'
                  AND column_name IN ('raw_description', 'structured_data');
                """
            )
            found = {r[0] for r in cur.fetchall()}
        _raw_jd_cols_present = {"raw_description", "structured_data"}.issubset(found)
    except Exception:
        _raw_jd_cols_present = False
    return _raw_jd_cols_present


def manage_job_workflow(
    job_id: str,
    redis_handler=None,
    msg_id: str = None,
    coordinator: Optional[AgentCoordinator] = None,
):
    global _resume_column_verified
    if not job_id:
        raise ValueError("job_id must be non-empty.")

    active_coordinator = coordinator or get_default_coordinator()
    conn = None
    job = None
    try:
        conn = init_db()
        if not _resume_column_verified:
            ensure_resume_path_column(conn)
            ensure_job_status_column(conn)
            _resume_column_verified = True
        job = get_job(conn, job_id)
        safe_close(conn)
        conn = None

        if not job:
            if redis_handler and msg_id:
                if hasattr(redis_handler, "clear_retry_count"):
                    redis_handler.clear_retry_count(job_id)
                redis_handler.acknowledge_job(msg_id)
                redis_handler.remove_job_from_process_stream(msg_id)
            return None

        wf_result = active_coordinator.run_job_workflow(job)
        is_eligible = wf_result.is_eligible
        update_fields = wf_result.update_fields

        # Reopen/borrow a fresh connection after long-running LLM/PDF work to avoid idle SSL drops.
        updated_job = None
        for db_attempt in range(2):
            try:
                conn = init_db()
                has_raw_cols = _check_raw_jd_columns(conn)
                if has_raw_cols:
                    candidate_raw = job.get("raw_description") or job.get("description")
                    raw_desc_val = (
                        candidate_raw
                        if (isinstance(candidate_raw, str) and not candidate_raw.lstrip().startswith("{"))
                        else None
                    )
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE jobs SET raw_description = COALESCE(raw_description, %s), structured_data = %s::jsonb WHERE id = %s;",
                            (raw_desc_val, json.dumps(wf_result.structured_data, ensure_ascii=False), job_id),
                        )
                    conn.commit()
                updated_job = update_job(conn, job_id, update_fields, preserve_terminal_status=True)
                break
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as db_err:
                safe_close(conn)
                conn = None
                if db_attempt == 1:
                    raise
                logger.warning(
                    "DB connection lost while updating job %s (%s); reconnecting and retrying once.",
                    job_id,
                    db_err,
                )
        safe_close(conn)
        conn = None
        if updated_job is None:
            logger.warning("Job %s disappeared before DB update completed.", job_id)

        if redis_handler and msg_id:
            if hasattr(redis_handler, "clear_retry_count"):
                redis_handler.clear_retry_count(job_id)
            redis_handler.acknowledge_job(msg_id)
            redis_handler.remove_job_from_process_stream(msg_id)

        return updated_job, is_eligible, update_fields["fit_resume"]

    except AllTokensExhaustedException:
        # Requeue as a fresh entry so a later worker restart picks it up immediately via ">".
        if redis_handler and msg_id:
            try:
                if hasattr(redis_handler, "requeue_job"):
                    redis_handler.requeue_job(job_id, msg_id)
            except Exception:
                logger.exception(
                    "Failed to requeue job %s (msg_id=%s) after token exhaustion; leaving pending for reclaim.",
                    job_id,
                    msg_id,
                )
        raise
    except Exception as e:
        if redis_handler and msg_id:
            try:
                if (
                    hasattr(redis_handler, "increment_retry_count")
                    and hasattr(redis_handler, "requeue_job")
                    and hasattr(redis_handler, "send_to_dlq")
                ):
                    attempts = redis_handler.increment_retry_count(job_id)
                    if attempts < MAX_JOB_RETRIES:
                        logger.warning(
                            "Retrying job %s (%d/%d) after error: %s",
                            job_id,
                            attempts,
                            MAX_JOB_RETRIES,
                            e,
                        )
                        redis_handler.requeue_job(job_id, msg_id)
                    else:
                        logger.error(
                            "Job %s exceeded %d retries; moving to DLQ. Error: %s",
                            job_id,
                            MAX_JOB_RETRIES,
                            e,
                        )
                        redis_handler.send_to_dlq(job_id, msg_id, str(e))
                else:
                    redis_handler.acknowledge_job(msg_id)
                    redis_handler.remove_job_from_process_stream(msg_id)
            except Exception:
                logger.exception("Failed handling Redis retry/DLQ transition for job %s (msg_id=%s).", job_id, msg_id)
        raise e
    finally:
        safe_close(conn)
