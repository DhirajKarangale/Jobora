from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from shared.scoring_config import (
    DIMENSION_WEIGHTS,
    MAX_OPTIMIZATION_ATTEMPTS,
    MAX_PROBABILITY,
    MIN_PROBABILITY,
    PROBABILITY_CALIBRATION_STATUS,
    PROBABILITY_ESTIMATE_LABEL,
    PROBABILITY_LIMITATIONS,
    PROBABILITY_MODEL_VERSION,
    SCORING_VERSION,
    TARGET_MATCH_SCORE,
    get_auto_accept_match_score,
)

SHORTLISTING_LEVELS = ("LOW", "MEDIUM", "HIGH", "VERY_HIGH")
SHORTLISTING_RANK: Dict[str, int] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "VERY_HIGH": 4,
}


def normalize_shortlisting_chances(value: Any) -> str:
    raw = str(value or "").strip().upper().replace("-", "_").replace(" ", "_")
    if raw in ("VERY_HIGH", "VERYHIGH", "EXCELLENT", "EXCEPTIONAL", "STRONG"):
        return "VERY_HIGH"
    if raw in ("HIGH", "GOOD"):
        return "HIGH"
    if raw in ("MEDIUM", "MODERATE", "FAIR", "AVERAGE"):
        return "MEDIUM"
    if raw in ("LOW", "WEAK", "POOR"):
        return "LOW"
    return "MEDIUM"


def downgrade_tier(current: str, max_allowed: str) -> str:
    if SHORTLISTING_RANK.get(current, 2) > SHORTLISTING_RANK.get(max_allowed, 4):
        return max_allowed
    return current


@dataclass
class ResumeMatchEvaluation:
    matching_score: float
    shortlisting_chances: str
    matched_role: str = ""
    keyword_coverage_ratio: float = 0.0
    matched_keywords: List[str] = field(default_factory=list)
    missing_keywords: List[str] = field(default_factory=list)
    strengths: List[str] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)
    improvement_suggestions: List[str] = field(default_factory=list)
    summary: str = ""
    partial_matches: List[str] = field(default_factory=list)
    missing_mandatory: List[str] = field(default_factory=list)
    critical_blockers: List[str] = field(default_factory=list)
    dimension_scores: Dict[str, float] = field(default_factory=dict)
    experience_fit: Dict[str, Any] = field(default_factory=dict)
    raw_llm_score: Optional[float] = None
    applied_caps: List[str] = field(default_factory=list)
    llm_missing_mandatory: List[str] = field(default_factory=list)
    selection_probability: Optional[float] = None
    gap_analysis: Dict[str, Any] = field(default_factory=dict)
    rejection_reasons: List[str] = field(default_factory=list)
    resume_improvements: List[str] = field(default_factory=list)
    score_explanation: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.shortlisting_chances = normalize_shortlisting_chances(self.shortlisting_chances)
        if self.selection_probability is None:
            from agents.selection_probability.calculator import compute_selection_probability_breakdown

            breakdown = compute_selection_probability_breakdown(
                matching_score=float(self.matching_score or 0.0),
                exp_fit=dict(self.experience_fit or {}),
                domain_fit={},
                education_fit={"meets_education": True},
                missing_mandatory=list(self.missing_mandatory or []),
                critical_blockers=list(self.critical_blockers or []),
                effective_mand_ratio=None,
                is_eligible=True,
                dimension_scores=self.dimension_scores or None,
            )
            self.selection_probability = float(breakdown["selection_probability"])
            if not self.score_explanation:
                self.score_explanation = {
                    "jd_match_score": round(float(self.matching_score or 0.0), 1),
                    "dimension_weights": dict(DIMENSION_WEIGHTS),
                    "dimension_scores": dict(self.dimension_scores or {}),
                    "applied_caps": list(self.applied_caps or []),
                    "content_fit_score": breakdown["factors"].get("content_fit_score"),
                    "base_from_content_fit": breakdown["factors"].get("base_from_match"),
                    "selection_probability": self.selection_probability,
                    "shortlisting_chances": self.shortlisting_chances,
                    "scoring_version": SCORING_VERSION,
                    "probability_model_version": PROBABILITY_MODEL_VERSION,
                    "probability_calibration_status": PROBABILITY_CALIBRATION_STATUS,
                    "is_calibrated": False,
                    "calibrated_probability_available": False,
                    "observed_outcome_count": 0,
                    "display_probability": None,
                    "estimate_type": "heuristic_indicator",
                    "estimate_label": PROBABILITY_ESTIMATE_LABEL,
                    "limitations": list(PROBABILITY_LIMITATIONS),
                    "unknown_jd_fields": list(breakdown["factors"].get("unknown_jd_fields") or []),
                    "applied_factors": list(breakdown["factors"].get("applied_factors") or []),
                    "immutable_multiplier": breakdown["factors"].get("immutable_multiplier", 1.0),
                }
        else:
            self.selection_probability = round(
                max(MIN_PROBABILITY, min(MAX_PROBABILITY, float(self.selection_probability))), 1
            )
        if not self.resume_improvements and self.improvement_suggestions:
            self.resume_improvements = list(self.improvement_suggestions)
        if not self.improvement_suggestions and self.resume_improvements:
            self.improvement_suggestions = list(self.resume_improvements)

    def meets_target(self) -> bool:
        score = round(float(self.matching_score or 0.0), 1)
        if score >= get_auto_accept_match_score():
            return True
        return score >= TARGET_MATCH_SCORE and self.shortlisting_chances == "VERY_HIGH"

    def rank_key(self) -> tuple:
        return (
            1 if self.meets_target() else 0,
            round(self.matching_score, 2),
            SHORTLISTING_RANK.get(self.shortlisting_chances, 0),
            round(float(self.selection_probability or 0.0), 2),
        )


@dataclass
class PdfBuildResult:
    success: bool
    pdf_bytes: Optional[bytes] = None
    pdf_path: Optional[str] = None
    page_count: int = 0
    latex_source: str = ""
    layout_adjustments: List[str] = field(default_factory=list)
    rule_violations: List[str] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class ResumeCandidate:
    attempt: int
    profile_name: str
    latex_source: str
    plain_text: str
    evaluation: ResumeMatchEvaluation
    pdf_result: Optional[PdfBuildResult] = None
    is_grounded: bool = True

    @property
    def is_valid_one_page_pdf(self) -> bool:
        return bool(
            self.is_grounded
            and self.pdf_result
            and self.pdf_result.success
            and self.pdf_result.page_count == 1
            and self.pdf_result.pdf_bytes
        )


@dataclass
class ResumeCreationResult:
    success: bool
    profile_name: str
    resume_path: Optional[str] = None
    matched_role: str = ""
    best_attempt: int = 0
    optimization_attempts: int = 0
    matching_score: float = 0.0
    shortlisting_chances: str = "LOW"
    page_count: int = 0
    summary: str = ""
    matched_keywords: List[str] = field(default_factory=list)
    missing_keywords: List[str] = field(default_factory=list)
    skipped: bool = False
    error: Optional[str] = None
    reused_existing: bool = False
    reuse_mode: str = ""
    selection_probability: float = 0.0
    baseline_match_score: Optional[float] = None
    baseline_selection_probability: Optional[float] = None
    dimension_scores: Dict[str, float] = field(default_factory=dict)
    experience_fit: Dict[str, Any] = field(default_factory=dict)
    partial_matches: List[str] = field(default_factory=list)
    missing_mandatory: List[str] = field(default_factory=list)
    critical_blockers: List[str] = field(default_factory=list)
    applied_caps: List[str] = field(default_factory=list)
    gap_analysis: Dict[str, Any] = field(default_factory=dict)
    rejection_reasons: List[str] = field(default_factory=list)
    resume_improvements: List[str] = field(default_factory=list)
    score_explanation: Dict[str, Any] = field(default_factory=dict)

    def to_metadata_dict(self) -> Dict[str, Any]:
        meta: Dict[str, Any] = {
            "resume_profile": self.profile_name,
            "matched_role": self.matched_role,
            "resume_match_score": round(self.matching_score, 1),
            "selection_probability": round(self.selection_probability, 1),
            "shortlisting_chances": self.shortlisting_chances,
            "resume_optimization_attempts": self.optimization_attempts,
            "resume_best_attempt": self.best_attempt,
            "resume_page_count": self.page_count,
            "resume_match_summary": self.summary[:600] if self.summary else "",
            "resume_reused": self.reused_existing,
        }
        if self.reuse_mode:
            meta["resume_reuse_mode"] = self.reuse_mode
        if self.baseline_match_score is not None:
            meta["baseline_match_score"] = round(self.baseline_match_score, 1)
        if self.baseline_selection_probability is not None:
            meta["baseline_selection_probability"] = round(self.baseline_selection_probability, 1)
        if self.dimension_scores:
            meta["dimension_scores"] = self.dimension_scores
        if self.experience_fit:
            meta["experience_fit"] = {
                k: v for k, v in self.experience_fit.items() if k != "roles_parsed"
            }
        if self.matched_keywords:
            meta["matched_keywords"] = self.matched_keywords[:25]
        if self.partial_matches:
            meta["partial_matches"] = self.partial_matches[:20]
        if self.missing_keywords:
            meta["missing_keywords"] = self.missing_keywords[:20]
        if self.missing_mandatory:
            meta["missing_mandatory"] = self.missing_mandatory[:20]
        if self.critical_blockers:
            meta["critical_blockers"] = self.critical_blockers[:12]
        if self.applied_caps:
            meta["applied_caps"] = self.applied_caps[:12]
        if self.gap_analysis:
            meta["gap_analysis"] = self.gap_analysis
        if self.rejection_reasons:
            meta["rejection_reasons"] = self.rejection_reasons[:15]
        if self.resume_improvements:
            meta["resume_improvements"] = self.resume_improvements[:15]
        if self.score_explanation:
            meta["score_explanation"] = self.score_explanation
        return meta


def evaluation_result_kwargs(
    ev: ResumeMatchEvaluation,
    *,
    baseline_eval: Optional[ResumeMatchEvaluation] = None,
) -> Dict[str, Any]:
    """Build diagnostic kwargs dict from an evaluation while keeping score/gaps consistent."""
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
        "score_explanation": dict(ev.score_explanation or {}),
    }
