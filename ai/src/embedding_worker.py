"""Dedicated worker consuming resume embedding jobs from Redis Streams."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from typing import Dict

import redis
from dotenv import load_dotenv

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

_ENV_PATH = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
logger = logging.getLogger(__name__)

from agents.resume_optimization.old_resume_checker import load_pdf_resume_text
from matching.reuse_index import upsert_resume_embedding
from utils.db import close_db_pool
from utils.embedding_redis import EmbeddingRedisClient, resume_retry_key

running = True
_MAX_RETRIES = max(1, int(os.getenv("EMBEDDING_MAX_RETRIES", "3") or "3"))


def _signal_handler(_signum, _frame):
    global running
    running = False


def _sleep_interruptible(seconds: float) -> None:
    deadline = time.monotonic() + max(0.0, seconds)
    while running and time.monotonic() < deadline:
        time.sleep(min(0.5, deadline - time.monotonic()))


def _publish_heartbeat(redis_handler: EmbeddingRedisClient, worker_id: int, state: str, filename: str = "") -> None:
    try:
        key = f"ai:embedding-worker:{worker_id}:{os.getpid()}:state"
        redis_handler.client.hset(
            key,
            mapping={
                "worker_id": str(worker_id),
                "pid": str(os.getpid()),
                "state": state,
                "filename": filename or "",
                "updated_at": str(int(time.time())),
            },
        )
        redis_handler.client.expire(key, 30)
    except Exception:
        pass


def _handle_retry_or_dlq(
    redis_handler: EmbeddingRedisClient,
    worker_id: int,
    msg_id: str,
    data: Dict[str, str],
    retry_key: str,
    filename: str,
    error_msg: str,
) -> None:
    attempts = redis_handler.increment_retry_count(retry_key)
    if attempts < _MAX_RETRIES:
        logger.warning(
            "[EmbeddingWorker %d] Retrying resume '%s' (attempt %d/%d): %s",
            worker_id,
            filename,
            attempts,
            _MAX_RETRIES,
            error_msg,
        )
        redis_handler.requeue_job(data, msg_id)
        logger.info("[EmbeddingWorker %d] Failed resume: %s (requeued)", worker_id, filename)
        _sleep_interruptible(2.0)
    else:
        logger.error(
            "[EmbeddingWorker %d] Moving resume '%s' to DLQ after %d failed attempts: %s",
            worker_id,
            filename,
            attempts,
            error_msg,
        )
        redis_handler.send_to_dlq(data, msg_id, error_msg, retry_key=retry_key)
        logger.info("[EmbeddingWorker %d] Failed resume: %s (dlq)", worker_id, filename)


signal.signal(signal.SIGINT, _signal_handler)
signal.signal(signal.SIGTERM, _signal_handler)


def run_embedding_worker(worker_id: int = 1) -> None:
    global running
    # Explicitly authorize this dedicated worker process to load Qwen3-Embedding-0.6B.
    os.environ["JOBORA_EMBEDDING_WORKER"] = "1"
    redis_handler = EmbeddingRedisClient(worker_id=worker_id)

    try:
        while running:
            _publish_heartbeat(redis_handler, worker_id, "idle")
            try:
                job_item = redis_handler.check_and_get_job()
                if not job_item:
                    _sleep_interruptible(redis_handler.check_rate_ms / 1000.0)
                    continue

                msg_id, data = job_item
                resume_path = str(data.get("resume_path") or "").strip()
                filename = str(data.get("filename") or (os.path.basename(resume_path) if resume_path else "unknown"))
                profile_name = str(data.get("profile_name") or "").strip()
                headline = str(data.get("headline") or "").strip()
                try:
                    page_count = max(1, int(data.get("page_count") or 1))
                except (TypeError, ValueError):
                    page_count = 1

                if not resume_path:
                    logger.warning("[EmbeddingWorker %d] Dropping empty message %s (missing resume_path).", worker_id, msg_id)
                    redis_handler.complete_job(msg_id)
                    continue

                retry_key = resume_retry_key(resume_path)
                logger.info("[EmbeddingWorker %d] Picked up resume: %s", worker_id, filename)
                _publish_heartbeat(redis_handler, worker_id, "processing", filename=filename)

                if not os.path.isfile(resume_path):
                    logger.warning(
                        "[EmbeddingWorker %d] Resume file not found on disk: %s. Removing from stream.",
                        worker_id,
                        resume_path,
                    )
                    redis_handler.complete_job(msg_id, retry_key=retry_key)
                    logger.info("[EmbeddingWorker %d] Skipped missing resume: %s", worker_id, filename)
                    continue

                try:
                    detected_pages, plain_text = load_pdf_resume_text(resume_path)
                    if not (plain_text or "").strip():
                        redis_handler.send_to_dlq(
                            data,
                            msg_id,
                            "Extracted PDF text is empty",
                            retry_key=retry_key,
                        )
                        logger.info("[EmbeddingWorker %d] Failed resume: %s (empty text)", worker_id, filename)
                        continue

                    ok = upsert_resume_embedding(
                        resume_path=resume_path,
                        plain_text=plain_text,
                        profile_name=profile_name,
                        headline=headline,
                        page_count=int(detected_pages or page_count),
                    )
                    if ok:
                        redis_handler.complete_job(msg_id, retry_key=retry_key)
                        logger.info("[EmbeddingWorker %d] Indexed resume: %s", worker_id, filename)
                    else:
                        _handle_retry_or_dlq(
                            redis_handler,
                            worker_id,
                            msg_id,
                            data,
                            retry_key,
                            filename,
                            "upsert_resume_embedding returned False",
                        )
                except Exception as job_err:
                    logger.exception("[EmbeddingWorker %d] Error indexing '%s': %s", worker_id, filename, job_err)
                    _handle_retry_or_dlq(
                        redis_handler,
                        worker_id,
                        msg_id,
                        data,
                        retry_key,
                        filename,
                        str(job_err),
                    )

            except redis.exceptions.ConnectionError as conn_err:
                logger.warning("[EmbeddingWorker %d] Redis connection error: %s. Retrying in 5s.", worker_id, conn_err)
                _sleep_interruptible(5.0)
            except Exception:
                if running:
                    logger.exception("[EmbeddingWorker %d] Unexpected embedding worker loop error. Retrying in 2s.", worker_id)
                    _sleep_interruptible(2.0)
    finally:
        logger.info("[EmbeddingWorker %d] Stopping worker", worker_id)
        try:
            redis_handler.client.delete(f"ai:embedding-worker:{worker_id}:{os.getpid()}:state")
        except Exception:
            pass
        redis_handler.cleanup_consumer()
        close_db_pool()


if __name__ == "__main__":
    worker_id_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    run_embedding_worker(worker_id_arg)
