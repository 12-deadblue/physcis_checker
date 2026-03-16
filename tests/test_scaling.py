"""
tests/test_scaling.py
Tests for the persistent SQLite stores and AnalysisService.
Uses an in-memory SQLite database so tests never touch the filesystem.

Run:
    pytest tests/test_scaling.py -v
"""

import json
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def use_in_memory_db(monkeypatch):
    """
    Redirect all database calls to an in-memory SQLite database.
    Every test starts with a completely fresh database.
    Automatically applied to every test in this file.
    """
    import core.database as db_module

    # Override DB_URL before any test runs
    monkeypatch.setattr(db_module, "DB_URL", "sqlite:///:memory:")

    # Override _get_sqlite_path to return the in-memory path
    monkeypatch.setattr(db_module, "_get_sqlite_path", lambda: ":memory:")

    # We need a persistent connection for in-memory DB (it disappears when closed)
    # So we patch get_connection to always return the same connection
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    monkeypatch.setattr(db_module, "get_connection", lambda: conn)

    # Run migrations on this fresh connection
    from core.database import run_migrations
    run_migrations()

    yield conn
    conn.close()


@pytest.fixture
def sub_store():
    from core.stores import SQLiteSubscriptionStore
    return SQLiteSubscriptionStore()


@pytest.fixture
def job_store():
    from core.stores import SQLiteJobStore
    return SQLiteJobStore()


@pytest.fixture
def mock_celery_task():
    """Prevent Celery from actually trying to connect to Redis in tests."""
    with patch("services.analysis_service.run_physics_analysis") as mock_task:
        mock_task.delay = MagicMock(return_value=None)
        yield mock_task


@pytest.fixture
def analysis_service(job_store, mock_celery_task):
    from services.analysis_service import AnalysisService
    return AnalysisService(job_store=job_store)


# ── SQLiteSubscriptionStore ───────────────────────────────────────────────────

class TestSQLiteSubscriptionStore:

    def test_activate_persists_to_db(self, sub_store):
        sub_store.activate("token_1", "user_1", "monthly_premium")
        assert sub_store.is_active("token_1") is True

    def test_deactivate_sets_active_false(self, sub_store):
        sub_store.activate("token_1", "user_1", "monthly_premium")
        sub_store.deactivate("token_1")
        assert sub_store.is_active("token_1") is False

    def test_get_returns_full_record(self, sub_store):
        sub_store.activate("token_1", "user_1", "monthly_premium")
        record = sub_store.get("token_1")
        assert record["user_id"] == "user_1"
        assert record["subscription_id"] == "monthly_premium"
        assert record["active"] == 1

    def test_get_unknown_token_returns_none(self, sub_store):
        assert sub_store.get("nonexistent") is None

    def test_is_active_unknown_returns_false(self, sub_store):
        assert sub_store.is_active("nonexistent") is False

    def test_deactivate_unknown_token_does_not_raise(self, sub_store):
        sub_store.deactivate("nonexistent")  # should not raise

    def test_activate_twice_updates_record(self, sub_store):
        sub_store.activate("token_1", "user_1", "monthly_premium")
        sub_store.activate("token_1", "user_2", "annual_premium")
        record = sub_store.get("token_1")
        assert record["user_id"] == "user_2"
        assert record["subscription_id"] == "annual_premium"

    def test_multiple_tokens_are_independent(self, sub_store):
        sub_store.activate("token_1", "user_1", "monthly_premium")
        sub_store.activate("token_2", "user_2", "monthly_premium")
        sub_store.deactivate("token_1")
        assert sub_store.is_active("token_1") is False
        assert sub_store.is_active("token_2") is True

    def test_reactivate_after_deactivate(self, sub_store):
        sub_store.activate("token_1", "user_1", "monthly_premium")
        sub_store.deactivate("token_1")
        sub_store.activate("token_1", "user_1", "monthly_premium")
        assert sub_store.is_active("token_1") is True


# ── SQLiteJobStore ────────────────────────────────────────────────────────────

class TestSQLiteJobStore:

    def test_create_returns_pending_job(self, job_store):
        job = job_store.create("job_1", "user_1", "/tmp/video.mp4")
        assert job["id"] == "job_1"
        assert job["status"] == "pending"
        assert job["user_id"] == "user_1"

    def test_set_processing_updates_status(self, job_store):
        job_store.create("job_1", "user_1", "/tmp/video.mp4")
        job_store.set_processing("job_1")
        job = job_store.get("job_1")
        assert job["status"] == "processing"

    def test_set_done_stores_result(self, job_store):
        result = json.dumps({"verdict": "plausible", "anomalies": []})
        job_store.create("job_1", "user_1", "/tmp/video.mp4")
        job_store.set_done("job_1", result)
        job = job_store.get("job_1")
        assert job["status"] == "done"
        assert json.loads(job["result"])["verdict"] == "plausible"

    def test_set_failed_stores_error(self, job_store):
        job_store.create("job_1", "user_1", "/tmp/video.mp4")
        job_store.set_failed("job_1", "OpenCV could not read file")
        job = job_store.get("job_1")
        assert job["status"] == "failed"
        assert "OpenCV" in job["error"]

    def test_get_unknown_job_returns_none(self, job_store):
        assert job_store.get("nonexistent") is None

    def test_get_by_user_returns_all_jobs(self, job_store):
        job_store.create("job_1", "user_1", "/tmp/v1.mp4")
        job_store.create("job_2", "user_1", "/tmp/v2.mp4")
        job_store.create("job_3", "user_2", "/tmp/v3.mp4")
        jobs = job_store.get_by_user("user_1")
        assert len(jobs) == 2
        assert all(j["user_id"] == "user_1" for j in jobs)

    def test_get_by_user_respects_limit(self, job_store):
        for i in range(5):
            job_store.create(f"job_{i}", "user_1", f"/tmp/v{i}.mp4")
        jobs = job_store.get_by_user("user_1", limit=3)
        assert len(jobs) == 3

    def test_get_by_user_returns_newest_first(self, job_store):
        job_store.create("job_old", "user_1", "/tmp/v1.mp4")
        job_store.create("job_new", "user_1", "/tmp/v2.mp4")
        jobs = job_store.get_by_user("user_1")
        assert jobs[0]["id"] == "job_new"

    def test_status_lifecycle(self, job_store):
        job_store.create("job_1", "user_1", "/tmp/v.mp4")
        assert job_store.get("job_1")["status"] == "pending"
        job_store.set_processing("job_1")
        assert job_store.get("job_1")["status"] == "processing"
        job_store.set_done("job_1", json.dumps({"verdict": "plausible"}))
        assert job_store.get("job_1")["status"] == "done"


# ── AnalysisService ───────────────────────────────────────────────────────────

class TestAnalysisService:

    def test_submit_creates_job_and_queues_task(self, analysis_service, job_store, mock_celery_task):
        result = analysis_service.submit("user_1", "/tmp/video.mp4")
        assert "job_id" in result
        assert result["status"] == "pending"
        mock_celery_task.delay.assert_called_once()

    def test_submit_persists_job_to_db(self, analysis_service, job_store):
        result = analysis_service.submit("user_1", "/tmp/video.mp4")
        job = job_store.get(result["job_id"])
        assert job is not None
        assert job["user_id"] == "user_1"

    def test_get_status_returns_job_state(self, analysis_service, job_store):
        submitted = analysis_service.submit("user_1", "/tmp/video.mp4")
        job_id = submitted["job_id"]
        status = analysis_service.get_status(job_id, "user_1")
        assert status["status"] == "pending"
        assert status["job_id"] == job_id

    def test_get_status_wrong_user_returns_none(self, analysis_service):
        submitted = analysis_service.submit("user_1", "/tmp/video.mp4")
        result = analysis_service.get_status(submitted["job_id"], "user_2")
        assert result is None

    def test_get_status_unknown_job_returns_none(self, analysis_service):
        assert analysis_service.get_status("nonexistent", "user_1") is None

    def test_get_result_not_available_until_done(self, analysis_service):
        submitted = analysis_service.submit("user_1", "/tmp/video.mp4")
        result = analysis_service.get_result(submitted["job_id"], "user_1")
        assert result is None   # still pending

    def test_get_result_returns_data_when_done(self, analysis_service, job_store):
        submitted = analysis_service.submit("user_1", "/tmp/video.mp4")
        job_id = submitted["job_id"]
        payload = json.dumps({"verdict": "plausible", "anomalies": [], "forces": [], "scene": {}})
        job_store.set_done(job_id, payload)
        result = analysis_service.get_result(job_id, "user_1")
        assert result["result"]["verdict"] == "plausible"

    def test_get_history_returns_user_jobs(self, analysis_service):
        analysis_service.submit("user_1", "/tmp/v1.mp4")
        analysis_service.submit("user_1", "/tmp/v2.mp4")
        analysis_service.submit("user_2", "/tmp/v3.mp4")
        history = analysis_service.get_history("user_1")
        assert len(history) == 2

    def test_get_history_respects_limit(self, analysis_service):
        for i in range(10):
            analysis_service.submit("user_1", f"/tmp/v{i}.mp4")
        history = analysis_service.get_history("user_1", limit=5)
        assert len(history) == 5

    def test_submit_each_job_gets_unique_id(self, analysis_service):
        r1 = analysis_service.submit("user_1", "/tmp/v1.mp4")
        r2 = analysis_service.submit("user_1", "/tmp/v2.mp4")
        assert r1["job_id"] != r2["job_id"]
