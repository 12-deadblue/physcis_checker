"""
core/worker.py
Celery worker configuration and task definitions.

Celery runs as a SEPARATE PROCESS from Flask.
Flask puts jobs onto the queue. Celery picks them up and runs the physics engine.
They communicate through Redis — Flask never waits for the analysis to finish.

Start the worker:
    celery -A core.worker worker --loglevel=info

Start Redis (required):
    # Using Docker (easiest):
    docker run -d -p 6379:6379 redis:alpine

    # Or install locally on Ubuntu:
    sudo apt install redis-server && sudo systemctl start redis
"""

import os
import json
import logging
from celery import Celery
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

# Redis URL — override with REDIS_URL in .env for a remote Redis instance
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Create the Celery app
# broker  = where tasks are sent (Redis queue)
# backend = where results are stored (Redis again)
celery_app = Celery(
    "physics_checker",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,

    # Retry failed tasks up to 3 times with 60s delay
    task_acks_late=True,
    task_reject_on_worker_lost=True,

    # Route slow video analysis to a dedicated queue
    # so fast API tasks aren't blocked by long video jobs
    task_routes={
        "core.worker.run_physics_analysis": {"queue": "analysis"},
    },
)


# ── Tasks ─────────────────────────────────────────────────────────────────────

@celery_app.task(
    bind=True,
    name="core.worker.run_physics_analysis",
    max_retries=3,
    default_retry_delay=60,
)
def run_physics_analysis(self, job_id: str, video_path: str, user_id: str):
    """
    Main background task — runs the full physics analysis pipeline on a video.

    Called by AnalysisService.submit(). Never called directly from a route.
    Updates job status in the database as it progresses.

    Args:
        job_id:     UUID of the analysis_jobs record
        video_path: path to the uploaded video file
        user_id:    for logging and quota tracking
    """

    # Import here to avoid circular imports and heavy loading at startup
    from core.stores import SQLiteJobStore
    from core.database import run_migrations

    run_migrations()
    job_store = SQLiteJobStore()

    try:
        logger.info(f"[{job_id}] Starting analysis for user {user_id}")
        job_store.set_processing(job_id)

        # ── Step 1: Detect scene objects ─────────────────────────────────
        logger.info(f"[{job_id}] Step 1/3 — scene detection")
        scene = _detect_scene(video_path)

        # ── Step 2: Build force baseline ─────────────────────────────────
        logger.info(f"[{job_id}] Step 2/3 — force mapping")
        forces = _build_force_baseline(scene)

        # ── Step 3: Check for anomalies ───────────────────────────────────
        logger.info(f"[{job_id}] Step 3/3 — anomaly check")
        anomalies = _check_anomalies(video_path, forces)

        result = {
            "scene": scene,
            "forces": forces,
            "anomalies": anomalies,
            "verdict": _overall_verdict(anomalies),
        }

        job_store.set_done(job_id, json.dumps(result))
        logger.info(f"[{job_id}] Analysis complete — {len(anomalies)} anomalies found")
        return result

    except Exception as exc:
        logger.error(f"[{job_id}] Analysis failed: {exc}")
        job_store.set_failed(job_id, str(exc))

        # Retry automatically up to max_retries times
        raise self.retry(exc=exc)


# ── Physics engine stubs ──────────────────────────────────────────────────────
# These call into core/physics/ — replace stub bodies with real implementations.
# Keeping them as separate functions makes them individually testable.

def _detect_scene(video_path: str) -> dict:
    """
    Detect objects, environment, and conditions from the video.
    Calls core/physics/detector.py (YOLOv8 + OpenCV).

    Returns a scene dict — same structure as the demo in the UI:
        { "objects": ["car", "person"], "environment": "outdoor", ... }
    """
    # TODO: replace with real detector
    # from core.physics.detector import SceneDetector
    # return SceneDetector().detect(video_path)
    return {
        "objects": ["person", "car"],
        "environment": "outdoor",
        "lighting": "daytime",
        "altitude": "ground_level",
    }


def _build_force_baseline(scene: dict) -> list[dict]:
    """
    Build the list of applicable physical forces based on detected scene.
    Calls core/physics/forces.py.

    Returns a list of force dicts:
        [{ "name": "gravity", "value": 9.81, "unit": "m/s²", ... }]
    """
    # TODO: replace with real force mapper
    # from core.physics.forces import ForceMapper
    # return ForceMapper().build(scene)
    forces = [
        {"name": "gravity",         "value": 9.81,  "unit": "m/s²",    "applies_to": "all"},
        {"name": "air_resistance",  "value": 1.225, "unit": "kg/m³",   "applies_to": "moving objects"},
        {"name": "inertia",         "value": None,  "unit": "kg",      "applies_to": "rigid objects"},
    ]
    if "liquid" in scene.get("objects", []):
        forces.append({"name": "fluid_dynamics", "value": None, "unit": None, "applies_to": "liquid"})
    return forces


def _check_anomalies(video_path: str, forces: list[dict]) -> list[dict]:
    """
    Frame-by-frame physics anomaly detection.
    Calls core/physics/checker.py.

    Returns a list of anomaly dicts, empty if video is physically plausible.
    """
    # TODO: replace with real checker
    # from core.physics.checker import AnomalyChecker
    # return AnomalyChecker().check(video_path, forces)
    return []


def _overall_verdict(anomalies: list[dict]) -> str:
    """Summarise the result for display."""
    if not anomalies:
        return "plausible"
    high = [a for a in anomalies if a.get("severity") == "high"]
    return "impossible" if high else "suspect"
