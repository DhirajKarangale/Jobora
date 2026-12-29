-- Migration 008: Store structured/processed JD metadata on Q&A sessions
-- Strictly additive & idempotent. Safe to run multiple times.

BEGIN;

ALTER TABLE qa_sessions
  ADD COLUMN IF NOT EXISTS processed_jd JSONB;

COMMIT;
