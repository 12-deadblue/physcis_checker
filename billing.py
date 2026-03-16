"""
billing.py — Kivy app side
Handles the connection between your app and your Flask backend.

Place this file in your project at: physics_checker/billing.py
"""

import requests
import json

# URL of your Flask backend — change this to your real server URL
# For local testing with ngrok: "https://abc123.ngrok.io"
BACKEND_URL = "https://your-server.com"


class BillingManager:
    """
    Manages subscription state in your Kivy app.
    Call these methods from your screens.
    """

    def __init__(self):
        self.purchase_token = None
        self.is_premium = False
        self._load_saved_token()

    def _load_saved_token(self):
        """Load purchase token saved from a previous session."""
        try:
            with open("purchase_token.txt", "r") as f:
                self.purchase_token = f.read().strip()
        except FileNotFoundError:
            self.purchase_token = None

    def _save_token(self, token: str):
        """Save purchase token so it persists between app restarts."""
        with open("purchase_token.txt", "w") as f:
            f.write(token)
        self.purchase_token = token

    def verify_new_purchase(self, purchase_token: str, user_id: str) -> bool:
        """
        Call this right after the user completes a Google Play purchase.
        purchase_token comes from the Google Play Billing Library callback.

        Returns True if the subscription is verified and active.
        """
        try:
            response = requests.post(
                f"{BACKEND_URL}/subscription/verify",
                json={
                    "purchase_token": purchase_token,
                    "subscription_id": "monthly_premium",
                    "user_id": user_id,
                },
                timeout=10
            )
            data = response.json()

            if data.get("active"):
                self._save_token(purchase_token)
                self.is_premium = True
                print("Subscription verified — premium unlocked!")
                return True
            else:
                print(f"Subscription not active: {data.get('state')}")
                return False

        except requests.RequestException as e:
            print(f"Network error during verification: {e}")
            return False

    def check_status(self) -> bool:
        """
        Check subscription status on app launch.
        Call this in your app's on_start() method.

        Returns True if user has an active subscription.
        """
        if not self.purchase_token:
            self.is_premium = False
            return False

        try:
            response = requests.get(
                f"{BACKEND_URL}/subscription/status",
                params={"purchase_token": self.purchase_token},
                timeout=10
            )
            data = response.json()
            self.is_premium = data.get("active", False)
            return self.is_premium

        except requests.RequestException as e:
            # If server unreachable, use last known state
            print(f"Could not reach server: {e}")
            return self.is_premium

    def get_subscription_plan(self) -> dict:
        """Returns the subscription plan details to show in the UI."""
        return {
            "name": "Physics Checker Premium",
            "price": "$4.99 / month",
            "features": [
                "Unlimited video analyses",
                "All physics force checks",
                "Detailed anomaly reports",
                "Export results as PDF",
            ]
        }


# ── Example usage in a Kivy screen ───────────────────────────────────────────
#
# from billing import BillingManager
#
# class UpgradeScreen(Screen):
#     def __init__(self, **kwargs):
#         super().__init__(**kwargs)
#         self.billing = BillingManager()
#
#     def on_enter(self):
#         # Check status every time user visits the upgrade screen
#         is_active = self.billing.check_status()
#         if is_active:
#             self.ids.status_label.text = "Premium active"
#         else:
#             self.ids.status_label.text = "Free plan"
#
#     def on_purchase_complete(self, purchase_token):
#         # Called by Google Play Billing Library after successful payment
#         success = self.billing.verify_new_purchase(purchase_token, user_id="user_123")
#         if success:
#             self.manager.current = "main"  # go back to main screen
