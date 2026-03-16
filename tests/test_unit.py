"""
Unit tests — physics_checker backend
Tests each class in isolation using mocks. No real HTTP, no real Google API.

Run:
    pip install pytest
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
    NotificationDecoder,
    SubscriptionService,
    create_app,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def store():
    """Fresh empty store for each test."""
    return SubscriptionStore()


@pytest.fixture
def mock_verifier():
    """A verifier that never calls Google — we control what it returns."""
    return MagicMock(spec=GooglePlayVerifier)


@pytest.fixture
def decoder():
    return NotificationDecoder()


@pytest.fixture
def service(store, mock_verifier):
    return SubscriptionService(store=store, verifier=mock_verifier)


def make_pubsub_body(inner_payload: dict) -> dict:
    """
    Wraps a notification dict in the Pub/Sub envelope Google actually sends.
    Reused by multiple tests.
    """
    encoded = base64.b64encode(
        json.dumps(inner_payload).encode("utf-8")
    ).decode("utf-8")
    return {"message": {"data": encoded}}


# ── SubscriptionStore ─────────────────────────────────────────────────────────

class TestSubscriptionStore:

    def test_activate_stores_record(self, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        assert store.is_active("token_abc") is True

    def test_deactivate_sets_active_false(self, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        store.deactivate("token_abc")
        assert store.is_active("token_abc") is False

    def test_get_returns_full_record(self, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        record = store.get("token_abc")
        assert record["user_id"] == "user_1"
        assert record["subscription_id"] == "monthly_premium"
        assert record["active"] is True

    def test_get_unknown_token_returns_none(self, store):
        assert store.get("nonexistent_token") is None

    def test_is_active_unknown_token_returns_false(self, store):
        assert store.is_active("nonexistent_token") is False

    def test_deactivate_unknown_token_does_not_raise(self, store):
        # Should silently do nothing, not crash
        store.deactivate("nonexistent_token")

    def test_activate_twice_overwrites(self, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        store.activate("token_abc", "user_2", "annual_premium")
        record = store.get("token_abc")
        assert record["user_id"] == "user_2"

    def test_multiple_tokens_are_independent(self, store):
        store.activate("token_1", "user_1", "monthly_premium")
        store.activate("token_2", "user_2", "monthly_premium")
        store.deactivate("token_1")
        assert store.is_active("token_1") is False
        assert store.is_active("token_2") is True


# ── NotificationDecoder ───────────────────────────────────────────────────────

class TestNotificationDecoder:

    def test_decode_valid_pubsub_message(self, decoder):
        inner = {"subscriptionNotification": {"notificationType": 4}}
        body = make_pubsub_body(inner)
        result = decoder.decode(body)
        assert result == inner

    def test_decode_missing_message_key_returns_none(self, decoder):
        assert decoder.decode({}) is None

    def test_decode_invalid_base64_returns_none(self, decoder):
        body = {"message": {"data": "!!!not_valid_base64!!!"}}
        assert decoder.decode(body) is None

    def test_decode_non_json_content_returns_none(self, decoder):
        encoded = base64.b64encode(b"this is not json").decode()
        body = {"message": {"data": encoded}}
        assert decoder.decode(body) is None

    def test_extract_subscription_event_present(self, decoder):
        notification = {"subscriptionNotification": {"notificationType": 4, "purchaseToken": "tok"}}
        event = decoder.extract_subscription_event(notification)
        assert event["notificationType"] == 4

    def test_extract_subscription_event_missing_returns_none(self, decoder):
        # e.g. a test ping from Google that has no subscriptionNotification
        notification = {"version": "1.0", "packageName": "com.test.app"}
        assert decoder.extract_subscription_event(notification) is None

    def test_is_activating_purchased(self, decoder):
        assert decoder.is_activating(4) is True   # PURCHASED

    def test_is_activating_renewed(self, decoder):
        assert decoder.is_activating(2) is True    # RENEWED

    def test_is_activating_recovered(self, decoder):
        assert decoder.is_activating(1) is True    # RECOVERED

    def test_is_activating_restarted(self, decoder):
        assert decoder.is_activating(7) is True    # RESTARTED

    def test_is_deactivating_cancelled(self, decoder):
        assert decoder.is_deactivating(3) is True  # CANCELLED

    def test_is_deactivating_expired(self, decoder):
        assert decoder.is_deactivating(12) is True # EXPIRED

    def test_is_deactivating_paused(self, decoder):
        assert decoder.is_deactivating(13) is True # PAUSED

    def test_unknown_type_is_neither(self, decoder):
        assert decoder.is_activating(99) is False
        assert decoder.is_deactivating(99) is False


# ── SubscriptionService ───────────────────────────────────────────────────────

class TestSubscriptionService:

    # verify_purchase ──────────────────────────────────────────────────────────

    def test_verify_purchase_active_subscription(self, service, store, mock_verifier):
        mock_verifier.verify.return_value = {
            "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE"
        }
        result = service.verify_purchase("token_abc", "monthly_premium", "user_1")
        assert result["active"] is True
        assert result["user_id"] == "user_1"
        assert store.is_active("token_abc") is True

    def test_verify_purchase_inactive_subscription(self, service, store, mock_verifier):
        mock_verifier.verify.return_value = {
            "subscriptionState": "SUBSCRIPTION_STATE_CANCELED"
        }
        result = service.verify_purchase("token_abc", "monthly_premium", "user_1")
        assert result["active"] is False
        assert store.is_active("token_abc") is False

    def test_verify_purchase_google_unreachable(self, service, mock_verifier):
        mock_verifier.verify.return_value = None
        result = service.verify_purchase("token_abc", "monthly_premium", "user_1")
        assert result["active"] is False
        assert "error" in result

    # check_status ─────────────────────────────────────────────────────────────

    def test_check_status_active_user(self, service, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        result = service.check_status("token_abc")
        assert result["active"] is True
        assert result["user_id"] == "user_1"

    def test_check_status_unknown_token(self, service):
        result = service.check_status("nonexistent_token")
        assert result["active"] is False
        assert result["user_id"] is None

    def test_check_status_deactivated_user(self, service, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        store.deactivate("token_abc")
        result = service.check_status("token_abc")
        assert result["active"] is False

    # handle_webhook ───────────────────────────────────────────────────────────

    def test_webhook_purchase_activates_subscription(self, service, store):
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 4,   # PURCHASED
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        message, status = service.handle_webhook(body)
        assert status == 200
        assert store.is_active("token_abc") is True

    def test_webhook_renewal_keeps_subscription_active(self, service, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 2,   # RENEWED
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        message, status = service.handle_webhook(body)
        assert status == 200
        assert store.is_active("token_abc") is True

    def test_webhook_cancellation_deactivates_subscription(self, service, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 3,   # CANCELLED
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        message, status = service.handle_webhook(body)
        assert status == 200
        assert store.is_active("token_abc") is False

    def test_webhook_expiry_deactivates_subscription(self, service, store):
        store.activate("token_abc", "user_1", "monthly_premium")
        body = make_pubsub_body({
            "subscriptionNotification": {
                "notificationType": 12,  # EXPIRED
                "purchaseToken": "token_abc",
                "subscriptionId": "monthly_premium",
            }
        })
        message, status = service.handle_webhook(body)
        assert status == 200
        assert store.is_active("token_abc") is False

    def test_webhook_test_ping_is_ignored(self, service):
        # Google sends a test ping with no subscriptionNotification
        body = make_pubsub_body({"version": "1.0", "packageName": "com.test.app"})
        message, status = service.handle_webhook(body)
        assert status == 200
        assert message == "ignored"

    def test_webhook_malformed_body_returns_400(self, service):
        message, status = service.handle_webhook({"bad": "data"})
        assert status == 400

    def test_webhook_empty_body_returns_400(self, service):
        message, status = service.handle_webhook({})
        assert status == 400
