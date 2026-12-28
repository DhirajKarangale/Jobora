-- Migration: Preserve raw JD separately, add JSONB structured_data, and pgvector HNSW resume index
-- Single clean path: Qwen/Qwen3-Embedding-0.6B (1024-dim cosine) stored in Postgres pgvector.

BEGIN;

ALTER TABLE jobs ADD COLUMN IF NOT EXISTS raw_description TEXT;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS structured_data JSONB;

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS resume_embeddings (
  resume_path TEXT PRIMARY KEY,
  filename TEXT NOT NULL,
  profile_name TEXT,
  headline TEXT,
  plain_text TEXT NOT NULL,
  page_count INTEGER NOT NULL DEFAULT 1,
  content_hash TEXT NOT NULL,
  embedding_model TEXT NOT NULL,
  embedding vector(1024) NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_resume_embeddings_profile ON resume_embeddings (profile_name);
CREATE INDEX IF NOT EXISTS idx_resume_embeddings_hash ON resume_embeddings (content_hash);
CREATE INDEX IF NOT EXISTS idx_resume_embeddings_hnsw
  ON resume_embeddings USING hnsw (embedding vector_cosine_ops);

COMMIT;
