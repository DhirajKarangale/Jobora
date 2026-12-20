-- Migration: Unified job status system
-- Replaces fragmented status indicators (is_expired, applied_date IS NOT NULL, fit_resume = 'NONE'/NULL)
-- with a single enum-backed `status` column on `jobs`.

BEGIN;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'job_status') THEN
    CREATE TYPE job_status AS ENUM (
      'review_pending',
      'open_to_apply',
      'applied',
      'expired',
      'not_eligible'
    );
  END IF;
END
$$;

ALTER TABLE jobs
  ADD COLUMN IF NOT EXISTS status job_status DEFAULT 'review_pending';

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'jobs'
      AND column_name = 'is_expired'
  ) THEN
    UPDATE jobs
    SET
      status = CASE
        WHEN applied_date IS NOT NULL THEN 'applied'::job_status
        WHEN is_expired = true THEN 'expired'::job_status
        WHEN fit_resume = 'NONE' THEN 'not_eligible'::job_status
        WHEN fit_resume IS NOT NULL AND TRIM(fit_resume) != '' AND fit_resume != 'NONE' THEN 'open_to_apply'::job_status
        ELSE 'review_pending'::job_status
      END,
      fit_resume = CASE
        WHEN fit_resume = 'NONE' THEN NULL
        ELSE fit_resume
      END;
  END IF;
END
$$;

ALTER TABLE jobs
  ALTER COLUMN status SET DEFAULT 'review_pending',
  ALTER COLUMN status SET NOT NULL;

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs (status);

ALTER TABLE jobs
  DROP COLUMN IF EXISTS is_expired;

COMMIT;
