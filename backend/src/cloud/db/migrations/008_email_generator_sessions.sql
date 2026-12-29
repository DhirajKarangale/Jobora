-- Migration 008: Email Generator Sessions
-- Adds session lifecycle status, error message, and idempotency key to email_generations.
-- Strictly additive & idempotent. Safe to run multiple times.

BEGIN;

ALTER TABLE email_generations
  ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'completed',
  ADD COLUMN IF NOT EXISTS error_message TEXT,
  ADD COLUMN IF NOT EXISTS client_request_id UUID;

ALTER TABLE email_generations
  ALTER COLUMN subject SET DEFAULT '',
  ALTER COLUMN body SET DEFAULT '';

CREATE UNIQUE INDEX IF NOT EXISTS idx_email_generations_client_request_id
  ON email_generations (client_request_id)
  WHERE client_request_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_email_generations_updated_at
  ON email_generations (updated_at DESC, created_at DESC);

COMMIT;
