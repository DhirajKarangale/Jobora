import os
import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

_ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))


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


def get_all_jobs(conn):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM jobs ORDER BY added_date DESC;")
        rows = cur.fetchall()
        return [dict(row) for row in rows] if rows else []


def get_job(conn, job_id):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM jobs WHERE id = %s;", (job_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def update_job(conn, job_id, update_fields):
    if not update_fields:
        return None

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


def delete_job(conn, job_id):
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE id = %s;", (job_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
