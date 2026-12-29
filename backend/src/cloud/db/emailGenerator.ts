import crypto from "node:crypto";
import { pool } from "./pool.ts";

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
  provider: string | null;
  model: string | null;
  createdAt: string | null;
  updatedAt: string | null;
}

const CREATE_TABLES_SQL = `
CREATE TABLE IF NOT EXISTS email_generations (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'Generated Email',
  company TEXT,
  role TEXT,
  recruiter_name TEXT,
  extra_details TEXT NOT NULL DEFAULT '',
  jd_text TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  suggested_resume JSONB,
  provider TEXT,
  model TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_email_generations_created_at ON email_generations (created_at DESC);
`;

let tablesEnsurePromise: Promise<void> | null = null;

export async function ensureEmailTables(): Promise<void> {
  if (!tablesEnsurePromise) {
    tablesEnsurePromise = pool
      .query(CREATE_TABLES_SQL)
      .then(() => undefined)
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
    title: row.title || "Generated Email",
    company: row.company ?? null,
    role: row.role ?? null,
    recruiterName: row.recruiter_name ?? null,
    extraDetails: typeof row.extra_details === "string" ? row.extra_details : "",
    jdText,
    hasJd: jdText.trim().length > 0,
    subject: row.subject || "",
    body: row.body || "",
    suggestedResume: mapSuggestedResume(row.suggested_resume),
    provider: row.provider ?? null,
    model: row.model ?? null,
    createdAt: toIso(row.created_at),
    updatedAt: toIso(row.updated_at),
  };
}

export function deriveEmailTitle(input: {
  role?: string | null;
  company?: string | null;
  recruiterName?: string | null;
  subject?: string | null;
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

  return "Generated Email";
}

export async function listEmailGenerations(): Promise<EmailGenerationDTO[]> {
  await ensureEmailTables();
  const { rows } = await pool.query(`
    SELECT
      id, title, company, role, recruiter_name, extra_details, jd_text,
      subject, body, suggested_resume, provider, model, created_at, updated_at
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
    SELECT
      id, title, company, role, recruiter_name, extra_details, jd_text,
      subject, body, suggested_resume, provider, model, created_at, updated_at
    FROM email_generations
    WHERE id = $1::uuid
    LIMIT 1;
    `,
    [id]
  );

  return rows[0] ? mapEmailRow(rows[0]) : null;
}

export async function createEmailGeneration(input: {
  company?: string | null;
  role?: string | null;
  recruiterName?: string | null;
  extraDetails?: string | null;
  jdText?: string | null;
  subject: string;
  body: string;
  suggestedResume?: SuggestedResumeDTO | null;
  provider?: string | null;
  model?: string | null;
}): Promise<EmailGenerationDTO> {
  await ensureEmailTables();

  const id = crypto.randomUUID();
  const cleanCompany = input.company?.trim() || null;
  const cleanRole = input.role?.trim() || null;
  const cleanRecruiter = input.recruiterName?.trim() || null;
  const cleanExtra = typeof input.extraDetails === "string" ? input.extraDetails.trim() : "";
  const cleanJd = typeof input.jdText === "string" ? input.jdText.trim() : "";
  const title = deriveEmailTitle({
    role: cleanRole,
    company: cleanCompany,
    recruiterName: cleanRecruiter,
    subject: input.subject,
  });

  const { rows } = await pool.query(
    `
    INSERT INTO email_generations (
      id, title, company, role, recruiter_name, extra_details, jd_text,
      subject, body, suggested_resume, provider, model
    )
    VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb, $11, $12)
    RETURNING
      id, title, company, role, recruiter_name, extra_details, jd_text,
      subject, body, suggested_resume, provider, model, created_at, updated_at;
    `,
    [
      id,
      title,
      cleanCompany,
      cleanRole,
      cleanRecruiter,
      cleanExtra,
      cleanJd,
      input.subject,
      input.body,
      input.suggestedResume ? JSON.stringify(input.suggestedResume) : null,
      input.provider ?? null,
      input.model ?? null,
    ]
  );

  return mapEmailRow(rows[0]);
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
