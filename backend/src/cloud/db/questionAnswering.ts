import crypto from "node:crypto";
import { pool } from "./pool.ts";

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

export interface QASessionDTO {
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

export interface QAMessageDTO {
  id: string;
  sessionId: string;
  question: string;
  answer: string;
  provider: string | null;
  model: string | null;
  profileHash: string | null;
  groundingReport: Record<string, unknown> | null;
  createdAt: string | null;
}

export interface QASessionDetailDTO extends QASessionDTO {
  messages: QAMessageDTO[];
}

const CREATE_TABLES_SQL = `
CREATE TABLE IF NOT EXISTS qa_sessions (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'New Session',
  company TEXT,
  role TEXT,
  jd_text TEXT NOT NULL DEFAULT '',
  processed_jd JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE qa_sessions ADD COLUMN IF NOT EXISTS processed_jd JSONB;

CREATE TABLE IF NOT EXISTS qa_messages (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES qa_sessions(id) ON DELETE CASCADE,
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  provider TEXT,
  model TEXT,
  profile_hash TEXT,
  grounding_report JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE qa_messages ADD COLUMN IF NOT EXISTS profile_hash TEXT;
ALTER TABLE qa_messages ADD COLUMN IF NOT EXISTS grounding_report JSONB;

CREATE INDEX IF NOT EXISTS idx_qa_sessions_updated_at ON qa_sessions (updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_qa_messages_session_created ON qa_messages (session_id, created_at ASC);
`;

let tablesEnsurePromise: Promise<void> | null = null;

export async function ensureQATables(): Promise<void> {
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

function normalizeProcessedJd(raw: unknown): QAProcessedJD | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const toStrArray = (v: unknown) =>
    Array.isArray(v) ? v.map((item) => String(item ?? "").trim()).filter(Boolean) : [];
  return {
    company: typeof obj.company === "string" && obj.company.trim() ? obj.company.trim() : null,
    role: typeof obj.role === "string" && obj.role.trim() ? obj.role.trim() : null,
    domain: typeof obj.domain === "string" ? obj.domain.trim() : "",
    experience: typeof obj.experience === "string" ? obj.experience.trim() : "",
    requiredSkills: toStrArray(obj.requiredSkills),
    preferredSkills: toStrArray(obj.preferredSkills),
    responsibilities: toStrArray(obj.responsibilities),
    summary: typeof obj.summary === "string" ? obj.summary.trim() : "",
    keywords: toStrArray(obj.keywords),
  };
}

function mapSessionRow(row: Record<string, any>): QASessionDTO {
  const jdText = typeof row.jd_text === "string" ? row.jd_text : "";
  return {
    id: String(row.id),
    title: row.title || "New Session",
    company: row.company ?? null,
    role: row.role ?? null,
    jdText,
    processedJd: normalizeProcessedJd(row.processed_jd),
    hasJd: jdText.trim().length > 0,
    messageCount: Number(row.message_count ?? 0),
    lastQuestion: row.last_question ?? null,
    createdAt: toIso(row.created_at),
    updatedAt: toIso(row.updated_at),
  };
}

function mapMessageRow(row: Record<string, any>): QAMessageDTO {
  return {
    id: String(row.id),
    sessionId: String(row.session_id),
    question: row.question || "",
    answer: row.answer || "",
    provider: row.provider ?? null,
    model: row.model ?? null,
    profileHash: row.profile_hash ?? null,
    groundingReport: row.grounding_report && typeof row.grounding_report === "object" ? row.grounding_report : null,
    createdAt: toIso(row.created_at),
  };
}

export function deriveSessionTitle(input: {
  title?: string | null;
  role?: string | null;
  company?: string | null;
  question?: string | null;
}): string {
  const cleanTitle = input.title?.trim();
  if (cleanTitle) return cleanTitle.slice(0, 120);

  const cleanRole = input.role?.trim();
  const cleanCompany = input.company?.trim();
  if (cleanRole && cleanCompany) return `${cleanRole} — ${cleanCompany}`.slice(0, 120);
  if (cleanRole) return cleanRole.slice(0, 120);
  if (cleanCompany) return cleanCompany.slice(0, 120);

  const cleanQuestion = input.question?.trim().replace(/\s+/g, " ");
  if (cleanQuestion) {
    return cleanQuestion.length > 60
      ? `${cleanQuestion.slice(0, 57).trimEnd()}...`
      : cleanQuestion;
  }

  return "New Session";
}

export async function listQASessions(): Promise<QASessionDTO[]> {
  await ensureQATables();
  const { rows } = await pool.query(`
    SELECT
      s.id,
      s.title,
      s.company,
      s.role,
      s.jd_text,
      s.processed_jd,
      s.created_at,
      s.updated_at,
      COUNT(m.id)::integer AS message_count,
      (
        SELECT m2.question
        FROM qa_messages m2
        WHERE m2.session_id = s.id
        ORDER BY m2.created_at DESC
        LIMIT 1
      ) AS last_question
    FROM qa_sessions s
    LEFT JOIN qa_messages m ON m.session_id = s.id
    GROUP BY s.id
    ORDER BY s.updated_at DESC
    LIMIT 100;
  `);

  return rows.map(mapSessionRow);
}

export async function getQASessionById(id: string): Promise<QASessionDetailDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureQATables();

  const [sessionRes, messagesRes] = await Promise.all([
    pool.query(
      `
      SELECT
        s.id,
        s.title,
        s.company,
        s.role,
        s.jd_text,
        s.processed_jd,
        s.created_at,
        s.updated_at,
        (
          SELECT COUNT(*)::integer
          FROM qa_messages m
          WHERE m.session_id = s.id
        ) AS message_count,
        (
          SELECT m2.question
          FROM qa_messages m2
          WHERE m2.session_id = s.id
          ORDER BY m2.created_at DESC
          LIMIT 1
        ) AS last_question
      FROM qa_sessions s
      WHERE s.id = $1::uuid
      LIMIT 1;
      `,
      [id]
    ),
    pool.query(
      `
      SELECT id, session_id, question, answer, provider, model, profile_hash, grounding_report, created_at
      FROM qa_messages
      WHERE session_id = $1::uuid
      ORDER BY created_at ASC;
      `,
      [id]
    ),
  ]);

  if (sessionRes.rows.length === 0) return null;

  return {
    ...mapSessionRow(sessionRes.rows[0]),
    messages: messagesRes.rows.map(mapMessageRow),
  };
}

export async function createQASession(input: {
  title?: string | null;
  company?: string | null;
  role?: string | null;
  question?: string | null;
  jdText?: string | null;
  processedJd?: QAProcessedJD | null;
}): Promise<QASessionDTO> {
  await ensureQATables();

  const id = crypto.randomUUID();
  const cleanCompany = input.company?.trim() || null;
  const cleanRole = input.role?.trim() || null;
  const cleanJd = typeof input.jdText === "string" ? input.jdText.trim() : "";
  const processedJd = cleanJd ? input.processedJd ?? null : null;
  const title = deriveSessionTitle({
    title: input.title,
    role: cleanRole,
    company: cleanCompany,
    question: input.question,
  });

  const { rows } = await pool.query(
    `
    INSERT INTO qa_sessions (id, title, company, role, jd_text, processed_jd)
    VALUES ($1::uuid, $2, $3, $4, $5, $6::jsonb)
    RETURNING id, title, company, role, jd_text, processed_jd, created_at, updated_at,
              0::integer AS message_count, NULL::text AS last_question;
    `,
    [id, title, cleanCompany, cleanRole, cleanJd, processedJd ? JSON.stringify(processedJd) : null]
  );

  return mapSessionRow(rows[0]);
}

export async function updateQASession(
  id: string,
  input: {
    title?: string;
    company?: string | null;
    role?: string | null;
    jdText?: string;
    processedJd?: QAProcessedJD | null;
  }
): Promise<QASessionDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureQATables();

  const sets: string[] = [];
  const params: unknown[] = [];

  if (input.title !== undefined) {
    const clean = input.title.trim();
    if (clean) {
      params.push(clean.slice(0, 120));
      sets.push(`title = $${params.length}`);
    }
  }
  if (input.company !== undefined) {
    const clean = typeof input.company === "string" ? input.company.trim() || null : null;
    params.push(clean);
    sets.push(`company = $${params.length}`);
  }
  if (input.role !== undefined) {
    const clean = typeof input.role === "string" ? input.role.trim() || null : null;
    params.push(clean);
    sets.push(`role = $${params.length}`);
  }
  if (input.jdText !== undefined) {
    const cleanJd = input.jdText.trim();
    params.push(cleanJd);
    sets.push(`jd_text = $${params.length}`);
    // Clear stale processed metadata when JD text is cleared and no fresh processedJd was supplied.
    if (!cleanJd && input.processedJd === undefined) {
      sets.push("processed_jd = NULL");
    }
  }
  if (input.processedJd !== undefined) {
    params.push(input.processedJd ? JSON.stringify(input.processedJd) : null);
    sets.push(`processed_jd = $${params.length}::jsonb`);
  }

  if (sets.length === 0) {
    const existing = await getQASessionById(id);
    if (!existing) return null;
    const { messages: _unused, ...session } = existing;
    return session;
  }

  sets.push("updated_at = NOW()");
  params.push(id);

  const { rows } = await pool.query(
    `
    UPDATE qa_sessions s
    SET ${sets.join(", ")}
    WHERE s.id = $${params.length}::uuid
    RETURNING
      s.id,
      s.title,
      s.company,
      s.role,
      s.jd_text,
      s.processed_jd,
      s.created_at,
      s.updated_at,
      (
        SELECT COUNT(*)::integer
        FROM qa_messages m
        WHERE m.session_id = s.id
      ) AS message_count,
      (
        SELECT m2.question
        FROM qa_messages m2
        WHERE m2.session_id = s.id
        ORDER BY m2.created_at DESC
        LIMIT 1
      ) AS last_question;
    `,
    params
  );

  return rows[0] ? mapSessionRow(rows[0]) : null;
}

export async function addQAMessage(input: {
  sessionId: string;
  question: string;
  answer: string;
  provider?: string | null;
  model?: string | null;
  profileHash?: string | null;
  groundingReport?: Record<string, unknown> | null;
  autoTitleIfDefault?: boolean;
}): Promise<{ session: QASessionDTO; message: QAMessageDTO } | null> {
  if (!input.sessionId || !isUuid(input.sessionId)) return null;
  await ensureQATables();

  const client = await pool.connect();
  try {
    await client.query("BEGIN");

    const sessionRes = await client.query(
      `SELECT id, title, company, role, jd_text FROM qa_sessions WHERE id = $1::uuid FOR UPDATE;`,
      [input.sessionId]
    );
    if (sessionRes.rows.length === 0) {
      await client.query("ROLLBACK");
      return null;
    }

    const existing = sessionRes.rows[0];
    const messageId = crypto.randomUUID();
    const msgRes = await client.query(
      `
      INSERT INTO qa_messages (id, session_id, question, answer, provider, model, profile_hash, grounding_report)
      VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8::jsonb)
      RETURNING id, session_id, question, answer, provider, model, profile_hash, grounding_report, created_at;
      `,
      [
        messageId,
        input.sessionId,
        input.question,
        input.answer,
        input.provider ?? null,
        input.model ?? null,
        input.profileHash ?? null,
        input.groundingReport ? JSON.stringify(input.groundingReport) : null,
      ]
    );

    const shouldRetitle =
      input.autoTitleIfDefault !== false &&
      String(existing.title || "").trim().toLowerCase() === "new session";
    const nextTitle = shouldRetitle
      ? deriveSessionTitle({
          role: existing.role,
          company: existing.company,
          question: input.question,
        })
      : String(existing.title || "New Session");

    const updatedSessionRes = await client.query(
      `
      UPDATE qa_sessions s
      SET title = $2,
          updated_at = NOW()
      WHERE s.id = $1::uuid
      RETURNING
        s.id,
        s.title,
        s.company,
        s.role,
        s.jd_text,
        s.processed_jd,
        s.created_at,
        s.updated_at,
        (
          SELECT COUNT(*)::integer
          FROM qa_messages m
          WHERE m.session_id = s.id
        ) AS message_count,
        (
          SELECT m2.question
          FROM qa_messages m2
          WHERE m2.session_id = s.id
          ORDER BY m2.created_at DESC
          LIMIT 1
        ) AS last_question;
      `,
      [input.sessionId, nextTitle]
    );

    await client.query("COMMIT");

    return {
      session: mapSessionRow(updatedSessionRes.rows[0]),
      message: mapMessageRow(msgRes.rows[0]),
    };
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}

export async function deleteQAMessage(
  sessionId: string,
  messageId: string
): Promise<boolean> {
  if (!sessionId || !isUuid(sessionId) || !messageId || !isUuid(messageId)) {
    return false;
  }
  await ensureQATables();

  const { rowCount } = await pool.query(
    `DELETE FROM qa_messages WHERE id = $1::uuid AND session_id = $2::uuid;`,
    [messageId, sessionId]
  );
  if ((rowCount ?? 0) > 0) {
    await pool.query(`UPDATE qa_sessions SET updated_at = NOW() WHERE id = $1::uuid;`, [
      sessionId,
    ]);
    return true;
  }
  return false;
}

export async function clearQAMessages(sessionId: string): Promise<QASessionDTO | null> {
  if (!sessionId || !isUuid(sessionId)) return null;
  await ensureQATables();

  const client = await pool.connect();
  try {
    await client.query("BEGIN");

    const existsRes = await client.query(
      `SELECT id FROM qa_sessions WHERE id = $1::uuid FOR UPDATE;`,
      [sessionId]
    );
    if (existsRes.rows.length === 0) {
      await client.query("ROLLBACK");
      return null;
    }

    await client.query(`DELETE FROM qa_messages WHERE session_id = $1::uuid;`, [sessionId]);

    const updatedRes = await client.query(
      `
      UPDATE qa_sessions s
      SET updated_at = NOW()
      WHERE s.id = $1::uuid
      RETURNING
        s.id,
        s.title,
        s.company,
        s.role,
        s.jd_text,
        s.processed_jd,
        s.created_at,
        s.updated_at,
        0::integer AS message_count,
        NULL::text AS last_question;
      `,
      [sessionId]
    );

    await client.query("COMMIT");
    return updatedRes.rows[0] ? mapSessionRow(updatedRes.rows[0]) : null;
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}

export async function deleteQASession(id: string): Promise<boolean> {
  if (!id || !isUuid(id)) return false;
  await ensureQATables();

  const { rowCount } = await pool.query(
    `DELETE FROM qa_sessions WHERE id = $1::uuid;`,
    [id]
  );
  return (rowCount ?? 0) > 0;
}

export async function deleteAllQASessions(): Promise<number> {
  await ensureQATables();

  const { rowCount } = await pool.query(`DELETE FROM qa_sessions;`);
  return rowCount ?? 0;
}
