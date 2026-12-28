from shared.resume_models import ResumeCandidate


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
