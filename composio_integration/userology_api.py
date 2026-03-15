"""Synchronous HTTP client for the Userology researcher-service API.

This mirrors the async api_client.py that the MCP server uses, but is
implemented synchronously so it can be called from Composio custom tool
functions (which are sync).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

import httpx

from .token_manager import TokenManager

logger = logging.getLogger("userology.api_client")


class UserologyAPIError(Exception):
    """Raised when the Userology API returns an error response."""
    def __init__(self, status_code: int, message: str, detail: Any = None):
        self.status_code = status_code
        self.message = message
        self.detail = detail
        super().__init__(f"[{status_code}] {message}")


class UserologyClient:
    """Synchronous HTTP client for the Userology researcher-service.

    Handles auth header injection, token refresh, and response envelope
    unwrapping. The standard researcher-service response envelope is:
        { "status": "success"|"error", "data": ..., "message": ... }

    Usage:
        client = UserologyClient(base_url=..., tenant_id=..., id_token=...)
        studies = client.get("study/all")
    """

    def __init__(
        self,
        base_url: str,
        tenant_id: str,
        id_token: Optional[str] = None,
        token_manager: Optional[TokenManager] = None,
        service_api_key: Optional[str] = None,
        service_api_secret: Optional[str] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.tenant_id = tenant_id
        self._id_token = id_token
        self._token_manager = token_manager
        self._service_api_key = service_api_key
        self._service_api_secret = service_api_secret

    def _auth_headers(self) -> dict[str, str]:
        """Return auth headers, utilizing service keys if available, else tokens."""
        headers: dict[str, str] = {"tenantid": self.tenant_id}

        # Priority 1: Service API Keys (permanent, no refresh needed)
        if self._service_api_key and self._service_api_secret:
            headers["x-service-api-key"] = self._service_api_key
            headers["x-service-api-secret"] = self._service_api_secret
            return headers

        # Priority 2: Firebase Token (requires refresh)
        if self._token_manager:
            token = self._token_manager.get_valid_token()
        elif self._id_token:
            token = self._id_token
        else:
            raise RuntimeError("No auth credentials available")

        headers["Authorization"] = f"Bearer {token}"
        return headers

    def request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        """Make a request and return the parsed JSON response."""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        kwargs: dict[str, Any] = {
            "headers": {
                "Content-Type": "application/json",
                **self._auth_headers(),
            },
            "timeout": timeout,
        }
        if params:
            kwargs["params"] = params
        if body is not None:
            kwargs["json"] = body

        try:
            with httpx.Client() as client:
                response = client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise UserologyAPIError(408, f"Request to {endpoint} timed out") from exc
        except httpx.HTTPError as exc:
            raise UserologyAPIError(500, f"HTTP error calling {endpoint}: {exc}") from exc

        # Parse response body
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            if response.is_success:
                return {"raw": response.text}
            raise UserologyAPIError(response.status_code, response.text)

        if not response.is_success:
            msg = data.get("message", response.reason_phrase or "Unknown error")
            raise UserologyAPIError(response.status_code, msg, detail=data)

        return data

    # ── Convenience methods ───────────────────────────────────────────────

    def get(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self.request("GET", endpoint, **kwargs)

    def post(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self.request("POST", endpoint, **kwargs)

    def put(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self.request("PUT", endpoint, **kwargs)

    def delete(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self.request("DELETE", endpoint, **kwargs)


def build_client_from_config(config: "Config") -> "UserologyClient":  # type: ignore[name-defined]
    """Factory: build a UserologyClient from the Config object.

    Preferences:
    1. Service API Keys (best for production/server-to-server)
    2. Firebase Refresh Token (good for long-running scripts)
    3. Static ID Token (manual/dev only)
    """
    token_manager: Optional[TokenManager] = None

    if config.service_api_key and config.service_api_secret:
        logger.info("🔐 Using Service API Key auth (permanent credential)")
    elif config.firebase_api_key and config.refresh_token:
        token_manager = TokenManager(
            firebase_api_key=config.firebase_api_key,
            refresh_token=config.refresh_token,
        )
        logger.info("🔐 Using Firebase refresh-token auth (auto-renewing)")
    elif config.id_token:
        logger.warning(
            "⚠️  Using static ID token — will expire in ~1 hour. "
            "Set USEROLOGY_SERVICE_API_KEY (preferred) or USEROLOGY_REFRESH_TOKEN."
        )
    else:
        raise ValueError("No Userology auth credentials available")

    return UserologyClient(
        base_url=config.userology_base_url,
        tenant_id=config.userology_tenant_id,
        id_token=config.id_token,
        token_manager=token_manager,
        service_api_key=config.service_api_key,
        service_api_secret=config.service_api_secret,
    )
