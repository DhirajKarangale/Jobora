export interface GapAnalysisData {
  missing_mandatory_skills?: string[];
  partial_or_adjacent_skills?: string[];
  missing_preferred_skills?: string[];
  skills_without_bullet_proof?: string[];
  experience_gap?: {
    candidate_effective_years?: number | null;
    relevant_years_estimate?: number | null;
    required_min_years?: number | null;
    gap_years?: number | null;
    meets_experience?: boolean | null;
  };
  qualification_gap?: string | null;
  domain_gaps?: string[];
  missing_concepts?: string[];
  summary_items?: string[];
}

export interface ExperienceFitData {
  candidate_full_time_years?: number;
  candidate_internship_years?: number;
  candidate_effective_years?: number;
  relevant_years_estimate?: number;
  required_min_years?: number | null;
  required_max_years?: number | null;
  meets_experience?: boolean | null;
  exp_ratio?: number | null;
  exp_gap_years?: number;
}

export interface Job {
  id: string;
  sourceName: string;
  companyName: string | null;
  description: string | null;
  link: string | null;
  isApplied?: boolean;
  addedDate?: string | null;
  isExpired?: boolean;
  portal_link?: string | null;
  isEligible?: boolean;
  appliedDate?: string | null;
  role?: string | null;
  isAutoApply?: boolean;
  fitResume?: string | null;
  resumePath?: string | null;
  matchedRole?: string | null;
  resumeMatchScore?: number | null;
  selectionProbability?: number | null;
  shortlistingChances?: string | null;
}

export interface ParsedJobData {
  title?: string;
  role?: string;
  skills?: string[];
  core_skills?: string[];
  required_core_skills?: string[];
  preferred_skills?: string[];
  secondary_skills?: string[];
  experience?: string;
  education?: string;
  salary?: string;
  location?: string;
  employment_type?: string;
  responsibilities?: string[];
  domain?: string;
  extra?: string[];
  match_tier?: "HIGH" | "STRETCH" | "NO" | string;
  secondary_resume?: string | null;
  eligibility_reason?: string;
  resume_profile?: string;
  matched_role?: string;
  resume_match_score?: number;
  selection_probability?: number;
  baseline_match_score?: number;
  baseline_selection_probability?: number;
  shortlisting_chances?: "VERY_HIGH" | "HIGH" | "MEDIUM" | "LOW" | string;
  resume_optimization_attempts?: number;
  resume_best_attempt?: number;
  resume_page_count?: number;
  resume_match_summary?: string;
  dimension_scores?: Record<string, number>;
  experience_fit?: ExperienceFitData;
  matched_keywords?: string[];
  partial_matches?: string[];
  missing_keywords?: string[];
  missing_mandatory?: string[];
  critical_blockers?: string[];
  applied_caps?: string[];
  gap_analysis?: GapAnalysisData;
  rejection_reasons?: string[];
  resume_improvements?: string[];
  unverified_claims?: string[];
  [key: string]: any;
}

export interface ParsedDescriptionResult {
  isJson: boolean;
  data: ParsedJobData | null;
  raw: string;
  title: string;
}

export interface ToggleAppliedResponse {
  success: boolean;
  jobId: string;
  isApplied: boolean;
}

export interface ToggleExpiredResponse {
  success: boolean;
  jobId: string;
  isExpired: boolean;
}

export interface DownloadResumeResponse {
  success: boolean;
  fileName?: string;
  savedPath?: string;
  error?: string;
}
