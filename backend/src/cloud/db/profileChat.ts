import crypto from "node:crypto";
import { pool } from "./pool.ts";

export type ProfileChatMessageRole = "user" | "assistant";

export type ProfileChatProposalStatus =
  | "answered"
  | "pending_confirmation"
  | "applied"
  | "cancelled"
  | "failed";

export interface ProfileChatChangeItem {
  file: string;
  location: string;
  action: string;
  before: unknown;
  after: unknown;
  reason: string;
  sensitivity: "normal" | "sensitive" | "destructive";
  auto_synced?: boolean;
}

export interface ProfileChatImpactedRef {
  location: string;
  file?: string | null;
  snippet: string;
  note: string;
  severity: "info" | "warning";
}

export interface ProfileChatVerification {
  ok: boolean;
  readback_verified: boolean;
  readback_checks: number;
  readback_failures: string[];
  validation_ok: boolean;
  validation_errors: string[];
  new_validation_errors: string[];
  warnings: string[];
  rolled_back: boolean;
  summary_regenerated: boolean;
  profile_hash_before?: string | null;
  profile_hash_after?: string | null;
}

export interface ProfileChatMessageMetadata {
  intent?: string;
  status?: ProfileChatProposalStatus;
  changeSummary?: string;
  operations?: Array<Record<string, unknown>>;
  changes?: ProfileChatChangeItem[];
  impactedReferences?: ProfileChatImpactedRef[];
  modifiedFiles?: string[];
  deletedResumePaths?: string[];
  verification?: ProfileChatVerification | null;
  confirmationReasons?: string[];
  warnings?: string[];
  error?: string | null;
  resolvedPendingMessageId?: string | null;
}

export interface ProfileChatSessionDTO {
  id: string;
  title: string;
  messageCount: number;
  pendingCount: number;
  lastMessagePreview: string | null;
  lastMessageRole: ProfileChatMessageRole | null;
  createdAt: string | null;
  updatedAt: string | null;
}

export interface ProfileChatMessageDTO {
  id: string;
  sessionId: string;
  role: ProfileChatMessageRole;
  content: string;
  provider: string | null;
  model: string | null;
  profileHashBefore: string | null;
  profileHashAfter: string | null;
  metadata: ProfileChatMessageMetadata | null;
  createdAt: string | null;
}

export interface ProfileChatSessionDetailDTO extends ProfileChatSessionDTO {
  messages: ProfileChatMessageDTO[];
}

const CREATE_TABLES_SQL = `
CREATE TABLE IF NOT EXISTS profile_chat_sessions (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'New Session',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS profile_chat_messages (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES profile_chat_sessions(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
  content TEXT NOT NULL,
  provider TEXT,
  model TEXT,
  profile_hash_before TEXT,
  profile_hash_after TEXT,
  metadata JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_profile_chat_sessions_updated_at
  ON profile_chat_sessions (updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_profile_chat_messages_session_created
  ON profile_chat_messages (session_id, created_at ASC);
`;

let tablesEnsurePromise: Promise<void> | null = null;

export async function ensureProfileChatTables(): Promise<void> {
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

function mapSessionRow(row: Record<string, any>): ProfileChatSessionDTO {
  return {
    id: String(row.id),
    title: row.title || "New Session",
    messageCount: Number(row.message_count ?? 0),
    pendingCount: Number(row.pending_count ?? 0),
    lastMessagePreview: row.last_message_preview ?? null,
    lastMessageRole: row.last_message_role === "user" || row.last_message_role === "assistant"
      ? row.last_message_role
      : null,
    createdAt: toIso(row.created_at),
    updatedAt: toIso(row.updated_at),
  };
}

function mapMessageRow(row: Record<string, any>): ProfileChatMessageDTO {
  return {
    id: String(row.id),
    sessionId: String(row.session_id),
    role: row.role === "assistant" ? "assistant" : "user",
    content: row.content || "",
    provider: row.provider ?? null,
    model: row.model ?? null,
    profileHashBefore: row.profile_hash_before ?? null,
    profileHashAfter: row.profile_hash_after ?? null,
    metadata: row.metadata && typeof row.metadata === "object"
      ? (row.metadata as ProfileChatMessageMetadata)
      : null,
    createdAt: toIso(row.created_at),
  };
}

export function deriveProfileChatTitle(input: { title?: string | null; firstMessage?: string | null }): string {
  const cleanTitle = input.title?.trim();
  if (cleanTitle) return cleanTitle.slice(0, 120);
  const cleanMsg = input.firstMessage?.trim().replace(/\s+/g, " ");
  if (cleanMsg) {
    return cleanMsg.length > 58 ? `${cleanMsg.slice(0, 55).trimEnd()}...` : cleanMsg;
  }
  return "New Session";
}

const SESSION_SELECT_SQL = `
  SELECT
    s.id,
    s.title,
    s.created_at,
    s.updated_at,
    (SELECT COUNT(*)::integer FROM profile_chat_messages m WHERE m.session_id = s.id) AS message_count,
    (
      SELECT COUNT(*)::integer
      FROM profile_chat_messages m
      WHERE m.session_id = s.id
        AND m.role = 'assistant'
        AND m.metadata->>'status' = 'pending_confirmation'
    ) AS pending_count,
    (
      SELECT LEFT(m2.content, 140)
      FROM profile_chat_messages m2
      WHERE m2.session_id = s.id
      ORDER BY m2.created_at DESC
      LIMIT 1
    ) AS last_message_preview,
    (
      SELECT m2.role
      FROM profile_chat_messages m2
      WHERE m2.session_id = s.id
      ORDER BY m2.created_at DESC
      LIMIT 1
    ) AS last_message_role
  FROM profile_chat_sessions s
`;

export async function listProfileChatSessions(): Promise<ProfileChatSessionDTO[]> {
  await ensureProfileChatTables();
  const { rows } = await pool.query(`
    ${SESSION_SELECT_SQL}
    ORDER BY s.updated_at DESC
    LIMIT 100;
  `);
  return rows.map(mapSessionRow);
}

export async function getProfileChatSessionById(id: string): Promise<ProfileChatSessionDetailDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureProfileChatTables();
  const [sessionRes, messagesRes] = await Promise.all([
    pool.query(`${SESSION_SELECT_SQL} WHERE s.id = $1::uuid LIMIT 1;`, [id]),
    pool.query(
      `
      SELECT id, session_id, role, content, provider, model, profile_hash_before, profile_hash_after, metadata, created_at
      FROM profile_chat_messages
      WHERE session_id = $1::uuid
      ORDER BY created_at ASC, id ASC;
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

export async function createProfileChatSession(input: {
  title?: string | null;
  firstMessage?: string | null;
}): Promise<ProfileChatSessionDTO> {
  await ensureProfileChatTables();
  const id = crypto.randomUUID();
  const title = deriveProfileChatTitle(input);
  const { rows } = await pool.query(
    `
    INSERT INTO profile_chat_sessions (id, title)
    VALUES ($1::uuid, $2)
    RETURNING id, title, created_at, updated_at,
              0::integer AS message_count,
              0::integer AS pending_count,
              NULL::text AS last_message_preview,
              NULL::text AS last_message_role;
    `,
    [id, title]
  );
  return mapSessionRow(rows[0]);
}

export async function updateProfileChatSession(
  id: string,
  input: { title?: string }
): Promise<ProfileChatSessionDTO | null> {
  if (!id || !isUuid(id)) return null;
  await ensureProfileChatTables();
  const cleanTitle = input.title?.trim();
  if (!cleanTitle) {
    const existing = await getProfileChatSessionById(id);
    if (!existing) return null;
    const { messages: _m, ...summary } = existing;
    return summary;
  }
  const { rows } = await pool.query(
    `
    UPDATE profile_chat_sessions
    SET title = $2, updated_at = NOW()
    WHERE id = $1::uuid
    RETURNING id;
    `,
    [id, cleanTitle.slice(0, 120)]
  );
  if (rows.length === 0) return null;
  const refreshed = await pool.query(`${SESSION_SELECT_SQL} WHERE s.id = $1::uuid LIMIT 1;`, [id]);
  return refreshed.rows[0] ? mapSessionRow(refreshed.rows[0]) : null;
}

export async function addProfileChatMessage(input: {
  sessionId: string;
  role: ProfileChatMessageRole;
  content: string;
  provider?: string | null;
  model?: string | null;
  profileHashBefore?: string | null;
  profileHashAfter?: string | null;
  metadata?: ProfileChatMessageMetadata | null;
  autoTitleIfDefault?: boolean;
}): Promise<{ session: ProfileChatSessionDTO; message: ProfileChatMessageDTO } | null> {
  if (!input.sessionId || !isUuid(input.sessionId)) return null;
  await ensureProfileChatTables();

  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    const sessRes = await client.query(
      `SELECT id, title FROM profile_chat_sessions WHERE id = $1::uuid FOR UPDATE;`,
      [input.sessionId]
    );
    if (sessRes.rows.length === 0) {
      await client.query("ROLLBACK");
      return null;
    }
    const existingTitle = String(sessRes.rows[0].title || "New Session");
    const msgId = crypto.randomUUID();
    const msgRes = await client.query(
      `
      INSERT INTO profile_chat_messages (
        id, session_id, role, content, provider, model, profile_hash_before, profile_hash_after, metadata
      )
      VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9::jsonb)
      RETURNING id, session_id, role, content, provider, model, profile_hash_before, profile_hash_after, metadata, created_at;
      `,
      [
        msgId,
        input.sessionId,
        input.role,
        input.content,
        input.provider ?? null,
        input.model ?? null,
        input.profileHashBefore ?? null,
        input.profileHashAfter ?? null,
        input.metadata ? JSON.stringify(input.metadata) : null,
      ]
    );

    const shouldRetitle =
      input.autoTitleIfDefault !== false &&
      input.role === "user" &&
      existingTitle.trim().toLowerCase() === "new session";
    const nextTitle = shouldRetitle
      ? deriveProfileChatTitle({ firstMessage: input.content })
      : existingTitle;

    await client.query(
      `UPDATE profile_chat_sessions SET title = $2, updated_at = NOW() WHERE id = $1::uuid;`,
      [input.sessionId, nextTitle]
    );
    const updatedRes = await client.query(`${SESSION_SELECT_SQL} WHERE s.id = $1::uuid LIMIT 1;`, [input.sessionId]);
    await client.query("COMMIT");

    return {
      session: mapSessionRow(updatedRes.rows[0]),
      message: mapMessageRow(msgRes.rows[0]),
    };
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}

export async function updateProfileChatMessageMetadata(input: {
  sessionId: string;
  messageId: string;
  metadataPatch: Partial<ProfileChatMessageMetadata>;
  profileHashAfter?: string | null;
}): Promise<ProfileChatMessageDTO | null> {
  if (!input.sessionId || !isUuid(input.sessionId) || !input.messageId || !isUuid(input.messageId)) {
    return null;
  }
  await ensureProfileChatTables();

  const { rows } = await pool.query(
    `
    UPDATE profile_chat_messages
    SET
      metadata = COALESCE(metadata, '{}'::jsonb) || $3::jsonb,
      profile_hash_after = COALESCE($4, profile_hash_after)
    WHERE id = $1::uuid AND session_id = $2::uuid
    RETURNING id, session_id, role, content, provider, model, profile_hash_before, profile_hash_after, metadata, created_at;
    `,
    [
      input.messageId,
      input.sessionId,
      JSON.stringify(input.metadataPatch),
      input.profileHashAfter ?? null,
    ]
  );
  if (rows.length === 0) return null;
  await pool.query(`UPDATE profile_chat_sessions SET updated_at = NOW() WHERE id = $1::uuid;`, [input.sessionId]);
  return mapMessageRow(rows[0]);
}

export async function getProfileChatMessageById(
  sessionId: string,
  messageId: string
): Promise<ProfileChatMessageDTO | null> {
  if (!sessionId || !isUuid(sessionId) || !messageId || !isUuid(messageId)) return null;
  await ensureProfileChatTables();
  const { rows } = await pool.query(
    `
    SELECT id, session_id, role, content, provider, model, profile_hash_before, profile_hash_after, metadata, created_at
    FROM profile_chat_messages
    WHERE id = $1::uuid AND session_id = $2::uuid
    LIMIT 1;
    `,
    [messageId, sessionId]
  );
  return rows[0] ? mapMessageRow(rows[0]) : null;
}

export async function deleteProfileChatMessage(sessionId: string, messageId: string): Promise<boolean> {
  if (!sessionId || !isUuid(sessionId) || !messageId || !isUuid(messageId)) return false;
  await ensureProfileChatTables();
  const { rowCount } = await pool.query(
    `DELETE FROM profile_chat_messages WHERE id = $1::uuid AND session_id = $2::uuid;`,
    [messageId, sessionId]
  );
  if ((rowCount ?? 0) > 0) {
    await pool.query(`UPDATE profile_chat_sessions SET updated_at = NOW() WHERE id = $1::uuid;`, [sessionId]);
    return true;
  }
  return false;
}

export async function clearProfileChatMessages(sessionId: string): Promise<ProfileChatSessionDTO | null> {
  if (!sessionId || !isUuid(sessionId)) return null;
  await ensureProfileChatTables();
  const { rowCount } = await pool.query(
    `DELETE FROM profile_chat_messages WHERE session_id = $1::uuid;`,
    [sessionId]
  );
  void rowCount;
  const check = await pool.query(
    `UPDATE profile_chat_sessions SET updated_at = NOW() WHERE id = $1::uuid RETURNING id;`,
    [sessionId]
  );
  if (check.rows.length === 0) return null;
  const refreshed = await pool.query(`${SESSION_SELECT_SQL} WHERE s.id = $1::uuid LIMIT 1;`, [sessionId]);
  return refreshed.rows[0] ? mapSessionRow(refreshed.rows[0]) : null;
}

export async function deleteProfileChatSession(id: string): Promise<boolean> {
  if (!id || !isUuid(id)) return false;
  await ensureProfileChatTables();
  const { rowCount } = await pool.query(`DELETE FROM profile_chat_sessions WHERE id = $1::uuid;`, [id]);
  return (rowCount ?? 0) > 0;
}

export async function deleteAllProfileChatSessions(): Promise<number> {
  await ensureProfileChatTables();
  const { rowCount } = await pool.query(`DELETE FROM profile_chat_sessions;`);
  return rowCount ?? 0;
}
