"""
core/database.py
Manages the SQLite database connection and schema.
Swap to PostgreSQL later by changing DB_URL in .env — nothing else changes.

SQLite  → development / single server
PostgreSQL → production / multiple servers (just change the URL)
"""

import os
import sqlite3
import logging
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

# Default to SQLite in the project folder.
# Override with DB_URL=postgresql://user:pass@host/dbname in .env for Postgres.
DB_URL = os.getenv("DB_URL", "sqlite:///physics_checker.db")


def _get_sqlite_path() -> str:
    """Extract the file path from a sqlite:/// URL."""
    return DB_URL.replace("sqlite:///", "")


def get_connection() -> sqlite3.Connection:
    """
    Returns a raw SQLite connection.
    When you switch to PostgreSQL, replace this function body with:
        import psycopg2
        return psycopg2.connect(DB_URL)
    Everything above this function stays the same.
    """
    path = _get_sqlite_path()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row   # rows behave like dicts: row["user_id"]
    conn.execute("PRAGMA journal_mode=WAL")  # allows concurrent reads + writes
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    """
    Context manager for database access. Automatically commits or rolls back.

    Usage:
        with db() as conn:
            conn.execute("INSERT INTO ...")
    """
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def run_migrations():
    """
    Creates all tables if they don't exist.
    Run this once on startup — it is safe to call multiple times.
    Add new tables here as the project grows.
    """
    with db() as conn:
        conn.executescript("""

            -- Users
            CREATE TABLE IF NOT EXISTS users (
                id          TEXT PRIMARY KEY,
                email       TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                is_active   INTEGER NOT NULL DEFAULT 1
            );

            -- Subscriptions
            CREATE TABLE IF NOT EXISTS subscriptions (
                purchase_token  TEXT PRIMARY KEY,
                user_id         TEXT NOT NULL,
                subscription_id TEXT NOT NULL,
                active          INTEGER NOT NULL DEFAULT 0,
                state           TEXT,
                updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            -- Analysis jobs
            CREATE TABLE IF NOT EXISTS analysis_jobs (
                id          TEXT PRIMARY KEY,
                user_id     TEXT NOT NULL,
                status      TEXT NOT NULL DEFAULT 'pending',
                video_path  TEXT,
                result      TEXT,           -- JSON blob of physics results
                error       TEXT,
                created_at  TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            -- Indexes for common queries
            CREATE INDEX IF NOT EXISTS idx_subscriptions_user
                ON subscriptions(user_id);

            CREATE INDEX IF NOT EXISTS idx_jobs_user
                ON analysis_jobs(user_id);

            CREATE INDEX IF NOT EXISTS idx_jobs_status
                ON analysis_jobs(status);

        """)
    logger.info("Database migrations complete")
