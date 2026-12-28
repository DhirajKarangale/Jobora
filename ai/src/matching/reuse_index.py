"""PostgreSQL pgvector (HNSW, 1024-dim) resume index for fast semantic recall."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional

from psycopg2.extras import RealDictCursor

from matching.embeddings import embed_documents, embed_query, get_embedding_model_name
from utils.db import db_connection

logger = logging.getLogger(__name__)

_EMBEDDING_ACTIVE_KEY = "ai:embeddings:active"
_EMBEDDING_STATUS_KEY = "ai:embeddings:status"
_REDIS_LOCK = threading.Lock()
_REDIS_CLIENT = None
_REDIS_INIT_ATTEMPTED = False


def _get_redis_client():
    global _REDIS_CLIENT, _REDIS_INIT_ATTEMPTED
    if _REDIS_CLIENT is not None:
        return _REDIS_CLIENT
    if _REDIS_INIT_ATTEMPTED:
        return None
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        with _REDIS_LOCK:
            _REDIS_INIT_ATTEMPTED = True
        return None
    with _REDIS_LOCK:
        if _REDIS_INIT_ATTEMPTED:
            return _REDIS_CLIENT
        _REDIS_INIT_ATTEMPTED = True
        try:
            import redis

            kwargs: dict[str, Any] = {
                "decode_responses": True,
                "socket_timeout": 2,
                "socket_connect_timeout": 2,
            }
            if redis_url.startswith("rediss://"):
                cert_reqs = os.getenv("REDIS_SSL_CERT_REQS", "required").strip().lower()
                kwargs["ssl_cert_reqs"] = None if cert_reqs == "none" else cert_reqs
            _REDIS_CLIENT = redis.Redis.from_url(redis_url, **kwargs)
        except Exception as err:
            logger.debug("[ResumeIndex] Redis unavailable for status updates: %s", err)
            _REDIS_CLIENT = None
        return _REDIS_CLIENT


def _active_member_id() -> str:
    return f"{os.getpid()}:{threading.get_ident()}"


def _mark_embedding_started(filename: str, model_name: str) -> None:
    client = _get_redis_client()
    if client is None:
        return
    now = int(time.time())
    try:
        pipe = client.pipeline()
        pipe.hset(_EMBEDDING_ACTIVE_KEY, _active_member_id(), f"{now}|{filename}")
        pipe.expire(_EMBEDDING_ACTIVE_KEY, 180)
        pipe.hset(
            _EMBEDDING_STATUS_KEY,
            mapping={
                "model": model_name,
                "updated_at": str(now),
            },
        )
        pipe.execute()
    except Exception:
        pass


def _mark_embedding_finished(
    *,
    filename: str,
    model_name: str,
    duration_ms: int,
    success: bool,
    error: str = "",
) -> None:
    client = _get_redis_client()
    if client is None:
        return
    now = int(time.time())
    mapping: Dict[str, str] = {
        "model": model_name,
        "last_duration_ms": str(max(0, int(duration_ms))),
        "updated_at": str(now),
    }
    if success:
        mapping["last_indexed_file"] = filename
        mapping["last_indexed_at"] = str(now)
        mapping["last_error"] = ""
    else:
        mapping["last_error"] = (error or f"Failed to index {filename}")[:240]
    try:
        pipe = client.pipeline()
        pipe.hdel(_EMBEDDING_ACTIVE_KEY, _active_member_id())
        pipe.hset(_EMBEDDING_STATUS_KEY, mapping=mapping)
        pipe.execute()
    except Exception:
        pass


def _vector_literal(vec: List[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def _hash_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", errors="ignore")).hexdigest()[:24]


def upsert_resume_embedding(
    *,
    resume_path: str,
    plain_text: str,
    profile_name: str = "",
    headline: str = "",
    page_count: int = 1,
    embedding: Optional[List[float]] = None,
) -> bool:
    """Persist or refresh a resume record and its 1024-dim vector embedding in pgvector."""
    abs_path = os.path.abspath(resume_path)
    filename = os.path.basename(abs_path)
    content_hash = _hash_text(plain_text)
    model_name = get_embedding_model_name()
    started_mono = time.monotonic()
    _mark_embedding_started(filename, model_name)
    success = False
    error_msg = ""

    try:
        if embedding is not None:
            vec = embedding
        else:
            vecs = embed_documents([plain_text])
            vec = vecs[0] if vecs else None
        if not vec:
            error_msg = "Embedding model returned no vector"
            logger.warning("[ResumeIndex] Skipping upsert for '%s': %s.", filename, error_msg)
            return False

        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO resume_embeddings (
                        resume_path, filename, profile_name, headline, plain_text,
                        page_count, content_hash, embedding_model, embedding, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector, NOW())
                    ON CONFLICT (resume_path) DO UPDATE SET
                        filename = EXCLUDED.filename,
                        profile_name = EXCLUDED.profile_name,
                        headline = EXCLUDED.headline,
                        plain_text = EXCLUDED.plain_text,
                        page_count = EXCLUDED.page_count,
                        content_hash = EXCLUDED.content_hash,
                        embedding_model = EXCLUDED.embedding_model,
                        embedding = EXCLUDED.embedding,
                        updated_at = NOW();
                    """,
                    (
                        abs_path,
                        filename,
                        profile_name or None,
                        headline or None,
                        plain_text,
                        int(page_count),
                        content_hash,
                        model_name,
                        _vector_literal(vec),
                    ),
                )
            conn.commit()
        success = True
        return True
    except Exception as err:
        error_msg = str(err)
        logger.warning("[ResumeIndex] Skipping upsert for '%s': %s", filename, err)
        return False
    finally:
        elapsed_ms = int((time.monotonic() - started_mono) * 1000)
        _mark_embedding_finished(
            filename=filename,
            model_name=model_name,
            duration_ms=elapsed_ms,
            success=success,
            error=error_msg,
        )


def query_similar_resumes(
    jd_text: str,
    *,
    profile_name: Optional[str] = None,
    top_k: int = 15,
) -> Optional[List[Dict[str, Any]]]:
    """Return top-K semantically similar resumes via pgvector HNSW cosine search."""
    query_vec = embed_query(jd_text)
    if query_vec is None:
        return None
    vec_lit = _vector_literal(query_vec)
    try:
        with db_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if profile_name:
                    cur.execute(
                        """
                        SELECT resume_path, filename, profile_name, headline, plain_text, page_count,
                               1 - (embedding <=> %s::vector) AS similarity
                        FROM resume_embeddings
                        WHERE profile_name = %s
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s;
                        """,
                        (vec_lit, profile_name, vec_lit, top_k),
                    )
                else:
                    cur.execute(
                        """
                        SELECT resume_path, filename, profile_name, headline, plain_text, page_count,
                               1 - (embedding <=> %s::vector) AS similarity
                        FROM resume_embeddings
                        ORDER BY embedding <=> %s::vector
                        LIMIT %s;
                        """,
                        (vec_lit, vec_lit, top_k),
                    )
                rows = cur.fetchall()
        return [
            dict(r)
            for r in rows
            if os.path.isfile(str(r.get("resume_path") or ""))
        ]
    except Exception as err:
        logger.debug("[ResumeIndex] Similarity query failed: %s", err)
        return None


def backfill_directory_embeddings(
    resumes_dir: str,
    records: List[Dict[str, Any]],
    *,
    batch_size: int = 16,
) -> int:
    """Batch-embed and index parsed PDF resume records into pgvector (skips unchanged hashes)."""
    if not records:
        return 0
    model_name = get_embedding_model_name()
    existing: Dict[str, tuple[str, str]] = {}
    try:
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT resume_path, content_hash, embedding_model FROM resume_embeddings;")
                existing = {str(r[0]): (str(r[1]), str(r[2])) for r in cur.fetchall()}
    except Exception as err:
        logger.warning("[ResumeIndex] Could not read existing index: %s", err)
        return 0

    to_index = [
        rec for rec in records
        if existing.get(os.path.abspath(str(rec.get("path") or "")))
        != (_hash_text(str(rec.get("normalized_text") or "")), model_name)
    ]
    if not to_index:
        logger.info("[ResumeIndex] All %d resume(s) already up to date for model '%s'.", len(records), model_name)
        return 0

    count = 0
    for start in range(0, len(to_index), batch_size):
        chunk = to_index[start : start + batch_size]
        texts = [str(r.get("normalized_text") or "") for r in chunk]
        vectors = embed_documents(texts, batch_size=batch_size)
        if vectors is None or len(vectors) != len(chunk):
            logger.warning("[ResumeIndex] Stopping backfill: embedding batch failed at offset %d.", start)
            break
        for rec, vec in zip(chunk, vectors):
            ok = upsert_resume_embedding(
                resume_path=str(rec["path"]),
                plain_text=str(rec.get("normalized_text") or ""),
                profile_name=str(rec.get("profile_name") or ""),
                headline=str(rec.get("headline") or ""),
                page_count=int(rec.get("page_count") or 1),
                embedding=vec,
            )
            if ok:
                count += 1
        logger.info("[ResumeIndex] Progress: %d/%d indexed.", count, len(to_index))

    logger.info("[ResumeIndex] Backfill complete: %d/%d resume embedding(s) indexed from '%s'.", count, len(to_index), resumes_dir)
    return count
