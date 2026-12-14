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
