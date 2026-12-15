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

from utils.generic_llm import AllTokensExhaustedException
from utils.redis import RedisClient
from workflow import manage_job_workflow

_ENV_PATH = os.path.abspath(os.path.join(current_dir, "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
logger = logging.getLogger(__name__)

running = True


def signal_handler(signum, frame):
    global running
    running = False


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def run_worker(worker_id: int = 1):
    global running
    redis_handler = RedisClient(worker_id=worker_id)

    try:
        while running:
            try:
                job_info = redis_handler.check_and_get_job()
                if not job_info:
                    time.sleep(redis_handler.check_rate_ms / 1000.0)
                    continue

                msg_id, job_id, message_data = job_info

                if job_id:
                    logger.info("[Worker %d] Picked up job: %s", worker_id, job_id)
                    try:
                        outcome = manage_job_workflow(job_id=job_id, redis_handler=redis_handler, msg_id=msg_id)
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
                        logger.critical(
                            "[Worker %d (PID: %d)] Stopping worker — all LLM tokens exhausted (%s). Job %s left queued.",
                            worker_id,
                            os.getpid(),
                            ate,
                            job_id,
                        )
                        running = False
                        break
                    except Exception as wf_err:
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
                logger.critical(
                    "[Worker %d (PID: %d)] Stopping worker — all LLM tokens exhausted (%s).",
                    worker_id,
                    os.getpid(),
                    ate,
                )
                running = False
                break
            except redis.exceptions.ConnectionError as conn_err:
                logger.warning("[Worker %d] Redis connection error: %s. Retrying in 5s.", worker_id, conn_err)
                time.sleep(5)
            except Exception:
                if running:
                    logger.exception("[Worker %d] Unexpected worker loop error. Retrying in 2s.", worker_id)
                    time.sleep(2)
    finally:
        redis_handler.cleanup_consumer()


if __name__ == "__main__":
    worker_id_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    run_worker(worker_id_arg)
