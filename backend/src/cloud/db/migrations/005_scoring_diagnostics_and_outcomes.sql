-- Migration 005: Structured scoring diagnostics & real hiring outcome tracking
-- Strictly additive & idempotent. Safe to run multiple times.

-- 1. Structured scoring diagnostics & version tags on `jobs`
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS dimension_scores JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS score_explanation JSONB;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS jd_match_version TEXT;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS probability_model_version TEXT;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS probability_calibration_status TEXT;

-- 2. Structured scoring diagnostics & version tags on `resume_creation_workflows`
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS dimension_scores JSONB;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS score_explanation JSONB;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS jd_match_version TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS probability_model_version TEXT;
ALTER TABLE resume_creation_workflows ADD COLUMN IF NOT EXISTS probability_calibration_status TEXT;

-- 3. Real hiring outcomes table for future Selection Probability calibration
CREATE TABLE IF NOT EXISTS application_outcomes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id UUID REFERENCES jobs(id) ON DELETE CASCADE,
  workflow_id UUID REFERENCES resume_creation_workflows(id) ON DELETE SET NULL,
  resume_path TEXT,
  outcome_status TEXT NOT NULL CHECK (
    outcome_status IN (
      'applied',
      'viewed',
      'oa_received',
      'shortlisted',
      'interview',
      'offer',
      'rejected',
      'ghosted'
    )
  ),
  is_shortlisted BOOLEAN,
  outcome_at TIMESTAMPTZ,
  days_to_response INTEGER,
  source TEXT NOT NULL DEFAULT 'manual',
  notes TEXT,
  -- Frozen score snapshot at application time (prevents future scoring leakage)
  snapshot_jd_match_score NUMERIC(5,2),
  snapshot_content_fit_score NUMERIC(5,2),
  snapshot_selection_probability NUMERIC(5,2),
  snapshot_dimension_scores JSONB,
  snapshot_score_explanation JSONB,
  snapshot_scoring_version TEXT,
  snapshot_probability_model_version TEXT,
  template_style TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_application_outcomes_job_id
  ON application_outcomes (job_id);
CREATE INDEX IF NOT EXISTS idx_application_outcomes_status
  ON application_outcomes (outcome_status);
CREATE INDEX IF NOT EXISTS idx_application_outcomes_created_at
  ON application_outcomes (created_at DESC);
