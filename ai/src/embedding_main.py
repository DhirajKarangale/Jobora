"""Multi-process entrypoint for the dedicated resume embedding worker pool."""

from __future__ import annotations

import logging
import multiprocessing
import os
import sys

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

from embedding_worker import run_embedding_worker
from utils.embedding_redis import read_configured_max_workers


def main() -> None:
    workers_count = read_configured_max_workers(default=1)
    processes: list[multiprocessing.Process] = []

    try:
        for i in range(1, workers_count + 1):
            p = multiprocessing.Process(
                target=run_embedding_worker,
                args=(i,),
                name=f"EmbeddingWorkerProcess-{i}",
            )
            p.daemon = True
            p.start()
            processes.append(p)

        logger.info("Successfully started %d embedding worker(s).", workers_count)

        for p in processes:
            p.join()

    except KeyboardInterrupt:
        logger.info("Received interrupt; terminating %d embedding worker(s).", len(processes))
        for p in processes:
            if p.is_alive():
                p.terminate()
        for p in processes:
            p.join(timeout=5)


if __name__ == "__main__":
    main()
