export const JOB_STATUSES = [
  "open_to_apply",
  "applied",
  "expired",
  "not_eligible",
  "review_pending",
] as const;

export type JobStatus = (typeof JOB_STATUSES)[number];

export interface Job {
  id: string;
  sourceName: string;
  companyName: string | null;
  description: string | null;
  link: string | null;
  status: JobStatus;
  addedDate?: string | null;
  portal_link?: string | null;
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
  shortlisting_chances?: "VERY_HIGH" | "HIGH" | "MEDIUM" | "LOW" | string;
  resume_optimization_attempts?: number;
  resume_best_attempt?: number;
  resume_page_count?: number;
  resume_match_summary?: string;
  [key: string]: any;
}

export interface ParsedDescriptionResult {
  isJson: boolean;
  data: ParsedJobData | null;
  raw: string;
  title: string;
}

export interface UpdateJobStatusResponse {
  success: boolean;
  jobId: string;
  status: JobStatus;
  appliedDate?: string | null;
}

export interface DownloadResumeResponse {
  success: boolean;
  fileName?: string;
  savedPath?: string;
  error?: string;
}
