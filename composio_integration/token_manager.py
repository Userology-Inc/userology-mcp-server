"""Firebase token refresh manager.

Automatically exchanges a long-lived refresh token for a short-lived ID token
using the Firebase REST API. The ID token is cached and refreshed 5 minutes
before it would expire, so callers always get a valid token.
"""

from __future__ import annotations

import logging
import time
import threading
from typing import Optional

import requests

logger = logging.getLogger("userology.token_manager")

# Firebase token-exchange endpoint
_FIREBASE_TOKEN_URL = "https://securetoken.googleapis.com/v1/token"

# ID tokens are valid for 3600 seconds (1 hour); we refresh 5 min early.
_TOKEN_TTL_SECONDS = 3600
_REFRESH_BUFFER_SECONDS = 300


class TokenManager:
    """Thread-safe Firebase ID token manager with automatic refresh.

    Usage:
        manager = TokenManager(firebase_api_key="...", refresh_token="...")
        headers = {"Authorization": f"Bearer {manager.get_valid_token()}"}
    """

    def __init__(self, firebase_api_key: str, refresh_token: str) -> None:
        self._firebase_api_key = firebase_api_key
        self._refresh_token = refresh_token
        self._id_token: Optional[str] = None
        self._expires_at: float = 0.0
        self._lock = threading.Lock()

    def get_valid_token(self) -> str:
        """Return a valid ID token, refreshing if necessary."""
        with self._lock:
            if self._id_token and time.time() < (self._expires_at - _REFRESH_BUFFER_SECONDS):
                return self._id_token
            # Need a fresh token
            self._do_refresh()
            return self._id_token  # type: ignore[return-value]

    def _do_refresh(self) -> None:
        """Exchange the refresh token for a new ID token via Firebase REST API."""
        logger.info("🔄 Refreshing Firebase ID token...")
        try:
            resp = requests.post(
                _FIREBASE_TOKEN_URL,
                params={"key": self._firebase_api_key},
                json={
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                },
                timeout=15,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise RuntimeError(f"Firebase token refresh failed: {exc}") from exc

        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"Firebase token refresh error: {data['error']}")

        self._id_token = data["id_token"]
        # Firebase returns `expires_in` as a string, e.g. "3600"
        expires_in = int(data.get("expires_in", _TOKEN_TTL_SECONDS))
        self._expires_at = time.time() + expires_in
        logger.info("✅ Firebase ID token refreshed (valid for %ss)", expires_in)
