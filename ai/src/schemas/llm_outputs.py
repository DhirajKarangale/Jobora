"""Pydantic v2 structured output schemas for LLM extraction, eligibility, matching, and grounding."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _BaseSchema(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class StructuredJobOutput(_BaseSchema):
    role: str = ""
    required_core_skills: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    secondary_skills: List[str] = Field(default_factory=list)
    experience: str = "Not provided"
    required_min_exp_years: Optional[float] = None
    required_max_exp_years: Optional[float] = None
    education: str = "Not provided"
    salary: str = "Not provided"
    location: str = "Not provided"
    employment_type: str = "Not provided"
    responsibilities: List[str] = Field(default_factory=list)
    domain: str = ""
    extra: List[str] = Field(default_factory=list)


class EligibilityOutput(_BaseSchema):
    role_category: Literal["AI", "MERN", "Java", "OTHER"] = "OTHER"
    role_domain: str = ""
    role_domain_match: bool = False
    core_skills_required: List[str] = Field(default_factory=list)
    candidate_has_core_skills: List[str] = Field(default_factory=list)
    candidate_missing_core_skills: List[str] = Field(default_factory=list)
    core_skill_match_ratio: float = 0.0
    seniority_level: str = ""
    seniority_compatible: bool = False
    match_tier: Literal["HIGH", "STRETCH", "NO"] = "NO"
    reasoning: str = ""
    eligible: Literal["YES", "NO"] = "NO"


class RequirementItem(_BaseSchema):
    req: str = ""
    status: Literal["EXACT", "PARTIAL", "MISSING"] = "MISSING"
    evidence: str = ""


class MatchDimensionScores(_BaseSchema):
    mandatory_skills: float = 0.0
    experience_years: float = 0.0
    responsibilities_alignment: float = 0.0
    projects_practical_depth: float = 0.0
    domain_knowledge: float = 0.0
    preferred_qualifications: float = 0.0
    required_qualifications: float = 0.0


class ResumeMatchOutput(_BaseSchema):
    matched_role: str = ""
    mandatory_requirements: List[RequirementItem] = Field(default_factory=list)
    preferred_requirements: List[RequirementItem] = Field(default_factory=list)
    preferred_applicable: bool = True
    dimension_scores: MatchDimensionScores = Field(default_factory=MatchDimensionScores)
    matched_keywords: List[str] = Field(default_factory=list)
    partial_matches: List[str] = Field(default_factory=list)
    missing_keywords: List[str] = Field(default_factory=list)
    missing_mandatory: List[str] = Field(default_factory=list)
    critical_blockers: List[str] = Field(default_factory=list)
    rejection_reasons: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)
    improvement_suggestions: List[str] = Field(default_factory=list)
    shortlisting_chances: str = "LOW"
    overall_recruiter_score: float = 0.0
    selection_probability: float = 0.0
    summary: str = ""


class GroundingCheckOutput(_BaseSchema):
    grounded: bool = True
    unsupported_claims: List[str] = Field(default_factory=list)
    notes: str = ""
