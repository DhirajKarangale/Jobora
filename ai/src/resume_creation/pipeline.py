import logging
import os
from typing import Any, Callable, Dict, Optional

from graphs.constants import VALID_RESUMES
from resume_creation.filters import (
    check_direct_company_apply_link,
    check_ignored_resume_apply_link,
)
from resume_creation.manager import persist_resume_metadata, save_generated_resume
from resume_creation.matching import select_and_match_resume
from resume_creation.models import MAX_OPTIMIZATION_ATTEMPTS, TARGET_MATCH_SCORE, ResumeCandidate, ResumeCreationResult, ResumeMatchEvaluation
from resume_creation.old_resume_checker import find_matching_existing_resume
from resume_creation.reevaluation import build_baseline_candidate, optimize_and_reevaluate
from llm import AllTokensExhaustedException

logger = logging.getLogger(__name__)


def _evaluation_result_kwargs(
    ev: ResumeMatchEvaluation,
    *,
    baseline_eval: Optional[ResumeMatchEvaluation] = None,
) -> Dict[str, Any]:
    # Always report diagnostics from the ACTUAL final returned resume's evaluation (`ev`)
    # so score, selection probability, gaps, and improvement suggestions stay strictly consistent.
    gap_analysis = dict(ev.gap_analysis or {})
    rejection_reasons = list(ev.rejection_reasons or [])
    resume_improvements = list(ev.resume_improvements or [])
    summary_text = ev.summary
    if ev.matching_score < TARGET_MATCH_SCORE:
        gap_note = (
            f" Tailored score: {ev.matching_score:.1f}% (< {TARGET_MATCH_SCORE:.0f}% target); remaining gap(s) listed in gap_analysis."
        )
        if "target)" not in (summary_text or "").lower():
            summary_text = f"{summary_text}{gap_note}".strip()
    return {
        "matched_role": ev.matched_role,
        "matching_score": ev.matching_score,
        "shortlisting_chances": ev.shortlisting_chances,
        "summary": summary_text,
        "matched_keywords": ev.matched_keywords,
        "missing_keywords": ev.missing_keywords,
        "selection_probability": float(ev.selection_probability or 0.0),
        "baseline_match_score": baseline_eval.matching_score if baseline_eval else ev.matching_score,
        "baseline_selection_probability": baseline_eval.selection_probability if baseline_eval else ev.selection_probability,
        "dimension_scores": dict(ev.dimension_scores or {}),
        "experience_fit": dict(ev.experience_fit or {}),
        "partial_matches": list(ev.partial_matches or []),
        "missing_mandatory": list(ev.missing_mandatory or []),
        "critical_blockers": list(ev.critical_blockers or []),
        "applied_caps": list(ev.applied_caps or []),
        "gap_analysis": gap_analysis,
        "rejection_reasons": rejection_reasons,
        "resume_improvements": resume_improvements,
    }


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
    baseline_evaluation: Optional[ResumeMatchEvaluation] = None,
) -> ResumeCreationResult:
    diag_kwargs = _evaluation_result_kwargs(
        candidate.evaluation,
        baseline_eval=baseline_evaluation,
    )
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
            best_attempt=candidate.attempt,
            optimization_attempts=attempts_run,
            page_count=candidate.pdf_result.page_count if candidate.pdf_result else 0,
            error=err_msg,
            **diag_kwargs,
        )

    saved_path = save_generated_resume(
        pdf_bytes=candidate.pdf_result.pdf_bytes,
        company=job_info["company"],
        role=job_info["role"],
        output_dir=output_dir,
        job_id=job_id or None,
    )

    if persist_path and conn is not None and job_id:
        persist_resume_metadata(
            conn,
            job_id,
            resume_path=saved_path,
            matched_role=candidate.evaluation.matched_role,
            resume_match_score=candidate.evaluation.matching_score,
            shortlisting_chances=candidate.evaluation.shortlisting_chances,
            selection_probability=candidate.evaluation.selection_probability,
        )

    return ResumeCreationResult(
        success=True,
        profile_name=profile_name,
        resume_path=saved_path,
        best_attempt=candidate.attempt,
        optimization_attempts=attempts_run,
        page_count=candidate.pdf_result.page_count,
        **diag_kwargs,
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
    require_direct_link: Optional[bool] = None,
    reuse_existing: Optional[bool] = None,
    force_optimize: bool = False,
    *,
    evaluate_fn: Optional[Callable[..., ResumeMatchEvaluation]] = None,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
    selection_probability_fn: Optional[Callable[..., float]] = None,
) -> ResumeCreationResult:
    """
    Execute the optimized Resume Creation workflow for a shortlisted job:
    1. Resume Score Check: evaluate selected base resume; if >= threshold (>=97% & VERY_HIGH) and not force_optimize, save dedicated copy.
    2. Old Resume Check (only when reuse_existing=True): scan existing generated PDFs.
    3. New Resume Creation: optimize -> compile 1-page PDF -> re-evaluate -> save per-job PDF.
    """
    if profile_name not in VALID_RESUMES:
        raise ValueError(
            f"Resume creation requires a valid shortlisted profile ({', '.join(VALID_RESUMES)}), got '{profile_name}'."
        )

    company = str(job.get("company") or "company").strip()
    role = str(job.get("role") or (structured_data or {}).get("role") or "role").strip()
    job_id = str(job.get("id") or "")

    # Always ignore LinkedIn and Naukri apply links across resume scoring, reuse, and creation.
    is_ignored_link, ignored_reason = check_ignored_resume_apply_link(job)
    if is_ignored_link:
        logger.info(
            "[ResumeCreation] Skipping job %s (%s - %s): %s",
            job_id,
            company,
            role,
            ignored_reason,
        )
        return ResumeCreationResult(
            success=False,
            profile_name=profile_name,
            resume_path=None,
            skipped=True,
            error=ignored_reason,
        )

    enforce_direct = (
        require_direct_link
        if require_direct_link is not None
        else os.getenv("REQUIRE_DIRECT_APPLY_LINK", "false").strip().lower() in ("1", "true", "yes", "on")
    )
    if enforce_direct:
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

    allow_reuse = (
        reuse_existing
        if reuse_existing is not None
        else os.getenv("REUSE_EXISTING_RESUMES", "false").strip().lower() in ("1", "true", "yes", "on")
    )

    try:
        # Step 1: Resume Score Check on the selected base resume
        baseline_latex, baseline_text, job_info, baseline_eval = select_and_match_resume(
            profile_name=profile_name,
            job=job,
            structured_data=structured_data,
            cleaned_text=cleaned_text,
            evaluate_fn=evaluate_fn,
        )

        precompiled_baseline: Optional[ResumeCandidate] = None
        if not force_optimize and baseline_eval.meets_target():
            logger.info(
                "[ResumeCreation] Selected '%s' resume meets threshold (>=%.0f%% & VERY_HIGH, score=%.1f%%) for job %s; using directly.",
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
                evaluate_fn=evaluate_fn,
                llm_text_fn=llm_text_fn,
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
                    baseline_evaluation=baseline_eval,
                )

        # Step 2: Old Resume Check Module (opt-in when reuse_existing=True)
        if allow_reuse:
            old_resume_result = find_matching_existing_resume(
                job_info=job_info,
                profile_name=profile_name,
                resumes_dir=output_dir,
                evaluate_fn=evaluate_fn,
                selection_probability_fn=selection_probability_fn,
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
                        selection_probability=eval_obj.selection_probability,
                    )
                diag_kwargs = _evaluation_result_kwargs(eval_obj, baseline_eval=baseline_eval)
                return ResumeCreationResult(
                    success=True,
                    profile_name=profile_name,
                    resume_path=reused_path,
                    best_attempt=0,
                    optimization_attempts=0,
                    page_count=1,
                    reused_existing=True,
                    reuse_mode=old_resume_result.selection_mode,
                    **diag_kwargs,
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
            evaluate_fn=evaluate_fn,
            llm_text_fn=llm_text_fn,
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
            baseline_evaluation=baseline_eval,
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
