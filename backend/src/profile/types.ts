export interface ProvenanceMeta {
  id: string;
  status: "verified" | "unverified" | "draft" | "deprecated";
  last_verified: string;
  source: string;
}

export interface LinkEntry {
  url: string;
  display: string;
  label: string;
  include_in_resume_header: boolean;
  include_in_email_signature: boolean;
}

export interface IdentityProfile {
  meta: ProvenanceMeta;
  display_name: string;
  preferred_first_name: string;
  initials: string;
  email: string;
  secondary_email: string | null;
  phone: {
    country_code: string;
    national: string;
    e164: string;
    display_hyphenated: string;
    display_spaced: string;
  };
  links: Record<string, LinkEntry>;
  current_location: {
    city: string;
    state: string;
    country: string;
    display: string;
    region_display: string;
  };
  resume_download_filename: string;
  summary: {
    master: string;
    short_neutral: string;
  };
}

export interface PrivateProfile {
  meta: ProvenanceMeta;
  legal_name: string | null;
  date_of_birth: string | null;
  address: {
    line1: string | null;
    city: string | null;
    state: string | null;
    postal_code: string | null;
    country: string | null;
  };
  compensation_current: {
    currency: string;
    annual_ctc_inr: number | null;
    fixed_inr: number | null;
    variable_inr: number | null;
    monthly_in_hand_inr: number | null;
  };
  availability: {
    currently_employed: boolean | null;
    serving_notice: boolean | null;
    notice_period_days: number | null;
    is_immediate_joiner: boolean | null;
    last_working_day: string | null;
  };
  eeo_demographics: Record<
    string,
    {
      value: string | null;
      default_action: "answer" | "prefer_not_to_say" | "skip";
      preferred_options: string[];
    }
  >;
  declarations: Record<string, boolean | string[] | null>;
  portal_accounts: {
    cutshort_matches_for_id: string | null;
    default_application_source: string | null;
  };
  sharing_policy: {
    expose_to_qa: Record<string, boolean>;
    expose_to_email: boolean;
    expose_to_frontend: boolean;
  };
}

export interface EducationEntry {
  id: string;
  degree_full: string;
  degree_short: string;
  degree_level: string;
  field_of_study: string;
  field_options: string[];
  institution: string;
  university: string;
  university_aliases: string[];
  location: string;
  start_date: string;
  end_date: string;
  grade: { scale: number; value: number; display: string };
  is_premier_institute: boolean;
  degree_options: string[];
}

export interface EducationProfile {
  meta: ProvenanceMeta;
  entries: EducationEntry[];
}

export interface ExperienceRole {
  id: string;
  company: string;
  base_title: string;
  role_variants_allowed: string[];
  employment_type: string;
  is_internship: boolean;
  yoe_weight: number;
  start_date: string;
  end_date: string | null;
  is_current: boolean;
  location: string;
  resume_location: string;
  summary_default: string;
  systems?: Array<{
    id: string;
    skill_ids?: string[];
    bullets?: Array<{ id: string; skill_ids?: string[]; metric_refs?: string[] }>;
    evidence_blocks?: Array<{ id: string; metric_refs?: string[] }>;
  }>;
}

export interface ExperienceProfile {
  meta: ProvenanceMeta;
  roles: ExperienceRole[];
}

export interface OwnedSkill {
  id: string;
  canonical: string;
  aliases: string[];
  evidence_level: "production" | "project" | "listed_only";
}

export interface SkillsProfile {
  meta: ProvenanceMeta;
  owned_skills: OwnedSkill[];
  known_non_owned_skills: string[];
  skill_aliases: Record<string, string[]>;
  strict_synonyms: Record<string, string[]>;
}

export interface PreferencesProfile {
  meta: ProvenanceMeta;
  employment_types: string[];
  work_modes: {
    preferred: string;
    remote_india: boolean;
    remote_international: boolean;
    hybrid: boolean;
    onsite: boolean;
  };
  locations: {
    preferred_cities: string[];
    open_to_anywhere_in_india: boolean;
    willing_to_relocate_india: boolean;
    allowed_non_india_remote: boolean;
    explicit_no_cities: string[];
    explicit_no_states: string[];
  };
  compensation_preference: {
    accepts_unpaid: boolean;
    note: string;
  };
  willingness?: {
    willing_to_travel?: boolean;
    comfortable_fast_paced?: boolean;
    consent_background_check?: boolean;
    consent_contact_references?: boolean;
    consent_future_opportunities?: boolean;
    english_proficiency?: string;
    over_18?: boolean;
  };
  self_ratings?: {
    scale_1_to_5?: number;
    scale_1_to_10?: number;
    primary_area?: string;
    secondary_area?: string;
  };
  portal_defaults?: Record<string, unknown>;
  likes: string[];
  dislikes: string[];
}

export interface EmploymentTypeSpec {
  category: "permanent" | "contract" | "internship" | "part_time" | "freelance" | "temporary";
  aliases: string[];
  linkedin_jt_code?: string | null;
  cutshort_role_type?: string | null;
  selection_prob_multiplier?: number | null;
}

export interface JobRulesProfile {
  meta: ProvenanceMeta;
  employment_type_catalog?: Record<string, EmploymentTypeSpec>;
  blacklisted_companies: Array<{
    name: string;
    aliases: string[];
    reason: string | null;
  }>;
  location_catalog?: {
    india_markers: string[];
    india_cities: string[];
    india_states: string[];
    city_aliases?: Record<string, string[]>;
  };
  portal_search: {
    expected_ctc?: {
      currency: string;
      annual_min_inr: number;
      annual_max_inr: number;
      monthly_expected_inr: number;
      lpa_min: number;
      lpa_max: number;
      display_range_qa: string;
    };
    linkedin?: { display_name?: string; job_url_prefix: string; search_url: string; easy_apply_search_url: string };
    instahyre?: { display_name?: string; search_url: string };
    wellfound?: { display_name?: string; job_url_prefix: string; search_url: string };
    naukri?: {
      display_name?: string;
      job_url_prefix: string;
      search_keywords?: string[];
      experience_years_param?: number;
      ctc_filters?: string[];
      ug_type_gids?: string[];
      glbl_qcrc?: string;
      job_age_days?: number;
      search_url_template: string;
    };
    cutshort?: {
      display_name?: string;
      job_url_prefix: string;
      min_salary_inr: number;
      salary_currency: string;
      min_exp: number;
      max_exp: number;
      role_type: string;
    };
  };
}

export interface TrackSpec {
  id: string;
  display_name: string;
  priority: number;
  resume_template: string;
  default_headline: string;
  allow_contract?: boolean;
  default_proof_link_ids?: string[];
  forbidden_primary_signals?: string[];
}

export interface TracksProfile {
  meta: ProvenanceMeta;
  fallback_track: string;
  tracks: Record<string, TrackSpec>;
}

export interface AutoApplyRuleRaw {
  id: string;
  category?: string;
  pattern: string;
  verification_policy:
    | "verified_fact"
    | "computed_skill_check"
    | "computed_availability_check"
    | "computed_comfort_check"
    | "manual_review"
    | "static_policy";
  value_ref?: string;
  fallback_ref?: string;
  numeric_value?: string | number | null;
  fallback_numeric_value?: string | number | null;
  text_value?: string | null;
  fallback_text_value?: string | null;
  dropdown_value?: string | null;
  preferred_options?: string[];
  note?: string;
}

export interface AutoApplyRulesProfile {
  meta: ProvenanceMeta;
  unmatched_policy: "skip_and_flag" | "manual_review";
  rules: AutoApplyRuleRaw[];
}

export interface WorkflowPoliciesProfile {
  meta: ProvenanceMeta;
  resume_creation: {
    enable_resume_creation: boolean;
    require_direct_apply_link: boolean;
    reuse_existing_resumes: boolean;
    process_ineligible_resumes: boolean;
    ignored_resume_apply_domains: string[];
    auto_accept_match_score: number;
    target_match_score?: number;
    max_optimization_attempts?: number;
    min_jd_chars?: number;
  };
  portal_automation: {
    instahyre_apply_limit: number;
    linkedin_auto_apply_enabled: boolean;
    naukri_skip_external_apply: boolean;
    job_portal_pagination: number;
    max_concurrent_portals: number;
    wait_time_ms: number;
    wait_time_auto_apply_ms: number;
    enabled_portals?: string[];
    portal_domains?: string[];
  };
  staleness_thresholds: {
    max_verified_age_days: number;
    warn_lwd_days_before: number;
  };
}

export interface AchievementsProfile {
  meta: ProvenanceMeta;
  superseded_metrics?: string[];
  metrics: Record<string, { value: string | number; display: string; anchor_tokens: string[] }>;
  items: Array<{ id: string; metric_refs?: string[] }>;
}

export interface ProjectsProfile {
  meta: ProvenanceMeta;
  projects: Array<{
    id: string;
    title: string;
    summary: string;
    default_tech_stack: string;
    priority: number;
    urls: Record<string, string>;
    primary_url_key: string;
    skill_ids?: string[];
    metric_refs?: string[];
    highlights?: Array<{ id: string; text: string; skill_ids?: string[]; metric_refs?: string[] }>;
  }>;
}

export interface ProfileBundle {
  root: string;
  profileHash: string;
  manifest: {
    schema_version: string;
    profile_id: string;
    files: {
      core: Record<string, string>;
      rules: Record<string, string>;
      templates: {
        master_template?: string;
        resume?: Record<string, string>;
      };
    };
  };
  identity: IdentityProfile;
  private: PrivateProfile;
  experience: ExperienceProfile;
  projects: ProjectsProfile;
  skills: SkillsProfile;
  education: EducationProfile;
  achievements: AchievementsProfile;
  preferences: PreferencesProfile;
  job_rules: JobRulesProfile;
  tracks: TracksProfile;
  auto_apply_rules: AutoApplyRulesProfile;
  communication_rules: {
    meta: ProvenanceMeta;
    email?: { signature_template?: string; signature_link_order?: string[] };
    qa?: { max_history_turns?: number; expected_ctc_format?: string; restricted_field_fallback?: string };
    sharing_policy?: { expose_to_frontend?: string[] };
  } & Record<string, unknown>;
  resume_layout_rules: {
    meta: ProvenanceMeta;
    master_template?: string;
    bounds?: Record<string, number>;
  } & Record<string, unknown>;
  workflow_policies: WorkflowPoliciesProfile;
}

export interface ResolvedAutoApplyRule {
  id: string;
  category?: string;
  pattern: string;
  verificationPolicy:
    | "verified_fact"
    | "computed_skill_check"
    | "computed_availability_check"
    | "computed_comfort_check"
    | "manual_review"
    | "static_policy";
  numericValue: string;
  fallbackNumericValue?: string;
  textValue: string;
  fallbackTextValue?: string;
  dropdownValue?: string;
  preferredOptions?: string[];
}

export interface PublicProfileSnapshot {
  display_name: string;
  preferred_first_name: string;
  initials: string;
  current_location: string;
  resume_download_filename: string;
  employment_types: string[];
  links: Record<string, { url: string; display: string; label: string }>;
  tracks: Array<{ id: string; display_name: string; priority: number; is_fallback: boolean }>;
  fallback_track: string;
  resume_count: number;
  master_template: string;
  portals: Array<{ key: string; display_name: string; job_url_prefix: string | null }>;
  target_pages: number;
  max_optimization_attempts: number;
  min_jd_chars: number;
  email_signoff_prefix: string;
  profile_hash: string;
}
