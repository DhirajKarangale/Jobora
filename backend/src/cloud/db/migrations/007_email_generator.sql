-- Migration 007: Email Generator Module
-- Stores generated professional outreach/application emails with optional JD, company details, and suggested resume.
-- Strictly additive & idempotent. Safe to run multiple times.

BEGIN;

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

COMMIT;
