"""Tests for silent token refresh in load_access_token and 401 error messaging.

Covers:
1. Valid token — returned as-is, no Firebase call made
2. Expired token + successful Firebase refresh — returns updated token, DB updated
3. Expired token + Firebase 401 (revoked) — returns None, token deleted from DB, logs warning
4. Expired token + network error — returns None, token deleted from DB, logs error
5. Token not in DB — returns None immediately
6. 401 from Userology API — raises APIError with user-friendly reconnect message
"""

import asyncio
import json
import time
import tempfile
import os
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_token_store(db_path: str):
    """Create a real TokenStore backed by a temp SQLite file."""
    from userology_mcp.oauth import TokenStore
    return TokenStore(db_path=db_path)


def make_stored_access_token(*, expires_at: float, firebase_refresh_token: str = "fake-refresh-token"):
    from userology_mcp.oauth import StoredAccessToken
    return StoredAccessToken(
        token="test-oauth-token-abc123",
        client_id="client-1",
        firebase_id_token="old-firebase-id-token",
        firebase_refresh_token=firebase_refresh_token,
        tenant_id="org-test-tenant",
        expires_at=expires_at,
        scopes=["mcp"],
    )


def make_oauth_provider(db_path: str):
    """Create a UserologyOAuthProvider with a real DB but fake Firebase key."""
    from userology_mcp.oauth import UserologyOAuthProvider
    return UserologyOAuthProvider(
        firebase_api_key="fake-firebase-api-key",
        server_base_url="http://localhost:8080",
        firebase_auth_domain="userologyai.firebaseapp.com",
        firebase_project_id="userologyai",
        db_path=db_path,
    )


def firebase_success_response(new_id_token: str = "new-firebase-id-token") -> dict:
    return {
        "id_token": new_id_token,
        "refresh_token": "new-firebase-refresh-token",
        "expires_in": "3600",
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_valid_token_returned_as_is():
    """A non-expired token is returned immediately — no Firebase call made."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        store = make_token_store(db_path)
        provider = make_oauth_provider(db_path)

        token = make_stored_access_token(expires_at=time.time() + 3600)
        store.save_access_token(token)

        with patch("httpx.AsyncClient") as mock_client:
            result = await provider.load_access_token("test-oauth-token-abc123")

        assert result is not None
        assert result.firebase_id_token == "old-firebase-id-token"
        mock_client.assert_not_called()  # Firebase was never contacted
    finally:
        os.unlink(db_path)


@pytest.mark.asyncio
async def test_expired_token_silently_refreshed():
    """An expired token triggers a Firebase refresh and returns the updated token."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        store = make_token_store(db_path)
        provider = make_oauth_provider(db_path)

        # Insert an already-expired token
        expired_token = make_stored_access_token(expires_at=time.time() - 10)
        store.save_access_token(expired_token)

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = firebase_success_response("brand-new-id-token")

        mock_http = AsyncMock()
        mock_http.__aenter__ = AsyncMock(return_value=mock_http)
        mock_http.__aexit__ = AsyncMock(return_value=False)
        mock_http.post = AsyncMock(return_value=mock_response)

        with patch("userology_mcp.oauth.httpx.AsyncClient", return_value=mock_http):
            result = await provider.load_access_token("test-oauth-token-abc123")

        # Should return refreshed token
        assert result is not None
        assert result.firebase_id_token == "brand-new-id-token"
        assert result.firebase_refresh_token == "new-firebase-refresh-token"
        assert result.expires_at > time.time()

        # DB should be updated with new credentials
        updated_in_db = store.get_access_token("test-oauth-token-abc123")
        assert updated_in_db is not None
        assert updated_in_db.firebase_id_token == "brand-new-id-token"

        # Firebase was called with correct payload
        mock_http.post.assert_called_once()
        call_kwargs = mock_http.post.call_args
        assert call_kwargs.kwargs["json"]["grant_type"] == "refresh_token"
        assert call_kwargs.kwargs["json"]["refresh_token"] == "fake-refresh-token"
    finally:
        os.unlink(db_path)


@pytest.mark.asyncio
async def test_expired_token_firebase_auth_failure_returns_none():
    """If Firebase returns 401 (revoked token), load_access_token returns None and cleans up."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        store = make_token_store(db_path)
        provider = make_oauth_provider(db_path)

        expired_token = make_stored_access_token(expires_at=time.time() - 10)
        store.save_access_token(expired_token)

        mock_response = MagicMock()
        mock_response.status_code = 401
        http_error = httpx.HTTPStatusError("401", request=MagicMock(), response=mock_response)

        mock_http = AsyncMock()
        mock_http.__aenter__ = AsyncMock(return_value=mock_http)
        mock_http.__aexit__ = AsyncMock(return_value=False)
        mock_http.post = AsyncMock(side_effect=http_error)

        with patch("userology_mcp.oauth.httpx.AsyncClient", return_value=mock_http):
            result = await provider.load_access_token("test-oauth-token-abc123")

        assert result is None

        # Token should be deleted from DB
        assert store.get_access_token("test-oauth-token-abc123") is None
    finally:
        os.unlink(db_path)


@pytest.mark.asyncio
async def test_expired_token_network_error_returns_none():
    """If Firebase is unreachable, load_access_token returns None and cleans up."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        store = make_token_store(db_path)
        provider = make_oauth_provider(db_path)

        expired_token = make_stored_access_token(expires_at=time.time() - 10)
        store.save_access_token(expired_token)

        mock_http = AsyncMock()
        mock_http.__aenter__ = AsyncMock(return_value=mock_http)
        mock_http.__aexit__ = AsyncMock(return_value=False)
        mock_http.post = AsyncMock(side_effect=httpx.ConnectError("Network unreachable"))

        with patch("userology_mcp.oauth.httpx.AsyncClient", return_value=mock_http):
            result = await provider.load_access_token("test-oauth-token-abc123")

        assert result is None
        assert store.get_access_token("test-oauth-token-abc123") is None
    finally:
        os.unlink(db_path)


@pytest.mark.asyncio
async def test_missing_token_returns_none():
    """A token that doesn't exist in the DB returns None immediately."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        provider = make_oauth_provider(db_path)

        with patch("httpx.AsyncClient") as mock_client:
            result = await provider.load_access_token("nonexistent-token")

        assert result is None
        mock_client.assert_not_called()
    finally:
        os.unlink(db_path)


def test_401_from_userology_api_raises_friendly_error():
    """A 401 from the Userology API raises an APIError with a user-friendly reconnect message."""
    import asyncio
    from userology_mcp.api_client import UserologyClient, APIError
    from userology_mcp.auth import AuthConfig

    config = AuthConfig(
        base_url="https://prod.userology.info/researcher/api",
        tenant_id="org-test",
        id_token="some-token",
    )
    client = UserologyClient(config)

    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_response.is_success = False
    mock_response.reason_phrase = "Unauthorized"
    mock_response.json.return_value = {"message": "Invalid or expired ID token"}

    async def run():
        with patch.object(client._client, "request", return_value=mock_response):
            await client.get("study/all")

    with pytest.raises(APIError) as exc_info:
        asyncio.get_event_loop().run_until_complete(run())

    error = exc_info.value
    assert error.status_code == 401
    assert "reconnect" in error.message.lower() or "Reconnect" in error.message
    assert "/mcp" in error.message
