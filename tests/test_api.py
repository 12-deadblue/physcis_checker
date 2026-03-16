"""
JSON / API tests — physics_checker backend
Tests the full HTTP layer using Flask's built-in test client.
Every request and response is real JSON — no mocking of routes.
Only the external Google API call is mocked.

Run:
    pytest tests/ -v
"""

import json
import base64
import pytest
from unittest.mock import MagicMock, patch

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import (
    SubscriptionStore,
    GooglePlayVerifier,
    SubscriptionService,
    create_app,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def mock_verifier():
    return MagicMock(spec=GooglePlayVerifier)


@pytest.fixture
def app(mock_verifier):
    """
    Full Flask app wired with a real store and a mock verifier.
    Each test gets a clean store so state never leaks between tests.
    """
    store   = SubscriptionStore()
    service = SubscriptionService(store=store, verifier=mock_verifier)
    flask_app = create_app(service)
    flask_app.config["TESTING"] = True
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


def make_pubsub_body(inner_payload: dict) -> dict:
    encoded = base64.b64encode(
        json.dumps(inner_payload).encode("utf-8")
    ).decode("utf-8")
    return {"message": {"data": encoded}}


def post_json(client, url, payload):
    return client.post(
        url,
        data=json.dumps(payload),
        content_type="application/json",
    )


def get_json(client, url, params=None):
    if params:
        query = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"{url}?{query}"
    return client.get(url)


# ── GET /health ───────────────────────────────────────────────────────────────

class TestHealth:

    def test_returns_200(self, client):
        res = get_json(client, "/health")
        assert res.status_code == 200

    def test_returns_ok_status(self, client):
        res = get_json(client, "/health")
        body = res.get_json()
        assert body["status"] == "ok"


# ── POST /subscription/verify ─────────────────────────────────────────────────

class TestVerifyEndpoint:

    def test_valid_active_subscription_returns_200(self, client, mock_verifier):
        mock_verifier.verify.return_value = {
            "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"
        }
        res = post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        assert res.status_code == 200
        body = res.get_json()
        assert body["active"] is True
        assert body["user_id"] == "user_1"

    def test_inactive_subscription_returns_400(self, client, mock_verifier):
        mock_verifier.verify.return_value = {
            "subscriptionState": "SUBSCRIPTION_STATE_CANCELED"
        }
        res = post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        assert res.status_code == 400
        body = res.get_json()
        assert body["active"] is False

    def test_google_unreachable_returns_400(self, client, mock_verifier):
        mock_verifier.verify.return_value = None
        res = post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        assert res.status_code == 400
        body = res.get_json()
        assert body["active"] is False
        assert "error" in body

    def test_missing_purchase_token_returns_400(self, client):
        res = post_json(client, "/subscription/verify", {
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        assert res.status_code == 400
        body = res.get_json()
        assert "error" in body

    def test_missing_user_id_returns_400(self, client):
        res = post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
        })
        assert res.status_code == 400

    def test_missing_subscription_id_returns_400(self, client):
        res = post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "user_id": "user_1",
        })
        assert res.status_code == 400

    def test_empty_body_returns_400(self, client):
        res = post_json(client, "/subscription/verify", {})
        assert res.status_code == 400

    def test_non_json_body_returns_400(self, client):
        res = client.post("/subscription/verify", data="not json", content_type="text/plain")
        assert res.status_code == 400

    def test_response_contains_state_field(self, client, mock_verifier):
        mock_verifier.verify.return_value = {
            "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"
        }
        res = post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        body = res.get_json()
        assert "state" in body
        assert body["state"] == "SUBSCRIPTION_STATE_ACTIVE"


# ── GET /subscription/status ──────────────────────────────────────────────────

class TestStatusEndpoint:

    def test_active_subscription_returns_active_true(self, client, mock_verifier):
        # First activate via verify
        mock_verifier.verify.return_value = {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"}
        post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        # Now check status
        res = get_json(client, "/subscription/status", {"purchase_token": "token_abc"})
        assert res.status_code == 200
        body = res.get_json()
        assert body["active"] is True
        assert body["user_id"] == "user_1"

    def test_unknown_token_returns_active_false(self, client):
        res = get_json(client, "/subscription/status", {"purchase_token": "unknown_token"})
        assert res.status_code == 200
        body = res.get_json()
        assert body["active"] is False

    def test_missing_purchase_token_returns_400(self, client):
        res = get_json(client, "/subscription/status")
        assert res.status_code == 400
        body = res.get_json()
        assert "error" in body

    def test_response_shape(self, client):
        res = get_json(client, "/subscription/status", {"purchase_token": "any_token"})
        body = res.get_json()
        assert "active" in body
        assert "user_id" in body


# ── POST /webhook/google-play ─────────────────────────────────────────────────

class TestWebhookEndpoint:

    def test_purchase_event_returns_200(self, client):
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 4,
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        res = post_json(client, "/webhook/google-play", body)
        assert res.status_code == 200

    def test_purchase_event_activates_subscription(self, client, mock_verifier):
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 4,
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        post_json(client, "/webhook/google-play", body)
        # Confirm via status endpoint
        res = get_json(client, "/subscription/status", {"purchase_token": "token_abc"})
        assert res.get_json()["active"] is True

    def test_cancellation_event_deactivates_subscription(self, client, mock_verifier):
        # First activate
        mock_verifier.verify.return_value = {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"}
        post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        # Then cancel via webhook
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 3,
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        post_json(client, "/webhook/google-play", body)
        # Confirm deactivated
        res = get_json(client, "/subscription/status", {"purchase_token": "token_abc"})
        assert res.get_json()["active"] is False

    def test_expiry_event_deactivates_subscription(self, client, mock_verifier):
        mock_verifier.verify.return_value = {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"}
        post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 12,
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        post_json(client, "/webhook/google-play", body)
        res = get_json(client, "/subscription/status", {"purchase_token": "token_abc"})
        assert res.get_json()["active"] is False

    def test_renewal_event_keeps_subscription_active(self, client, mock_verifier):
        mock_verifier.verify.return_value = {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"}
        post_json(client, "/subscription/verify", {
            "purchase_token": "token_abc",
            "subscription_id": "monthly_premium",
            "user_id": "user_1",
        })
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 2,
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        post_json(client, "/webhook/google-play", body)
        res = get_json(client, "/subscription/status", {"purchase_token": "token_abc"})
        assert res.get_json()["active"] is True

    def test_test_ping_returns_200(self, client):
        body = make_pubsub_body({"version": "1.0", "packageName": "com.test.app"})
        res = post_json(client, "/webhook/google-play", body)
        assert res.status_code == 200
        assert res.get_json()["status"] == "ignored"

    def test_malformed_body_returns_400(self, client):
        res = post_json(client, "/webhook/google-play", {"junk": "data"})
        assert res.status_code == 400

    def test_empty_body_returns_400(self, client):
        res = client.post("/webhook/google-play", data="", content_type="application/json")
        assert res.status_code == 400

    def test_response_has_status_field(self, client):
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 4,
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        res = post_json(client, "/webhook/google-play", body)
        body = res.get_json()
        assert "status" in body
