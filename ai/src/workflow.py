import json
from utils.db import init_db, get_job, update_job
from graphs.graph import process_job_description, select_resume_deterministically, VALID_RESUMES
from utils.generic_llm import AllTokensExhaustedException

MAX_JOB_RETRIES = 3


def manage_job_workflow(job_id: str, redis_handler=None, msg_id: str = None):
    conn = None
    job = None
    try:
        conn = init_db()
        job = get_job(conn, job_id)

        if not job:
            if redis_handler and msg_id:
                if hasattr(redis_handler, "clear_retry_count"):
                    redis_handler.clear_retry_count(job_id)
                redis_handler.acknowledge_job(msg_id)
                redis_handler.remove_job_from_process_stream(msg_id)
            return None

        result = process_job_description(job)

        if not result or not isinstance(result, dict) or "eligible" not in result:
            raise ValueError(f"Processing failed or returned invalid result structure for job ID {job_id}")

        eligible_val = str(result.get("eligible", "NO")).strip().upper()
        is_eligible = eligible_val in ["YES", "TRUE", "ELIGIBLE"]

        structured_data = dict(result.get("structured_data") or {})
        if not structured_data:
            raise ValueError(f"Processing failed: structured_data is empty for job ID {job_id}")

        match_tier = str(result.get("match_tier") or ("HIGH" if is_eligible else "NO")).strip().upper()
        if is_eligible and match_tier not in ("HIGH", "STRETCH"):
            match_tier = "HIGH"
        elif not is_eligible:
            match_tier = "NO"

        structured_data["match_tier"] = match_tier

        reasoning = str(result.get("reasoning") or "").strip()
        if reasoning:
            structured_data["eligibility_reason"] = reasoning[:600]

        if is_eligible:
            fit_resume = result.get("fit_resume")
            secondary_resume = result.get("secondary_resume")
            if fit_resume not in VALID_RESUMES:
                fb_primary, fb_secondary = select_resume_deterministically(
                    structured_data,
                    job_role=str(job.get("role") or ""),
                    raw_text=str(job.get("description") or ""),
                )
                fit_resume = fb_primary
                if not secondary_resume and fb_secondary and fb_secondary != fit_resume:
                    secondary_resume = fb_secondary
            if secondary_resume in VALID_RESUMES and secondary_resume != fit_resume:
                structured_data["secondary_resume"] = secondary_resume
            else:
                structured_data.pop("secondary_resume", None)
        else:
            fit_resume = "NONE"
            structured_data.pop("secondary_resume", None)

        structured_json = json.dumps(structured_data, ensure_ascii=False)
        update_fields = {
            "description": structured_json,
            "fit_resume": fit_resume,
        }

        updated_job = update_job(conn, job_id, update_fields)

        if redis_handler and msg_id:
            if hasattr(redis_handler, "clear_retry_count"):
                redis_handler.clear_retry_count(job_id)
            redis_handler.acknowledge_job(msg_id)
            redis_handler.remove_job_from_process_stream(msg_id)

        return updated_job, is_eligible, update_fields["fit_resume"]

    except AllTokensExhaustedException:
        # Preserve message in Redis stream so a later worker restart can process it.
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
                        print(f"[Workflow] Retrying job {job_id} ({attempts}/{MAX_JOB_RETRIES}) after error: {e}")
                        redis_handler.requeue_job(job_id, msg_id)
                    else:
                        print(f"[Workflow] Job {job_id} exceeded {MAX_JOB_RETRIES} retries; moving to DLQ. Error: {e}")
                        redis_handler.send_to_dlq(job_id, msg_id, str(e))
                else:
                    redis_handler.acknowledge_job(msg_id)
                    redis_handler.remove_job_from_process_stream(msg_id)
            except Exception:
                pass
        raise e
    finally:
        if conn:
            conn.close()
