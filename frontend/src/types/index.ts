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
  dimension_scores?: Record<string, number>;
  applied_caps?: string[];
  score_explanation?: ScoreExplanation;
  [key: string]: any;
}

export interface ScoreFactorEntry {
  factor: string;
  multiplier: number;
  impact_pts: number;
  category: "fixable" | "immutable" | string;
  reason: string;
}

export interface ScoreExplanation {
  jd_match_score?: number;
  raw_weighted_score?: number | null;
  dimension_weights?: Record<string, number>;
  dimension_scores?: Record<string, number>;
  preferred_applicable?: boolean;
  mandatory_cap_applied?: number | null;
  applied_caps?: string[];
  content_fit_score?: number | null;
  base_from_content_fit?: number | null;
  selection_probability?: number;
  shortlisting_chances?: string;
  scoring_version?: string;
  probability_model_version?: string;
  probability_calibration_status?: string;
  estimate_type?: string;
  estimate_label?: string;
  limitations?: string[];
  unknown_jd_fields?: string[];
  applied_factors?: ScoreFactorEntry[];
  immutable_multiplier?: number;
  llm_subjective_prob?: number | null;
  [key: string]: unknown;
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

export type ResumeWorkflowStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "cancelled"
  | "failed";

export interface ResumeWorkflowProgressEvent {
  timestamp: string;
  stage: string;
  agent: string;
  message: string;
  kind?: string;
  data?: Record<string, unknown>;
}

export interface ResumeWorkflowAttemptEntry {
  attempt: number;
  label: string;
  matching_score: number | null;
  selection_probability: number | null;
  shortlisting_chances: string;
  matched_role?: string;
  page_count: number;
  is_valid_one_page_pdf: boolean;
  meets_target: boolean;
  weak_dimensions?: string[];
  missing_mandatory?: string[];
  is_best: boolean;
  error?: string | null;
}

export interface ResumeCreationWorkflow {
  id: string;
  title: string;
  company: string | null;
  role: string | null;
  jdText: string;
  status: ResumeWorkflowStatus;
  currentStage: string;
  currentAgent: string;
  currentActivity: string;
  progressPercent: number;
  progressEvents: ResumeWorkflowProgressEvent[];
  isEligible: boolean | null;
  eligibilityReasoning: string | null;
  matchTier: string | null;
  roleCategory: string | null;
  selectedProfile: string | null;
  secondaryProfile: string | null;
  selectionReasoning: string | null;
  suitableResumeFound: boolean | null;
  requiresApproval: boolean;
  approvalReason: string | null;
  userApproved: boolean | null;
  resumePath: string | null;
  matchedRole: string | null;
  baselineMatchScore: number | null;
  baselineSelectionProbability: number | null;
  finalMatchScore: number | null;
  finalSelectionProbability: number | null;
  shortlistingChances: string | null;
  optimizationAttempts: number;
  bestAttempt: number;
  pageCount: number;
  attemptHistory: ResumeWorkflowAttemptEntry[];
  evaluationSummary: string | null;
  matchedKeywords: string[];
  missingKeywords: string[];
  gapAnalysis: Record<string, unknown> | null;
  dimensionScores?: Record<string, number> | null;
  scoreExplanation?: ScoreExplanation | null;
  jdMatchVersion?: string | null;
  probabilityModelVersion?: string | null;
  probabilityCalibrationStatus?: string | null;
  jobStatus: JobStatus | null;
  jobUrl: string | null;
  externalJobId: string | null;
  jobRecordId: string | null;
  clientRequestId?: string | null;
  errorMessage: string | null;
  createdAt: string | null;
  startedAt: string | null;
  pausedAt: string | null;
  resumedAt: string | null;
  completedAt: string | null;
  activeProcessingMs: number;
  queueTimeMs: number;
  approvalWaitMs: number;
  totalDurationMs: number;
  updatedAt: string | null;
}

export interface QAProcessedJD {
  company: string | null;
  role: string | null;
  domain: string;
  experience: string;
  requiredSkills: string[];
  preferredSkills: string[];
  responsibilities: string[];
  summary: string;
  keywords: string[];
}

export interface QASession {
  id: string;
  title: string;
  company: string | null;
  role: string | null;
  jdText: string;
  processedJd: QAProcessedJD | null;
  hasJd: boolean;
  messageCount: number;
  lastQuestion: string | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface QAMessage {
  id: string;
  sessionId: string;
  question: string;
  answer: string;
  provider: string | null;
  model: string | null;
  createdAt: string | null;
}

export interface QASessionDetail extends QASession {
  messages: QAMessage[];
}

export interface SuggestedResume {
  track: string;
  label: string;
  filename: string;
  secondaryTrack: string | null;
  secondaryFilename: string | null;
  confidence: string;
  reason: string;
}

export type EmailGenerationStatus = "generating" | "completed" | "failed";

export interface EmailGeneration {
  id: string;
  title: string;
  company: string | null;
  role: string | null;
  recruiterName: string | null;
  extraDetails: string;
  jdText: string;
  hasJd: boolean;
  subject: string;
  body: string;
  suggestedResume: SuggestedResume | null;
  status: EmailGenerationStatus;
  errorMessage: string | null;
  provider: string | null;
  model: string | null;
  clientRequestId?: string | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export type JobAvailabilityStatus =
  | "available"
  | "already_applied"
  | "expired"
  | "closed"
  | "unavailable"
  | "unverified";

export type JobValidationOverallStatus =
  | "valid"
  | "already_applied"
  | "duplicate"
  | "expired"
  | "closed"
  | "unavailable"
  | "ineligible"
  | "blocked_by_rules"
  | "unverified";

export type ValidationCheckState = "pass" | "fail" | "warn" | "skipped";

export interface ValidationCheckItem {
  key:
    | "availability"
    | "already_applied"
    | "duplicate"
    | "rules"
    | "eligibility"
    | "jd_match";
  label: string;
  status: ValidationCheckState;
  detail: string;
}

export interface JobAiValidationSummary {
  checked: boolean;
  error?: string | null;
  isEligible: boolean | null;
  matchTier: string | null;
  roleCategory: string | null;
  selectedProfile: string | null;
  secondaryProfile: string | null;
  eligibilityReasoning: string | null;
  selectionReasoning: string | null;
  jdMatchScore: number | null;
  selectionProbability: number | null;
  shortlistingChances: string | null;
  matchedRole: string | null;
  matchedKeywords: string[];
  missingKeywords: string[];
  missingMandatory: string[];
  criticalBlockers: string[];
  appliedCaps: string[];
  dimensionScores: Record<string, number> | null;
  scoreExplanation: ScoreExplanation | null;
  validationFlags: string[];
  scoringVersion?: string | null;
  probabilityCalibrationStatus?: string | null;
}

export interface JobValidationResult {
  overallStatus: JobValidationOverallStatus;
  canProceed: boolean;
  portalName: string;
  normalizedUrl: string | null;
  portalJobId: string | null;
  availability: {
    status: JobAvailabilityStatus;
    isAvailable: boolean | null;
    isAlreadyApplied: boolean;
    isExpired: boolean;
    isClosed: boolean;
    isUnavailable: boolean;
    checked: boolean;
    skipped?: boolean;
    reason: string;
    finalUrl?: string | null;
    httpStatus?: number | null;
  };
  duplicate: {
    checked: boolean;
    exists: boolean;
    isApplied: boolean;
    isInQueue: boolean;
    isApplying: boolean;
    status?: string | null;
    existingStatus?: string | null;
    matchSource?: string | null;
    matchedBy?: "jobId" | "link" | null;
    matchedValue?: string | null;
    existingRowId?: string | null;
  };
  rules: {
    passed: boolean;
    isBlacklisted: boolean;
    employmentTypeAllowed: boolean;
    matchedDisallowedType: string | null;
    isUnpaid: boolean;
    missingFields: string[];
    reasons: string[];
  };
  aiEvaluation: JobAiValidationSummary | null;
  checks: ValidationCheckItem[];
  blockingReasons: string[];
  warnings: string[];
  verifiedAt: string;
}
