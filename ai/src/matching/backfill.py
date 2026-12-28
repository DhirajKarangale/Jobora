"""One-shot CLI to embed and index all existing 1-page PDF resumes into Postgres pgvector."""

from __future__ import annotations

import logging
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from agents.resume_optimization.old_resume_checker import scan_generated_resumes
from agents.resume_optimization.storage import get_generated_resumes_dir
from matching.reuse_index import backfill_directory_embeddings
from utils.db import close_db_pool

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    target_dir = get_generated_resumes_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    logger.info("Scanning generated PDFs in '%s'...", target_dir)
    records = scan_generated_resumes(resumes_dir=target_dir)
    logger.info("Found %d valid 1-page PDF resume(s). Starting pgvector backfill...", len(records))
    try:
        indexed = backfill_directory_embeddings(target_dir, records, batch_size=8)
        logger.info("Done. Indexed/updated %d resume(s).", indexed)
    finally:
        close_db_pool()


if __name__ == "__main__":
    main()
