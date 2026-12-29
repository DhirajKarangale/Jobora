-- Migration 006: Question Answering Module
-- Stores isolated Q&A sessions (with optional Job Description) and per-session message history.
-- Strictly additive & idempotent. Safe to run multiple times.

BEGIN;

CREATE TABLE IF NOT EXISTS qa_sessions (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'New Session',
  company TEXT,
  role TEXT,
  jd_text TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS qa_messages (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES qa_sessions(id) ON DELETE CASCADE,
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  provider TEXT,
  model TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_qa_sessions_updated_at ON qa_sessions (updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_qa_messages_session_created ON qa_messages (session_id, created_at ASC);

COMMIT;
