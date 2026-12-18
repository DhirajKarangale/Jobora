import logging
from typing import Any, Dict, Optional

from graphs.constants import VALID_RESUMES
from resume_creation.filters import check_direct_company_apply_link
from resume_creation.manager import persist_resume_metadata, save_generated_resume
from resume_creation.matching import select_and_match_resume
from resume_creation.models import MAX_OPTIMIZATION_ATTEMPTS, TARGET_MATCH_SCORE, ResumeCandidate, ResumeCreationResult
from resume_creation.old_resume_checker import find_matching_existing_resume
from resume_creation.reevaluation import build_baseline_candidate, optimize_and_reevaluate
from utils.generic_llm import AllTokensExhaustedException

logger = logging.getLogger(__name__)


def _finalize_candidate_result(
    candidate: ResumeCandidate,
    *,
    profile_name: str,
    job_info: Dict[str, Any],
    job_id: str,
    company: str,
    role: str,
    attempts_run: int,
    output_dir: Optional[str],
    conn,
    persist_path: bool,
) -> ResumeCreationResult:
    if not candidate.is_valid_one_page_pdf:
        err_msg = (
            candidate.pdf_result.error
            if candidate.pdf_result
            else "PDF generation did not produce a valid one-page resume."
        )
        logger.error(
            "[ResumeCreation] Failed to produce a 1-page PDF for job %s (%s - %s): %s",
            job_id,
            company,
            role,
            err_msg,
        )
        return ResumeCreationResult(
            success=False,
            profile_name=profile_name,
            resume_path=None,
            matched_role=candidate.evaluation.matched_role,
            best_attempt=candidate.attempt,
            optimization_attempts=attempts_run,
            matching_score=candidate.evaluation.matching_score,
            shortlisting_chances=candidate.evaluation.shortlisting_chances,
            page_count=candidate.pdf_result.page_count if candidate.pdf_result else 0,
            summary=candidate.evaluation.summary,
            matched_keywords=candidate.evaluation.matched_keywords,
            missing_keywords=candidate.evaluation.missing_keywords,
            error=err_msg,
        )

    saved_path = save_generated_resume(
        pdf_bytes=candidate.pdf_result.pdf_bytes,
        company=job_info["company"],
        role=job_info["role"],
        output_dir=output_dir,
    )

    if persist_path and conn is not None and job_id:
        persist_resume_metadata(
            conn,
            job_id,
            resume_path=saved_path,
            matched_role=candidate.evaluation.matched_role,
            resume_match_score=candidate.evaluation.matching_score,
            shortlisting_chances=candidate.evaluation.shortlisting_chances,
        )

    return ResumeCreationResult(
        success=True,
        profile_name=profile_name,
        resume_path=saved_path,
        matched_role=candidate.evaluation.matched_role,
        best_attempt=candidate.attempt,
        optimization_attempts=attempts_run,
        matching_score=candidate.evaluation.matching_score,
        shortlisting_chances=candidate.evaluation.shortlisting_chances,
        page_count=candidate.pdf_result.page_count,
        summary=candidate.evaluation.summary,
        matched_keywords=candidate.evaluation.matched_keywords,
        missing_keywords=candidate.evaluation.missing_keywords,
    )


def run_resume_creation_pipeline(
    job: Dict[str, Any],
    profile_name: str,
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
    output_dir: Optional[str] = None,
    max_attempts: int = MAX_OPTIMIZATION_ATTEMPTS,
    conn=None,
    persist_path: bool = False,
) -> ResumeCreationResult:
    """
    Execute the optimized Resume Creation workflow for a shortlisted job:
    1. Resume Score Check: evaluate selected base resume; if >= threshold (>98% & VERY_HIGH), use it directly.
    2. Old Resume Check: scan existing generated PDFs (>=95% reuse directly; 90-95% LLM verify; <=90% reject).
    3. New Resume Creation: if no existing resume qualifies, optimize -> compile 1-page PDF -> re-evaluate -> save.
    """
    if profile_name not in VALID_RESUMES:
        raise ValueError(
            f"Resume creation requires a valid shortlisted profile ({', '.join(VALID_RESUMES)}), got '{profile_name}'."
        )

    company = str(job.get("company") or "company").strip()
    role = str(job.get("role") or (structured_data or {}).get("role") or "role").strip()
    job_id = str(job.get("id") or "")

    # Pre-check: skip ALL resume operations unless job has a direct company apply link.
    is_direct_link, link_reason = check_direct_company_apply_link(job)
    if not is_direct_link:
        logger.info(
            "[ResumeCreation] Skipping job %s (%s - %s): %s",
            job_id,
            company,
            role,
            link_reason,
        )
        return ResumeCreationResult(
            success=False,
            profile_name=profile_name,
            resume_path=None,
            skipped=True,
            error=link_reason,
        )

    try:
        # Step 1: Resume Score Check on the selected base resume
        baseline_latex, baseline_text, job_info, baseline_eval = select_and_match_resume(
            profile_name=profile_name,
            job=job,
            structured_data=structured_data,
            cleaned_text=cleaned_text,
        )

        precompiled_baseline: Optional[ResumeCandidate] = None
        if baseline_eval.meets_target():
            logger.info(
                "[ResumeCreation] Selected '%s' resume meets threshold (>%.0f%% & VERY_HIGH, score=%.1f%%) for job %s; using directly.",
                profile_name,
                TARGET_MATCH_SCORE,
                baseline_eval.matching_score,
                job_id,
            )
            precompiled_baseline = build_baseline_candidate(
                profile_name=profile_name,
                baseline_latex=baseline_latex,
                baseline_plain_text=baseline_text,
                job_info=job_info,
                baseline_evaluation=baseline_eval,
            )
            if precompiled_baseline.is_valid_one_page_pdf and precompiled_baseline.evaluation.meets_target():
                return _finalize_candidate_result(
                    precompiled_baseline,
                    profile_name=profile_name,
                    job_info=job_info,
                    job_id=job_id,
                    company=company,
                    role=role,
                    attempts_run=0,
                    output_dir=output_dir,
                    conn=conn,
                    persist_path=persist_path,
                )

        # Step 2: Old Resume Check Module (find and reuse previously generated resumes)
        old_resume_result = find_matching_existing_resume(
            job_info=job_info,
            profile_name=profile_name,
            resumes_dir=output_dir,
        )
        if old_resume_result.found and old_resume_result.selected_resume_path and old_resume_result.evaluation:
            eval_obj = old_resume_result.evaluation
            reused_path = old_resume_result.selected_resume_path
            if persist_path and conn is not None and job_id:
                persist_resume_metadata(
                    conn,
                    job_id,
                    resume_path=reused_path,
                    matched_role=eval_obj.matched_role,
                    resume_match_score=eval_obj.matching_score,
                    shortlisting_chances=eval_obj.shortlisting_chances,
                )
            return ResumeCreationResult(
                success=True,
                profile_name=profile_name,
                resume_path=reused_path,
                matched_role=eval_obj.matched_role,
                best_attempt=0,
                optimization_attempts=0,
                matching_score=eval_obj.matching_score,
                shortlisting_chances=eval_obj.shortlisting_chances,
                page_count=1,
                summary=eval_obj.summary,
                matched_keywords=eval_obj.matched_keywords,
                missing_keywords=eval_obj.missing_keywords,
                reused_existing=True,
                reuse_mode=old_resume_result.selection_mode,
            )

        # Step 3: New Resume Creation (Optimize -> Compile 1-page PDF -> Re-evaluate)
        best_candidate, attempts_run = optimize_and_reevaluate(
            profile_name=profile_name,
            baseline_latex=baseline_latex,
            baseline_plain_text=baseline_text,
            job_info=job_info,
            baseline_evaluation=precompiled_baseline.evaluation if precompiled_baseline else baseline_eval,
            max_attempts=max_attempts,
            baseline_candidate=precompiled_baseline,
        )
        return _finalize_candidate_result(
            best_candidate,
            profile_name=profile_name,
            job_info=job_info,
            job_id=job_id,
            company=company,
            role=role,
            attempts_run=attempts_run,
            output_dir=output_dir,
            conn=conn,
            persist_path=persist_path,
        )

    except AllTokensExhaustedException:
        raise
    except Exception as err:
        logger.exception("[ResumeCreation] Pipeline error for job %s (%s - %s): %s", job_id, company, role, err)
        return ResumeCreationResult(
            success=False,
            profile_name=profile_name,
            resume_path=None,
            error=str(err),
        )
