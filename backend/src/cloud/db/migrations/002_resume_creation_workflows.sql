-- Migration: External Resume Creation Workflows
-- Stores concurrent external JD resume creation workflows, real-time agent activity,
-- user approval decisions, optimization attempt history, scores, and timing metrics.

BEGIN;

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
  job_status TEXT,
  job_url TEXT,
  external_job_id TEXT,
  job_record_id UUID,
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
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_status TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_url TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS external_job_id TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS job_record_id UUID;

COMMIT;
