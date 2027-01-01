"""Single source of truth for Jobora JD Match & Selection Probability scoring."""

from __future__ import annotations

from typing import Dict, Tuple

SCORING_VERSION = "v2.2"
PROBABILITY_MODEL_VERSION = "heuristic_v2.2"
PROBABILITY_CALIBRATION_STATUS = "heuristic_uncalibrated"
PROBABILITY_ESTIMATE_LABEL = "Estimated Shortlist Fit (Uncalibrated Heuristic — Not a Calibrated Probability)"
PROBABILITY_LIMITATIONS: Tuple[str, ...] = (
    "Uncalibrated heuristic shortlist-fit indicator, NOT a statistically validated probability of selection.",
    "No historical hiring outcome data is currently available (application_outcomes n = 0).",
    "Does not observe applicant volume, referrals, recruiter preferences, hiring urgency, compensation fit, or interview performance.",
    "Requires real application outcome data (30+ outcomes for beta Platt scaling, 100+ with 20+ per class for full calibration).",
)

def get_auto_accept_match_score() -> float:
    from profile_store import load_profile_bundle
    return float(load_profile_bundle().workflow_policies.resume_creation.auto_accept_match_score)


def get_target_match_score() -> float:
    from profile_store import load_profile_bundle
    return float(load_profile_bundle().workflow_policies.resume_creation.target_match_score)


def get_max_optimization_attempts() -> int:
    from profile_store import load_profile_bundle
    return int(load_profile_bundle().workflow_policies.resume_creation.max_optimization_attempts)


TARGET_MATCH_SCORE = get_target_match_score()
AUTO_ACCEPT_MATCH_SCORE = get_auto_accept_match_score()
MAX_OPTIMIZATION_ATTEMPTS = get_max_optimization_attempts()
MIN_PROBABILITY = 2.0
MAX_PROBABILITY = 88.0
INELIGIBLE_PROBABILITY_CAP = 30.0
INELIGIBLE_MATCH_CAP = 65.0
MISSING_DEGREE_MATCH_CAP = 78.0
MISSING_PHD_MATCH_CAP = 62.0
INCOMPLETE_JD_MATCH_CAP = 50.0
INCOMPLETE_JD_PROBABILITY_CAP = 28.0
STUB_RESUME_MATCH_CAP = 15.0
NO_EXPERIENCE_OR_PROJECTS_MATCH_CAP = 40.0
THIN_RESUME_MATCH_CAP = 58.0
ZERO_OVERLAP_MATCH_CAP = 12.0
STUB_RESUME_PROBABILITY_CAP = 5.0
NO_EXPERIENCE_OR_PROJECTS_PROBABILITY_CAP = 25.0
ZERO_OVERLAP_PROBABILITY_CAP = 12.0
FIXABLE_HEADROOM_STOP_THRESHOLD = 2.0

# Authoritative 7-dimension weights for JD Match % (sum = 1.00)
DIMENSION_WEIGHTS: Dict[str, float] = {
    "mandatory_skills": 0.35,
    "experience_years": 0.15,
    "responsibilities_alignment": 0.15,
    "projects_practical_depth": 0.10,
    "domain_knowledge": 0.10,
    "preferred_qualifications": 0.10,
    "required_qualifications": 0.05,
}

# Orthogonal technical/content dimensions used as base for Selection Probability
# (excludes experience_years, domain_knowledge, and required_qualifications to avoid double-counting)
CONTENT_FIT_WEIGHTS: Dict[str, float] = {
    "mandatory_skills": 0.48,
    "responsibilities_alignment": 0.22,
    "projects_practical_depth": 0.16,
    "preferred_qualifications": 0.14,
}

# Unified evidence credit scale shared across ALL matchers, prompts, and reuse ranking
EVIDENCE_CREDIT: Dict[str, float] = {
    "MISSING": 0.00,
    "ADJACENT": 0.35,
    "PARTIAL": 0.50,
    "EXACT_SKILLS": 0.80,
    "EXACT_EXP": 1.00,
}

# Smooth piecewise-linear mandatory-coverage ceiling (no cliff at 0.90)
MANDATORY_CAP_ANCHORS: Tuple[Tuple[float, float], ...] = (
    (0.00, 12.0),
    (0.35, 42.0),
    (0.50, 56.0),
    (0.75, 78.0),
    (0.90, 91.0),
    (1.00, 100.0),
)

# Relative weight of PROJECTS section when computing proven-skill ratio
PROJECT_PROOF_WEIGHT = 0.75

# Calibration promotion gates
CALIBRATION_MIN_BETA_OUTCOMES = 30
CALIBRATION_MIN_FULL_OUTCOMES = 100
CALIBRATION_MIN_CLASS_COUNT = 20


def interpolate_mandatory_cap(ratio: float) -> float:
    """Return smooth mandatory-coverage ceiling in [12.0, 100.0] with no discontinuity."""
    r = max(0.0, min(1.0, float(ratio)))
    anchors = MANDATORY_CAP_ANCHORS
    for i in range(len(anchors) - 1):
        x0, y0 = anchors[i]
        x1, y1 = anchors[i + 1]
        if r <= x1:
            if x1 <= x0:
                return y1
            t = (r - x0) / (x1 - x0)
            return round(y0 + t * (y1 - y0), 1)
    return 100.0


def compute_content_fit_score(
    dimension_scores: Dict[str, float],
    *,
    preferred_applicable: bool = True,
) -> float:
    """Compute orthogonal technical/content fit base score (0-100) from tailorable dimensions."""
    active = {
        k: v
        for k, v in CONTENT_FIT_WEIGHTS.items()
        if k != "preferred_qualifications" or preferred_applicable
    }
    total_w = sum(active.values())
    if total_w <= 0:
        return 0.0
    weighted = sum(float(dimension_scores.get(k, 0.0) or 0.0) * w for k, w in active.items()) / total_w
    return max(0.0, min(100.0, round(weighted, 1)))
