"""Centralized Pydantic v2 runtime settings for Jobora AI service."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_AI_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_ENV_PATH = os.path.join(_AI_ROOT, ".env")
load_dotenv(_ENV_PATH, override=False)


def _wf_default(flag: str, fallback: bool) -> bool:
    try:
        from profile_store import load_profile_bundle
        return bool(getattr(load_profile_bundle().workflow_policies.resume_creation, flag))
    except Exception:
        return fallback


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # PostgreSQL
    db_host: str = Field(default="", alias="DB_HOST")
    db_name: str = Field(default="", alias="DB_NAME")
    db_user: str = Field(default="", alias="DB_USER")
    db_password: str = Field(default="", alias="DB_PASSWORD")
    db_port: int = Field(default=5432, alias="DB_PORT")
    db_sslmode: Optional[str] = Field(default=None, alias="DB_SSLMODE")
    db_pool_min: int = Field(default=1, alias="DB_POOL_MIN")
    db_pool_max: int = Field(default=8, alias="DB_POOL_MAX")

    # Redis
    redis_url: str = Field(default="", alias="REDIS_URL")
    redis_consumer_process: str = Field(default="jobora_process", alias="REDIS_CONSUMER_PROCESS")
    redis_check_rate_ms: int = Field(default=2000, alias="REDIS_CHECK_RATE")
    redis_claim_min_idle_ms: int = Field(default=180_000, alias="REDIS_CLAIM_MIN_IDLE_MS")
    redis_ssl_cert_reqs: str = Field(default="required", alias="REDIS_SSL_CERT_REQS")

    # Worker / service
    workers: int = Field(default=1, alias="WORKERS")
    external_resume_service_port: int = Field(default=2405, alias="EXTERNAL_RESUME_SERVICE_PORT")
    external_resume_max_workers: int = Field(default=4, alias="EXTERNAL_RESUME_MAX_WORKERS")
    external_resume_auth_token: str = Field(default="", alias="EXTERNAL_RESUME_AUTH_TOKEN")
    node_callback_url: str = Field(default="", alias="NODE_CALLBACK_URL")

    # Feature flags (env overrides win; defaults come from profile/rules/workflow_policies.json)
    enable_resume_creation: bool = Field(default_factory=lambda: _wf_default("enable_resume_creation", True), alias="ENABLE_RESUME_CREATION")
    require_direct_apply_link: bool = Field(default_factory=lambda: _wf_default("require_direct_apply_link", False), alias="REQUIRE_DIRECT_APPLY_LINK")
    reuse_existing_resumes: bool = Field(default_factory=lambda: _wf_default("reuse_existing_resumes", False), alias="REUSE_EXISTING_RESUMES")
    process_ineligible_resumes: bool = Field(default_factory=lambda: _wf_default("process_ineligible_resumes", False), alias="PROCESS_INELIGIBLE_RESUMES")
    enable_llm_usage_db_log: bool = Field(default=True, alias="ENABLE_LLM_USAGE_DB_LOG")
    enable_embeddings: bool = Field(default=True, alias="ENABLE_EMBEDDINGS")
    embedding_model_name: str = Field(default="Qwen/Qwen3-Embedding-0.6B", alias="EMBEDDING_MODEL_NAME")
    llm_timeout_seconds: float = Field(default=60.0, alias="LLM_TIMEOUT_SECONDS")
    llm_provider_priority: str = Field(default="", alias="LLM_PROVIDER_PRIORITY")
    generated_resumes_dir: str = Field(default="", alias="GENERATED_RESUMES_DIR")
    llm_exhausted_backoff_base_s: int = Field(default=30, alias="LLM_EXHAUSTED_BACKOFF_BASE_S")
    llm_exhausted_backoff_max_s: int = Field(default=300, alias="LLM_EXHAUSTED_BACKOFF_MAX_S")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
