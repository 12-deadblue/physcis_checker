"""
Physics Checker App — Google Play subscription backend
Refactored with encapsulated classes so each part can be swapped independently.

Install dependencies:
    pip install flask google-auth google-api-python-client requests python-dotenv

Run locally:
    python app.py

Expose to internet for testing:
    ngrok http 5000
"""

import os
import json
import base64
import logging
from dotenv import load_dotenv

from flask import Flask, request, jsonify
from google.oauth2 import service_account
from googleapiclient.discovery import build

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ── 1. Subscription Store ────────────────────────────────────────────────────
# Responsible for: storing and retrieving subscription state.
# To swap to SQLite or PostgreSQL later, only change this class.

class SubscriptionStore:
    """
    In-memory store for subscription records.
    Replace the internal dict with a database call when ready —
    the interface (activate / deactivate / get / is_active) stays the same.
    """

    def __init__(self):
        self._store = {}

    def activate(self, purchase_token: str, user_id: str, subscription_id: str):
        self._store[purchase_token] = {
            "user_id": user_id,
            "subscription_id": subscription_id,
            "active": True,
        }
        logger.info(f"Activated subscription for user {user_id}")

    def deactivate(self, purchase_token: str):
        if purchase_token in self._store:
            self._store[purchase_token]["active"] = False
            logger.info(f"Deactivated: {purchase_token[:20]}...")

    def get(self, purchase_token: str) -> dict | None:
        return self._store.get(purchase_token)

    def is_active(self, purchase_token: str) -> bool:
        sub = self._store.get(purchase_token)
        return bool(sub and sub.get("active"))


# ── 2. Google Play Verifier ──────────────────────────────────────────────────
# Responsible for: talking to the Google Play Developer API.
# To support another platform later (e.g. Apple App Store), just add an
# AppStoreVerifier class with the same verify() / is_active() interface.

class GooglePlayVerifier:
    """
    Verifies subscription tokens against the Google Play Developer API.
    Requires a service account JSON with Android Publisher permissions.
    """

    def __init__(self, package_name: str, service_account_path: str):
        self.package_name = package_name
        self.service_account_path = service_account_path

    def _build_service(self):
        credentials = service_account.Credentials.from_service_account_file(
            self.service_account_path,
            scopes=["https://www.googleapis.com/auth/androidpublisher"]
        )
        return build("androidpublisher", "v3", credentials=credentials)

    def verify(self, purchase_token: str, subscription_id: str) -> dict | None:
        """
        Returns the raw subscription object from Google, or None if it fails.
        The caller decides what to do with the result.
        """
        try:
            service = self._build_service()
            result = service.purchases().subscriptionsv2().get(
                packageName=self.package_name,
                token=purchase_token
            ).execute()
            logger.info(f"Google Play state: {result.get('subscriptionState')}")
            return result
        except Exception as e:
            logger.error(f"Google Play verification failed: {e}")
            return None

    def is_active(self, purchase_token: str, subscription_id: str) -> bool:
        result = self.verify(purchase_token, subscription_id)
        return result is not None and result.get("subscriptionState") == "SUBSCRIPTION_STATE_ACTIVE"


# ── 3. Notification Decoder ──────────────────────────────────────────────────
# Responsible for: unpacking Google's Pub/Sub webhook envelope.
# Isolated here so it's easy to test with mock payloads without a real server.

class NotificationDecoder:
    """
    Decodes the base64-encoded Pub/Sub message Google sends to your webhook.
    """

    # Notification type codes from Google Play
    ACTIVE_TYPES   = {1, 2, 4, 7}   # recovered, renewed, purchased, restarted
    INACTIVE_TYPES = {3, 5, 12, 13}  # cancelled, on_hold, expired, paused

    def decode(self, raw_body: dict) -> dict | None:
        """
        Decodes the outer Pub/Sub envelope.
        Returns the inner notification dict, or None if malformed.
        """
        try:
            encoded = raw_body["message"]["data"]
            decoded = base64.b64decode(encoded).decode("utf-8")
            return json.loads(decoded)
        except Exception as e:
            logger.error(f"Failed to decode Pub/Sub message: {e}")
            return None

    def extract_subscription_event(self, notification: dict) -> dict | None:
        """
        Pulls the subscriptionNotification block out of the decoded payload.
        Returns None if this isn't a subscription event (e.g. a test ping).
        """
        return notification.get("subscriptionNotification")

    def is_activating(self, notification_type: int) -> bool:
        return notification_type in self.ACTIVE_TYPES

    def is_deactivating(self, notification_type: int) -> bool:
        return notification_type in self.INACTIVE_TYPES


# ── 4. Subscription Service ──────────────────────────────────────────────────
# Responsible for: orchestrating the verifier and store together.
# This is the single entry point for all subscription business logic.
# Routes call this — they never touch the store or verifier directly.

class SubscriptionService:
    """
    Coordinates verification and storage.
    Swap the store or verifier without touching this class or the routes.
    """

    def __init__(self, store: SubscriptionStore, verifier: GooglePlayVerifier):
        self.store = store
        self.verifier = verifier
        self.decoder = NotificationDecoder()

    def handle_webhook(self, raw_body: dict) -> tuple[str, int]:
        """
        Processes an incoming Google Play webhook notification.
        Returns a (message, http_status) tuple for the route to send back.
        """
        notification = self.decoder.decode(raw_body)
        if not notification:
            return "Could not decode message", 400

        event = self.decoder.extract_subscription_event(notification)
        if not event:
            logger.info("Not a subscription event — ignoring")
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
        """
        Verifies a new purchase with Google and activates it in the store.
        Returns a result dict the route can send as JSON.
        """
        result = self.verifier.verify(purchase_token, subscription_id)
        if not result:
            return {"active": False, "error": "Could not verify with Google"}

        state = result.get("subscriptionState")
        is_active = state == "SUBSCRIPTION_STATE_ACTIVE"

        if is_active:
            self.store.activate(purchase_token, user_id, subscription_id)

        return {"active": is_active, "state": state, "user_id": user_id}

    def check_status(self, purchase_token: str) -> dict:
        """
        Returns current subscription status for a given token.
        """
        active = self.store.is_active(purchase_token)
        sub = self.store.get(purchase_token)
        return {
            "active": active,
            "user_id": sub["user_id"] if sub else None,
        }


# ── 5. App Factory ───────────────────────────────────────────────────────────
# Builds and wires everything together.
# Keeping routes separate from setup means you can pass mock objects in tests.

def create_app(service: SubscriptionService) -> Flask:
    app = Flask(__name__)

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"}), 200

    @app.route("/webhook/google-play", methods=["POST"])
    def google_play_webhook():
        """
        Receives real-time notifications from Google Play.
        Set this URL in Google Play Console:
            Monetisation → Subscriptions → Real-time developer notifications
        """
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Invalid payload"}), 400

        message, status = service.handle_webhook(data)
        return jsonify({"status": message}), status

    @app.route("/subscription/verify", methods=["POST"])
    def verify_purchase():
        """
        Called by your Kivy app right after a successful purchase.

        Request JSON:
            { "purchase_token": "...", "subscription_id": "...", "user_id": "..." }
        """
        body = request.get_json(silent=True)
        if not body:
            return jsonify({"error": "Invalid request"}), 400

        purchase_token  = body.get("purchase_token")
        subscription_id = body.get("subscription_id")
        user_id         = body.get("user_id")

        if not all([purchase_token, subscription_id, user_id]):
            return jsonify({"error": "Missing required fields"}), 400

        result = service.verify_purchase(purchase_token, subscription_id, user_id)
        status = 200 if result.get("active") else 400
        return jsonify(result), status

    @app.route("/subscription/status", methods=["GET"])
    def subscription_status():
        """
        Called by your Kivy app on launch to check if the user is still premium.

        Query param: ?purchase_token=...
        """
        purchase_token = request.args.get("purchase_token")
        if not purchase_token:
            return jsonify({"error": "Missing purchase_token"}), 400

        result = service.check_status(purchase_token)
        return jsonify(result), 200

    return app


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    store    = SubscriptionStore()
    verifier = GooglePlayVerifier(
        package_name=os.getenv("GOOGLE_PACKAGE_NAME"),
        service_account_path=os.getenv("GOOGLE_SERVICE_ACCOUNT"),
    )
    service  = SubscriptionService(store=store, verifier=verifier)
    app      = create_app(service)
    app.run(debug=True, port=5000)
