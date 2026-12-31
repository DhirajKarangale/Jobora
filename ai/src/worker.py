import logging
import os
import signal
import sys
import time
import redis
from dotenv import load_dotenv

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from llm import AllTokensExhaustedException
from utils.db import close_db_pool
from utils.redis import RedisClient
from workflow import manage_job_workflow

_ENV_PATH = os.path.abspath(os.path.join(current_dir, "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
logger = logging.getLogger(__name__)

running = True
_BACKOFF_BASE_S = max(5, int(os.getenv("LLM_EXHAUSTED_BACKOFF_BASE_S", "30") or "30"))
_BACKOFF_MAX_S = max(_BACKOFF_BASE_S, int(os.getenv("LLM_EXHAUSTED_BACKOFF_MAX_S", "300") or "300"))


def signal_handler(signum, frame):
    global running
    running = False


def _sleep_interruptible(seconds: float) -> None:
    deadline = time.monotonic() + max(0.0, seconds)
    while running and time.monotonic() < deadline:
        time.sleep(min(0.5, deadline - time.monotonic()))


def _publish_heartbeat(redis_handler: RedisClient, worker_id: int, state: str, job_id: str = "") -> None:
    try:
        key = f"ai:worker:{worker_id}:{os.getpid()}:state"
        redis_handler.client.hset(
            key,
            mapping={
                "worker_id": str(worker_id),
                "pid": str(os.getpid()),
                "state": state,
                "job_id": job_id or "",
                "updated_at": str(int(time.time())),
            },
        )
        redis_handler.client.expire(key, 30)
    except Exception:
        pass


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def run_worker(worker_id: int = 1):
    global running
    # Ensure AI job workers never load the local embedding model into GPU/RAM.
    os.environ["JOBORA_EMBEDDING_WORKER"] = "0"
    redis_handler = RedisClient(worker_id=worker_id)
    exhausted_streak = 0

    try:
        while running:
            _publish_heartbeat(redis_handler, worker_id, "idle")
            try:
                job_info = redis_handler.check_and_get_job()
                if not job_info:
                    _sleep_interruptible(redis_handler.check_rate_ms / 1000.0)
                    continue

                msg_id, job_id, message_data = job_info

                if job_id:
                    logger.info("[Worker %d] Picked up job: %s", worker_id, job_id)
                    _publish_heartbeat(redis_handler, worker_id, "processing", job_id=job_id)
                    try:
                        outcome = manage_job_workflow(job_id=job_id, redis_handler=redis_handler, msg_id=msg_id)
                        exhausted_streak = 0
                        if outcome is None:
                            logger.info("[Worker %d] Job %s not found in DB; removed from stream.", worker_id, job_id)
                            continue
                        _, is_eligible, fit_resume = outcome
                        elig_str = "YES" if is_eligible else "NO"
                        res_str = fit_resume if fit_resume else "NONE"
                        logger.info(
                            "[Worker %d] Updated job: %s | Eligible: %s | Resume: %s",
                            worker_id,
                            job_id,
                            elig_str,
                            res_str,
                        )
                    except AllTokensExhaustedException as ate:
                        # Circuit-breaker backoff instead of permanently killing the worker on transient 429 bursts.
                        exhausted_streak += 1
                        wait_s = min(_BACKOFF_MAX_S, _BACKOFF_BASE_S * (2 ** min(exhausted_streak - 1, 4)))
                        logger.warning(
                            "[Worker %d] All LLM providers temporarily exhausted (streak=%d: %s). "
                            "Job %s requeued; pausing for %ds before retrying.",
                            worker_id,
                            exhausted_streak,
                            ate,
                            job_id,
                            wait_s,
                        )
                        _publish_heartbeat(redis_handler, worker_id, "paused")
                        _sleep_interruptible(wait_s)
                    except Exception as wf_err:
                        exhausted_streak = 0
                        logger.exception(
                            "[Worker %d] Processing failed for job %s: %s. Moving to next job.",
                            worker_id,
                            job_id,
                            wf_err,
                        )
                else:
                    redis_handler.acknowledge_job(msg_id)
                    redis_handler.remove_job_from_process_stream(msg_id)

            except AllTokensExhaustedException as ate:
                exhausted_streak += 1
                wait_s = min(_BACKOFF_MAX_S, _BACKOFF_BASE_S * (2 ** min(exhausted_streak - 1, 4)))
                logger.warning(
                    "[Worker %d] All LLM providers temporarily exhausted (streak=%d: %s). Pausing %ds.",
                    worker_id,
                    exhausted_streak,
                    ate,
                    wait_s,
                )
                _publish_heartbeat(redis_handler, worker_id, "paused")
                _sleep_interruptible(wait_s)
            except redis.exceptions.ConnectionError as conn_err:
                logger.warning("[Worker %d] Redis connection error: %s. Retrying in 5s.", worker_id, conn_err)
                _sleep_interruptible(5)
            except Exception:
                if running:
                    logger.exception("[Worker %d] Unexpected worker loop error. Retrying in 2s.", worker_id)
                    _sleep_interruptible(2)
    finally:
        try:
            redis_handler.client.delete(f"ai:worker:{worker_id}:{os.getpid()}:state")
        except Exception:
            pass
        redis_handler.cleanup_consumer()
        close_db_pool()


if __name__ == "__main__":
    worker_id_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    run_worker(worker_id_arg)
