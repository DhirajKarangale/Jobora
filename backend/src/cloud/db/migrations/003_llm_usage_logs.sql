-- Migration: Persistent LLM usage & cost telemetry
-- Records every LLM call (success or failure) with token counts, cached tokens, latency, stage, and error category.

BEGIN;

CREATE TABLE IF NOT EXISTS llm_usage_logs (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  job_id TEXT,
  workflow_id TEXT,
  stage TEXT,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  key_index INTEGER,
  success BOOLEAN NOT NULL,
  input_tokens INTEGER,
  output_tokens INTEGER,
  cached_tokens INTEGER,
  total_tokens INTEGER,
  latency_ms DOUBLE PRECISION,
  finish_reason TEXT,
  error_category TEXT
);

CREATE INDEX IF NOT EXISTS idx_llm_usage_created_at ON llm_usage_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_llm_usage_job_id ON llm_usage_logs (job_id) WHERE job_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_llm_usage_workflow_id ON llm_usage_logs (workflow_id) WHERE workflow_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_llm_usage_provider_model ON llm_usage_logs (provider, model);

COMMIT;
