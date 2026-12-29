from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid


class AgentStatus(str, Enum):
    """Execution status returned by an agent."""

    SUCCESS = "success"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True)
class AgentMessage:
    """Structured message envelope exchanged between agents via the coordinator."""

    sender: str
    recipient: str
    message_type: str
    payload: Any
    correlation_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    message_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    reply_to: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def reply(
        self,
        sender: str,
        payload: Any,
        message_type: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> "AgentMessage":
        """Create a correlated response message addressed to the original sender."""
        return AgentMessage(
            sender=sender,
            recipient=self.sender,
            message_type=message_type or f"{self.message_type}.reply",
            payload=payload,
            correlation_id=self.correlation_id,
            reply_to=self.message_id,
            metadata=dict(metadata or {}),
        )


@dataclass
class AgentResult:
    """Standardized response envelope returned by `BaseAgent.execute()`."""

    agent_name: str
    status: AgentStatus
    data: Any = None
    messages: List[AgentMessage] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status == AgentStatus.SUCCESS


# ---------------------------------------------------------------------------
# 1. LLM Provider Management Agent Contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LLMCallRequest:
    """Structured request accepted by the LLM Provider Management Agent."""

    prompt: str
    temperature: float = 0.0
    model_names: Optional[List[str]] = None
    system_prompt: Optional[str] = None
    max_tokens: Optional[int] = None
    timeout: Optional[float] = None
    provider_priority: Optional[List[str]] = None
    parse_as_json: bool = False
    clean_output: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMCallResponse:
    """Structured response produced by the LLM Provider Management Agent."""

    text: str
    provider: str = ""
    model: str = ""
    key_index: int = 0
    latency_ms: float = 0.0
    usage: Dict[str, int] = field(default_factory=dict)
    finish_reason: Optional[str] = None
    parsed_json: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------------------
# 2. Job Eligibility Checking Agent Contracts
# ---------------------------------------------------------------------------


@dataclass
class EligibilityRequest:
    """Structured input for the Job Eligibility Checking Agent."""

    job: Any = None
    raw_text: str = ""
    cleaned_description: str = ""
    job_role: str = ""
    company: str = ""
    job_id: str = ""
    source_job_id: str = ""
    structured_data: Optional[Dict[str, Any]] = None
    profile_data: str = ""
    skip_structuring: bool = False


@dataclass
class EligibilityAssessment:
    """Structured output produced by the Job Eligibility Checking Agent."""

    id: str = ""
    source_job_id: str = ""
    eligible: str = "NO"
    is_eligible: bool = False
    match_tier: str = "NO"
    role_category: str = "OTHER"
    role_priority: int = 4
    reasoning: str = ""
    cleaned_description: str = ""
    structured_data: Dict[str, Any] = field(default_factory=dict)
    role_info: Dict[str, Any] = field(default_factory=dict)
    hard_filter_result: Dict[str, Any] = field(default_factory=dict)
    skill_check: Dict[str, Any] = field(default_factory=dict)
    validation_flags: List[str] = field(default_factory=list)
    role_domain: str = ""
    secondary_category: Optional[str] = None

    def to_legacy_dict(self) -> Dict[str, Any]:
        """Convert assessment to the legacy dict format returned by `process_job_description`."""
        return {
            "id": self.id,
            "source_job_id": self.source_job_id,
            "eligible": self.eligible,
            "match_tier": self.match_tier,
            "role_category": self.role_category,
            "role_priority": self.role_priority,
            "reasoning": self.reasoning,
            "cleaned_description": self.cleaned_description,
            "structured_data": self.structured_data,
        }


# ---------------------------------------------------------------------------
# 3. Resume Selection Agent Contracts
# ---------------------------------------------------------------------------


@dataclass
class ResumeSelectionRequest:
    """Structured input for the Resume Selection Agent."""

    structured_data: Dict[str, Any] = field(default_factory=dict)
    job_role: str = ""
    raw_text: str = ""
    role_category: Optional[str] = None
    is_eligible: bool = True
    allow_llm: bool = True


@dataclass
class ResumeSelectionResult:
    """Structured output produced by the Resume Selection Agent."""

    fit_resume: Optional[str] = None
    secondary_resume: Optional[str] = None
    role_category: str = "OTHER"
    role_priority: int = 4
    reasoning: str = ""
    used_fallback: bool = False
    verified_file_path: Optional[str] = None


# ---------------------------------------------------------------------------
# 4. Resume-JD Matching & Score Calculation Agent Contracts
# ---------------------------------------------------------------------------


@dataclass
class MatchEvaluationRequest:
    """Structured input for the Resume-JD Matching & Score Calculation Agent."""

    profile_name: str
    job: Optional[Dict[str, Any]] = None
    job_info: Optional[Dict[str, Any]] = None
    structured_data: Optional[Dict[str, Any]] = None
    cleaned_text: str = ""
    resume_text: Optional[str] = None
    latex_source: Optional[str] = None
    deterministic_only: bool = False
    is_eligible: bool = True
    extra_rejection_reasons: Optional[List[str]] = None
    reference_date: Optional[Any] = None


@dataclass
class MatchEvaluationResult:
    """Structured matching & score telemetry produced by the Resume Matching Agent."""

    profile_name: str
    matching_score: float
    matched_role: str = ""
    keyword_coverage_ratio: float = 0.0
    dimension_scores: Dict[str, float] = field(default_factory=dict)
    telemetry: Dict[str, Any] = field(default_factory=dict)
    experience_fit: Dict[str, Any] = field(default_factory=dict)
    domain_fit: Dict[str, Any] = field(default_factory=dict)
    education_fit: Dict[str, Any] = field(default_factory=dict)
    matched_keywords: List[str] = field(default_factory=list)
    partial_matches: List[str] = field(default_factory=list)
    missing_keywords: List[str] = field(default_factory=list)
    missing_mandatory: List[str] = field(default_factory=list)
    critical_blockers: List[str] = field(default_factory=list)
    applied_caps: List[str] = field(default_factory=list)
    strengths: List[str] = field(default_factory=list)
    llm_gaps: List[str] = field(default_factory=list)
    llm_rejection_reasons: List[str] = field(default_factory=list)
    llm_improvement_suggestions: List[str] = field(default_factory=list)
    llm_missing_mandatory: List[str] = field(default_factory=list)
    raw_llm_score: Optional[float] = None
    llm_selection_probability: Optional[float] = None
    llm_tier: str = "MEDIUM"
    max_tier: str = "VERY_HIGH"
    effective_mand_ratio: Optional[float] = None
    is_incomplete_jd: bool = False
    summary: str = ""
    job_info: Dict[str, Any] = field(default_factory=dict)
    latex_source: str = ""
    resume_text: str = ""
    is_eligible: bool = True
    extra_rejection_reasons: List[str] = field(default_factory=list)
    used_deterministic_fallback: bool = False


# ---------------------------------------------------------------------------
# 5. Candidate Selection Probability Agent Contracts
# ---------------------------------------------------------------------------


@dataclass
class SelectionProbabilityRequest:
    """Structured input for the Candidate Selection Probability Calculation Agent."""

    matching_score: float
    experience_fit: Dict[str, Any] = field(default_factory=dict)
    domain_fit: Dict[str, Any] = field(default_factory=dict)
    education_fit: Dict[str, Any] = field(default_factory=dict)
    missing_mandatory: List[str] = field(default_factory=list)
    critical_blockers: List[str] = field(default_factory=list)
    effective_mand_ratio: Optional[float] = None
    llm_selection_probability: Optional[float] = None
    is_eligible: bool = True
    job_info: Optional[Dict[str, Any]] = None
    max_tier: str = "VERY_HIGH"
    llm_tier: str = "MEDIUM"
    is_incomplete_jd: bool = False
    match_result: Optional[MatchEvaluationResult] = None


@dataclass
class SelectionProbabilityResult:
    """Structured probability and tier result produced by SelectionProbabilityAgent."""

    selection_probability: float
    shortlisting_chances: str
    factor_breakdown: Dict[str, Any] = field(default_factory=dict)
    gap_analysis: Dict[str, Any] = field(default_factory=dict)
    gaps: List[str] = field(default_factory=list)
    rejection_reasons: List[str] = field(default_factory=list)
    resume_improvements: List[str] = field(default_factory=list)
    summary: str = ""
    evaluation: Optional[Any] = None


# ---------------------------------------------------------------------------
# 6. Resume Creation & Optimization Agent Contracts
# ---------------------------------------------------------------------------


@dataclass
class ResumeCreationRequest:
    """Structured input for the Resume Creation & Optimization Agent."""

    job: Dict[str, Any]
    profile_name: str
    structured_data: Optional[Dict[str, Any]] = None
    cleaned_text: str = ""
    output_dir: Optional[str] = None
    max_attempts: Optional[int] = None
    conn: Any = None
    persist_path: bool = False
    require_direct_link: Optional[bool] = None
    reuse_existing: Optional[bool] = None
    force_optimize: bool = False


@dataclass
class ResumeCreationPayload:
    """Structured output produced by the Resume Creation & Optimization Agent."""

    result: Any
    skipped: bool = False
    skip_reason: str = ""


# ---------------------------------------------------------------------------
# 7. Resume Evaluation & Resume Optimization Agent Contracts
# ---------------------------------------------------------------------------


@dataclass
class ResumeEvaluationFeedback:
    """
    Structured weakness analysis and improvement feedback produced by the
    Resume Evaluation Agent and consumed by the Resume Optimization Agent.
    """

    matching_score: float
    selection_probability: float
    shortlisting_chances: str
    matched_role: str = ""
    meets_target: bool = False
    dimension_scores: Dict[str, float] = field(default_factory=dict)
    matched_keywords: List[str] = field(default_factory=list)
    partial_matches: List[str] = field(default_factory=list)
    missing_keywords: List[str] = field(default_factory=list)
    missing_mandatory: List[str] = field(default_factory=list)
    critical_blockers: List[str] = field(default_factory=list)
    weak_dimensions: List[str] = field(default_factory=list)
    skills_without_bullet_proof: List[str] = field(default_factory=list)
    skills_to_surface_from_profile: List[str] = field(default_factory=list)
    missing_preferred_skills: List[str] = field(default_factory=list)
    missing_concepts: List[str] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)
    rejection_reasons: List[str] = field(default_factory=list)
    improvement_suggestions: List[str] = field(default_factory=list)
    gap_analysis: Dict[str, Any] = field(default_factory=dict)
    experience_fit: Dict[str, Any] = field(default_factory=dict)
    applied_caps: List[str] = field(default_factory=list)
    summary: str = ""
    attempt_notes: List[str] = field(default_factory=list)
    score_explanation: Dict[str, Any] = field(default_factory=dict)
    fixable_headroom: float = 100.0
    is_at_achievable_ceiling: bool = False

    @classmethod
    def from_evaluation(
        cls,
        evaluation: Any,
        *,
        attempt_notes: Optional[List[str]] = None,
    ) -> "ResumeEvaluationFeedback":
        """Build structured feedback directly from a `ResumeMatchEvaluation` instance."""
        from shared.scoring_config import DIMENSION_WEIGHTS, FIXABLE_HEADROOM_STOP_THRESHOLD

        dim_scores = dict(getattr(evaluation, "dimension_scores", {}) or {})
        gap_analysis = dict(getattr(evaluation, "gap_analysis", {}) or {})
        score_explanation = dict(getattr(evaluation, "score_explanation", {}) or {})
        weak_dims = [f"{k}={v:.0f}" for k, v in dim_scores.items() if float(v) < 95.0]
        surface_from_profile = list(gap_analysis.get("skills_to_surface_from_profile") or [])
        unproven_in_bullets = list(gap_analysis.get("skills_without_bullet_proof") or [])
        missing_concepts = list(gap_analysis.get("missing_concepts") or [])
        missing_mand = list(getattr(evaluation, "missing_mandatory", []) or [])

        # Estimate tailor-fixable headroom strictly from dimensions & verified profile gaps
        # (excludes immutable constraints: experience_years, domain_knowledge, required_qualifications).
        fixable_dims = (
            "mandatory_skills",
            "responsibilities_alignment",
            "projects_practical_depth",
            "preferred_qualifications",
        )
        headroom = 0.0
        for dk in fixable_dims:
            if dk in dim_scores:
                gap_pts = max(0.0, 98.0 - float(dim_scores[dk] or 0.0))
                if dk == "mandatory_skills" and missing_mand and not surface_from_profile:
                    # True unowned mandatory skills cannot be fixed by rewriting.
                    gap_pts = min(gap_pts, 4.0)
                headroom += gap_pts * DIMENSION_WEIGHTS.get(dk, 0.0)
        if surface_from_profile:
            headroom = max(headroom, 6.0)
        elif unproven_in_bullets:
            headroom = max(headroom, 3.0)
        headroom = round(headroom, 1)
        at_ceiling = (
            bool(dim_scores)
            and headroom <= FIXABLE_HEADROOM_STOP_THRESHOLD
            and not surface_from_profile
            and not unproven_in_bullets
        )

        return cls(
            matching_score=float(getattr(evaluation, "matching_score", 0.0) or 0.0),
            selection_probability=float(getattr(evaluation, "selection_probability", 0.0) or 0.0),
            shortlisting_chances=str(getattr(evaluation, "shortlisting_chances", "LOW") or "LOW"),
            matched_role=str(getattr(evaluation, "matched_role", "") or ""),
            meets_target=bool(evaluation.meets_target()) if hasattr(evaluation, "meets_target") else False,
            dimension_scores=dim_scores,
            matched_keywords=list(getattr(evaluation, "matched_keywords", []) or []),
            partial_matches=list(getattr(evaluation, "partial_matches", []) or []),
            missing_keywords=list(getattr(evaluation, "missing_keywords", []) or []),
            missing_mandatory=missing_mand,
            critical_blockers=list(getattr(evaluation, "critical_blockers", []) or []),
            weak_dimensions=weak_dims,
            skills_without_bullet_proof=unproven_in_bullets,
            skills_to_surface_from_profile=surface_from_profile,
            missing_preferred_skills=list(gap_analysis.get("missing_preferred_skills") or []),
            missing_concepts=missing_concepts,
            gaps=list(getattr(evaluation, "gaps", []) or []),
            rejection_reasons=list(getattr(evaluation, "rejection_reasons", []) or []),
            improvement_suggestions=list(
                getattr(evaluation, "resume_improvements", None)
                or getattr(evaluation, "improvement_suggestions", [])
                or []
            ),
            gap_analysis=gap_analysis,
            experience_fit=dict(getattr(evaluation, "experience_fit", {}) or {}),
            applied_caps=list(getattr(evaluation, "applied_caps", []) or []),
            summary=str(getattr(evaluation, "summary", "") or ""),
            attempt_notes=list(attempt_notes or []),
            score_explanation=score_explanation,
            fixable_headroom=headroom,
            is_at_achievable_ceiling=at_ceiling,
        )


@dataclass
class ResumeEvaluationRequest:
    """Structured input for the Resume Evaluation Agent."""

    profile_name: str
    job: Optional[Dict[str, Any]] = None
    job_info: Optional[Dict[str, Any]] = None
    structured_data: Optional[Dict[str, Any]] = None
    cleaned_text: str = ""
    resume_text: Optional[str] = None
    latex_source: Optional[str] = None
    deterministic_only: bool = False
    is_eligible: bool = True
    extra_rejection_reasons: Optional[List[str]] = None
    reference_date: Optional[Any] = None
    attempt_notes: List[str] = field(default_factory=list)


@dataclass
class ResumeEvaluationResult:
    """Structured output produced by the Resume Evaluation Agent."""

    profile_name: str
    matching_score: float
    selection_probability: float
    shortlisting_chances: str
    matched_role: str
    meets_target: bool
    feedback: ResumeEvaluationFeedback
    evaluation: Any
    factor_breakdown: Dict[str, Any] = field(default_factory=dict)
    job_info: Dict[str, Any] = field(default_factory=dict)
    latex_source: str = ""
    resume_text: str = ""


@dataclass
class ResumeOptimizationRequest:
    """Structured input for the Resume Optimization Agent."""

    profile_name: str
    latex_source: str
    job_info: Dict[str, Any]
    feedback: Optional[ResumeEvaluationFeedback] = None
    evaluation: Optional[Any] = None
    baseline_latex: str = ""
    attempt: int = 1
    attempt_notes: List[str] = field(default_factory=list)
    candidate_profile_truth: str = ""
    compile_pdf: bool = True


@dataclass
class ResumeOptimizationResult:
    """Structured output produced by the Resume Optimization Agent."""

    attempt: int
    profile_name: str
    latex_source: str
    plain_text: str
    pdf_result: Optional[Any] = None
    is_valid_one_page_pdf: bool = False
    page_count: int = 0
    success: bool = False
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Central Coordinator Workflow Contracts
# ---------------------------------------------------------------------------


@dataclass
class JobWorkflowResult:
    """Structured end-to-end result produced by `AgentCoordinator.run_job_workflow`."""

    job_id: str
    is_eligible: bool
    fit_resume: Optional[str]
    secondary_resume: Optional[str]
    status: str
    structured_data: Dict[str, Any]
    update_fields: Dict[str, Any]
    eligibility: Optional[EligibilityAssessment] = None
    selection: Optional[ResumeSelectionResult] = None
    resume_creation: Optional[ResumeCreationPayload] = None
    diagnostics_evaluation: Optional[Any] = None
    correlation_id: str = ""
