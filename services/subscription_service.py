"""
services/subscription_service.py
Same logic as the SubscriptionService in app.py — now uses SQLiteSubscriptionStore.
Drop this file in and update app.py to import from here.
"""

import logging
from core.stores import SQLiteSubscriptionStore
from app import GooglePlayVerifier, NotificationDecoder

logger = logging.getLogger(__name__)


class SubscriptionService:
    """
    Coordinates Google Play verification with persistent SQLite storage.
    Identical interface to the original — routes don't change at all.
    """

    def __init__(self, store: SQLiteSubscriptionStore, verifier: GooglePlayVerifier):
        self.store = store
        self.verifier = verifier
        self.decoder = NotificationDecoder()

    def handle_webhook(self, raw_body: dict) -> tuple[str, int]:
        notification = self.decoder.decode(raw_body)
        if not notification:
            return "Could not decode message", 400

        event = self.decoder.extract_subscription_event(notification)
        if not event:
            return "ignored", 200

        purchase_token    = event.get("purchaseToken")
        subscription_id   = event.get("subscriptionId")
        notification_type = event.get("notificationType")

        if self.decoder.is_activating(notification_type):
            self.store.activate(purchase_token, user_id="unknown", subscription_id=subscription_id)
        elif self.decoder.is_deactivating(notification_type):
            self.store.deactivate(purchase_token)
        else:
            logger.info(f"Unhandled notification type: {notification_type}")

        return "ok", 200

    def verify_purchase(self, purchase_token: str, subscription_id: str, user_id: str) -> dict:
        result = self.verifier.verify(purchase_token, subscription_id)
        if not result:
            return {"active": False, "error": "Could not verify with Google"}

        state = result.get("subscriptionState")
        is_active = state == "SUBSCRIPTION_STATE_ACTIVE"

        if is_active:
            self.store.activate(purchase_token, user_id, subscription_id)

        return {"active": is_active, "state": state, "user_id": user_id}

    def check_status(self, purchase_token: str) -> dict:
        active = self.store.is_active(purchase_token)
        sub = self.store.get(purchase_token)
        return {
            "active":  active,
            "user_id": sub["user_id"] if sub else None,
        }
