import json
from utils.db import init_db, get_job, update_job
from graphs.graph import process_job_description
from utils.generic_llm import AllTokensExhaustedException


def manage_job_workflow(job_id: str, redis_handler=None, msg_id: str = None):
    conn = None
    try:
        conn = init_db()
        job = get_job(conn, job_id)

        if not job:
            if redis_handler and msg_id:
                redis_handler.acknowledge_job(msg_id)
                redis_handler.remove_job_from_process_stream(msg_id)
            return None

        result = process_job_description(job)

        if not result or not isinstance(result, dict) or "eligible" not in result:
            raise ValueError(f"Processing failed or returned invalid result structure for job ID {job_id}")

        eligible_val = str(result.get("eligible", "NO")).strip().upper()
        is_eligible = eligible_val in ["YES", "TRUE", "ELIGIBLE"]

        structured_data = dict(result.get("structured_data", {}))
        if not structured_data:
            raise ValueError(f"Processing failed: structured_data is empty for job ID {job_id}")

        reasoning = str(result.get("reasoning") or "").strip()
        if reasoning:
            structured_data["eligibility_reason"] = reasoning[:600]

        structured_json = json.dumps(structured_data, ensure_ascii=False)
        fit_resume = result.get("fit_resume") if is_eligible else "NONE"
        if is_eligible and fit_resume not in ("AI", "FullStack"):
            is_eligible = False
            fit_resume = "NONE"

        update_fields = {
            "description": structured_json,
            "fit_resume": fit_resume,
        }

        updated_job = update_job(conn, job_id, update_fields)

        if redis_handler and msg_id:
            redis_handler.acknowledge_job(msg_id)
            redis_handler.remove_job_from_process_stream(msg_id)

        return updated_job, is_eligible, update_fields["fit_resume"]

    except AllTokensExhaustedException:
        # Preserve message in Redis stream so a later worker restart can process it.
        raise
    except Exception as e:
        if redis_handler and msg_id:
            try:
                redis_handler.acknowledge_job(msg_id)
                redis_handler.remove_job_from_process_stream(msg_id)
            except Exception:
                pass
        raise e
    finally:
        if conn:
            conn.close()
