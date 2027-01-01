import crypto from "node:crypto";
import { pool } from "./pool.ts";

export type EmailGenerationStatus = "generating" | "completed" | "failed";

export interface SuggestedResumeDTO {
  track: string;
  label: string;
  filename: string;
  secondaryTrack: string | null;
  secondaryFilename: string | null;
  confidence: string;
  reason: string;
}

export interface EmailGenerationDTO {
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
  suggestedResume: SuggestedResumeDTO | null;
  status: EmailGenerationStatus;
  errorMessage: string | null;
  provider: string | null;
  model: string | null;
  profileHash: string | null;
  groundingReport: Record<string, unknown> | null;
  clientRequestId?: string | null;
  createdAt: string | null;
  updatedAt: string | null;
}

const CREATE_TABLES_SQL = `
CREATE TABLE IF NOT EXISTS email_generations (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'New Email',
  company TEXT,
  role TEXT,
  recruiter_name TEXT,
  extra_details TEXT NOT NULL DEFAULT '',
  jd_text TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  suggested_resume JSONB,
  status TEXT NOT NULL DEFAULT 'completed',
  error_message TEXT,
  client_request_id UUID,
  provider TEXT,
  model TEXT,
  profile_hash TEXT,
  grounding_report JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE email_generations
  ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'completed',
  ADD COLUMN IF NOT EXISTS error_message TEXT,
  ADD COLUMN IF NOT EXISTS client_request_id UUID,
  ADD COLUMN IF NOT EXISTS profile_hash TEXT,
  ADD COLUMN IF NOT EXISTS grounding_report JSONB;

ALTER TABLE email_generations
  ALTER COLUMN subject SET DEFAULT '',
  ALTER COLUMN body SET DEFAULT '';

CREATE UNIQUE INDEX IF NOT EXISTS idx_email_generations_client_request_id
  ON email_generations (client_request_id)
  WHERE client_request_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_email_generations_created_at
  ON email_generations (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_email_generations_updated_at
  ON email_generations (updated_at DESC, created_at DESC);
`;

const SELECT_COLUMNS = `
  id, title, company, role, recruiter_name, extra_details, jd_text,
  subject, body, suggested_resume, status, error_message, client_request_id, provider, model,
  profile_hash, grounding_report, created_at, updated_at
`;

let tablesEnsurePromise: Promise<void> | null = null;
let interruptedCleanupDone = false;

export async function ensureEmailTables(): Promise<void> {
  if (!tablesEnsurePromise) {
    tablesEnsurePromise = pool
      .query(CREATE_TABLES_SQL)
      .then(async () => {
        if (!interruptedCleanupDone) {
          interruptedCleanupDone = true;
          await pool.query(
            `
            UPDATE email_generations
            SET status = 'failed',
                error_message = COALESCE(error_message, 'Generation was interrupted by a server restart. Please retry.'),
                updated_at = NOW()
            WHERE status = 'generating';
            `
          );
        }
      })
      .catch((err) => {
        tablesEnsurePromise = null;
        throw err;
      });
  }
  await tablesEnsurePromise;
}

function isUuid(str: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(str);
}

function toIso(val: unknown): string | null {
  if (!val) return null;
  if (val instanceof Date) return val.toISOString();
  return String(val);
}

function normalizeStatus(raw: unknown): EmailGenerationStatus {
  if (raw === "generating" || raw === "failed" || raw === "completed") {
    return raw;
  }
  return "completed";
}

function mapSuggestedResume(raw: unknown): SuggestedResumeDTO | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const track = typeof obj.track === "string" ? obj.track.trim() : "";
  if (!track) return null;
  return {
    track,
    label: typeof obj.label === "string" && obj.label.trim() ? obj.label.trim() : track,
    filename: typeof obj.filename === "string" ? obj.filename : "",
    secondaryTrack: typeof obj.secondaryTrack === "string" ? obj.secondaryTrack : null,
    secondaryFilename: typeof obj.secondaryFilename === "string" ? obj.secondaryFilename : null,
    confidence: typeof obj.confidence === "string" ? obj.confidence : "MEDIUM",
    reason: typeof obj.reason === "string" ? obj.reason : "",
  };
}

function mapEmailRow(row: Record<string, any>): EmailGenerationDTO {
  const jdText = typeof row.jd_text === "string" ? row.jd_text : "";
  return {
    id: String(row.id),
    title: row.title || "New Email",
    company: row.company ?? null,
    role: row.role ?? null,
    recruiterName: row.recruiter_name ?? null,
    extraDetails: typeof row.extra_details === "string" ? row.extra_details : "",
    jdText,
    hasJd: jdText.trim().length > 0,
    subject: row.subject || "",
    body: row.body || "",
    suggestedResume: mapSuggestedResume(row.suggested_resume),
    status: normalizeStatus(row.status),
    errorMessage: row.error_message ?? null,
    provider: row.provider ?? null,
    model: row.model ?? null,
    profileHash: row.profile_hash ?? null,
    groundingReport: row.grounding_report && typeof row.grounding_report === "object" ? row.grounding_report : null,
    clientRequestId: row.client_request_id ? String(row.client_request_id) : null,
    createdAt: toIso(row.created_at),
    updatedAt: toIso(row.updated_at),
  };
}

export function deriveDraftSessionTitle(rawInput: string): string {
  const clean = rawInput.trim().replace(/\s+/g, " ");
  if (!clean) return "General Outreach Email";
  return clean.length > 52 ? `${clean.slice(0, 49).trimEnd()}...` : clean;
}

export function deriveEmailTitle(input: {
  role?: string | null;
  company?: string | null;
  recruiterName?: string | null;
  subject?: string | null;
  rawInput?: string | null;
}): string {
  const cleanRole = input.role?.trim();
  const cleanCompany = input.company?.trim();
  const cleanRecruiter = input.recruiterName?.trim();

  if (cleanRole && cleanCompany) return `${cleanRole} — ${cleanCompany}`.slice(0, 120);
  if (cleanCompany && cleanRecruiter) return `${cleanCompany} (${cleanRecruiter})`.slice(0, 120);
  if (cleanRole) return cleanRole.slice(0, 120);
  if (cleanCompany) return cleanCompany.slice(0, 120);
  if (cleanRecruiter) return `Outreach to ${cleanRecruiter}`.slice(0, 120);

  const cleanSubject = input.subject?.trim();
  if (cleanSubject) {
    return cleanSubject.length > 60
      ? `${cleanSubject.slice(0, 57).trimEnd()}...`
      : cleanSubject;
  }

  return deriveDraftSessionTitle(input.rawInput || "");
}

export async function listEmailGenerations(): Promise<EmailGenerationDTO[]> {
  await ensureEmailTables();
  const { rows } = await pool.query(`
    SELECT ${SELECT_COLUMNS}
    FROM email_generations
    ORDER BY created_at DESC
    LIMIT 100;
  `);

  return rows.map(mapEmailRow);
}

export async function getEmailGenerationById(id: string): Promise<EmailGenerationDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureEmailTables();

  const { rows } = await pool.query(
    `
    SELECT ${SELECT_COLUMNS}
    FROM email_generations
    WHERE id = $1::uuid
    LIMIT 1;
    `,
    [id]
  );

  return rows[0] ? mapEmailRow(rows[0]) : null;
}

/**
 * Create a new email generation session immediately in `generating` state.
 * Uses `clientRequestId` for strict idempotency so a single request never creates duplicates.
 */
export async function createEmailSession(input: {
  rawInput?: string | null;
  company?: string | null;
  role?: string | null;
  recruiterName?: string | null;
  extraDetails?: string | null;
  jdText?: string | null;
  clientRequestId?: string | null;
}): Promise<{ session: EmailGenerationDTO; created: boolean }> {
  await ensureEmailTables();

  const cleanReqId =
    input.clientRequestId && isUuid(input.clientRequestId.trim())
      ? input.clientRequestId.trim()
      : null;

  if (cleanReqId) {
    const existing = await pool.query(
      `
      SELECT ${SELECT_COLUMNS}
      FROM email_generations
      WHERE client_request_id = $1::uuid
      LIMIT 1;
      `,
      [cleanReqId]
    );
    if (existing.rows.length > 0) {
      return { session: mapEmailRow(existing.rows[0]), created: false };
    }
  }

  const id = crypto.randomUUID();
  const cleanRaw = typeof input.rawInput === "string" ? input.rawInput.trim() : "";
  const cleanExtra =
    cleanRaw || (typeof input.extraDetails === "string" ? input.extraDetails.trim() : "");
  const cleanJd = typeof input.jdText === "string" ? input.jdText.trim() : "";
  const cleanCompany = input.company?.trim() || null;
  const cleanRole = input.role?.trim() || null;
  const cleanRecruiter = input.recruiterName?.trim() || null;
  const title = deriveEmailTitle({
    role: cleanRole,
    company: cleanCompany,
    recruiterName: cleanRecruiter,
    rawInput: cleanExtra || cleanJd,
  });

  const { rows } = await pool.query(
    `
    INSERT INTO email_generations (
      id, title, company, role, recruiter_name, extra_details, jd_text,
      subject, body, suggested_resume, status, error_message, client_request_id
    )
    VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, '', '', NULL, 'generating', NULL, $8::uuid)
    ON CONFLICT (client_request_id) WHERE client_request_id IS NOT NULL DO NOTHING
    RETURNING ${SELECT_COLUMNS};
    `,
    [id, title, cleanCompany, cleanRole, cleanRecruiter, cleanExtra, cleanJd, cleanReqId]
  );

  if (rows.length > 0) {
    return { session: mapEmailRow(rows[0]), created: true };
  }

  // Concurrent duplicate request won the unique constraint race — return that session.
  const winner = await pool.query(
    `
    SELECT ${SELECT_COLUMNS}
    FROM email_generations
    WHERE client_request_id = $1::uuid
    LIMIT 1;
    `,
    [cleanReqId]
  );
  return { session: mapEmailRow(winner.rows[0]), created: false };
}

export async function markEmailSessionGenerating(
  id: string,
  overrideRawInput?: string
): Promise<EmailGenerationDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureEmailTables();

  const hasOverride = typeof overrideRawInput === "string";
  const cleanRaw = hasOverride ? overrideRawInput.trim() : undefined;

  const { rows } = hasOverride
    ? await pool.query(
        `
        UPDATE email_generations
        SET status = 'generating',
            error_message = NULL,
            extra_details = $2,
            updated_at = NOW()
        WHERE id = $1::uuid
        RETURNING ${SELECT_COLUMNS};
        `,
        [id, cleanRaw]
      )
    : await pool.query(
        `
        UPDATE email_generations
        SET status = 'generating',
            error_message = NULL,
            updated_at = NOW()
        WHERE id = $1::uuid
        RETURNING ${SELECT_COLUMNS};
        `,
        [id]
      );

  return rows[0] ? mapEmailRow(rows[0]) : null;
}

export async function completeEmailSession(
  id: string,
  input: {
    company?: string | null;
    role?: string | null;
    recruiterName?: string | null;
    jdText?: string | null;
    subject: string;
    body: string;
    suggestedResume?: SuggestedResumeDTO | null;
    provider?: string | null;
    model?: string | null;
    profileHash?: string | null;
    groundingReport?: Record<string, unknown> | null;
    rawInput?: string | null;
  }
): Promise<EmailGenerationDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureEmailTables();

  const cleanCompany = input.company?.trim() || null;
  const cleanRole = input.role?.trim() || null;
  const cleanRecruiter = input.recruiterName?.trim() || null;
  const cleanJd = typeof input.jdText === "string" ? input.jdText.trim() : "";
  const title = deriveEmailTitle({
    role: cleanRole,
    company: cleanCompany,
    recruiterName: cleanRecruiter,
    subject: input.subject,
    rawInput: input.rawInput,
  });

  const { rows } = await pool.query(
    `
    UPDATE email_generations
    SET title = $2,
        company = $3,
        role = $4,
        recruiter_name = $5,
        jd_text = $6,
        subject = $7,
        body = $8,
        suggested_resume = $9::jsonb,
        status = 'completed',
        error_message = NULL,
        provider = $10,
        model = $11,
        profile_hash = $12,
        grounding_report = $13::jsonb,
        updated_at = NOW()
    WHERE id = $1::uuid
    RETURNING ${SELECT_COLUMNS};
    `,
    [
      id,
      title,
      cleanCompany,
      cleanRole,
      cleanRecruiter,
      cleanJd,
      input.subject,
      input.body,
      input.suggestedResume ? JSON.stringify(input.suggestedResume) : null,
      input.provider ?? null,
      input.model ?? null,
      input.profileHash ?? null,
      input.groundingReport ? JSON.stringify(input.groundingReport) : null,
    ]
  );

  return rows[0] ? mapEmailRow(rows[0]) : null;
}

export async function failEmailSession(
  id: string,
  errorMessage: string
): Promise<EmailGenerationDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureEmailTables();

  const safeMsg = (errorMessage || "Failed to generate email.").slice(0, 1000);
  const { rows } = await pool.query(
    `
    UPDATE email_generations
    SET status = 'failed',
        error_message = $2,
        updated_at = NOW()
    WHERE id = $1::uuid
    RETURNING ${SELECT_COLUMNS};
    `,
    [id, safeMsg]
  );

  return rows[0] ? mapEmailRow(rows[0]) : null;
}

export async function deleteEmailGeneration(id: string): Promise<boolean> {
  if (!id || !isUuid(id)) return false;
  await ensureEmailTables();

  const { rowCount } = await pool.query(
    `DELETE FROM email_generations WHERE id = $1::uuid;`,
    [id]
  );
  return (rowCount ?? 0) > 0;
}

export async function deleteAllEmailGenerations(): Promise<number> {
  await ensureEmailTables();

  const { rowCount } = await pool.query(`DELETE FROM email_generations;`);
  return rowCount ?? 0;
}
