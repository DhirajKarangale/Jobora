import logging
import multiprocessing
import os
import sys
from dotenv import load_dotenv

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from worker import run_worker

_ENV_PATH = os.path.abspath(os.path.join(current_dir, "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
logger = logging.getLogger(__name__)


def main():
    # Ensure AI job workers never load the local embedding model into GPU/RAM.
    os.environ["JOBORA_EMBEDDING_WORKER"] = "0"
    workers_env = os.getenv("WORKERS")
    if not workers_env:
        raise ValueError("Environment variable 'WORKERS' is required but not set.")

    try:
        workers_count = int(workers_env)
    except ValueError as err:
        raise ValueError(f"Environment variable 'WORKERS' must be an integer, got {workers_env!r}.") from err
    if workers_count < 1:
        raise ValueError(f"Environment variable 'WORKERS' must be >= 1, got {workers_count}.")

    processes = []

    try:
        for i in range(1, workers_count + 1):
            p = multiprocessing.Process(
                target=run_worker,
                args=(i,),
                name=f"WorkerProcess-{i}",
            )
            p.daemon = True
            p.start()
            processes.append(p)

        logger.info("Successfully started %d worker(s).", workers_count)

        for p in processes:
            p.join()

    except KeyboardInterrupt:
        logger.info("Received interrupt; terminating %d worker(s).", len(processes))
        for p in processes:
            if p.is_alive():
                p.terminate()
        for p in processes:
            p.join(timeout=5)


if __name__ == "__main__":
    main()
