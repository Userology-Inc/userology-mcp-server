"""Async HTTP client for the Userology researcher-service API."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from .auth import AuthConfig

logger = logging.getLogger("userology-mcp")

# Longer timeout for AI generation endpoints
_GENERATION_ENDPOINTS = frozenset([
    "study/setup/web",
    "study/setup/convert",
    "study/setup/regenerate-recruit",
    "study/rephrase-guide",
    "study/rephrase",
])


class APIError(Exception):
    """Raised when the Userology API returns an error response."""

    def __init__(self, status_code: int, message: str, detail: Any = None):
        self.status_code = status_code
        self.message = message
        self.detail = detail
        super().__init__(f"[{status_code}] {message}")


class UserologyClient:
    """Reusable async HTTP client for the researcher-service.

    Handles header injection, timeouts, and response envelope unwrapping.
    The standard researcher-service response envelope is:
        { "status": "success"|"error", "data": ..., "message": ... }
    """

    def __init__(self, config: AuthConfig) -> None:
        self.config = config
        self._client = httpx.AsyncClient(
            base_url=config.base_url,
            headers={
                "Content-Type": "application/json",
                **config.headers,
            },
            timeout=httpx.Timeout(30.0, connect=10.0),
        )

    def update_auth(self, *, tenant_id: str, id_token: str) -> None:
        """Dynamically update the auth credentials (tenant + token).

        Used in HTTP/OAuth mode to inject the per-user tenant and Firebase
        token that were resolved during the OAuth login flow.
        """
        self._client.headers["tenantid"] = tenant_id
        self._client.headers["Authorization"] = f"Bearer {id_token}"
        # Also update the config for any code that reads it directly
        object.__setattr__(self.config, "tenant_id", tenant_id)
        object.__setattr__(self.config, "id_token", id_token)

    async def close(self) -> None:
        await self._client.aclose()

    # ── Core request helpers ────────────────────────────────────────────

    async def request(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Make a request and return the parsed JSON response.

        Automatically unwraps the { data: ... } envelope when present.
        """
        # Use longer timeout for generation-heavy endpoints
        if timeout is None:
            for gen_ep in _GENERATION_ENDPOINTS:
                if gen_ep in endpoint:
                    timeout = 120.0
                    break

        # Per-request Firebase auth injected by OAuth load_access_token.
        # This correctly handles multi-user SSE and token refresh without
        # shared mutable state between concurrent connections.
        request_headers: dict[str, str] = {}
        try:
            from .oauth import _firebase_request_auth
            auth = _firebase_request_auth.get()
            if auth is not None:
                firebase_id_token, tenant_id = auth
                request_headers = {
                    "Authorization": f"Bearer {firebase_id_token}",
                    "tenantid": tenant_id,
                }
        except (ImportError, LookupError):
            pass

        kwargs: dict[str, Any] = {}
        if params:
            kwargs["params"] = params
        if body is not None:
            kwargs["json"] = body
        if timeout:
            kwargs["timeout"] = timeout
        if request_headers:
            kwargs["headers"] = request_headers

        try:
            response = await self._client.request(method, endpoint, **kwargs)
        except httpx.TimeoutException as exc:
            raise APIError(408, f"Request to {endpoint} timed out") from exc
        except httpx.HTTPError as exc:
            raise APIError(500, f"HTTP error calling {endpoint}: {exc}") from exc

        # Parse response
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            if response.is_success:
                return {"raw": response.text}
            raise APIError(response.status_code, response.text)

        # Handle error responses
        if not response.is_success:
            if response.status_code == 401:
                raise APIError(
                    401,
                    "Your Userology session has expired. To reconnect: in Claude Code, "
                    "run /mcp and click 'Reconnect' next to Userology, then log in again.",
                    detail=data,
                )
            if isinstance(data, dict):
                msg = data.get("message", data.get("error", response.reason_phrase or "Unknown error"))
            else:
                msg = response.reason_phrase or f"HTTP {response.status_code}"
            raise APIError(response.status_code, msg, detail=data)

        return data

    # ── Convenience methods ─────────────────────────────────────────────

    async def get(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return await self.request("GET", endpoint, **kwargs)

    async def post(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return await self.request("POST", endpoint, **kwargs)

    async def put(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return await self.request("PUT", endpoint, **kwargs)

    async def patch(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return await self.request("PATCH", endpoint, **kwargs)

    async def delete(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return await self.request("DELETE", endpoint, **kwargs)
