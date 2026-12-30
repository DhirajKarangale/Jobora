"""Strict Pydantic v2 models for the centralized `profile/` directory."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProvenanceMeta(_StrictModel):
    id: str
    status: Literal["verified", "unverified", "draft", "deprecated"]
    last_verified: str
    source: str


# ---------- identity.json ----------
class PhoneInfo(_StrictModel):
    country_code: str
    national: str
    e164: str
    display_hyphenated: str
    display_spaced: str


class LinkEntry(_StrictModel):
    url: str
    display: str
    label: str
    include_in_resume_header: bool
    include_in_email_signature: bool


class LocationInfo(_StrictModel):
    city: str
    state: str
    country: str
    display: str
    region_display: str


class SummaryInfo(_StrictModel):
    master: str
    short_neutral: str


class IdentityProfile(_StrictModel):
    meta: ProvenanceMeta
    display_name: str
    preferred_first_name: str
    initials: str
    email: str
    secondary_email: Optional[str] = None
    phone: PhoneInfo
    links: Dict[str, LinkEntry]
    current_location: LocationInfo
    resume_download_filename: str
    summary: SummaryInfo


# ---------- private.json ----------
class AddressInfo(_StrictModel):
    line1: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = None


class CompensationCurrent(_StrictModel):
    currency: str
    annual_ctc_inr: Optional[float] = None
    fixed_inr: Optional[float] = None
    variable_inr: Optional[float] = None
    monthly_in_hand_inr: Optional[float] = None


class AvailabilityInfo(_StrictModel):
    currently_employed: Optional[bool] = None
    serving_notice: Optional[bool] = None
    notice_period_days: Optional[int] = None
    is_immediate_joiner: Optional[bool] = None
    last_working_day: Optional[str] = None


class EeoField(_StrictModel):
    value: Optional[str] = None
    default_action: Literal["answer", "prefer_not_to_say", "skip"]
    preferred_options: List[str] = Field(default_factory=list)


class EeoDemographics(_StrictModel):
    gender: EeoField
    pronouns: EeoField
    race_ethnicity: EeoField
    sexual_orientation: EeoField
    veteran_status: EeoField
    disability_status: EeoField
    hispanic_latino: EeoField


class DeclarationsInfo(_StrictModel):
    work_authorized_countries: List[str] = Field(default_factory=list)
    requires_visa_sponsorship: Optional[bool] = None
    has_non_compete: Optional[bool] = None
    has_criminal_history: Optional[bool] = None
    has_security_clearance: Optional[bool] = None
    has_outside_business: Optional[bool] = None
    currently_interviewing: Optional[bool] = None
    is_military_veteran_service: Optional[bool] = None
    is_government_affiliated: Optional[bool] = None
    in_embargoed_country: Optional[bool] = None
    willing_to_travel: Optional[bool] = None
    open_to_background_check: Optional[bool] = None
    age_over_18: Optional[bool] = None
    contact_references_allowed: Optional[bool] = None
    accept_terms_and_privacy: Optional[bool] = None
    has_active_referral: Optional[bool] = None
    former_employee_generic: Optional[bool] = None
    vendor_applied_generic: Optional[bool] = None
    previously_applied_generic: Optional[bool] = None


class PortalAccountsInfo(_StrictModel):
    cutshort_matches_for_id: Optional[str] = None
    default_application_source: Optional[str] = None


class QASharingPolicy(_StrictModel):
    expected_ctc: bool
    current_city: bool
    current_ctc: bool
    notice_period: bool
    last_working_day: bool
    address: bool
    date_of_birth: bool
    eeo_demographics: bool


class PrivateSharingPolicy(_StrictModel):
    expose_to_qa: QASharingPolicy
    expose_to_email: bool
    expose_to_frontend: bool


class PrivateProfile(_StrictModel):
    meta: ProvenanceMeta
    legal_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    address: AddressInfo
    compensation_current: CompensationCurrent
    availability: AvailabilityInfo
    eeo_demographics: EeoDemographics
    declarations: DeclarationsInfo
    portal_accounts: PortalAccountsInfo
    sharing_policy: PrivateSharingPolicy


# ---------- experience.json ----------
class ExperienceBullet(_StrictModel):
    id: str
    group: Optional[str] = None
    text: str
    skill_ids: List[str] = Field(default_factory=list)
    metric_refs: List[str] = Field(default_factory=list)


class EvidenceBlock(_StrictModel):
    id: str
    system: str
    lenses: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    metric_refs: List[str] = Field(default_factory=list)
    text: str


class ExperienceSystem(_StrictModel):
    id: str
    name: str
    overview: str
    tech_stack_labels: List[str] = Field(default_factory=list)
    skill_ids: List[str] = Field(default_factory=list)
    track_tags: List[str] = Field(default_factory=list)
    bullets: List[ExperienceBullet] = Field(default_factory=list)
    evidence_blocks: List[EvidenceBlock] = Field(default_factory=list)


class ExperienceRole(_StrictModel):
    id: str
    company: str
    base_title: str
    role_variants_allowed: List[str]
    employment_type: str
    is_internship: bool
    yoe_weight: float
    start_date: str
    end_date: Optional[str] = None
    is_current: bool
    location: str
    resume_location: str
    summary_default: str
    track_specializations: List[str] = Field(default_factory=list)
    track_tags: List[str] = Field(default_factory=list)
    status: Literal["verified", "unverified", "draft", "deprecated"]
    last_verified: str
    source: str
    systems: List[ExperienceSystem] = Field(default_factory=list)


class ExperienceProfile(_StrictModel):
    meta: ProvenanceMeta
    roles: List[ExperienceRole]


# ---------- projects.json ----------
class InlineLink(_StrictModel):
    label: str
    url: str


class ProjectHighlight(_StrictModel):
    id: str
    text: str
    skill_ids: List[str] = Field(default_factory=list)
    metric_refs: List[str] = Field(default_factory=list)


class ProjectEntry(_StrictModel):
    id: str
    title: str
    subtitle: str
    date_label: str
    year: str
    urls: Dict[str, str]
    primary_url_key: str
    inline_links: List[InlineLink] = Field(default_factory=list)
    summary: str
    default_tech_stack: str
    highlights: List[ProjectHighlight] = Field(default_factory=list)
    tech_labels: List[str] = Field(default_factory=list)
    skill_ids: List[str] = Field(default_factory=list)
    metric_refs: List[str] = Field(default_factory=list)
    track_tags: List[str] = Field(default_factory=list)
    proof_pitch: Optional[str] = None
    proof_tags: List[str] = Field(default_factory=list)
    proof_name: Optional[str] = None
    priority: int
    status: Literal["verified", "unverified", "draft", "deprecated"]
    last_verified: str
    source: str


class ProjectsProfile(_StrictModel):
    meta: ProvenanceMeta
    projects: List[ProjectEntry]


# ---------- skills.json ----------
class SkillCategory(_StrictModel):
    id: str
    title: str
    lines: List[str]


class OwnedSkill(_StrictModel):
    id: str
    canonical: str
    category: str
    aliases: List[str]
    evidence_level: Literal["production", "project", "listed_only"]
    evidence_refs: List[str] = Field(default_factory=list)
    track_tags: List[str] = Field(default_factory=list)
    is_generic_supporting: bool = False
    rating_1_to_5: Optional[int] = None
    rating_1_to_10: Optional[int] = None


class TechFamily(_StrictModel):
    keywords: List[str]
    unrelated_label: str


class JdSkillCatalogItem(_StrictModel):
    label: str
    token: str


class SkillsProfile(_StrictModel):
    meta: ProvenanceMeta
    categories: List[SkillCategory]
    owned_skills: List[OwnedSkill]
    known_non_owned_skills: List[str]
    skill_aliases: Dict[str, List[str]]
    strict_synonyms: Dict[str, List[str]]
    adjacent_tech_groups: List[List[str]]
    umbrella_evidence_map: Dict[str, List[str]]
    semantic_concept_clusters: Dict[str, List[str]]
    industry_domain_terms: Dict[str, List[str]]
    tech_families: Dict[str, TechFamily]
    generic_supporting_skills: List[str]
    jd_skill_catalog: List[JdSkillCatalogItem]


# ---------- education.json ----------
class GradeInfo(_StrictModel):
    scale: float
    value: float
    display: str


class EducationEntry(_StrictModel):
    id: str
    degree_full: str
    degree_short: str
    degree_level: Literal["high_school", "diploma", "bachelor", "master", "phd"]
    field_of_study: str
    field_options: List[str]
    institution: str
    university: str
    university_aliases: List[str]
    location: str
    start_date: str
    end_date: str
    grade: GradeInfo
    is_premier_institute: bool
    degree_options: List[str]
    status: Literal["verified", "unverified", "draft", "deprecated"]
    last_verified: str
    source: str


class EducationProfile(_StrictModel):
    meta: ProvenanceMeta
    entries: List[EducationEntry]


# ---------- achievements.json ----------
class MetricEntry(_StrictModel):
    value: Union[float, int, str]
    display: str
    anchor_tokens: List[str]
    last_verified: str
    source: str


class AchievementItem(_StrictModel):
    id: str
    kind: Literal["certification", "award", "open_source", "hackathon"]
    title: str
    issuer: Optional[str] = None
    year: Optional[str] = None
    participation_level: Literal["certified", "winner", "finalist", "selected", "ranked", "published", "participant"]
    text: str
    metric_refs: List[str] = Field(default_factory=list)
    track_tags: List[str] = Field(default_factory=list)
    links: List[InlineLink] = Field(default_factory=list)
    highlight_priority: int
    resume_include: bool
    email_include: bool
    status: Literal["verified", "unverified", "draft", "deprecated"]
    last_verified: str
    source: str


class AchievementsProfile(_StrictModel):
    meta: ProvenanceMeta
    superseded_metrics: List[str] = Field(default_factory=list)
    metrics: Dict[str, MetricEntry]
    signature_highlights: List[str]
    items: List[AchievementItem]


# ---------- preferences.json ----------
class WorkModes(_StrictModel):
    preferred: str
    remote_india: bool
    remote_international: bool
    hybrid: bool
    onsite: bool


class LocationPreferences(_StrictModel):
    preferred_cities: List[str]
    open_to_anywhere_in_india: bool
    willing_to_relocate_india: bool
    allowed_non_india_remote: bool
    explicit_no_cities: List[str]
    explicit_no_states: List[str]


class CompensationPreference(_StrictModel):
    accepts_unpaid: bool
    note: str


class PreferencesProfile(_StrictModel):
    meta: ProvenanceMeta
    employment_types: List[str]
    work_modes: WorkModes
    locations: LocationPreferences
    compensation_preference: CompensationPreference
    willingness: Optional[Dict[str, Any]] = None
    self_ratings: Optional[Dict[str, Any]] = None
    portal_defaults: Optional[Dict[str, Any]] = None
    likes: List[str] = Field(default_factory=list)
    dislikes: List[str] = Field(default_factory=list)


# ---------- rules/job_rules.json ----------
class ExperiencePolicyGlobal(_StrictModel):
    hard_ceiling_years: float
    buffer_years: float
    pre_llm_yoe_cutoff: float
    pre_llm_yoe_max: float


class BlacklistedCompany(_StrictModel):
    name: str
    aliases: List[str]
    reason: Optional[str] = None


class PatternRule(_StrictModel):
    pattern: str
    label: str


class PreLlmTriageConfig(_StrictModel):
    hard_skip_title_patterns: List[PatternRule]


class ClassifierRules(_StrictModel):
    non_target_title_patterns: List[PatternRule]
    off_target_stacks: List[str]
    hard_discipline_override_stacks: List[str]
    non_mern_java_py_stacks: List[str]
    override_guards: Dict[str, Any]
    score_weights: Dict[str, Any] = Field(default_factory=dict)
    tie_break_order: List[str] = Field(default_factory=list)


class EmploymentTypeSpec(_StrictModel):
    category: Literal["permanent", "contract", "internship", "part_time", "freelance", "temporary"]
    aliases: List[str]
    linkedin_jt_code: Optional[str] = None
    cutshort_role_type: Optional[str] = None
    selection_prob_multiplier: Optional[float] = None


class LocationCatalog(_StrictModel):
    india_markers: List[str] = Field(default_factory=list)
    india_cities: List[str] = Field(default_factory=list)
    india_states: List[str] = Field(default_factory=list)
    city_aliases: Dict[str, List[str]] = Field(default_factory=dict)


class JobRulesProfile(_StrictModel):
    meta: ProvenanceMeta
    experience_policy: ExperiencePolicyGlobal
    seniority_hard_reject: List[str]
    ai_relaxable_seniority_titles: List[str]
    compatible_domains: List[str]
    incompatible_domains: List[str]
    incompatible_primary_stacks: List[str]
    core_skill_match_min_ratio: float
    employment_type_catalog: Dict[str, EmploymentTypeSpec] = Field(default_factory=dict)
    blacklisted_companies: List[BlacklistedCompany]
    pre_llm_triage: PreLlmTriageConfig
    classifier_rules: ClassifierRules
    portal_search: Dict[str, Any]
    location_catalog: Optional[LocationCatalog] = None


# ---------- rules/tracks.json ----------
class TrackExperiencePolicy(_StrictModel):
    experience_hard_ceiling_years: float
    experience_senior_range_min: float
    experience_senior_range_max: float
    stretch_exp_threshold: float
    core_skill_match_min_ratio: float
    single_incompatible_min_ratio: float


class TrackLocationPolicy(_StrictModel):
    allow_non_india_location: bool
    allow_other_india_cities: bool
    other_india_city_is_stretch: bool


class TrackSpec(_StrictModel):
    id: str
    display_name: str
    priority: int
    resume_template: str
    default_headline: str
    experience_policy: TrackExperiencePolicy
    location_policy: TrackLocationPolicy
    allow_contract: bool
    allow_stretch_seniority_titles: bool
    flexible_adjacent_stacks: List[str]
    flexible_domains: List[str]
    target_roles: List[str]
    signals: Dict[str, Any]
    preferred_subsystems: List[str]
    preferred_projects: List[str]
    preferred_achievements: List[str]
    tech_family_label: str
    tech_family_keywords: List[str]
    default_proof_link_ids: List[str] = Field(default_factory=list)
    forbidden_primary_signals: List[str] = Field(default_factory=list)


class TracksProfile(_StrictModel):
    meta: ProvenanceMeta
    fallback_track: str
    tracks: Dict[str, TrackSpec]


# ---------- rules/auto_apply_rules.json ----------
class AutoApplyRule(_StrictModel):
    id: str
    category: Optional[str] = None
    pattern: str
    verification_policy: Literal[
        "verified_fact",
        "computed_skill_check",
        "computed_availability_check",
        "computed_comfort_check",
        "manual_review",
        "static_policy",
    ]
    value_ref: Optional[str] = None
    fallback_ref: Optional[str] = None
    numeric_value: Optional[Union[str, int, float]] = None
    fallback_numeric_value: Optional[Union[str, int, float]] = None
    text_value: Optional[str] = None
    fallback_text_value: Optional[str] = None
    dropdown_value: Optional[str] = None
    preferred_options: Optional[List[str]] = None
    note: Optional[str] = None


class AutoApplyRulesProfile(_StrictModel):
    meta: ProvenanceMeta
    unmatched_policy: Literal["skip_and_flag", "manual_review"]
    rules: List[AutoApplyRule]


# ---------- rules/communication_rules.json ----------
class EmailRules(_StrictModel):
    signature_template: str
    signature_link_order: List[str]
    banned_phrases: List[str]
    max_profile_chars: int
    max_jd_chars: int
    word_range: List[int]
    max_bold_phrases: int
    max_achievements: int
    subject_word_range: List[int]


class QARules(_StrictModel):
    banned_phrases: List[str]
    expected_ctc_format: str
    missing_field_fallback: str
    restricted_field_fallback: str
    max_history_turns: int


class CommunicationSharingPolicy(_StrictModel):
    expose_to_qa: List[str]
    expose_to_email: List[str]
    expose_to_resume: List[str]
    expose_to_frontend: List[str]
    expose_to_auto_apply: List[str]
    never_expose_to_llm: List[str]


class PlainReplacement(_StrictModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    from_text: str = Field(alias="from")
    to: str


class CommunicationRulesProfile(_StrictModel):
    meta: ProvenanceMeta
    email: EmailRules
    qa: QARules
    sharing_policy: CommunicationSharingPolicy
    plain_english_replacements: List[PlainReplacement]


# ---------- rules/resume_layout_rules.json ----------
class ResumeBounds(_StrictModel):
    headline_max_chars: int
    pdftitle_max_chars: int
    summary_max_chars: int
    achievement_max_chars: int
    tech_stack_max_chars: int
    skill_rows_min: int
    skill_rows_max: int
    skill_words_min: int
    skill_words_max: int
    primary_role_bullets_min: int
    primary_role_bullets_max: int
    internship_bullets_count: int
    achievements_min: int
    achievements_max: int
    projects_min: int
    projects_max: int
    project_bullets_min: int
    project_bullets_max: int
    target_pages: int


class ResumeSafety(_StrictModel):
    forbidden_visible_chars: str
    forbidden_macros: List[str]


class InternshipInclusionPolicy(_StrictModel):
    min_jd_years: float
    keywords: List[str]


class ResumeLayoutRulesProfile(_StrictModel):
    meta: ProvenanceMeta
    template_style: str
    master_template: Optional[str] = None
    required_section_order: List[str]
    recommended_section_order: List[str]
    bounds: ResumeBounds
    safety: ResumeSafety
    layout_tightening_levels: List[Dict[str, Any]]
    condensation_order: List[str]
    internship_inclusion_policy: InternshipInclusionPolicy
    section_rules: Dict[str, Any]
    default_lengths: Dict[str, str] = Field(default_factory=dict)


# ---------- rules/workflow_policies.json ----------
class ResumeCreationPolicy(_StrictModel):
    enable_resume_creation: bool
    require_direct_apply_link: bool
    reuse_existing_resumes: bool
    process_ineligible_resumes: bool
    ignored_resume_apply_domains: List[str]
    auto_accept_match_score: float
    target_match_score: float = 92.0
    max_optimization_attempts: int = 3
    min_jd_chars: int = 30


class ReuseThresholds(_StrictModel):
    direct_reuse_threshold: float
    llm_shortlist_threshold: float
    llm_suitable_min_score: float


class PortalAutomationPolicy(_StrictModel):
    instahyre_apply_limit: int
    linkedin_auto_apply_enabled: bool
    naukri_skip_external_apply: bool
    job_portal_pagination: int
    max_concurrent_portals: int
    wait_time_ms: int
    wait_time_auto_apply_ms: int
    enabled_portals: List[str] = Field(default_factory=list)
    portal_domains: List[str] = Field(default_factory=list)


class StalenessThresholds(_StrictModel):
    max_verified_age_days: int
    warn_lwd_days_before: int


class WorkflowPoliciesProfile(_StrictModel):
    meta: ProvenanceMeta
    resume_creation: ResumeCreationPolicy
    reuse_thresholds: ReuseThresholds
    portal_automation: PortalAutomationPolicy
    staleness_thresholds: StalenessThresholds


# ---------- Aggregated bundle ----------
class ProfileBundle(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    root: str
    profile_hash: str
    manifest: Dict[str, Any]
    identity: IdentityProfile
    private: PrivateProfile
    experience: ExperienceProfile
    projects: ProjectsProfile
    skills: SkillsProfile
    education: EducationProfile
    achievements: AchievementsProfile
    preferences: PreferencesProfile
    job_rules: JobRulesProfile
    tracks: TracksProfile
    auto_apply_rules: AutoApplyRulesProfile
    communication_rules: CommunicationRulesProfile
    resume_layout_rules: ResumeLayoutRulesProfile
    workflow_policies: WorkflowPoliciesProfile
    resume_creation_rules_md: str
