-- Migration 009: Profile Management Chat Module
-- Stores persistent chat sessions and messages (including structured change plans,
-- before/after diffs, confirmation state, and verification reports) for the
-- chat-based Profile Management system.
-- Strictly additive & idempotent. Safe to run multiple times.

BEGIN;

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

COMMIT;
