import crypto from "node:crypto";
import { pool } from "./pool.ts";
import { getTracksOrdered } from "../../profile/loader.ts";
import { type JobStatus, isValidJobStatus } from "../../utils/constants.ts";
import {
  analyzeJobUrl,
  checkJobDuplicate,
  extractPortalJobIdFromUrl,
  invalidateRedisQueueCache,
} from "../../utils/jobDuplicateChecker.ts";

export type WorkflowStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "cancelled"
  | "failed";

export interface WorkflowProgressEvent {
  timestamp: string;
  stage: string;
  agent: string;
  message: string;
  kind?: string;
  data?: Record<string, unknown>;
}

export interface AttemptHistoryEntry {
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

export interface ResumeCreationWorkflowDTO {
  id: string;
  title: string;
  company: string | null;
  role: string | null;
  jdText: string;
  status: WorkflowStatus;
  currentStage: string;
  currentAgent: string;
  currentActivity: string;
  progressPercent: number;
  progressEvents: WorkflowProgressEvent[];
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
  attemptHistory: AttemptHistoryEntry[];
  evaluationSummary: string | null;
  matchedKeywords: string[];
  missingKeywords: string[];
  gapAnalysis: Record<string, unknown> | null;
  dimensionScores: Record<string, number> | null;
  scoreExplanation: Record<string, unknown> | null;
  jdMatchVersion: string | null;
  probabilityModelVersion: string | null;
  probabilityCalibrationStatus: string | null;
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

const CREATE_TABLE_SQL = `
CREATE TABLE IF NOT EXISTS resume_creation_workflows (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'External Job Opportunity',
  company TEXT,
  role TEXT,
  jd_text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  current_stage TEXT NOT NULL DEFAULT 'queued',
  current_agent TEXT NOT NULL DEFAULT 'coordinator',
  current_activity TEXT NOT NULL DEFAULT 'Queued for processing...',
  progress_percent INTEGER NOT NULL DEFAULT 0,
  progress_events JSONB NOT NULL DEFAULT '[]'::jsonb,
  is_eligible BOOLEAN,
  eligibility_reasoning TEXT,
  match_tier TEXT,
  role_category TEXT,
  selected_profile TEXT,
  secondary_profile TEXT,
  selection_reasoning TEXT,
  suitable_resume_found BOOLEAN,
  requires_approval BOOLEAN NOT NULL DEFAULT false,
  approval_reason TEXT,
  user_approved BOOLEAN,
  structured_data JSONB,
  cleaned_description TEXT,
  resume_path TEXT,
  matched_role TEXT,
  baseline_match_score NUMERIC(5,2),
  baseline_selection_probability NUMERIC(5,2),
  final_match_score NUMERIC(5,2),
  final_selection_probability NUMERIC(5,2),
  shortlisting_chances TEXT,
  optimization_attempts INTEGER NOT NULL DEFAULT 0,
  best_attempt INTEGER NOT NULL DEFAULT 0,
  page_count INTEGER NOT NULL DEFAULT 0,
  attempt_history JSONB NOT NULL DEFAULT '[]'::jsonb,
  evaluation_summary TEXT,
  matched_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
  missing_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
  gap_analysis JSONB,
  job_status TEXT,
  job_url TEXT,
  external_job_id TEXT,
  job_record_id UUID,
  client_request_id UUID,
  error_message TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  started_at TIMESTAMPTZ,
  paused_at TIMESTAMPTZ,
  resumed_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  active_processing_ms INTEGER NOT NULL DEFAULT 0,
  queue_time_ms INTEGER NOT NULL DEFAULT 0,
  approval_wait_ms INTEGER NOT NULL DEFAULT 0,
  total_duration_ms INTEGER NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rcw_created_at ON resume_creation_workflows (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_rcw_status ON resume_creation_workflows (status);
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_status TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_url TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS external_job_id TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_record_id UUID;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS dimension_scores JSONB;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS score_explanation JSONB;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS jd_match_version TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS probability_model_version TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS probability_calibration_status TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS client_request_id UUID;
CREATE UNIQUE INDEX IF NOT EXISTS idx_rcw_client_request_id
  ON resume_creation_workflows (client_request_id)
  WHERE client_request_id IS NOT NULL;
`;

let tableEnsurePromise: Promise<void> | null = null;

export async function ensureResumeCreationTable(): Promise<void> {
  if (!tableEnsurePromise) {
    tableEnsurePromise = pool.query(CREATE_TABLE_SQL).then(() => undefined).catch((err) => {
      tableEnsurePromise = null;
      throw err;
    });
  }
  await tableEnsurePromise;
}

function isUuid(str: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(str);
}

function toIso(val: unknown): string | null {
  if (!val) return null;
  if (val instanceof Date) return val.toISOString();
  return String(val);
}

function toNum(val: unknown): number | null {
  if (val === null || val === undefined) return null;
  const n = Number(val);
  return Number.isFinite(n) ? n : null;
}

export function mapWorkflowRow(row: Record<string, any>): ResumeCreationWorkflowDTO {
  return {
    id: String(row.id),
    title: row.title || "External Job Opportunity",
    company: row.company ?? null,
    role: row.role ?? null,
    jdText: row.jd_text || "",
    status: (row.status || "queued") as WorkflowStatus,
    currentStage: row.current_stage || "queued",
    currentAgent: row.current_agent || "coordinator",
    currentActivity: row.current_activity || "",
    progressPercent: Number(row.progress_percent ?? 0),
    progressEvents: Array.isArray(row.progress_events) ? row.progress_events : [],
    isEligible: row.is_eligible === null || row.is_eligible === undefined ? null : Boolean(row.is_eligible),
    eligibilityReasoning: row.eligibility_reasoning ?? null,
    matchTier: row.match_tier ?? null,
    roleCategory: row.role_category ?? null,
    selectedProfile: row.selected_profile ?? null,
    secondaryProfile: row.secondary_profile ?? null,
    selectionReasoning: row.selection_reasoning ?? null,
    suitableResumeFound:
      row.suitable_resume_found === null || row.suitable_resume_found === undefined
        ? null
        : Boolean(row.suitable_resume_found),
    requiresApproval: Boolean(row.requires_approval),
    approvalReason: row.approval_reason ?? null,
    userApproved: row.user_approved === null || row.user_approved === undefined ? null : Boolean(row.user_approved),
    resumePath: row.resume_path ?? null,
    matchedRole: row.matched_role ?? null,
    baselineMatchScore: toNum(row.baseline_match_score),
    baselineSelectionProbability: toNum(row.baseline_selection_probability),
    finalMatchScore: toNum(row.final_match_score),
    finalSelectionProbability: toNum(row.final_selection_probability),
    shortlistingChances: row.shortlisting_chances ?? null,
    optimizationAttempts: Number(row.optimization_attempts ?? 0),
    bestAttempt: Number(row.best_attempt ?? 0),
    pageCount: Number(row.page_count ?? 0),
    attemptHistory: Array.isArray(row.attempt_history) ? row.attempt_history : [],
    evaluationSummary: row.evaluation_summary ?? null,
    matchedKeywords: Array.isArray(row.matched_keywords) ? row.matched_keywords : [],
    missingKeywords: Array.isArray(row.missing_keywords) ? row.missing_keywords : [],
    gapAnalysis: row.gap_analysis && typeof row.gap_analysis === "object" ? row.gap_analysis : null,
    dimensionScores:
      row.dimension_scores && typeof row.dimension_scores === "object" ? row.dimension_scores : null,
    scoreExplanation:
      row.score_explanation && typeof row.score_explanation === "object" ? row.score_explanation : null,
    jdMatchVersion: row.jd_match_version ?? null,
    probabilityModelVersion: row.probability_model_version ?? null,
    probabilityCalibrationStatus: row.probability_calibration_status ?? null,
    jobStatus: isValidJobStatus(row.job_status) ? row.job_status : null,
    jobUrl: row.job_url ?? null,
    externalJobId: row.external_job_id ?? null,
    jobRecordId: row.job_record_id ? String(row.job_record_id) : null,
    clientRequestId: row.client_request_id ? String(row.client_request_id) : null,
    errorMessage: row.error_message ?? null,
    createdAt: toIso(row.created_at),
    startedAt: toIso(row.started_at),
    pausedAt: toIso(row.paused_at),
    resumedAt: toIso(row.resumed_at),
    completedAt: toIso(row.completed_at),
    activeProcessingMs: Number(row.active_processing_ms ?? 0),
    queueTimeMs: Number(row.queue_time_ms ?? 0),
    approvalWaitMs: Number(row.approval_wait_ms ?? 0),
    totalDurationMs: Number(row.total_duration_ms ?? 0),
    updatedAt: toIso(row.updated_at),
  };
}

export async function createResumeWorkflow(input: {
  jdText: string;
  company?: string | null;
  role?: string | null;
  jobUrl?: string | null;
  externalJobId?: string | null;
  clientRequestId?: string | null;
}): Promise<{ workflow: ResumeCreationWorkflowDTO; created: boolean }> {
  await ensureResumeCreationTable();

  const cleanReqId =
    input.clientRequestId && isUuid(input.clientRequestId.trim())
      ? input.clientRequestId.trim()
      : null;

  if (cleanReqId) {
    const existing = await pool.query(
      `SELECT * FROM resume_creation_workflows WHERE client_request_id = $1::uuid LIMIT 1;`,
      [cleanReqId]
    );
    if (existing.rows.length > 0) {
      return { workflow: mapWorkflowRow(existing.rows[0]), created: false };
    }
  }

  const id = crypto.randomUUID();
  const cleanCompany = input.company?.trim() || null;
  const cleanRole = input.role?.trim() || null;
  const cleanJobUrl = input.jobUrl?.trim() || null;
  const cleanExternalJobId = input.externalJobId?.trim() || null;
  const initialTitle = cleanRole
    ? cleanCompany
      ? `${cleanRole} — ${cleanCompany}`
      : cleanRole
    : cleanCompany
      ? `Role at ${cleanCompany}`
      : "Analyzing Job Description...";

  const initialEvent: WorkflowProgressEvent = {
    timestamp: new Date().toISOString(),
    stage: "queued",
    agent: "coordinator",
    message: "Workflow created and queued for AI agent execution.",
    kind: "stage",
  };

  const { rows } = await pool.query(
    `
    INSERT INTO resume_creation_workflows (
      id, title, company, role, jd_text, job_url, external_job_id, client_request_id,
      status, current_stage, current_agent, current_activity, progress_percent, progress_events
    )
    VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, $8::uuid, 'queued', 'queued', 'coordinator', $9, 2, $10::jsonb)
    ON CONFLICT (client_request_id) WHERE client_request_id IS NOT NULL DO NOTHING
    RETURNING *;
    `,
    [
      id,
      initialTitle,
      cleanCompany,
      cleanRole,
      input.jdText,
      cleanJobUrl,
      cleanExternalJobId,
      cleanReqId,
      "Queued for validation & AI eligibility analysis...",
      JSON.stringify([initialEvent]),
    ]
  );

  if (rows.length > 0) {
    return { workflow: mapWorkflowRow(rows[0]), created: true };
  }

  const winner = await pool.query(
    `SELECT * FROM resume_creation_workflows WHERE client_request_id = $1::uuid LIMIT 1;`,
    [cleanReqId]
  );
  return { workflow: mapWorkflowRow(winner.rows[0]), created: false };
}

export async function updateWorkflowValidationProgress(
  id: string,
  input: {
    status?: WorkflowStatus;
    currentStage: string;
    currentAgent: string;
    currentActivity: string;
    progressPercent: number;
    event: WorkflowProgressEvent;
    requiresApproval?: boolean;
    approvalReason?: string | null;
    paused?: boolean;
  }
): Promise<ResumeCreationWorkflowDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureResumeCreationTable();

  const { rows } = await pool.query(
    `
    UPDATE resume_creation_workflows
    SET status = COALESCE($2, status),
        current_stage = $3,
        current_agent = $4,
        current_activity = $5,
        progress_percent = $6,
        requires_approval = COALESCE($7, requires_approval),
        approval_reason = CASE WHEN $8::text IS NOT NULL THEN $8::text ELSE approval_reason END,
        paused_at = CASE WHEN $9::boolean THEN NOW() ELSE paused_at END,
        progress_events = COALESCE(progress_events, '[]'::jsonb) || $10::jsonb,
        updated_at = NOW()
    WHERE id = $1::uuid AND status NOT IN ('cancelled', 'completed', 'failed')
    RETURNING *;
    `,
    [
      id,
      input.status ?? null,
      input.currentStage,
      input.currentAgent,
      input.currentActivity,
      input.progressPercent,
      input.requiresApproval ?? null,
      input.approvalReason ?? null,
      Boolean(input.paused),
      JSON.stringify([input.event]),
    ]
  );

  return rows[0] ? mapWorkflowRow(rows[0]) : null;
}

export async function listResumeWorkflows(): Promise<ResumeCreationWorkflowDTO[]> {
  await ensureResumeCreationTable();
  const { rows } = await pool.query(
    `
    SELECT *
    FROM resume_creation_workflows
    ORDER BY created_at DESC
    LIMIT 100;
    `
  );
  return rows.map(mapWorkflowRow);
}

export async function getResumeWorkflowById(id: string): Promise<ResumeCreationWorkflowDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureResumeCreationTable();
  const { rows } = await pool.query(
    `SELECT * FROM resume_creation_workflows WHERE id = $1::uuid LIMIT 1;`,
    [id]
  );
  return rows[0] ? mapWorkflowRow(rows[0]) : null;
}

export async function submitWorkflowApprovalDecision(
  id: string,
  decision: "proceed" | "cancel",
  profileName?: string,
  identifiers?: { jobUrl?: string; externalJobId?: string }
): Promise<ResumeCreationWorkflowDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureResumeCreationTable();

  const validTrackIds = getTracksOrdered().map((t) => t.id);
  const validProfile =
    profileName && validTrackIds.includes(profileName) ? profileName : null;
  const cleanJobUrl = identifiers?.jobUrl?.trim() || null;
  const cleanExternalJobId = identifiers?.externalJobId?.trim() || null;

  if (decision === "cancel") {
    const cancelEvent: WorkflowProgressEvent = {
      timestamp: new Date().toISOString(),
      stage: "cancelled",
      agent: "coordinator",
      message: "Cancelled by user after review.",
      kind: "stage",
    };

    const { rows } = await pool.query(
      `
      UPDATE resume_creation_workflows
      SET status = 'cancelled',
          current_stage = 'cancelled',
          current_agent = 'coordinator',
          current_activity = 'Cancelled by user.',
          user_approved = false,
          job_url = COALESCE($3, job_url),
          external_job_id = COALESCE($4, external_job_id),
          completed_at = NOW(),
          approval_wait_ms = approval_wait_ms + COALESCE(
            GREATEST(0, ROUND(EXTRACT(EPOCH FROM (NOW() - paused_at)) * 1000))::integer,
            0
          ),
          total_duration_ms = GREATEST(
            active_processing_ms,
            ROUND(EXTRACT(EPOCH FROM (NOW() - created_at)) * 1000)::integer
          ),
          progress_events = COALESCE(progress_events, '[]'::jsonb) || $2::jsonb,
          updated_at = NOW()
      WHERE id = $1::uuid AND status = 'awaiting_approval'
      RETURNING *;
      `,
      [id, JSON.stringify([cancelEvent]), cleanJobUrl, cleanExternalJobId]
    );
    return rows[0] ? mapWorkflowRow(rows[0]) : null;
  }

  const approveEvent: WorkflowProgressEvent = {
    timestamp: new Date().toISOString(),
    stage: "approved_queued",
    agent: "coordinator",
    message: validProfile
      ? `User approved proceeding with '${validProfile}' profile. Queued for evaluation & optimization...`
      : "User approved proceeding anyway. Queued for processing...",
    kind: "stage",
  };

  const { rows } = await pool.query(
    `
    UPDATE resume_creation_workflows
    SET status = 'queued',
        current_stage = 'approved_queued',
        current_agent = 'coordinator',
        current_activity = CASE
          WHEN is_eligible IS NULL THEN 'Approved by user. Queued for AI eligibility & resume analysis...'
          ELSE 'Approved by user. Queued for resume evaluation & optimization...'
        END,
        user_approved = true,
        selected_profile = COALESCE($2, selected_profile),
        job_url = COALESCE($3, job_url),
        external_job_id = COALESCE($4, external_job_id),
        resumed_at = NOW(),
        approval_wait_ms = approval_wait_ms + COALESCE(
          GREATEST(0, ROUND(EXTRACT(EPOCH FROM (NOW() - paused_at)) * 1000))::integer,
          0
        ),
        progress_percent = CASE
          WHEN is_eligible IS NULL THEN GREATEST(progress_percent, 8)
          ELSE GREATEST(progress_percent, 38)
        END,
        progress_events = COALESCE(progress_events, '[]'::jsonb) || $5::jsonb,
        updated_at = NOW()
    WHERE id = $1::uuid AND status = 'awaiting_approval'
    RETURNING *;
    `,
    [
      id,
      validProfile,
      cleanJobUrl,
      cleanExternalJobId,
      JSON.stringify([approveEvent]),
    ]
  );

  return rows[0] ? mapWorkflowRow(rows[0]) : null;
}

export async function markWorkflowFailed(
  id: string,
  errorMessage: string
): Promise<ResumeCreationWorkflowDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureResumeCreationTable();

  const failEvent: WorkflowProgressEvent = {
    timestamp: new Date().toISOString(),
    stage: "failed",
    agent: "coordinator",
    message: errorMessage,
    kind: "stage",
  };

  const { rows } = await pool.query(
    `
    UPDATE resume_creation_workflows
    SET status = 'failed',
        current_stage = 'failed',
        current_agent = 'coordinator',
        current_activity = $2,
        error_message = $2,
        completed_at = COALESCE(completed_at, NOW()),
        total_duration_ms = GREATEST(
          active_processing_ms,
          ROUND(EXTRACT(EPOCH FROM (NOW() - created_at)) * 1000)::integer
        ),
        progress_percent = 100,
        progress_events = COALESCE(progress_events, '[]'::jsonb) || $3::jsonb,
        updated_at = NOW()
    WHERE id = $1::uuid
    RETURNING *;
    `,
    [id, errorMessage, JSON.stringify([failEvent])]
  );

  return rows[0] ? mapWorkflowRow(rows[0]) : null;
}

export async function isResumePathReferenced(resumePath: string): Promise<boolean> {
  const trimmed = resumePath.trim();
  if (!trimmed) return false;
  await ensureResumeCreationTable();

  const { rows } = await pool.query<{ exists: boolean }>(
    `
    SELECT EXISTS (
      SELECT 1 FROM resume_creation_workflows WHERE resume_path = $1
      UNION ALL
      SELECT 1 FROM jobs WHERE resume_path = $1
    ) AS exists;
    `,
    [trimmed]
  );
  return Boolean(rows[0]?.exists);
}

export async function removeResumeEmbeddingByPath(resumePath: string): Promise<void> {
  const trimmed = resumePath.trim();
  if (!trimmed) return;
  await pool
    .query(`DELETE FROM resume_embeddings WHERE resume_path = $1;`, [trimmed])
    .catch(() => undefined);
}

export async function deleteResumeWorkflow(id: string): Promise<{ deleted: boolean; resumePath: string | null }> {
  if (!id || !isUuid(id)) return { deleted: false, resumePath: null };
  await ensureResumeCreationTable();

  const { rows } = await pool.query<{ resume_path: string | null }>(
    `
    DELETE FROM resume_creation_workflows
    WHERE id = $1::uuid AND status NOT IN ('running', 'queued')
    RETURNING resume_path;
    `,
    [id]
  );

  if (rows.length === 0) return { deleted: false, resumePath: null };
  return { deleted: true, resumePath: rows[0].resume_path ?? null };
}

export type WorkflowFilterCategory = "all" | "ongoing" | "approval" | "completed" | "stopped";

export async function deleteResumeWorkflowsByCategory(
  category: WorkflowFilterCategory
): Promise<{ deletedIds: string[]; resumePaths: string[] }> {
  await ensureResumeCreationTable();

  let whereClause: string;
  switch (category) {
    case "ongoing":
    case "approval":
      whereClause = "status = 'awaiting_approval'";
      break;
    case "completed":
      whereClause = "status = 'completed'";
      break;
    case "stopped":
      whereClause = "status IN ('cancelled', 'failed')";
      break;
    case "all":
    default:
      whereClause = "status NOT IN ('running', 'queued')";
      break;
  }

  const { rows } = await pool.query<{ id: string; resume_path: string | null }>(
    `
    DELETE FROM resume_creation_workflows
    WHERE ${whereClause}
    RETURNING id, resume_path;
    `
  );

  return {
    deletedIds: rows.map((r) => String(r.id)),
    resumePaths: rows
      .map((r) => r.resume_path)
      .filter((p): p is string => typeof p === "string" && p.trim().length > 0),
  };
}

function inferPortalSource(host: string): { sourceName: string; isPortal: boolean } {
  const clean = host.toLowerCase().replace(/^www\./, "");
  if (clean === "linkedin.com" || clean.endsWith(".linkedin.com")) {
    return { sourceName: "LinkedIn", isPortal: true };
  }
  if (clean === "naukri.com" || clean.endsWith(".naukri.com")) {
    return { sourceName: "Naukri", isPortal: true };
  }
  if (clean === "wellfound.com" || clean.endsWith(".wellfound.com") || clean === "angel.co") {
    return { sourceName: "Wellfound", isPortal: true };
  }
  if (clean === "cutshort.io" || clean.endsWith(".cutshort.io")) {
    return { sourceName: "Cutshort", isPortal: true };
  }
  if (clean === "instahyre.com" || clean.endsWith(".instahyre.com")) {
    return { sourceName: "Instahyre", isPortal: true };
  }
  return { sourceName: "External", isPortal: false };
}

export async function saveWorkflowJobStatus(
  workflowId: string,
  input: {
    status: JobStatus;
    jobUrl?: string | null;
    externalJobId?: string | null;
  }
): Promise<ResumeCreationWorkflowDTO | null> {
  if (!workflowId || !isUuid(workflowId) || !isValidJobStatus(input.status)) {
    return null;
  }
  await ensureResumeCreationTable();

  const wfRes = await pool.query(`SELECT * FROM resume_creation_workflows WHERE id = $1::uuid LIMIT 1;`, [
    workflowId,
  ]);
  if (wfRes.rows.length === 0) return null;
  const wf = wfRes.rows[0];

  let rawUrl = typeof input.jobUrl === "string" ? input.jobUrl.trim() : "";
  let rawId = typeof input.externalJobId === "string" ? input.externalJobId.trim() : "";

  // If user pasted a URL into the Job ID box, treat it as URL as well
  if (!rawUrl && /^https?:\/\//i.test(rawId)) {
    rawUrl = rawId;
    rawId = "";
  }

  if (!rawUrl && !rawId) {
    throw new Error("Please provide a Job URL or Job ID.");
  }

  let normalizedUrl: string | null = null;
  let portalLink: string | null = null;
  let sourceName = "External";
  let extractedPortalId: string | null = null;

  if (rawUrl) {
    let parsedUrl: URL;
    try {
      parsedUrl = new URL(rawUrl);
    } catch {
      throw new Error("Please enter a valid Job URL starting with http:// or https://.");
    }
    if (parsedUrl.protocol !== "http:" && parsedUrl.protocol !== "https:") {
      throw new Error("Job URL must start with http:// or https://.");
    }

    const analyzed = analyzeJobUrl(rawUrl);
    normalizedUrl = analyzed.unwrappedUrl || parsedUrl.toString();
    extractedPortalId = extractPortalJobIdFromUrl(normalizedUrl);
    const inferred = inferPortalSource(analyzed.host || parsedUrl.hostname);
    sourceName = inferred.sourceName;
    if (inferred.isPortal) {
      portalLink = normalizedUrl;
    }
  }

  const cleanExternalId = rawId
    ? rawId.toLowerCase()
    : extractedPortalId
      ? extractedPortalId.toLowerCase()
      : null;

  const sourceJobId = cleanExternalId || `ext-${workflowId}`;
  const applyLink = normalizedUrl || `external://job-id/${sourceJobId}`;

  // Check if already linked to a jobs row or matching an existing DB row by ID/URL
  let targetJobRowId: string | null = wf.job_record_id ? String(wf.job_record_id) : null;
  if (targetJobRowId) {
    const existsCheck = await pool.query(`SELECT id FROM jobs WHERE id = $1::uuid LIMIT 1;`, [
      targetJobRowId,
    ]);
    if (existsCheck.rows.length === 0) {
      targetJobRowId = null;
    }
  }

  if (!targetJobRowId) {
    const dup = await checkJobDuplicate(
      {
        jobId: cleanExternalId || undefined,
        extraIds: [extractedPortalId, sourceJobId],
        portalApplyLink: portalLink,
        websiteApplyLink: normalizedUrl,
      },
      {
        skipActiveApplyCheck: true,
        skipQueueCheck: true,
        skipRedisCheck: true,
      }
    );
    if (dup.exists && dup.existingRowId) {
      targetJobRowId = dup.existingRowId;
    }
  }

  const companyName = String(wf.company || "External Opportunity").trim() || "External Opportunity";
  const roleTitle = String(wf.role || wf.matched_role || wf.title || "External Role").trim() || "External Role";
  const fitResume = wf.selected_profile ? String(wf.selected_profile) : null;
  const resumePath = wf.resume_path ? String(wf.resume_path) : null;
  const matchedRole = wf.matched_role ? String(wf.matched_role) : null;
  const matchScore = toNum(wf.final_match_score ?? wf.baseline_match_score);
  const selProb = toNum(wf.final_selection_probability ?? wf.baseline_selection_probability);
  const shortlistingChances = wf.shortlisting_chances ? String(wf.shortlisting_chances) : null;
  const descriptionPayload =
    wf.structured_data && typeof wf.structured_data === "object"
      ? JSON.stringify(wf.structured_data)
      : String(wf.jd_text || "");

  const client = await pool.connect();
  let updatedWorkflowRow: Record<string, any>;
  try {
    await client.query("BEGIN");

    if (targetJobRowId) {
      const updateQuery =
        input.status === "applied"
          ? `
            UPDATE jobs
            SET status = $2::job_status,
                applied_date = COALESCE(applied_date, CURRENT_DATE),
                is_auto_apply = COALESCE(is_auto_apply, false),
                source_job_id = COALESCE(NULLIF($3, ''), source_job_id),
                external_job_id = COALESCE(NULLIF($4, ''), external_job_id),
                apply_link = COALESCE(NULLIF($5, ''), apply_link),
                portal_link = COALESCE(NULLIF($6, ''), portal_link),
                fit_resume = COALESCE(fit_resume, $7),
                resume_path = COALESCE(resume_path, $8),
                matched_role = COALESCE(matched_role, $9),
                resume_match_score = COALESCE(resume_match_score, $10),
                selection_probability = COALESCE(selection_probability, $11),
                shortlisting_chances = COALESCE(shortlisting_chances, $12)
            WHERE id = $1::uuid
            RETURNING id;
          `
          : `
            UPDATE jobs
            SET status = $2::job_status,
                applied_date = NULL,
                is_auto_apply = NULL,
                source_job_id = COALESCE(NULLIF($3, ''), source_job_id),
                external_job_id = COALESCE(NULLIF($4, ''), external_job_id),
                apply_link = COALESCE(NULLIF($5, ''), apply_link),
                portal_link = COALESCE(NULLIF($6, ''), portal_link),
                fit_resume = COALESCE(fit_resume, $7),
                resume_path = COALESCE(resume_path, $8),
                matched_role = COALESCE(matched_role, $9),
                resume_match_score = COALESCE(resume_match_score, $10),
                selection_probability = COALESCE(selection_probability, $11),
                shortlisting_chances = COALESCE(shortlisting_chances, $12)
            WHERE id = $1::uuid
            RETURNING id;
          `;

      await client.query(updateQuery, [
        targetJobRowId,
        input.status,
        sourceJobId,
        cleanExternalId,
        normalizedUrl,
        portalLink,
        fitResume,
        resumePath,
        matchedRole,
        matchScore,
        selProb,
        shortlistingChances,
      ]);
    } else {
      const insertRes = await client.query<{ id: string }>(
        `
        INSERT INTO jobs (
          source,
          source_job_id,
          company,
          external_job_id,
          description,
          apply_link,
          added_date,
          applied_date,
          portal_link,
          role,
          is_auto_apply,
          fit_resume,
          resume_path,
          matched_role,
          resume_match_score,
          selection_probability,
          shortlisting_chances,
          status
        )
        VALUES (
          $1, $2, $3, $4, $5, $6, CURRENT_DATE,
          $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17::job_status
        )
        RETURNING id;
        `,
        [
          sourceName,
          sourceJobId,
          companyName,
          cleanExternalId,
          descriptionPayload,
          applyLink,
          input.status === "applied" ? new Date() : null,
          portalLink,
          roleTitle,
          input.status === "applied" ? false : null,
          fitResume,
          resumePath,
          matchedRole,
          matchScore,
          selProb,
          shortlistingChances,
          input.status,
        ]
      );
      targetJobRowId = String(insertRes.rows[0].id);
    }

    const statusEvent: WorkflowProgressEvent = {
      timestamp: new Date().toISOString(),
      stage: "job_status_saved",
      agent: "coordinator",
      message: `Job status saved as '${input.status}'${normalizedUrl ? ` (${normalizedUrl})` : cleanExternalId ? ` (ID: ${cleanExternalId})` : ""}.`,
      kind: "stage",
    };

    const wfUpdate = await client.query(
      `
      UPDATE resume_creation_workflows
      SET job_status = $2,
          job_url = $3,
          external_job_id = $4,
          job_record_id = $5::uuid,
          progress_events = COALESCE(progress_events, '[]'::jsonb) || $6::jsonb,
          updated_at = NOW()
      WHERE id = $1::uuid
      RETURNING *;
      `,
      [
        workflowId,
        input.status,
        normalizedUrl,
        cleanExternalId,
        targetJobRowId,
        JSON.stringify([statusEvent]),
      ]
    );

    await client.query("COMMIT");
    updatedWorkflowRow = wfUpdate.rows[0];
  } catch (err) {
    await client.query("ROLLBACK").catch(() => undefined);
    throw err;
  } finally {
    client.release();
  }

  invalidateRedisQueueCache();
  return mapWorkflowRow(updatedWorkflowRow);
}
