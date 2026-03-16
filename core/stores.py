"""
core/stores.py
Persistent store implementations backed by SQLite.
Same interfaces as the in-memory versions in app.py — drop-in replacements.

To swap to PostgreSQL: change DB_URL in .env. These classes stay identical.
"""

import logging
from datetime import datetime
from core.database import db

logger = logging.getLogger(__name__)


class SQLiteSubscriptionStore:
    """
    Persists subscription records to SQLite.
    Replaces the in-memory SubscriptionStore from app.py.

    Interface is identical — activate / deactivate / get / is_active.
    SubscriptionService never knows which store it's using.
    """

    def activate(self, purchase_token: str, user_id: str, subscription_id: str):
        with db() as conn:
            conn.execute("""
                INSERT INTO subscriptions (purchase_token, user_id, subscription_id, active, updated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(purchase_token) DO UPDATE SET
                    active       = 1,
                    subscription_id = excluded.subscription_id,
                    updated_at   = excluded.updated_at
            """, (purchase_token, user_id, subscription_id, datetime.utcnow().isoformat()))
        logger.info(f"Activated subscription for user {user_id}")

    def deactivate(self, purchase_token: str):
        with db() as conn:
            conn.execute("""
                UPDATE subscriptions
                SET active = 0, updated_at = ?
                WHERE purchase_token = ?
            """, (datetime.utcnow().isoformat(), purchase_token))
        logger.info(f"Deactivated: {purchase_token[:20]}...")

    def get(self, purchase_token: str) -> dict | None:
        with db() as conn:
            row = conn.execute("""
                SELECT * FROM subscriptions WHERE purchase_token = ?
            """, (purchase_token,)).fetchone()
        return dict(row) if row else None

    def is_active(self, purchase_token: str) -> bool:
        with db() as conn:
            row = conn.execute("""
                SELECT active FROM subscriptions WHERE purchase_token = ?
            """, (purchase_token,)).fetchone()
        return bool(row and row["active"])


class SQLiteJobStore:
    """
    Persists analysis job records to SQLite.
    Used by AnalysisService to track video analysis job state.

    Status lifecycle:
        pending → processing → done
                            → failed
    """

    def create(self, job_id: str, user_id: str, video_path: str) -> dict:
        now = datetime.utcnow().isoformat()
        with db() as conn:
            conn.execute("""
                INSERT INTO analysis_jobs
                    (id, user_id, status, video_path, created_at, updated_at)
                VALUES (?, ?, 'pending', ?, ?, ?)
            """, (job_id, user_id, video_path, now, now))
        return self.get(job_id)

    def set_processing(self, job_id: str):
        self._set_status(job_id, "processing")

    def set_done(self, job_id: str, result: str):
        """result is a JSON string of physics analysis output."""
        with db() as conn:
            conn.execute("""
                UPDATE analysis_jobs
                SET status = 'done', result = ?, updated_at = ?
                WHERE id = ?
            """, (result, datetime.utcnow().isoformat(), job_id))

    def set_failed(self, job_id: str, error: str):
        with db() as conn:
            conn.execute("""
                UPDATE analysis_jobs
                SET status = 'failed', error = ?, updated_at = ?
                WHERE id = ?
            """, (error, datetime.utcnow().isoformat(), job_id))

    def get(self, job_id: str) -> dict | None:
        with db() as conn:
            row = conn.execute("""
                SELECT * FROM analysis_jobs WHERE id = ?
            """, (job_id,)).fetchone()
        return dict(row) if row else None

    def get_by_user(self, user_id: str, limit: int = 20) -> list[dict]:
        with db() as conn:
            rows = conn.execute("""
                SELECT * FROM analysis_jobs
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            """, (user_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def _set_status(self, job_id: str, status: str):
        with db() as conn:
            conn.execute("""
                UPDATE analysis_jobs
                SET status = ?, updated_at = ?
                WHERE id = ?
            """, (status, datetime.utcnow().isoformat(), job_id))
