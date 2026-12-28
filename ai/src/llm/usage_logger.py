"""Lightweight structured LLM usage telemetry (structured logs + optional Postgres sink)."""

from __future__ import annotations

from contextlib import contextmanager
import contextvars
import logging
import os
import threading
from typing import Any, Dict, Iterator, Optional

import psycopg2

from utils.db import init_db, safe_close, safe_rollback

logger = logging.getLogger(__name__)

_DB_STATE_LOCK = threading.Lock()
_db_table_missing = False
_USAGE_CTX: contextvars.ContextVar[Dict[str, Optional[str]]] = contextvars.ContextVar(
    "jobora_llm_usage_ctx",
    default={},
)


@contextmanager
def llm_usage_scope(
    *,
    job_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    stage: Optional[str] = None,
) -> Iterator[None]:
    """Attach contextual (job_id, workflow_id, stage) metadata to all LLM calls in this scope."""
    prev = _USAGE_CTX.get()
    merged = dict(prev)
    if job_id is not None:
        merged["job_id"] = str(job_id).strip() or None
    if workflow_id is not None:
        merged["workflow_id"] = str(workflow_id).strip() or None
    if stage is not None:
        merged["stage"] = str(stage).strip() or None
    token = _USAGE_CTX.set(merged)
    try:
        yield
    finally:
        _USAGE_CTX.reset(token)


def _is_db_logging_enabled() -> bool:
    raw = os.getenv("ENABLE_LLM_USAGE_DB_LOG", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _extract_meta_str(metadata: Optional[Dict[str, Any]], key: str) -> Optional[str]:
    if not metadata:
        return None
    val = metadata.get(key)
    if val is None:
        return None
    s = str(val).strip()
    return s or None


def record_llm_usage(
    *,
    provider: str,
    model: str,
    key_index: Optional[int],
    success: bool,
    latency_ms: float = 0.0,
    usage: Optional[Dict[str, int]] = None,
    finish_reason: Optional[str] = None,
    error_category: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    """Emit structured token/latency telemetry and best-effort persist to `llm_usage_logs`."""
    global _db_table_missing

    u = usage or {}
    tokens_in = u.get("input_tokens")
    tokens_out = u.get("output_tokens")
    tokens_cached = u.get("cached_tokens")
    tokens_total = u.get("total_tokens")
    if tokens_total is None and (tokens_in is not None or tokens_out is not None):
        tokens_total = int(tokens_in or 0) + int(tokens_out or 0)

    ctx = _USAGE_CTX.get()
    stage = _extract_meta_str(metadata, "stage") or ctx.get("stage")
    job_id = _extract_meta_str(metadata, "job_id") or ctx.get("job_id")
    workflow_id = _extract_meta_str(metadata, "workflow_id") or ctx.get("workflow_id")

    logger.info(
        "[LLMUsage] stage=%s provider=%s model=%s key=%s ok=%s in=%s cached=%s out=%s total=%s latency=%.0fms err=%s",
        stage or "-",
        provider,
        model,
        key_index if key_index is not None else "-",
        success,
        tokens_in if tokens_in is not None else "-",
        tokens_cached if tokens_cached is not None else "-",
        tokens_out if tokens_out is not None else "-",
        tokens_total if tokens_total is not None else "-",
        latency_ms,
        error_category or "-",
    )

    if not _is_db_logging_enabled():
        return
    with _DB_STATE_LOCK:
        if _db_table_missing:
            return

    conn = None
    try:
        conn = init_db()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO llm_usage_logs (
                    job_id, workflow_id, stage, provider, model, key_index,
                    success, input_tokens, output_tokens, cached_tokens, total_tokens,
                    latency_ms, finish_reason, error_category
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    job_id,
                    workflow_id,
                    stage,
                    provider,
                    model,
                    key_index,
                    success,
                    tokens_in,
                    tokens_out,
                    tokens_cached,
                    tokens_total,
                    round(float(latency_ms), 2),
                    finish_reason,
                    error_category,
                ),
            )
        conn.commit()
    except psycopg2.errors.UndefinedTable:
        safe_rollback(conn)
        with _DB_STATE_LOCK:
            _db_table_missing = True
        logger.warning(
            "[LLMUsage] Table 'llm_usage_logs' not found; apply migration 003_llm_usage_logs.sql to enable DB logging."
        )
    except Exception as err:
        safe_rollback(conn)
        logger.debug("[LLMUsage] Skipping DB usage insert due to error: %s", err)
    finally:
        safe_close(conn)
