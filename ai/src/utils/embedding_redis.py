"""Redis Streams queue helpers for the dedicated resume embedding pipeline."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from typing import Any, Dict, Optional, Tuple

import redis
from dotenv import load_dotenv

_ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_STREAM = "jobora_embeddings"
DEFAULT_EMBEDDING_CHECK_RATE_MS = 2000
DEFAULT_CLAIM_MIN_IDLE_MS = 300_000
DEFAULT_CLAIM_INTERVAL_S = 30.0
EMBEDDING_CONFIG_KEY = "ai:embeddings:config"
MIN_EMBEDDING_WORKERS = 1
MAX_EMBEDDING_WORKERS = 8

_PRODUCER_LOCK = threading.Lock()
_PRODUCER_CLIENT: Optional[redis.Redis] = None
_PRODUCER_INIT_ATTEMPTED = False


def get_embedding_stream_name() -> str:
    return os.getenv("REDIS_EMBEDDING_STREAM", DEFAULT_EMBEDDING_STREAM).strip() or DEFAULT_EMBEDDING_STREAM


def _build_redis_kwargs(*, socket_timeout: int = 15) -> Dict[str, Any]:
    redis_url = os.getenv("REDIS_URL", "").strip()
    kwargs: Dict[str, Any] = {
        "decode_responses": True,
        "socket_timeout": socket_timeout,
        "socket_connect_timeout": socket_timeout,
    }
    if redis_url.startswith("rediss://"):
        cert_reqs = os.getenv("REDIS_SSL_CERT_REQS", "required").strip().lower()
        kwargs["ssl_cert_reqs"] = None if cert_reqs == "none" else cert_reqs
    return kwargs


def _get_producer_client() -> Optional[redis.Redis]:
    global _PRODUCER_CLIENT, _PRODUCER_INIT_ATTEMPTED
    if _PRODUCER_CLIENT is not None:
        return _PRODUCER_CLIENT
    with _PRODUCER_LOCK:
        if _PRODUCER_CLIENT is not None:
            return _PRODUCER_CLIENT
        if _PRODUCER_INIT_ATTEMPTED:
            return None
        _PRODUCER_INIT_ATTEMPTED = True
        redis_url = os.getenv("REDIS_URL", "").strip()
        if not redis_url:
            logger.warning("[EmbeddingQueue] REDIS_URL not set; skipping enqueue.")
            return None
        try:
            _PRODUCER_CLIENT = redis.Redis.from_url(redis_url, **_build_redis_kwargs(socket_timeout=5))
        except Exception as err:
            logger.warning("[EmbeddingQueue] Failed to initialize Redis client: %s", err)
            _PRODUCER_CLIENT = None
        return _PRODUCER_CLIENT


def resume_retry_key(resume_path: str) -> str:
    normalized = os.path.abspath(resume_path).lower()
    return hashlib.sha1(normalized.encode("utf-8", errors="ignore")).hexdigest()[:24]


def enqueue_resume_embedding(
    resume_path: str,
    *,
    profile_name: str = "",
    headline: str = "",
    page_count: int = 1,
    job_id: Optional[str] = None,
) -> Optional[str]:
    """Push a newly generated resume onto the Redis embedding stream."""
    if not resume_path or not str(resume_path).strip():
        return None
    client = _get_producer_client()
    if client is None:
        return None

    abs_path = os.path.abspath(str(resume_path).strip())
    filename = os.path.basename(abs_path)
    stream_name = get_embedding_stream_name()
    payload: Dict[str, str] = {
        "resume_path": abs_path,
        "filename": filename,
        "profile_name": str(profile_name or "").strip(),
        "headline": str(headline or "").strip(),
        "page_count": str(max(1, int(page_count or 1))),
        "job_id": str(job_id or "").strip(),
        "queued_at": str(int(time.time())),
    }
    try:
        msg_id = client.xadd(stream_name, payload)
        logger.info("[EmbeddingQueue] Enqueued '%s' onto stream '%s' (msg_id=%s).", filename, stream_name, msg_id)
        return str(msg_id) if msg_id else None
    except Exception as err:
        logger.warning("[EmbeddingQueue] Failed to enqueue '%s': %s", filename, err)
        return None


def clamp_worker_count(raw: Any, default: int = 1) -> int:
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return max(MIN_EMBEDDING_WORKERS, min(MAX_EMBEDDING_WORKERS, val))


def read_configured_max_workers(default: int = 1) -> int:
    """Resolve max embedding workers: env EMBEDDING_WORKERS -> Redis config -> default."""
    env_raw = os.getenv("EMBEDDING_WORKERS", "").strip()
    if env_raw:
        return clamp_worker_count(env_raw, default=default)
    client = _get_producer_client()
    if client is not None:
        try:
            raw = client.hget(EMBEDDING_CONFIG_KEY, "max_workers")
            if raw is not None and str(raw).strip():
                return clamp_worker_count(raw, default=default)
        except Exception:
            pass
    return clamp_worker_count(default, default=1)


class EmbeddingRedisClient:
    """Redis Streams consumer dedicated to resume embedding generation."""

    def __init__(self, worker_id: int = 1) -> None:
        self.worker_id = worker_id
        self.redis_url = os.getenv("REDIS_URL", "").strip()
        if not self.redis_url:
            raise ValueError("Environment variable 'REDIS_URL' is required but not set.")

        self.stream_name = get_embedding_stream_name()
        self.consumer_group = f"{self.stream_name}_group"
        self.consumer_name = f"emb_worker_{self.worker_id}_{os.getpid()}"

        check_rate_raw = os.getenv("EMBEDDING_CHECK_RATE_MS", "").strip()
        try:
            self.check_rate_ms = max(250, int(check_rate_raw)) if check_rate_raw else DEFAULT_EMBEDDING_CHECK_RATE_MS
        except ValueError:
            self.check_rate_ms = DEFAULT_EMBEDDING_CHECK_RATE_MS

        claim_idle_raw = os.getenv("EMBEDDING_CLAIM_MIN_IDLE_MS", "").strip()
        try:
            self.claim_min_idle_ms = max(10_000, int(claim_idle_raw)) if claim_idle_raw else DEFAULT_CLAIM_MIN_IDLE_MS
        except ValueError:
            self.claim_min_idle_ms = DEFAULT_CLAIM_MIN_IDLE_MS

        self._claim_interval_s = DEFAULT_CLAIM_INTERVAL_S
        self._claim_cursor = "0-0"
        self._next_claim_check = 0.0

        self.client = redis.Redis.from_url(self.redis_url, **_build_redis_kwargs(socket_timeout=15))
        self._init_consumer_group()

    def _init_consumer_group(self) -> None:
        try:
            self.client.xgroup_create(
                name=self.stream_name,
                groupname=self.consumer_group,
                id="0",
                mkstream=True,
            )
        except redis.exceptions.ResponseError as err:
            if "BUSYGROUP" not in str(err):
                raise

    def claim_abandoned_job(self) -> Optional[Tuple[str, Dict[str, str]]]:
        try:
            result = self.client.xautoclaim(
                name=self.stream_name,
                groupname=self.consumer_group,
                consumername=self.consumer_name,
                min_idle_time=self.claim_min_idle_ms,
                start_id=self._claim_cursor,
                count=1,
            )
        except redis.exceptions.ResponseError as err:
            if "NOGROUP" in str(err):
                self._init_consumer_group()
                self._claim_cursor = "0-0"
                return None
            raise

        next_id = result[0] if result else "0-0"
        messages = result[1] if len(result) > 1 else []
        self._claim_cursor = next_id or "0-0"

        for msg_id, data in messages:
            if not data:
                self.acknowledge_job(msg_id)
                self.remove_job_from_stream(msg_id)
                continue
            return str(msg_id), dict(data)
        return None

    def check_and_get_job(self) -> Optional[Tuple[str, Dict[str, str]]]:
        now = time.monotonic()
        if now >= self._next_claim_check:
            claimed = self.claim_abandoned_job()
            if claimed is not None:
                logger.info(
                    "[EmbeddingWorker %d] Reclaimed abandoned embedding job (msg_id=%s) idle >= %dms.",
                    self.worker_id,
                    claimed[0],
                    self.claim_min_idle_ms,
                )
                return claimed
            if self._claim_cursor == "0-0":
                self._next_claim_check = now + self._claim_interval_s

        try:
            response = self.client.xreadgroup(
                groupname=self.consumer_group,
                consumername=self.consumer_name,
                streams={self.stream_name: ">"},
                count=1,
                block=self.check_rate_ms,
            )
        except redis.exceptions.ResponseError as err:
            if "NOGROUP" in str(err):
                self._init_consumer_group()
                return None
            raise

        if not response:
            return None

        for _stream, messages in response:
            for msg_id, data in messages:
                return str(msg_id), dict(data or {})
        return None

    @property
    def retry_hash_key(self) -> str:
        return f"{self.stream_name}:retries"

    @property
    def dlq_stream_key(self) -> str:
        return f"{self.stream_name}:dlq"

    def acknowledge_job(self, msg_id: str) -> None:
        self.client.xack(self.stream_name, self.consumer_group, msg_id)

    def remove_job_from_stream(self, msg_id: str) -> None:
        self.client.xdel(self.stream_name, msg_id)

    def increment_retry_count(self, retry_key: str) -> int:
        return int(self.client.hincrby(self.retry_hash_key, retry_key, 1))

    def clear_retry_count(self, retry_key: str) -> None:
        self.client.hdel(self.retry_hash_key, retry_key)

    def complete_job(self, msg_id: str, retry_key: Optional[str] = None) -> None:
        if retry_key:
            self.clear_retry_count(retry_key)
        self.acknowledge_job(msg_id)
        self.remove_job_from_stream(msg_id)

    def requeue_job(self, data: Dict[str, str], msg_id: str) -> None:
        self.client.xadd(self.stream_name, data)
        self.acknowledge_job(msg_id)
        self.remove_job_from_stream(msg_id)

    def send_to_dlq(self, data: Dict[str, str], msg_id: str, error: str, retry_key: Optional[str] = None) -> None:
        dlq_payload = dict(data)
        dlq_payload["error"] = str(error)[:400]
        dlq_payload["failed_at"] = str(int(time.time()))
        self.client.xadd(self.dlq_stream_key, dlq_payload)
        self.complete_job(msg_id, retry_key=retry_key)

    def cleanup_consumer(self) -> None:
        try:
            consumers = self.client.xinfo_consumers(self.stream_name, self.consumer_group)
            for consumer in consumers:
                if consumer.get("name") == self.consumer_name and consumer.get("pending", 0) == 0:
                    self.client.xgroup_delconsumer(
                        self.stream_name,
                        self.consumer_group,
                        self.consumer_name,
                    )
                    return
        except redis.exceptions.RedisError:
            pass
