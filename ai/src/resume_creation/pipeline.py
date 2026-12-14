import logging
from typing import Any, Dict, Optional

from graphs.constants import VALID_RESUMES
from resume_creation.filters import check_direct_company_apply_link
from resume_creation.manager import persist_resume_metadata, save_generated_resume
from resume_creation.matching import select_and_match_resume
from resume_creation.models import MAX_OPTIMIZATION_ATTEMPTS, ResumeCreationResult
from resume_creation.reevaluation import optimize_and_reevaluate
from utils.generic_llm import AllTokensExhaustedException

logger = logging.getLogger(__name__)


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
    Execute the complete Resume Creation workflow for a shortlisted job:
    1. Resume Selection & Matching
    2. Resume Optimization (if score <= 95% or shortlisting != VERY_HIGH)
    3. LaTeX to PDF Conversion via PyTinyTeX (strictly 1 page)
    4. Re-evaluation (max 2 optimization attempts, keep best)
    5. Resume Management (save as resume_companyname_jobrole.pdf in ai/resumes)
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
        # Step 1: Resume Selection & Matching
        baseline_latex, baseline_text, job_info, baseline_eval = select_and_match_resume(
            profile_name=profile_name,
            job=job,
            structured_data=structured_data,
            cleaned_text=cleaned_text,
        )

        # Steps 2, 3 & 4: Optimize -> Compile (1 page) -> Re-evaluate (up to max_attempts)
        best_candidate, attempts_run = optimize_and_reevaluate(
            profile_name=profile_name,
            baseline_latex=baseline_latex,
            baseline_plain_text=baseline_text,
            job_info=job_info,
            baseline_evaluation=baseline_eval,
            max_attempts=max_attempts,
        )

        if not best_candidate.is_valid_one_page_pdf:
            err_msg = (
                best_candidate.pdf_result.error
                if best_candidate.pdf_result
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
                matched_role=best_candidate.evaluation.matched_role,
                best_attempt=best_candidate.attempt,
                optimization_attempts=attempts_run,
                matching_score=best_candidate.evaluation.matching_score,
                shortlisting_chances=best_candidate.evaluation.shortlisting_chances,
                page_count=best_candidate.pdf_result.page_count if best_candidate.pdf_result else 0,
                summary=best_candidate.evaluation.summary,
                matched_keywords=best_candidate.evaluation.matched_keywords,
                missing_keywords=best_candidate.evaluation.missing_keywords,
                error=err_msg,
            )

        # Step 5: Save final best-performing 1-page PDF
        saved_path = save_generated_resume(
            pdf_bytes=best_candidate.pdf_result.pdf_bytes,
            company=job_info["company"],
            role=job_info["role"],
            output_dir=output_dir,
        )

        if persist_path and conn is not None and job_id:
            persist_resume_metadata(
                conn,
                job_id,
                resume_path=saved_path,
                matched_role=best_candidate.evaluation.matched_role,
                resume_match_score=best_candidate.evaluation.matching_score,
                shortlisting_chances=best_candidate.evaluation.shortlisting_chances,
            )

        return ResumeCreationResult(
            success=True,
            profile_name=profile_name,
            resume_path=saved_path,
            matched_role=best_candidate.evaluation.matched_role,
            best_attempt=best_candidate.attempt,
            optimization_attempts=attempts_run,
            matching_score=best_candidate.evaluation.matching_score,
            shortlisting_chances=best_candidate.evaluation.shortlisting_chances,
            page_count=best_candidate.pdf_result.page_count,
            summary=best_candidate.evaluation.summary,
            matched_keywords=best_candidate.evaluation.matched_keywords,
            missing_keywords=best_candidate.evaluation.missing_keywords,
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
