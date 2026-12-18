from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

TARGET_MATCH_SCORE = 98.0
MAX_OPTIMIZATION_ATTEMPTS = 3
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

    def meets_target(self) -> bool:
        return (
            self.matching_score > TARGET_MATCH_SCORE
            and self.shortlisting_chances == "VERY_HIGH"
        )

    def rank_key(self) -> tuple:
        return (
            1 if self.meets_target() else 0,
            round(self.matching_score, 2),
            SHORTLISTING_RANK.get(self.shortlisting_chances, 0),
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

    @property
    def is_valid_one_page_pdf(self) -> bool:
        return bool(
            self.pdf_result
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

    def to_metadata_dict(self) -> Dict[str, Any]:
        meta: Dict[str, Any] = {
            "resume_profile": self.profile_name,
            "matched_role": self.matched_role,
            "resume_match_score": round(self.matching_score, 1),
            "shortlisting_chances": self.shortlisting_chances,
            "resume_optimization_attempts": self.optimization_attempts,
            "resume_best_attempt": self.best_attempt,
            "resume_page_count": self.page_count,
            "resume_match_summary": self.summary[:600] if self.summary else "",
            "resume_reused": self.reused_existing,
        }
        if self.reuse_mode:
            meta["resume_reuse_mode"] = self.reuse_mode
        return meta
