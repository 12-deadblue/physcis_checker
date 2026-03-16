"""
services/analysis_service.py
Handles video upload, job queuing, and result retrieval.

The route calls submit() and gets back a job_id immediately.
The actual physics analysis runs in the background via Celery.
The app polls get_status() until the job is done.
"""

import uuid
import logging
from core.stores import SQLiteJobStore
from core.worker import run_physics_analysis

logger = logging.getLogger(__name__)


class AnalysisService:
    """
    Manages the lifecycle of a physics analysis job.

    submit()      → save video, create job record, enqueue Celery task
    get_status()  → return current job state (pending / processing / done / failed)
    get_result()  → return full result if done
    get_history() → return all jobs for a user
    """

    def __init__(self, job_store: SQLiteJobStore):
        self.job_store = job_store

    def submit(self, user_id: str, video_path: str) -> dict:
        """
        Accepts a video and queues it for analysis.
        Returns immediately with a job_id — does NOT wait for analysis.

        Args:
            user_id:    the authenticated user submitting the video
            video_path: path where the video has already been saved

        Returns:
            { "job_id": "...", "status": "pending" }
        """
        job_id = str(uuid.uuid4())

        # Create the database record first
        job = self.job_store.create(job_id, user_id, video_path)

        # Enqueue the Celery task — returns immediately, runs in background
        run_physics_analysis.delay(job_id, video_path, user_id)

        logger.info(f"Job {job_id} queued for user {user_id}")
        return {"job_id": job_id, "status": "pending"}

    def get_status(self, job_id: str, user_id: str) -> dict | None:
        """
        Returns the current status of a job.
        Returns None if the job doesn't exist or belongs to a different user.

        Status values: pending | processing | done | failed
        """
        job = self.job_store.get(job_id)
        if not job or job["user_id"] != user_id:
            return None

        return {
            "job_id":     job["id"],
            "status":     job["status"],
            "created_at": job["created_at"],
            "updated_at": job["updated_at"],
        }

    def get_result(self, job_id: str, user_id: str) -> dict | None:
        """
        Returns the full analysis result for a completed job.
        Returns None if not found, not owned by user, or not yet done.
        """
        import json

        job = self.job_store.get(job_id)
        if not job or job["user_id"] != user_id:
            return None

        if job["status"] != "done":
            return None

        result = json.loads(job["result"]) if job["result"] else {}
        return {
            "job_id":  job["id"],
            "status":  job["status"],
            "result":  result,
        }

    def get_history(self, user_id: str, limit: int = 20) -> list[dict]:
        """
        Returns recent analysis jobs for a user, newest first.
        Does not include full result payloads — just status and metadata.
        """
        jobs = self.job_store.get_by_user(user_id, limit=limit)
        return [
            {
                "job_id":     j["id"],
                "status":     j["status"],
                "created_at": j["created_at"],
            }
            for j in jobs
        ]
