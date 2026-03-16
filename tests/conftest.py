# tests/conftest.py
# Shared fixtures available to all test files.
# Add new shared fixtures here as the project grows.

import pytest


# Nothing here yet — fixtures are defined in each test file for now.
# As you add auth, analysis, and report tests, move shared fixtures here
# so they don't get duplicated across files.
#
# Example of what will go here later:
#
# @pytest.fixture
# def auth_token(client):
#     """Returns a valid JWT token for use in protected route tests."""
#     res = client.post("/auth/login", json={"email": "test@test.com", "password": "pass"})
#     return res.get_json()["token"]
