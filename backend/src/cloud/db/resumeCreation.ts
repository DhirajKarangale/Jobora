import crypto from "node:crypto";
import { pool } from "./pool.ts";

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
}): Promise<ResumeCreationWorkflowDTO> {
  await ensureResumeCreationTable();

  const id = crypto.randomUUID();
  const cleanCompany = input.company?.trim() || null;
  const cleanRole = input.role?.trim() || null;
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
      id, title, company, role, jd_text, status, current_stage,
      current_agent, current_activity, progress_percent, progress_events
    )
    VALUES ($1::uuid, $2, $3, $4, $5, 'queued', 'queued', 'coordinator', $6, 2, $7::jsonb)
    RETURNING *;
    `,
    [
      id,
      initialTitle,
      cleanCompany,
      cleanRole,
      input.jdText,
      "Queued for AI eligibility & resume analysis...",
      JSON.stringify([initialEvent]),
    ]
  );

  return mapWorkflowRow(rows[0]);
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
  profileName?: string
): Promise<ResumeCreationWorkflowDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureResumeCreationTable();

  const validProfile =
    profileName && ["AI", "MERN", "Java"].includes(profileName) ? profileName : null;

  if (decision === "cancel") {
    const cancelEvent: WorkflowProgressEvent = {
      timestamp: new Date().toISOString(),
      stage: "cancelled",
      agent: "coordinator",
      message: "Cancelled by user after eligibility / resume suitability check.",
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
      [id, JSON.stringify([cancelEvent])]
    );
    return rows[0] ? mapWorkflowRow(rows[0]) : null;
  }

  const approveEvent: WorkflowProgressEvent = {
    timestamp: new Date().toISOString(),
    stage: "approved_queued",
    agent: "coordinator",
    message: validProfile
      ? `User approved proceeding with '${validProfile}' profile. Queued for evaluation & optimization...`
      : "User approved proceeding anyway. Queued for evaluation & optimization...",
    kind: "stage",
  };

  const { rows } = await pool.query(
    `
    UPDATE resume_creation_workflows
    SET status = 'queued',
        current_stage = 'approved_queued',
        current_agent = 'coordinator',
        current_activity = $2,
        user_approved = true,
        selected_profile = COALESCE($3, selected_profile),
        resumed_at = NOW(),
        approval_wait_ms = approval_wait_ms + COALESCE(
          GREATEST(0, ROUND(EXTRACT(EPOCH FROM (NOW() - paused_at)) * 1000))::integer,
          0
        ),
        progress_percent = GREATEST(progress_percent, 38),
        progress_events = COALESCE(progress_events, '[]'::jsonb) || $4::jsonb,
        updated_at = NOW()
    WHERE id = $1::uuid AND status = 'awaiting_approval'
    RETURNING *;
    `,
    [
      id,
      "Approved by user. Queued for resume evaluation & optimization...",
      validProfile,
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
