import logging
from typing import Any, Dict, Optional, Tuple

from resume_creation.latex_to_pdf import compile_latex_to_pdf
from resume_creation.matching import evaluate_resume_match, extract_resume_text_for_matching
from resume_creation.models import (
    MAX_OPTIMIZATION_ATTEMPTS,
    TARGET_MATCH_SCORE,
    ResumeCandidate,
    ResumeMatchEvaluation,
)
from resume_creation.optimizer import (
    _get_allowed_catalog_urls,
    detect_unverified_claims,
    optimize_resume_latex,
    repair_resume_latex_with_llm,
    tighten_resume_latex_with_llm,
)
from utils.generic_llm import AllTokensExhaustedException

logger = logging.getLogger(__name__)


def is_better_candidate(candidate: ResumeCandidate, current_best: ResumeCandidate) -> bool:
    """Prefer verified 1-page PDFs, then target achievement, then (matching_score, shortlisting_chances)."""
    cand_key = (
        1 if candidate.is_valid_one_page_pdf else 0,
        *candidate.evaluation.rank_key(),
    )
    best_key = (
        1 if current_best.is_valid_one_page_pdf else 0,
        *current_best.evaluation.rank_key(),
    )
    return cand_key > best_key


def build_baseline_candidate(
    profile_name: str,
    baseline_latex: str,
    baseline_plain_text: str,
    job_info: Dict[str, Any],
    baseline_evaluation: ResumeMatchEvaluation,
) -> ResumeCandidate:
    """Compile the baseline LaTeX resume to a verified 1-page PDF and re-evaluate only if repaired."""
    allowed_urls = _get_allowed_catalog_urls()

    def _repair_fn(tex: str, violations: list) -> str:
        return repair_resume_latex_with_llm(tex, violations, reference_latex=baseline_latex)

    baseline_pdf = compile_latex_to_pdf(
        baseline_latex,
        llm_tighten_fn=tighten_resume_latex_with_llm,
        allow_layout_override=False,
        reference_latex=baseline_latex,
        verify_rules=True,
        llm_repair_fn=_repair_fn,
        allowed_urls=allowed_urls,
    )
    final_baseline_latex = baseline_pdf.latex_source or baseline_latex
    final_baseline_text = baseline_plain_text
    final_baseline_eval = baseline_evaluation
    if final_baseline_latex != baseline_latex:
        final_baseline_text = extract_resume_text_for_matching(final_baseline_latex)
        final_baseline_eval = evaluate_resume_match(
            profile_name=profile_name,
            resume_text=final_baseline_text,
            job_info=job_info,
        )

    return ResumeCandidate(
        attempt=0,
        profile_name=profile_name,
        latex_source=final_baseline_latex,
        plain_text=final_baseline_text,
        evaluation=final_baseline_eval,
        pdf_result=baseline_pdf,
    )


def optimize_and_reevaluate(
    profile_name: str,
    baseline_latex: str,
    baseline_plain_text: str,
    job_info: Dict[str, Any],
    baseline_evaluation: ResumeMatchEvaluation,
    max_attempts: int = MAX_OPTIMIZATION_ATTEMPTS,
    baseline_candidate: Optional[ResumeCandidate] = None,
) -> Tuple[ResumeCandidate, int]:
    """
    Build the baseline candidate PDF and, if score <= TARGET_MATCH_SCORE (98%) or shortlisting chances != VERY_HIGH,
    run up to `max_attempts` optimize -> compile (1-page) -> re-evaluate iterations.
    Always returns the best-performing candidate and the number of optimization attempts executed.
    """
    logger.info(
        "[ResumeCreation] Baseline '%s' evaluation for '%s - %s': score=%.1f%%, chances=%s",
        profile_name,
        job_info.get("company"),
        job_info.get("role"),
        baseline_evaluation.matching_score,
        baseline_evaluation.shortlisting_chances,
    )

    allowed_urls = _get_allowed_catalog_urls()

    def _repair_fn(tex: str, violations: list) -> str:
        return repair_resume_latex_with_llm(tex, violations, reference_latex=baseline_latex)

    best_candidate = baseline_candidate or build_baseline_candidate(
        profile_name=profile_name,
        baseline_latex=baseline_latex,
        baseline_plain_text=baseline_plain_text,
        job_info=job_info,
        baseline_evaluation=baseline_evaluation,
    )

    if best_candidate.evaluation.meets_target() and best_candidate.is_valid_one_page_pdf:
        logger.info("[ResumeCreation] Baseline already meets target (>=%d%% & VERY_HIGH, 1 page). Skipping optimization.", int(TARGET_MATCH_SCORE))
        return best_candidate, 0

    attempts_run = 0
    for attempt in range(1, max_attempts + 1):
        attempts_run = attempt
        logger.info(
            "[ResumeCreation] Running optimization attempt %d/%d (current best: %.1f%%, %s, 1-page=%s)",
            attempt,
            max_attempts,
            best_candidate.evaluation.matching_score,
            best_candidate.evaluation.shortlisting_chances,
            best_candidate.is_valid_one_page_pdf,
        )

        try:
            opt_latex = optimize_resume_latex(
                profile_name=profile_name,
                latex_source=best_candidate.latex_source,
                job_info=job_info,
                evaluation=best_candidate.evaluation,
                attempt=attempt,
            )
        except AllTokensExhaustedException:
            raise
        except Exception as opt_err:
            logger.warning(
                "[ResumeCreation] Optimization attempt %d failed for '%s - %s': %s",
                attempt,
                job_info.get("company"),
                job_info.get("role"),
                opt_err,
            )
            continue

        opt_pdf = compile_latex_to_pdf(
            opt_latex,
            llm_tighten_fn=tighten_resume_latex_with_llm,
            allow_layout_override=False,
            reference_latex=baseline_latex,
            verify_rules=True,
            llm_repair_fn=_repair_fn,
            allowed_urls=allowed_urls,
        )
        final_opt_latex = opt_pdf.latex_source or opt_latex
        opt_plain_text = extract_resume_text_for_matching(final_opt_latex)

        if not opt_pdf.success:
            logger.warning(
                "[ResumeCreation] Attempt %d PDF build failed (pages=%d): %s",
                attempt,
                opt_pdf.page_count,
                opt_pdf.error,
            )

        opt_eval = evaluate_resume_match(
            profile_name=profile_name,
            resume_text=opt_plain_text,
            job_info=job_info,
        )
        try:
            opt_eval.unverified_claims = detect_unverified_claims(
                opt_plain_text, reference_latex=baseline_latex
            )
        except Exception:
            pass
        candidate = ResumeCandidate(
            attempt=attempt,
            profile_name=profile_name,
            latex_source=final_opt_latex,
            plain_text=opt_plain_text,
            evaluation=opt_eval,
            pdf_result=opt_pdf,
        )

        logger.info(
            "[ResumeCreation] Attempt %d result: score=%.1f%%, chances=%s, pages=%d, ok=%s",
            attempt,
            opt_eval.matching_score,
            opt_eval.shortlisting_chances,
            opt_pdf.page_count,
            opt_pdf.success,
        )

        if is_better_candidate(candidate, best_candidate):
            best_candidate = candidate

        if best_candidate.evaluation.meets_target() and best_candidate.is_valid_one_page_pdf:
            logger.info("[ResumeCreation] Target reached on attempt %d (>=%d%% & VERY_HIGH, 1 page).", attempt, int(TARGET_MATCH_SCORE))
            break

    return best_candidate, attempts_run
