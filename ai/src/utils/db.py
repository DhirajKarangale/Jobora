import os
import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

_ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))

JOB_STATUSES = ("review_pending", "open_to_apply", "applied", "expired", "not_eligible")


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
        conn.rollback()
        raise


def init_db():
    load_dotenv(_ENV_PATH)
    load_dotenv()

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
    }
    if db_sslmode:
        connect_kwargs["sslmode"] = db_sslmode

    return psycopg2.connect(**connect_kwargs)


def get_job(conn, job_id):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM jobs WHERE id = %s;", (job_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def update_job(conn, job_id, update_fields):
    if not update_fields:
        return None

    if "status" in update_fields:
        status_val = update_fields["status"]
        if status_val not in JOB_STATUSES:
            raise ValueError(f"Invalid job status: {status_val!r}. Expected one of {JOB_STATUSES}.")

    assignments = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(col)) for col in update_fields.keys()
    )
    values = list(update_fields.values()) + [job_id]
    query = sql.SQL("UPDATE jobs SET {} WHERE id = %s RETURNING *;").format(assignments)

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, values)
            updated_job = cur.fetchone()
        conn.commit()
        return dict(updated_job) if updated_job else None
    except Exception:
        conn.rollback()
        raise
