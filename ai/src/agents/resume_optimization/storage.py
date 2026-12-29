import json
import logging
import os
import re
import tempfile
from typing import Any, Dict, Optional

from shared.scoring_config import (
    PROBABILITY_CALIBRATION_STATUS,
    PROBABILITY_MODEL_VERSION,
    SCORING_VERSION,
)
from utils.db import safe_rollback, update_job

logger = logging.getLogger(__name__)

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AI_ROOT_DIR = os.path.abspath(os.path.join(_BASE_DIR, "..", "..", ".."))
DEFAULT_GENERATED_RESUMES_DIR = os.path.join(AI_ROOT_DIR, "resumes")


def get_generated_resumes_dir(override_dir: Optional[str] = None) -> str:
    if override_dir:
        return os.path.abspath(override_dir)
    env_dir = os.getenv("GENERATED_RESUMES_DIR", "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    return DEFAULT_GENERATED_RESUMES_DIR


def sanitize_filename_segment(value: str, fallback: str, max_len: int = 50) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("c++", "cpp").replace("c#", "csharp").replace(".net", "dotnet")
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        return fallback
    return text[:max_len].rstrip("_") or fallback


def build_resume_filename(
    company: str,
    role: str,
    extension: str = ".pdf",
    job_id: Optional[str] = None,
) -> str:
    company_slug = sanitize_filename_segment(company, fallback="company")
    role_slug = sanitize_filename_segment(role, fallback="role")
    ext = extension if extension.startswith(".") else f".{extension}"
    if job_id:
        id_slug = sanitize_filename_segment(str(job_id)[:8], fallback="")
        if id_slug:
            return f"resume_{company_slug}_{role_slug}_{id_slug}{ext}"
    return f"resume_{company_slug}_{role_slug}{ext}"


def save_generated_resume(
    pdf_bytes: bytes,
    company: str,
    role: str,
    output_dir: Optional[str] = None,
    job_id: Optional[str] = None,
) -> str:
    if not pdf_bytes:
        raise ValueError("Cannot save empty resume PDF bytes.")

    target_dir = get_generated_resumes_dir(output_dir)
    os.makedirs(target_dir, exist_ok=True)

    filename = build_resume_filename(company, role, extension=".pdf", job_id=job_id)
    target_path = os.path.abspath(os.path.join(target_dir, filename))

    # Write atomically so partial PDFs are never served to the downloader
    fd, tmp_path = tempfile.mkstemp(prefix=".resume_", suffix=".tmp", dir=target_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(pdf_bytes)
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

    logger.info("[ResumeManager] Saved final resume to %s", target_path)
    return target_path


def ensure_resume_path_column(conn) -> None:
    """Idempotently ensure resume & matching diagnostic columns exist on `jobs`."""
    try:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS resume_path TEXT;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS matched_role TEXT;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS resume_match_score NUMERIC(5,2);")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS selection_probability NUMERIC(5,2);")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS shortlisting_chances TEXT;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS dimension_scores JSONB;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS score_explanation JSONB;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS jd_match_version TEXT;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS probability_model_version TEXT;")
            cur.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS probability_calibration_status TEXT;")
        conn.commit()
    except Exception:
        safe_rollback(conn)
        raise


def persist_resume_metadata(
    conn,
    job_id: str,
    resume_path: Optional[str],
    matched_role: Optional[str] = None,
    resume_match_score: Optional[float] = None,
    shortlisting_chances: Optional[str] = None,
    selection_probability: Optional[float] = None,
    dimension_scores: Optional[Dict[str, Any]] = None,
    score_explanation: Optional[Dict[str, Any]] = None,
):
    fields: Dict[str, Any] = {
        "resume_path": resume_path,
        "matched_role": matched_role,
        "resume_match_score": resume_match_score,
        "shortlisting_chances": shortlisting_chances,
        "jd_match_version": SCORING_VERSION,
        "probability_model_version": PROBABILITY_MODEL_VERSION,
        "probability_calibration_status": PROBABILITY_CALIBRATION_STATUS,
    }
    if selection_probability is not None:
        fields["selection_probability"] = selection_probability
    if dimension_scores is not None:
        fields["dimension_scores"] = json.dumps(dimension_scores, ensure_ascii=False)
    if score_explanation is not None:
        fields["score_explanation"] = json.dumps(score_explanation, ensure_ascii=False)
    return update_job(conn, job_id, fields)
