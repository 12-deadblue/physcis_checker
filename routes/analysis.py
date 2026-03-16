"""
routes/analysis.py
HTTP endpoints for video upload and analysis job management.

Routes:
    POST /analysis/upload       — upload video, get back job_id immediately
    GET  /analysis/status/:id   — poll for job progress
    GET  /analysis/result/:id   — get full result when done
    GET  /analysis/history      — list past jobs for this user
"""

import os
from flask import Blueprint, request, jsonify
from services.analysis_service import AnalysisService
from core.stores import SQLiteJobStore

analysis_bp = Blueprint("analysis", __name__, url_prefix="/analysis")

UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "/tmp/physics_checker_uploads")
ALLOWED_EXTENSIONS = {"mp4", "mov", "webm", "avi"}
MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", 500))

# Wire up the service — injectable for testing
_job_store = SQLiteJobStore()
_service   = AnalysisService(job_store=_job_store)


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def _get_user_id() -> str | None:
    """
    Placeholder — returns user_id from the request.
    Replace with real JWT auth middleware once auth routes are built.
    """
    return request.headers.get("X-User-Id")


@analysis_bp.route("/upload", methods=["POST"])
def upload():
    """
    Accepts a video file and queues it for physics analysis.
    Returns a job_id immediately — analysis runs in the background.

    Form data:
        video: the video file

    Response:
        { "job_id": "...", "status": "pending" }
    """
    user_id = _get_user_id()
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401

    if "video" not in request.files:
        return jsonify({"error": "No video file provided"}), 400

    file = request.files["video"]
    if not file.filename or not _allowed_file(file.filename):
        return jsonify({"error": f"Invalid file type. Allowed: {ALLOWED_EXTENSIONS}"}), 400

    # Save the file
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    import uuid
    ext = file.filename.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4()}.{ext}"
    video_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(video_path)

    result = _service.submit(user_id=user_id, video_path=video_path)
    return jsonify(result), 202   # 202 Accepted = processing has started


@analysis_bp.route("/status/<job_id>", methods=["GET"])
def status(job_id):
    """
    Returns the current status of an analysis job.
    Poll this every 2-3 seconds from the Kivy app until status == 'done'.

    Response:
        { "job_id": "...", "status": "pending|processing|done|failed", ... }
    """
    user_id = _get_user_id()
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401

    result = _service.get_status(job_id, user_id)
    if result is None:
        return jsonify({"error": "Job not found"}), 404

    return jsonify(result), 200


@analysis_bp.route("/result/<job_id>", methods=["GET"])
def result(job_id):
    """
    Returns the full physics analysis result for a completed job.
    Only available when status == 'done'.

    Response:
        {
          "job_id": "...",
          "status": "done",
          "result": {
            "scene":    { ... },
            "forces":   [ ... ],
            "anomalies": [ ... ],
            "verdict":  "plausible|suspect|impossible"
          }
        }
    """
    user_id = _get_user_id()
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401

    result = _service.get_result(job_id, user_id)
    if result is None:
        return jsonify({"error": "Result not available"}), 404

    return jsonify(result), 200


@analysis_bp.route("/history", methods=["GET"])
def history():
    """
    Returns the user's past analysis jobs, newest first.

    Query params:
        limit (optional, default 20)
    """
    user_id = _get_user_id()
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401

    limit = int(request.args.get("limit", 20))
    jobs  = _service.get_history(user_id, limit=limit)
    return jsonify({"jobs": jobs}), 200
