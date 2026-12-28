import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from agents.resume_optimization.latex_to_pdf import compile_latex_to_pdf
from shared.resume_analysis import extract_resume_text_for_matching
from shared.resume_models import (
    MAX_OPTIMIZATION_ATTEMPTS,
    TARGET_MATCH_SCORE,
    ResumeCandidate,
    ResumeMatchEvaluation,
)
from agents.resume_optimization.optimizer import (
    _get_allowed_catalog_urls,
    condense_latex_for_one_page,
    optimize_resume_latex,
    repair_resume_latex_with_llm,
    tighten_resume_latex_with_llm,
)
from llm import AllTokensExhaustedException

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
    *,
    evaluate_fn: Optional[Callable[..., ResumeMatchEvaluation]] = None,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> ResumeCandidate:
    """Compile the baseline LaTeX resume to a verified 1-page PDF and re-evaluate only if repaired."""
    allowed_urls = _get_allowed_catalog_urls()

    def _repair_fn(tex: str, violations: list) -> str:
        return repair_resume_latex_with_llm(
            tex, violations, reference_latex=baseline_latex, llm_text_fn=llm_text_fn
        )

    def _tighten_fn(tex: str, page_count: int) -> str:
        return tighten_resume_latex_with_llm(tex, page_count, llm_text_fn=llm_text_fn)

    baseline_pdf = compile_latex_to_pdf(
        baseline_latex,
        llm_tighten_fn=_tighten_fn,
        allow_layout_override=True,
        reference_latex=baseline_latex,
        verify_rules=True,
        llm_repair_fn=_repair_fn,
        allowed_urls=allowed_urls,
        deterministic_condense_fn=condense_latex_for_one_page,
    )
    final_baseline_latex = baseline_pdf.latex_source or baseline_latex
    final_baseline_text = baseline_plain_text
    final_baseline_eval = baseline_evaluation
    if final_baseline_latex != baseline_latex:
        final_baseline_text = extract_resume_text_for_matching(final_baseline_latex)
        if evaluate_fn is not None:
            eval_callable = evaluate_fn
        else:
            from resume_creation.matching import evaluate_resume_match
            eval_callable = evaluate_resume_match
        final_baseline_eval = eval_callable(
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
    *,
    evaluate_fn: Optional[Callable[..., ResumeMatchEvaluation]] = None,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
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
    job_kw_set: Set[str] = {
        str(k).strip().lower()
        for field in ("required_core_skills", "preferred_skills", "secondary_skills")
        for k in (job_info.get(field) or [])
        if str(k).strip()
    }

    def _repair_fn(tex: str, violations: list) -> str:
        return repair_resume_latex_with_llm(
            tex, violations, reference_latex=baseline_latex, llm_text_fn=llm_text_fn
        )

    def _tighten_fn(tex: str, page_count: int) -> str:
        return tighten_resume_latex_with_llm(tex, page_count, llm_text_fn=llm_text_fn)

    def _condense_fn(tex: str) -> Optional[str]:
        return condense_latex_for_one_page(tex, job_keywords=job_kw_set)

    best_candidate = baseline_candidate or build_baseline_candidate(
        profile_name=profile_name,
        baseline_latex=baseline_latex,
        baseline_plain_text=baseline_plain_text,
        job_info=job_info,
        baseline_evaluation=baseline_evaluation,
        evaluate_fn=evaluate_fn,
        llm_text_fn=llm_text_fn,
    )

    if best_candidate.evaluation.meets_target() and best_candidate.is_valid_one_page_pdf:
        logger.info("[ResumeCreation] Baseline already meets target (>=%d%% & VERY_HIGH, 1 page). Skipping optimization.", int(TARGET_MATCH_SCORE))
        return best_candidate, 0

    attempts_run = 0
    attempt_notes: List[str] = []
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
                attempt_notes=attempt_notes,
                llm_text_fn=llm_text_fn,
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
            attempt_notes.append(
                f"Attempt {attempt} validation/generation failed ({str(opt_err)[:180]}). "
                "Keep bullets 88-112 chars, strictly ASCII safe characters, and 2 projects or 3 projects with 3 bullets each."
            )
            continue

        opt_pdf = compile_latex_to_pdf(
            opt_latex,
            llm_tighten_fn=_tighten_fn,
            allow_layout_override=True,
            reference_latex=baseline_latex,
            verify_rules=True,
            llm_repair_fn=_repair_fn,
            allowed_urls=allowed_urls,
            deterministic_condense_fn=_condense_fn,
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
            attempt_notes.append(
                f"Attempt {attempt} PDF failed ({opt_pdf.page_count} page(s): {str(opt_pdf.error or 'overflow')[:140]}). "
                "Use 2 projects (4 bullets each) or 3 concise projects (3 bullets each) and shorter 88-105 char bullets."
            )

        if evaluate_fn is not None:
            eval_callable = evaluate_fn
        else:
            from resume_creation.matching import evaluate_resume_match
            eval_callable = evaluate_resume_match
        opt_eval = eval_callable(
            profile_name=profile_name,
            resume_text=opt_plain_text,
            job_info=job_info,
        )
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
        if not (best_candidate.evaluation.meets_target() and best_candidate.is_valid_one_page_pdf):
            weak_dims = [f"{k}={v:.0f}" for k, v in (opt_eval.dimension_scores or {}).items() if v < 95.0]
            gaps_dict = opt_eval.gap_analysis or {}
            unproven = gaps_dict.get("skills_without_bullet_proof") or []
            missing_m = opt_eval.missing_mandatory or []
            attempt_notes.append(
                f"Attempt {attempt} scored {opt_eval.matching_score:.1f}% ({opt_eval.shortlisting_chances}, pages={opt_pdf.page_count}). "
                f"Focus next attempt on: weak_dims={weak_dims[:4]}, unproven_in_bullets={unproven[:5]}, missing_mandatory={missing_m[:5]}."
            )

        if best_candidate.evaluation.meets_target() and best_candidate.is_valid_one_page_pdf:
            logger.info("[ResumeCreation] Target reached on attempt %d (>=%d%% & VERY_HIGH, 1 page).", attempt, int(TARGET_MATCH_SCORE))
            break

    return best_candidate, attempts_run
