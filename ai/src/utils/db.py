"""PostgreSQL connection pooling and CRUD helpers for Jobora AI workers."""

from __future__ import annotations

from contextlib import contextmanager
import logging
import os
import threading
from typing import Iterator, Optional

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool
from dotenv import load_dotenv

_ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(_ENV_PATH)
load_dotenv()

logger = logging.getLogger(__name__)

JOB_STATUSES = ("review_pending", "open_to_apply", "applied", "expired", "not_eligible")

_POOL_LOCK = threading.Lock()
_POOL: Optional[ThreadedConnectionPool] = None
_POOLED_CONN_IDS: set[int] = set()


def _build_connect_kwargs() -> dict:
    db_host = os.getenv("DB_HOST")
    db_name = os.getenv("DB_NAME")
    db_user = os.getenv("DB_USER")
    db_password = os.getenv("DB_PASSWORD")
    db_port = os.getenv("DB_PORT")
    db_sslmode = os.getenv("DB_SSLMODE")

    required_env = {
        "DB_HOST": db_host,
        "DB_NAME": db_name,
        "DB_USER": db_user,
        "DB_PASSWORD": db_password,
        "DB_PORT": db_port,
    }
    missing = [k for k, v in required_env.items() if not v]
    if missing:
        raise ValueError(f"Missing required database environment variable(s): {', '.join(missing)}")

    connect_kwargs = {
        "host": db_host,
        "database": db_name,
        "user": db_user,
        "password": db_password,
        "port": db_port,
        "connect_timeout": 15,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 5,
    }
    if db_sslmode:
        connect_kwargs["sslmode"] = db_sslmode
    return connect_kwargs


def get_db_pool() -> ThreadedConnectionPool:
    """Return a lazily-initialized process-wide ThreadedConnectionPool."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is None or _POOL.closed:
            min_conn = max(1, int(os.getenv("DB_POOL_MIN", "1") or "1"))
            max_conn = max(min_conn, int(os.getenv("DB_POOL_MAX", "8") or "8"))
            kwargs = _build_connect_kwargs()
            _POOL = ThreadedConnectionPool(min_conn, max_conn, **kwargs)
            logger.info("Initialized PostgreSQL connection pool (min=%d, max=%d).", min_conn, max_conn)
        return _POOL


def close_db_pool() -> None:
    """Close the process-wide pool cleanly on worker shutdown."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None and not _POOL.closed:
            try:
                _POOL.closeall()
            except Exception:
                pass
        _POOL = None
        _POOLED_CONN_IDS.clear()


def safe_rollback(conn) -> None:
    """Roll back only when the connection is still open, avoiding masking the original error."""
    if conn is None or getattr(conn, "closed", 0):
        return
    try:
        conn.rollback()
    except (psycopg2.InterfaceError, psycopg2.OperationalError):
        pass


def safe_close(conn, *, discard: bool = False) -> None:
    """Return pooled connections back to the pool (or close standalone/broken connections)."""
    if conn is None:
        return
    conn_id = id(conn)
    is_pooled = conn_id in _POOLED_CONN_IDS
    if is_pooled:
        _POOLED_CONN_IDS.discard(conn_id)
        pool = _POOL
        if pool is not None and not pool.closed:
            try:
                is_broken = discard or bool(getattr(conn, "closed", 0))
                if not is_broken:
                    try:
                        conn.rollback()
                    except Exception:
                        is_broken = True
                pool.putconn(conn, close=is_broken)
                return
            except Exception:
                pass
    if getattr(conn, "closed", 0):
        return
    try:
        conn.close()
    except (psycopg2.InterfaceError, psycopg2.OperationalError):
        pass


def init_db():
    """Borrow a live connection from the pool (backward-compatible drop-in for legacy callers)."""
    pool = get_db_pool()
    conn = pool.getconn()
    if getattr(conn, "closed", 0):
        try:
            pool.putconn(conn, close=True)
        except Exception:
            pass
        conn = pool.getconn()
    _POOLED_CONN_IDS.add(id(conn))
    return conn


@contextmanager
def db_connection() -> Iterator:
    """Context manager borrowing a pooled PostgreSQL connection and returning/discarding safely."""
    conn = init_db()
    broken = False
    try:
        yield conn
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        broken = True
        raise
    finally:
        safe_close(conn, discard=broken)


def ensure_job_status_column(conn):
    """Idempotently ensure the `job_status` enum and `jobs.status` column exist."""
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'job_status') THEN
                    CREATE TYPE job_status AS ENUM (
                      'review_pending',
                      'open_to_apply',
                      'applied',
                      'expired',
                      'not_eligible'
                    );
                  END IF;
                END
                $$;
                """
            )
            cur.execute(
                "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS status job_status NOT NULL DEFAULT 'review_pending';"
            )
        conn.commit()
    except Exception:
        safe_rollback(conn)
        raise


def get_job(conn, job_id):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM jobs WHERE id = %s;", (job_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def update_job(conn, job_id, update_fields, *, preserve_terminal_status: bool = False):
    if not update_fields:
        return None

    if "status" in update_fields:
        status_val = update_fields["status"]
        if status_val not in JOB_STATUSES:
            raise ValueError(f"Invalid job status: {status_val!r}. Expected one of {JOB_STATUSES}.")

    assignment_parts = []
    values = []
    for col, val in update_fields.items():
        if preserve_terminal_status and col == "status":
            assignment_parts.append(
                sql.SQL(
                    "status = CASE WHEN status IN ('applied'::job_status, 'expired'::job_status) "
                    "THEN status ELSE %s::job_status END"
                )
            )
        else:
            assignment_parts.append(sql.SQL("{} = %s").format(sql.Identifier(col)))
        values.append(val)

    assignments = sql.SQL(", ").join(assignment_parts)
    values.append(job_id)
    query = sql.SQL("UPDATE jobs SET {} WHERE id = %s RETURNING *;").format(assignments)

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, values)
            updated_job = cur.fetchone()
        conn.commit()
        return dict(updated_job) if updated_job else None
    except Exception:
        safe_rollback(conn)
        raise
