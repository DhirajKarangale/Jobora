import json
import logging
import os
import psycopg2
from utils.db import init_db, get_job, update_job, ensure_job_status_column, safe_close
from graphs.graph import (
    ROLE_CATEGORY_PRIORITY,
    VALID_RESUMES,
    VALID_ROLE_CATEGORIES,
    is_eligible_flag,
    process_job_description,
    select_resume_deterministically,
)
from resume_creation import (
    ResumeCreationResult,
    check_direct_company_apply_link,
    check_ignored_resume_apply_link,
    compute_deterministic_match_report,
    ensure_resume_path_column,
    run_resume_creation_pipeline,
)
from llm import AllTokensExhaustedException

logger = logging.getLogger(__name__)
MAX_JOB_RETRIES = 3
_resume_column_verified = False


def manage_job_workflow(job_id: str, redis_handler=None, msg_id: str = None):
    global _resume_column_verified
    if not job_id:
        raise ValueError("job_id must be non-empty.")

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

        result = process_job_description(job)

        if not result or not isinstance(result, dict) or "eligible" not in result:
            raise ValueError(f"Processing failed or returned invalid result structure for job ID {job_id}")

        eligible_val = result.get("eligible", "NO")
        is_eligible = is_eligible_flag(eligible_val)

        structured_data = dict(result.get("structured_data") or {})
        if not structured_data:
            raise ValueError(f"Processing failed: structured_data is empty for job ID {job_id}")

        match_tier = str(result.get("match_tier") or ("HIGH" if is_eligible else "NO")).strip().upper()
        if is_eligible and match_tier not in ("HIGH", "STRETCH"):
            match_tier = "HIGH"
        elif not is_eligible:
            match_tier = "NO"

        role_category = str(result.get("role_category") or ("OTHER" if not is_eligible else "")).strip()
        if role_category not in VALID_ROLE_CATEGORIES:
            role_category = result.get("fit_resume") if result.get("fit_resume") in VALID_RESUMES else "OTHER"
        role_priority = int(result.get("role_priority") or ROLE_CATEGORY_PRIORITY.get(role_category, 4))

        structured_data["match_tier"] = match_tier
        structured_data["role_category"] = role_category
        structured_data["role_priority"] = role_priority

        reasoning = str(result.get("reasoning") or "").strip()
        if reasoning:
            structured_data["eligibility_reason"] = reasoning[:1200]

        if is_eligible:
            fit_resume = result.get("fit_resume")
            secondary_resume = result.get("secondary_resume")
            if fit_resume not in VALID_RESUMES:
                fb_primary, fb_secondary = select_resume_deterministically(
                    structured_data,
                    job_role=str(job.get("role") or ""),
                    raw_text=str(job.get("description") or ""),
                    role_category=role_category if role_category in VALID_RESUMES else None,
                )
                fit_resume = fb_primary
                if not secondary_resume and fb_secondary and fb_secondary != fit_resume:
                    secondary_resume = fb_secondary
            if secondary_resume in VALID_RESUMES and secondary_resume != fit_resume:
                structured_data["secondary_resume"] = secondary_resume
            else:
                structured_data.pop("secondary_resume", None)
        else:
            fit_resume = None
            structured_data.pop("secondary_resume", None)

        resume_path = None
        matched_role = None
        resume_match_score = None
        selection_probability = None
        shortlisting_chances = None

        is_ignored_resume_link, ignored_link_reason = check_ignored_resume_apply_link(job)

        def _attach_deterministic_diagnostics(target_profile: str, eligible_flag: bool) -> None:
            nonlocal matched_role, resume_match_score, selection_probability, shortlisting_chances
            report = compute_deterministic_match_report(
                profile_name=target_profile,
                job=job,
                structured_data=structured_data,
                cleaned_text=str(result.get("cleaned_description") or ""),
                extra_rejection_reasons=[reasoning] if (not eligible_flag and reasoning) else None,
                is_eligible=eligible_flag,
            )
            diag_res = ResumeCreationResult(
                success=False,
                profile_name=target_profile,
                matched_role=report.matched_role,
                matching_score=report.matching_score,
                selection_probability=float(report.selection_probability or 0.0),
                baseline_match_score=report.matching_score,
                baseline_selection_probability=report.selection_probability,
                shortlisting_chances=report.shortlisting_chances,
                summary=report.summary,
                matched_keywords=report.matched_keywords,
                missing_keywords=report.missing_keywords,
                dimension_scores=report.dimension_scores,
                experience_fit=report.experience_fit,
                partial_matches=report.partial_matches,
                missing_mandatory=report.missing_mandatory,
                critical_blockers=report.critical_blockers,
                applied_caps=report.applied_caps,
                gap_analysis=report.gap_analysis,
                rejection_reasons=report.rejection_reasons,
                resume_improvements=report.resume_improvements,
                skipped=True,
            )
            structured_data.update(diag_res.to_metadata_dict())
            matched_role = report.matched_role or None
            resume_match_score = round(float(report.matching_score), 2)
            selection_probability = round(float(report.selection_probability or 0.0), 2)
            shortlisting_chances = report.shortlisting_chances or None

        if is_ignored_resume_link:
            logger.info(
                "Skipping resume creation module for job %s (%s - %s): %s",
                job_id,
                job.get("company"),
                job.get("role"),
                ignored_link_reason,
            )
        elif is_eligible and fit_resume in VALID_RESUMES:
            enable_resume_creation = os.getenv("ENABLE_RESUME_CREATION", "true").strip().lower() not in (
                "0", "false", "no", "off"
            )
            require_direct_link = os.getenv("REQUIRE_DIRECT_APPLY_LINK", "false").strip().lower() in (
                "1", "true", "yes", "on"
            )
            reuse_existing = os.getenv("REUSE_EXISTING_RESUMES", "false").strip().lower() in (
                "1", "true", "yes", "on"
            )
            ran_pipeline = False
            if enable_resume_creation:
                is_direct_link, link_reason = (
                    check_direct_company_apply_link(job)
                    if require_direct_link
                    else (True, "")
                )
                if not is_direct_link:
                    logger.info(
                        "Skipping resume creation for job %s (%s - %s): %s",
                        job_id,
                        job.get("company"),
                        job.get("role"),
                        link_reason,
                    )
                else:
                    resume_result = run_resume_creation_pipeline(
                        job=job,
                        profile_name=fit_resume,
                        structured_data=structured_data,
                        cleaned_text=str(result.get("cleaned_description") or ""),
                        conn=None,
                        persist_path=False,
                        require_direct_link=require_direct_link,
                        reuse_existing=reuse_existing,
                    )
                    if not resume_result.skipped:
                        ran_pipeline = True
                        structured_data.update(resume_result.to_metadata_dict())
                        matched_role = resume_result.matched_role or None
                        resume_match_score = round(float(resume_result.matching_score), 2)
                        selection_probability = round(float(resume_result.selection_probability), 2)
                        shortlisting_chances = resume_result.shortlisting_chances or None
                        if resume_result.success and resume_result.resume_path:
                            resume_path = resume_result.resume_path
                            action_label = (
                                f"Reused existing resume ({resume_result.reuse_mode})"
                                if resume_result.reused_existing
                                else "Generated resume"
                            )
                            logger.info(
                                "%s for job %s: %s (matched_role=%s, score=%.1f%%, sel=%.1f%%, chances=%s, pages=%d, attempts=%d)",
                                action_label,
                                job_id,
                                resume_path,
                                matched_role,
                                resume_result.matching_score,
                                resume_result.selection_probability,
                                resume_result.shortlisting_chances,
                                resume_result.page_count,
                                resume_result.optimization_attempts,
                            )
                        else:
                            logger.warning(
                                "Resume creation did not produce a saved PDF for job %s: %s",
                                job_id,
                                resume_result.error,
                            )
            if not ran_pipeline:
                _attach_deterministic_diagnostics(fit_resume, eligible_flag=True)
        else:
            # Evaluate/optimize closest track for ineligible jobs when PROCESS_INELIGIBLE_RESUMES=true; else deterministic diagnostics.
            fb_profile, _ = select_resume_deterministically(
                structured_data,
                job_role=str(job.get("role") or ""),
                raw_text=str(job.get("description") or ""),
                role_category=role_category if role_category in VALID_RESUMES else None,
            )
            chosen_fb = fb_profile or "MERN"
            process_ineligible = os.getenv("PROCESS_INELIGIBLE_RESUMES", "false").strip().lower() in (
                "1", "true", "yes", "on"
            )
            ran_inelig = False
            if process_ineligible and os.getenv("ENABLE_RESUME_CREATION", "true").strip().lower() not in ("0", "false", "no", "off"):
                resume_result = run_resume_creation_pipeline(
                    job=job,
                    profile_name=chosen_fb,
                    structured_data=structured_data,
                    cleaned_text=str(result.get("cleaned_description") or ""),
                    conn=None,
                    persist_path=False,
                    require_direct_link=False,
                    reuse_existing=False,
                )
                if not resume_result.skipped:
                    ran_inelig = True
                    structured_data.update(resume_result.to_metadata_dict())
                    matched_role = resume_result.matched_role or None
                    resume_match_score = round(float(resume_result.matching_score), 2)
                    selection_probability = round(float(resume_result.selection_probability), 2)
                    shortlisting_chances = resume_result.shortlisting_chances or None
                    if resume_result.success and resume_result.resume_path:
                        resume_path = resume_result.resume_path
            if not ran_inelig:
                _attach_deterministic_diagnostics(chosen_fb, eligible_flag=False)

        existing_status = str(job.get("status") or "").strip().lower()
        if existing_status in ("applied", "expired"):
            job_status = existing_status
        else:
            job_status = "open_to_apply" if is_eligible else "not_eligible"

        structured_json = json.dumps(structured_data, ensure_ascii=False)
        update_fields = {
            "description": structured_json,
            "fit_resume": fit_resume,
            "status": job_status,
            "resume_path": resume_path,
            "matched_role": matched_role,
            "resume_match_score": resume_match_score,
            "selection_probability": selection_probability,
            "shortlisting_chances": shortlisting_chances,
        }

        # Reopen a fresh connection after long-running LLM/PDF work to avoid idle SSL drops.
        for db_attempt in range(2):
            try:
                conn = init_db()
                updated_job = update_job(conn, job_id, update_fields)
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
