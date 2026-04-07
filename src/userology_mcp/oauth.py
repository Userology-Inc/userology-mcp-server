"""OAuth 2.1 provider that bridges Firebase Authentication with MCP's OAuth framework.

When a customer connects via Claude.ai → Connectors → Add Custom Connector,
the following flow occurs:

1. Claude discovers OAuth endpoints via /.well-known/oauth-authorization-server
2. Claude redirects the customer to our /authorize endpoint
3. We redirect the customer to a Firebase login page hosted on our server
4. Customer logs in with their Userology credentials (Firebase email/password)
5. We get back Firebase tokens (id_token + refresh_token)
6. We redirect back to Claude's callback URL with an authorization code
7. Claude exchanges the code for an access token at our /token endpoint
8. Claude uses the access token (which is the Firebase id_token) for MCP requests
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import html
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Generator
from urllib.parse import urlencode, urlparse, urlunparse, parse_qs

import httpx
from mcp.server.auth.provider import (
    AuthorizationCode,
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    OAuthClientInformationFull,
    OAuthToken,
    construct_redirect_uri,
)

logger = logging.getLogger("userology.oauth")

# Per-MCP-request Firebase credentials set by load_access_token().
# Using a ContextVar means each asyncio task (= each MCP connection) gets its
# own isolated value — no shared mutable state between concurrent users.
_firebase_request_auth: contextvars.ContextVar[tuple[str, str] | None] = (
    contextvars.ContextVar("_firebase_request_auth", default=None)
)

# Firebase REST API endpoints
_FIREBASE_SIGN_IN_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
_FIREBASE_TOKEN_URL = "https://securetoken.googleapis.com/v1/token"


# ---------------------------------------------------------------------------
# In-memory stores (replace with Redis/DB in production at scale)
# ---------------------------------------------------------------------------

@dataclass
class StoredAuthCode:
    """An authorization code waiting to be exchanged."""
    code: str
    client_id: str
    redirect_uri: str
    redirect_uri_provided_explicitly: bool
    code_challenge: str
    firebase_id_token: str
    firebase_refresh_token: str
    tenant_id: str
    expires_at: float
    scopes: list[str] = field(default_factory=list)


@dataclass
class StoredAccessToken:
    """An issued access token (maps to a Firebase id_token)."""
    token: str
    client_id: str
    firebase_id_token: str
    firebase_refresh_token: str
    tenant_id: str
    expires_at: float
    scopes: list[str] = field(default_factory=list)


@dataclass
class StoredRefreshToken:
    """An issued refresh token (maps to a Firebase refresh_token)."""
    token: str
    client_id: str
    firebase_refresh_token: str
    tenant_id: str
    scopes: list[str] = field(default_factory=list)


@dataclass
class PendingLogin:
    """Tracks an in-progress login flow."""
    client_id: str
    redirect_uri: str
    redirect_uri_provided_explicitly: bool
    state: str | None
    code_challenge: str
    scopes: list[str]
    created_at: float


@dataclass
class PreAuthEntry:
    """Short-lived entry that lets an already-authenticated Userology user skip
    the login form during Claude OAuth.  Created by POST /userology/pre-auth
    (called from the Userology dashboard) and consumed once by the login page."""
    firebase_id_token: str
    firebase_refresh_token: str
    tenant_id: str
    expires_at: float


# ---------------------------------------------------------------------------
# SQLite-backed token store (survives container restarts via Docker volume)
# ---------------------------------------------------------------------------

class TokenStore:
    """Thread-safe SQLite store for OAuth clients, access tokens, and refresh tokens.

    Persists state to a file on a Docker volume so sessions survive container
    restarts and redeployments. Auth codes and pending logins are intentionally
    kept in-memory — they have short TTLs (5/10 min) and are safe to lose.
    """

    def __init__(self, db_path: str = "/data/tokens.db") -> None:
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._db_path = db_path
        self._lock = threading.Lock()
        self._init_db()
        logger.info("TokenStore initialised at %s", db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS clients (
                    client_id TEXT PRIMARY KEY,
                    data      TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS access_tokens (
                    token                  TEXT PRIMARY KEY,
                    client_id              TEXT NOT NULL,
                    firebase_id_token      TEXT NOT NULL,
                    firebase_refresh_token TEXT NOT NULL,
                    tenant_id              TEXT NOT NULL,
                    expires_at             REAL NOT NULL,
                    scopes                 TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS refresh_tokens (
                    token                  TEXT PRIMARY KEY,
                    client_id              TEXT NOT NULL,
                    firebase_refresh_token TEXT NOT NULL,
                    tenant_id              TEXT NOT NULL,
                    scopes                 TEXT NOT NULL
                );
            """)
        self.cleanup_expired_tokens()

    def cleanup_expired_tokens(self) -> int:
        """Delete access tokens that have already expired. Returns count deleted."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM access_tokens WHERE expires_at < ?", (time.time(),)
            )
            deleted = cursor.rowcount
        if deleted:
            logger.info("TokenStore: cleaned up %d expired access tokens", deleted)
        return deleted

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    # ── Clients ────────────────────────────────────────────────────────────

    def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM clients WHERE client_id = ?", (client_id,)
            ).fetchone()
        if row is None:
            return None
        return OAuthClientInformationFull.model_validate_json(row["data"])

    def save_client(self, client: OAuthClientInformationFull) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO clients (client_id, data) VALUES (?, ?)",
                (client.client_id, client.model_dump_json()),
            )

    # ── Access tokens ──────────────────────────────────────────────────────

    def get_access_token(self, token: str) -> StoredAccessToken | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM access_tokens WHERE token = ?", (token,)
            ).fetchone()
        if row is None:
            return None
        return StoredAccessToken(
            token=row["token"],
            client_id=row["client_id"],
            firebase_id_token=row["firebase_id_token"],
            firebase_refresh_token=row["firebase_refresh_token"],
            tenant_id=row["tenant_id"],
            expires_at=row["expires_at"],
            scopes=json.loads(row["scopes"]),
        )

    def save_access_token(self, t: StoredAccessToken) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO access_tokens "
                "(token, client_id, firebase_id_token, firebase_refresh_token,"
                " tenant_id, expires_at, scopes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (t.token, t.client_id, t.firebase_id_token,
                 t.firebase_refresh_token, t.tenant_id, t.expires_at,
                 json.dumps(t.scopes)),
            )

    def delete_access_token(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM access_tokens WHERE token = ?", (token,))

    def delete_access_tokens_by_client(self, client_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM access_tokens WHERE client_id = ?", (client_id,)
            )

    # ── Refresh tokens ─────────────────────────────────────────────────────

    def get_refresh_token(self, token: str) -> StoredRefreshToken | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM refresh_tokens WHERE token = ?", (token,)
            ).fetchone()
        if row is None:
            return None
        return StoredRefreshToken(
            token=row["token"],
            client_id=row["client_id"],
            firebase_refresh_token=row["firebase_refresh_token"],
            tenant_id=row["tenant_id"],
            scopes=json.loads(row["scopes"]),
        )

    def save_refresh_token(self, t: StoredRefreshToken) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO refresh_tokens "
                "(token, client_id, firebase_refresh_token, tenant_id, scopes)"
                " VALUES (?, ?, ?, ?, ?)",
                (t.token, t.client_id, t.firebase_refresh_token,
                 t.tenant_id, json.dumps(t.scopes)),
            )

    def delete_refresh_token(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM refresh_tokens WHERE token = ?", (token,))

    def has_valid_refresh_token_for_tenant(self, tenant_id: str) -> bool:
        """Return True if a refresh token exists for the given tenant."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM refresh_tokens WHERE tenant_id = ? LIMIT 1",
                (tenant_id,),
            ).fetchone()
        return row is not None


class UserologyOAuthProvider(OAuthAuthorizationServerProvider[StoredAuthCode, StoredRefreshToken, StoredAccessToken]):
    """
    MCP OAuth provider backed by Firebase Authentication.

    The flow:
    - /authorize → returns URL to our login page
    - Login page → authenticates with Firebase → generates auth code → redirects to Claude
    - /token → exchanges auth code for access_token (Firebase id_token)
    - /token (refresh) → uses Firebase refresh_token to get a new id_token
    """

    def __init__(self, firebase_api_key: str, server_base_url: str,
                 firebase_auth_domain: str = "userologyai-dev.firebaseapp.com",
                 firebase_project_id: str = "userologyai-dev",
                 db_path: str = "/data/tokens.db") -> None:
        self._firebase_api_key = firebase_api_key
        self._server_base_url = server_base_url.rstrip("/")
        self._firebase_auth_domain = firebase_auth_domain
        self._firebase_project_id = firebase_project_id
        self._api_base_url = os.environ.get(
            "USEROLOGY_API_BASE_URL",
            "https://dev.userology.info/researcher/api",
        ).rstrip("/")

        # Persistent store (clients, access tokens, refresh tokens survive restarts)
        self._store = TokenStore(db_path)

        # In-memory only — short TTL, safe to lose on restart
        self._auth_codes: dict[str, StoredAuthCode] = {}
        self._pending_logins: dict[str, PendingLogin] = {}
        self._pre_auth_codes: dict[str, PreAuthEntry] = {}

    # ── Client registration (Dynamic Client Registration) ─────────────

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self._store.get_client(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        self._store.save_client(client_info)
        logger.info("Registered OAuth client: %s", client_info.client_id)

    # ── Authorization ─────────────────────────────────────────────────

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        """
        Called by MCP SDK when Claude hits /authorize.
        Returns a URL to redirect the user to — in our case, our login page.
        """
        # Reject if too many pending sessions (prevents memory exhaustion under bot traffic)
        if len(self._pending_logins) >= 1000:
            raise ValueError("Too many pending login sessions. Please try again later.")

        # Generate a unique login session ID
        login_id = secrets.token_urlsafe(32)

        # Store the pending login
        self._pending_logins[login_id] = PendingLogin(
            client_id=client.client_id,
            redirect_uri=str(params.redirect_uri),
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            state=params.state,
            code_challenge=params.code_challenge,
            scopes=params.scopes or [],
            created_at=time.time(),
        )

        # Return URL to our login page
        login_url = f"{self._server_base_url}/userology/login?login_id={login_id}"
        logger.info("Authorization requested, redirecting to login page: %s", login_url)
        return login_url

    # ── Tenant resolution ──────────────────────────────────────────────

    async def _resolve_tenant_id(self, id_token: str) -> str:
        """Call the researcher-service /api/organizations endpoint to auto-resolve
        the user's tenant ID from their Firebase token — mirrors the researcher
        app's logic in firebase/auth.ts currentUser().
        """
        # The /api/organizations endpoint lives on the researcher backend.
        # USEROLOGY_API_BASE_URL is typically "https://dev.userology.info/researcher/api"
        # The orgs endpoint is at the same level: .../researcher/api/organizations
        org_url = self._api_base_url.rstrip("/") + "/organizations"

        try:
            async with httpx.AsyncClient() as http:
                resp = await http.get(
                    org_url,
                    headers={"Authorization": f"Bearer {id_token}"},
                    timeout=15,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            logger.warning("Failed to resolve tenant from /api/organizations: %s", exc)
            return ""

        orgs = data.get("data", data) if isinstance(data, dict) else data
        if not isinstance(orgs, list) or not orgs:
            return ""

        # Priority: active > available > first
        for status in ("active", "available"):
            match = next((o for o in orgs if o.get("status") == status), None)
            if match:
                tenant = match.get("oid", "")
                logger.info("Auto-resolved tenant=%s (status=%s)", tenant, status)
                return tenant

        # Fallback to first org
        tenant = orgs[0].get("oid", "")
        logger.info("Auto-resolved tenant=%s (fallback first org)", tenant)
        return tenant

    # ── Login handling (called by our custom login endpoint) ──────────

    async def handle_login(
        self,
        login_id: str,
        email: str = "",
        password: str = "",
        auth_method: str = "email",
        google_id_token: str = "",
        google_refresh_token: str = "",
    ) -> str:
        """
        Authenticate and generate auth code, then return the redirect URL.

        Supports two auth methods:
        - 'email': Firebase email/password sign-in
        - 'google': Google sign-in (tokens provided directly from Firebase JS SDK)

        The tenant_id is auto-resolved from the user's Firebase token.
        """
        pending = self._pending_logins.get(login_id)
        if not pending:
            raise ValueError("Invalid or expired login session")

        if time.time() - pending.created_at > 600:  # 10 min timeout
            del self._pending_logins[login_id]
            raise ValueError("Login session expired")

        if auth_method == "google":
            # Google sign-in — tokens come directly from Firebase JS SDK
            if not google_id_token:
                raise ValueError("Missing Google ID token")
            id_token = google_id_token
            refresh_token = google_refresh_token
            logger.info("Google sign-in for login_id=%s", login_id)
        else:
            # Email/password sign-in via Firebase REST API
            try:
                async with httpx.AsyncClient() as http:
                    resp = await http.post(
                        _FIREBASE_SIGN_IN_URL,
                        params={"key": self._firebase_api_key},
                        json={
                            "email": email,
                            "password": password,
                            "returnSecureToken": True,
                        },
                        timeout=15,
                    )
                    resp.raise_for_status()
                    firebase_data = resp.json()
            except httpx.HTTPStatusError as exc:
                error_msg = "Invalid credentials"
                try:
                    error_data = exc.response.json()
                    error_msg = error_data.get("error", {}).get("message", error_msg)
                except Exception:
                    pass
                raise ValueError(f"Firebase authentication failed: {error_msg}") from exc

            id_token = firebase_data["idToken"]
            refresh_token = firebase_data["refreshToken"]

        # Auto-resolve tenant from Firebase token
        tenant_id = await self._resolve_tenant_id(id_token)
        if not tenant_id:
            raise ValueError(
                "Could not find a Userology organisation for this account. "
                "Please ensure your account has access and try again."
            )

        # Generate authorization code
        code = secrets.token_urlsafe(48)
        self._auth_codes[code] = StoredAuthCode(
            code=code,
            client_id=pending.client_id,
            redirect_uri=pending.redirect_uri,
            redirect_uri_provided_explicitly=pending.redirect_uri_provided_explicitly,
            code_challenge=pending.code_challenge,
            firebase_id_token=id_token,
            firebase_refresh_token=refresh_token,
            tenant_id=tenant_id,
            expires_at=time.time() + 300,  # 5 min expiry
            scopes=pending.scopes,
        )

        # Clean up pending login
        del self._pending_logins[login_id]

        # Build redirect URL back to Claude
        redirect_url = construct_redirect_uri(
            pending.redirect_uri,
            code=code,
            state=pending.state,
        )

        logger.info("Login successful (method=%s, tenant=%s), redirecting to client", auth_method, tenant_id)
        return str(redirect_url)

    # ── Pre-auth (one-click connect from Userology dashboard) ─────────

    async def create_pre_auth_code(
        self, firebase_id_token: str, firebase_refresh_token: str, tenant_id: str
    ) -> str:
        """Mint a short-lived pre-auth code for an already-authenticated user.

        Called by POST /userology/pre-auth when a user clicks "Connect to Claude"
        in the Userology dashboard.  The tenant_id is supplied by the frontend
        (already resolved via localStorage.currentOrganization) so no extra API
        call is needed here.  The code is stored in memory and consumed once by
        the login-page handler to skip re-authentication.
        """
        if not firebase_id_token or not tenant_id:
            raise ValueError("firebase_id_token and tenant_id are required.")
        code = secrets.token_urlsafe(32)
        self._pre_auth_codes[code] = PreAuthEntry(
            firebase_id_token=firebase_id_token,
            firebase_refresh_token=firebase_refresh_token,
            tenant_id=tenant_id,
            expires_at=time.time() + 600,  # 10-minute window
        )
        logger.info("Pre-auth code created for tenant=%s", tenant_id)
        return code

    def consume_pre_auth_code(self, code: str) -> PreAuthEntry | None:
        """Consume a pre-auth code (single-use). Returns None if unknown/expired."""
        entry = self._pre_auth_codes.pop(code, None)
        if entry is None:
            return None
        if time.time() > entry.expires_at:
            logger.warning("Pre-auth code expired, ignoring")
            return None
        return entry

    async def handle_login_with_tokens(
        self,
        login_id: str,
        firebase_id_token: str,
        firebase_refresh_token: str,
        tenant_id: str,
    ) -> str:
        """Complete an OAuth login using already-validated Firebase tokens.

        Skips the Firebase REST authentication step — tokens were validated
        when the pre-auth code was created.
        """
        pending = self._pending_logins.get(login_id)
        if not pending:
            raise ValueError("Invalid or expired login session")

        code = secrets.token_urlsafe(48)
        self._auth_codes[code] = StoredAuthCode(
            code=code,
            client_id=pending.client_id,
            redirect_uri=pending.redirect_uri,
            redirect_uri_provided_explicitly=pending.redirect_uri_provided_explicitly,
            code_challenge=pending.code_challenge,
            firebase_id_token=firebase_id_token,
            firebase_refresh_token=firebase_refresh_token,
            tenant_id=tenant_id,
            expires_at=time.time() + 300,
            scopes=pending.scopes,
        )
        del self._pending_logins[login_id]

        redirect_url = construct_redirect_uri(
            pending.redirect_uri,
            code=code,
            state=pending.state,
        )
        logger.info("Pre-auth login completed (tenant=%s)", tenant_id)
        return str(redirect_url)

    # ── Token exchange ────────────────────────────────────────────────

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> StoredAuthCode | None:
        stored = self._auth_codes.get(authorization_code)
        if stored and stored.client_id == client.client_id:
            if time.time() < stored.expires_at:
                return stored
            else:
                del self._auth_codes[authorization_code]
        return None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: StoredAuthCode
    ) -> OAuthToken:
        """Exchange auth code for access + refresh tokens."""
        # Remove the used auth code
        self._auth_codes.pop(authorization_code.code, None)

        # Generate our own access token that maps to the Firebase id_token
        access_token = secrets.token_urlsafe(48)
        refresh_token = secrets.token_urlsafe(48)

        self._store.save_access_token(StoredAccessToken(
            token=access_token,
            client_id=client.client_id,
            firebase_id_token=authorization_code.firebase_id_token,
            firebase_refresh_token=authorization_code.firebase_refresh_token,
            tenant_id=authorization_code.tenant_id,
            expires_at=time.time() + 3300,  # 55 min (Firebase tokens last 1 hour)
            scopes=authorization_code.scopes,
        ))

        self._store.save_refresh_token(StoredRefreshToken(
            token=refresh_token,
            client_id=client.client_id,
            firebase_refresh_token=authorization_code.firebase_refresh_token,
            tenant_id=authorization_code.tenant_id,
            scopes=authorization_code.scopes,
        ))

        logger.info("Issued access token for tenant=%s", authorization_code.tenant_id)
        return OAuthToken(
            access_token=access_token,
            token_type="Bearer",
            expires_in=3300,
            refresh_token=refresh_token,
            scope=" ".join(authorization_code.scopes) if authorization_code.scopes else None,
        )

    # ── Refresh token ─────────────────────────────────────────────────

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> StoredRefreshToken | None:
        stored = self._store.get_refresh_token(refresh_token)
        if stored and stored.client_id == client.client_id:
            return stored
        return None

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: StoredRefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        """Use Firebase refresh_token to get a new id_token."""
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient() as http:
                    resp = await http.post(
                        _FIREBASE_TOKEN_URL,
                        params={"key": self._firebase_api_key},
                        json={
                            "grant_type": "refresh_token",
                            "refresh_token": refresh_token.firebase_refresh_token,
                        },
                        timeout=15,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                break  # success
            except httpx.HTTPStatusError:
                raise  # auth errors (401, 403) are not transient — fail immediately
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(1.0)
        else:
            raise RuntimeError(
                f"Firebase token refresh failed after 3 attempts: {last_exc}"
            )

        new_id_token = data["id_token"]
        new_refresh = data.get("refresh_token", refresh_token.firebase_refresh_token)
        expires_in = int(data.get("expires_in", 3600))

        # Rotate tokens
        new_access_token = secrets.token_urlsafe(48)
        new_refresh_token = secrets.token_urlsafe(48)

        # Remove old tokens
        self._store.delete_access_tokens_by_client(client.client_id)
        self._store.delete_refresh_token(refresh_token.token)

        # Store new tokens
        self._store.save_access_token(StoredAccessToken(
            token=new_access_token,
            client_id=client.client_id,
            firebase_id_token=new_id_token,
            firebase_refresh_token=new_refresh,
            tenant_id=refresh_token.tenant_id,
            expires_at=time.time() + expires_in - 300,
            scopes=scopes or refresh_token.scopes,
        ))
        self._store.save_refresh_token(StoredRefreshToken(
            token=new_refresh_token,
            client_id=client.client_id,
            firebase_refresh_token=new_refresh,
            tenant_id=refresh_token.tenant_id,
            scopes=scopes or refresh_token.scopes,
        ))

        logger.info("Refreshed token for tenant=%s", refresh_token.tenant_id)
        return OAuthToken(
            access_token=new_access_token,
            token_type="Bearer",
            expires_in=expires_in - 300,
            refresh_token=new_refresh_token,
            scope=" ".join(scopes) if scopes else None,
        )

    # ── Access token verification ─────────────────────────────────────

    async def load_access_token(self, token: str) -> StoredAccessToken | None:
        stored = self._store.get_access_token(token)
        if not stored:
            return None

        # Token still valid — inject credentials and return
        if time.time() < stored.expires_at:
            _firebase_request_auth.set((stored.firebase_id_token, stored.tenant_id))
            return stored

        # Token expired — attempt silent Firebase refresh so the user doesn't
        # have to re-authenticate every hour
        logger.info(
            "Access token expired for tenant=%s — attempting silent refresh",
            stored.tenant_id,
        )
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                resp = await http.post(
                    _FIREBASE_TOKEN_URL,
                    params={"key": self._firebase_api_key},
                    json={
                        "grant_type": "refresh_token",
                        "refresh_token": stored.firebase_refresh_token,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            new_id_token = data["id_token"]
            new_refresh = data.get("refresh_token", stored.firebase_refresh_token)
            expires_in = int(data.get("expires_in", 3600))

            updated = StoredAccessToken(
                token=stored.token,
                client_id=stored.client_id,
                firebase_id_token=new_id_token,
                firebase_refresh_token=new_refresh,
                tenant_id=stored.tenant_id,
                expires_at=time.time() + expires_in - 300,  # 5-min buffer
                scopes=stored.scopes,
            )
            self._store.save_access_token(updated)
            _firebase_request_auth.set((new_id_token, stored.tenant_id))
            logger.info("Silent token refresh successful for tenant=%s", stored.tenant_id)
            return updated

        except httpx.HTTPStatusError as exc:
            logger.warning(
                "Silent token refresh failed for tenant=%s (Firebase returned %s). "
                "User must re-authenticate: open Claude Code → run /mcp → "
                "click Reconnect next to Userology.",
                stored.tenant_id, exc.response.status_code,
            )
        except Exception as exc:
            logger.error(
                "Silent token refresh error for tenant=%s: %s. "
                "User must re-authenticate: open Claude Code → run /mcp → "
                "click Reconnect next to Userology.",
                stored.tenant_id, exc,
            )

        self._store.delete_access_token(token)
        return None

    # ── Revocation ────────────────────────────────────────────────────

    async def revoke_token(self, token: StoredAccessToken | StoredRefreshToken) -> None:
        if isinstance(token, StoredAccessToken):
            self._store.delete_access_token(token.token)
        elif isinstance(token, StoredRefreshToken):
            self._store.delete_refresh_token(token.token)

    # ── Helper: get Firebase credentials from access token ────────────

    def get_firebase_credentials(self, access_token: str) -> tuple[str, str, str] | None:
        """Returns (firebase_id_token, tenant_id, firebase_refresh_token) for an access token."""
        stored = self._store.get_access_token(access_token)
        if stored:
            return stored.firebase_id_token, stored.tenant_id, stored.firebase_refresh_token
        return None


# ---------------------------------------------------------------------------
# Login page HTML
# ---------------------------------------------------------------------------

LOGIN_PAGE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Connect to Userology</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #f5f5f7;
            color: #1a1a1a;
        }
        .login-card {
            width: 100%;
            max-width: 400px;
            padding: 40px 32px;
            background: #fff;
            border-radius: 16px;
            box-shadow: 0 4px 24px rgba(0,0,0,0.06);
            margin: 24px;
        }
        .logo {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 6px;
        }
        .logo svg { border-radius: 8px; }
        .logo-text {
            font-size: 22px;
            font-weight: 700;
            color: #1a1a1a;
        }
        .subtitle {
            color: #666;
            font-size: 14px;
            margin-bottom: 28px;
        }
        .google-btn {
            width: 100%;
            padding: 12px 16px;
            border-radius: 8px;
            border: 1px solid #dadce0;
            background: #fff;
            color: #3c4043;
            font-size: 14px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            transition: background 0.2s, box-shadow 0.2s;
            font-family: inherit;
        }
        .google-btn:hover {
            background: #f8f9fa;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .google-btn:disabled { opacity: 0.6; cursor: not-allowed; }
        .google-icon { width: 18px; height: 18px; }
        .divider {
            display: flex;
            align-items: center;
            gap: 12px;
            margin: 24px 0;
            color: #999;
            font-size: 13px;
        }
        .divider::before, .divider::after {
            content: '';
            flex: 1;
            height: 1px;
            background: #e0e0e0;
        }
        .form-group { margin-bottom: 16px; }
        label {
            display: block;
            font-size: 13px;
            font-weight: 500;
            color: #555;
            margin-bottom: 6px;
        }
        input {
            width: 100%;
            padding: 10px 14px;
            border-radius: 8px;
            border: 1px solid #d0d0d0;
            background: #fff;
            color: #1a1a1a;
            font-size: 14px;
            font-family: inherit;
            transition: border-color 0.2s;
        }
        input:focus {
            outline: none;
            border-color: #6430F7;
            box-shadow: 0 0 0 3px rgba(100, 48, 247, 0.12);
        }
        input::placeholder { color: #aaa; }
        .submit-btn {
            width: 100%;
            padding: 12px;
            border-radius: 8px;
            border: none;
            background: #6430F7;
            color: #fff;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: background 0.2s;
            margin-top: 4px;
            font-family: inherit;
        }
        .submit-btn:hover { background: #5528d4; }
        .submit-btn:disabled { opacity: 0.6; cursor: not-allowed; }
        .toggle-link {
            display: block;
            text-align: center;
            margin-top: 16px;
            color: #6430F7;
            font-size: 13px;
            cursor: pointer;
            text-decoration: none;
            font-weight: 500;
        }
        .toggle-link:hover { text-decoration: underline; }
        .error {
            background: #fef2f2;
            border: 1px solid #fecaca;
            color: #ef4444;
            padding: 10px 14px;
            border-radius: 8px;
            font-size: 13px;
            margin-bottom: 16px;
            display: none;
        }
        .email-form { display: none; }
    </style>
</head>
<body>
    <div class="login-card">
        <div class="logo">
            <svg width="36" height="36" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
                <rect width="32" height="32" rx="8" fill="#1F1E26"/>
                <path d="M18.435 8C20.5464 8 22.6577 8 24.833 8C24.8513 10.3788 24.8513 10.3788 24.8553 11.4034C24.858 12.0988 24.8612 12.7942 24.8674 13.4896C24.8725 14.0512 24.8752 14.6126 24.8763 15.1742C24.8772 15.387 24.8788 15.5997 24.8813 15.8125C24.9005 17.5254 24.7429 19.1409 23.919 20.6816C23.8654 20.7866 23.8118 20.8917 23.7565 20.9998C22.5418 23.2412 20.6174 24.5827 18.1954 25.3243C17.4629 25.5179 16.7545 25.5367 16.0001 25.5301C15.8642 25.5293 15.7282 25.5285 15.5882 25.5277C14.1322 25.5011 12.9684 25.1682 11.6943 24.4519C12.0927 24.3191 12.2646 24.365 12.6726 24.4447C14.7022 24.7784 16.4933 24.6554 18.2244 23.4856C18.9804 22.8931 19.4396 22.0688 19.9203 21.2529C19.9967 21.125 19.9967 21.125 20.0747 20.9945C20.869 19.5484 20.8539 17.8298 20.8985 16.2259C20.9035 16.0595 20.9085 15.893 20.9135 15.7265C20.9257 15.3218 20.9371 14.917 20.9485 14.5122C20.1191 14.5122 19.2896 14.5122 18.435 14.5122C18.435 12.3632 18.435 10.2141 18.435 8Z" fill="white"/>
                <path d="M7.23901 8C9.12412 8 11.0092 8 12.9515 8C12.9515 9.88511 12.9515 11.7702 12.9515 13.7125C12.2351 13.7125 11.5188 13.7125 10.7807 13.7125C10.7919 14.2364 10.8037 14.7603 10.817 15.2842C10.8213 15.4617 10.8253 15.6391 10.8289 15.8166C10.8751 18.0495 11.0352 20.087 12.6087 21.8241C12.698 21.9291 12.698 21.9291 12.789 22.0361C13.2842 22.5805 13.8652 22.9141 14.5077 23.2656C14.5973 23.3178 14.687 23.3699 14.7794 23.4236C14.7794 23.4613 14.7794 23.499 14.7794 23.5379C12.9871 23.6435 11.4055 23.1424 10.0288 21.9741C8.4055 20.5277 7.38785 18.6211 7.22036 16.4401C7.19296 15.8322 7.19947 15.2245 7.20554 14.6162C7.20618 14.424 7.20667 14.2317 7.20701 14.0395C7.2083 13.5397 7.21165 13.04 7.21547 12.5402C7.21964 11.9372 7.22118 11.3343 7.22317 10.7313C7.22647 9.82087 7.23304 8.91047 7.23901 8Z" fill="white"/>
            </svg>
            <span class="logo-text">Userology</span>
        </div>
        <p class="subtitle">Sign in to connect your AI assistant</p>

        <div class="error" id="error"></div>

        <button class="google-btn" id="googleBtn" onclick="signInWithGoogle()">
            <svg class="google-icon" viewBox="0 0 24 24"><path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z"/><path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/><path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/><path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/></svg>
            Sign in with Google
        </button>

        <a class="toggle-link" id="toggleLink" onclick="toggleEmailForm()">Sign in with email and password</a>

        <div class="email-form" id="emailForm">
            <div class="divider">or</div>
            <form id="loginForm" method="POST">
                <input type="hidden" name="login_id" value="__LOGIN_ID__">
                <div class="form-group">
                    <label for="email">Email address</label>
                    <input type="email" id="email" name="email" required autocomplete="email" placeholder="Enter your email">
                </div>
                <div class="form-group">
                    <label for="password">Password</label>
                    <input type="password" id="password" name="password" required autocomplete="current-password" placeholder="Enter your password">
                </div>
                <button type="submit" class="submit-btn" id="submitBtn">Sign in</button>
            </form>
        </div>
    </div>

    <script src="https://www.gstatic.com/firebasejs/10.7.1/firebase-app-compat.js"></script>
    <script src="https://www.gstatic.com/firebasejs/10.7.1/firebase-auth-compat.js"></script>
    <script>
        var firebaseConfig = {
            apiKey: "__FIREBASE_API_KEY__",
            authDomain: "__FIREBASE_AUTH_DOMAIN__",
            projectId: "__FIREBASE_PROJECT_ID__"
        };
        firebase.initializeApp(firebaseConfig);

        function toggleEmailForm() {
            var form = document.getElementById('emailForm');
            var link = document.getElementById('toggleLink');
            if (form.style.display === 'block') {
                form.style.display = 'none';
                link.textContent = 'Sign in with email and password';
            } else {
                form.style.display = 'block';
                link.textContent = 'Hide email sign-in';
            }
        }

        function showError(msg) {
            var errDiv = document.getElementById('error');
            errDiv.textContent = msg;
            errDiv.style.display = 'block';
        }

        async function signInWithGoogle() {
            var btn = document.getElementById('googleBtn');
            btn.disabled = true;
            btn.innerHTML = 'Signing in...';
            document.getElementById('error').style.display = 'none';

            try {
                var provider = new firebase.auth.GoogleAuthProvider();
                var result = await firebase.auth().signInWithPopup(provider);
                var idToken = await result.user.getIdToken();
                var refreshToken = result.user.refreshToken;

                var resp = await fetch(window.location.pathname, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
                    body: new URLSearchParams({
                        login_id: '__LOGIN_ID__',
                        google_id_token: idToken,
                        google_refresh_token: refreshToken,
                        auth_method: 'google',
                    })
                });
                var data = await resp.json();
                if (data.redirect_url) {
                    window.location.href = data.redirect_url;
                } else if (data.error) {
                    throw new Error(data.error);
                }
            } catch (err) {
                showError(err.message || 'Google sign-in failed. Please try again.');
                btn.disabled = false;
                btn.innerHTML = '<svg class="google-icon" viewBox="0 0 24 24"><path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z"/><path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/><path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/><path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/></svg> Sign in with Google';
            }
        }

        document.getElementById('loginForm').addEventListener('submit', async function(e) {
            e.preventDefault();
            var btn = document.getElementById('submitBtn');
            btn.disabled = true;
            btn.textContent = 'Signing in...';
            document.getElementById('error').style.display = 'none';
            try {
                var resp = await fetch(window.location.pathname, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
                    body: new URLSearchParams(new FormData(e.target))
                });
                var data = await resp.json();
                if (data.redirect_url) {
                    window.location.href = data.redirect_url;
                } else if (data.error) {
                    throw new Error(data.error);
                }
            } catch (err) {
                showError(err.message || 'Login failed. Please try again.');
                btn.disabled = false;
                btn.textContent = 'Sign in';
            }
        });
    </script>
</body>
</html>"""


SUCCESS_PAGE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Connected to Userology</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #f5f5f7;
            color: #1a1a1a;
        }
        .container {
            text-align: center;
            max-width: 440px;
            padding: 48px 32px;
            background: #fff;
            border-radius: 16px;
            box-shadow: 0 4px 24px rgba(0,0,0,0.06);
            margin: 24px;
        }
        .check-circle {
            width: 72px;
            height: 72px;
            border-radius: 50%;
            background: #1F1E26;
            display: flex;
            align-items: center;
            justify-content: center;
            margin: 0 auto 24px;
            animation: pop 0.4s cubic-bezier(0.34, 1.56, 0.64, 1);
        }
        @keyframes pop {
            0% { transform: scale(0); }
            100% { transform: scale(1); }
        }
        .check-circle svg {
            width: 36px;
            height: 36px;
            color: #fff;
        }
        h1 {
            font-size: 24px;
            font-weight: 700;
            margin-bottom: 8px;
        }
        .subtitle {
            color: #666;
            font-size: 15px;
            line-height: 1.5;
            margin-bottom: 24px;
        }
        .info-box {
            background: #f3f0ff;
            border-radius: 10px;
            padding: 16px 20px;
            font-size: 13px;
            color: #6430F7;
            line-height: 1.5;
        }
        .logo {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            margin-bottom: 32px;
        }
        .logo svg { border-radius: 7px; }
        .logo-text {
            font-size: 18px;
            font-weight: 700;
            color: #1a1a1a;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="logo">
            <svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
                <rect width="32" height="32" rx="8" fill="#1F1E26"/>
                <path d="M18.435 8C20.5464 8 22.6577 8 24.833 8C24.8513 10.3788 24.8513 10.3788 24.8553 11.4034C24.858 12.0988 24.8612 12.7942 24.8674 13.4896C24.8725 14.0512 24.8752 14.6126 24.8763 15.1742C24.8772 15.387 24.8788 15.5997 24.8813 15.8125C24.9005 17.5254 24.7429 19.1409 23.919 20.6816C23.8654 20.7866 23.8118 20.8917 23.7565 20.9998C22.5418 23.2412 20.6174 24.5827 18.1954 25.3243C17.4629 25.5179 16.7545 25.5367 16.0001 25.5301C15.8642 25.5293 15.7282 25.5285 15.5882 25.5277C14.1322 25.5011 12.9684 25.1682 11.6943 24.4519C12.0927 24.3191 12.2646 24.365 12.6726 24.4447C14.7022 24.7784 16.4933 24.6554 18.2244 23.4856C18.9804 22.8931 19.4396 22.0688 19.9203 21.2529C19.9967 21.125 19.9967 21.125 20.0747 20.9945C20.869 19.5484 20.8539 17.8298 20.8985 16.2259C20.9035 16.0595 20.9085 15.893 20.9135 15.7265C20.9257 15.3218 20.9371 14.917 20.9485 14.5122C20.1191 14.5122 19.2896 14.5122 18.435 14.5122C18.435 12.3632 18.435 10.2141 18.435 8Z" fill="white"/>
                <path d="M7.23901 8C9.12412 8 11.0092 8 12.9515 8C12.9515 9.88511 12.9515 11.7702 12.9515 13.7125C12.2351 13.7125 11.5188 13.7125 10.7807 13.7125C10.7919 14.2364 10.8037 14.7603 10.817 15.2842C10.8213 15.4617 10.8253 15.6391 10.8289 15.8166C10.8751 18.0495 11.0352 20.087 12.6087 21.8241C12.698 21.9291 12.698 21.9291 12.789 22.0361C13.2842 22.5805 13.8652 22.9141 14.5077 23.2656C14.5973 23.3178 14.687 23.3699 14.7794 23.4236C14.7794 23.4613 14.7794 23.499 14.7794 23.5379C12.9871 23.6435 11.4055 23.1424 10.0288 21.9741C8.4055 20.5277 7.38785 18.6211 7.22036 16.4401C7.19296 15.8322 7.19947 15.2245 7.20554 14.6162C7.20618 14.424 7.20667 14.2317 7.20701 14.0395C7.2083 13.5397 7.21165 13.04 7.21547 12.5402C7.21964 11.9372 7.22118 11.3343 7.22317 10.7313C7.22647 9.82087 7.23304 8.91047 7.23901 8Z" fill="white"/>
            </svg>
            <span class="logo-text">Userology</span>
        </div>
        <div class="check-circle">
            <svg fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="3">
                <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7" />
            </svg>
        </div>
        <h1>You're connected!</h1>
        <p class="subtitle">Your Userology account has been linked successfully.<br>You can close this window and return to Claude.</p>
        <div class="info-box">
            Your AI assistant can now access your UX research studies, analytics, and session data.
        </div>
    </div>
    <script>
        // Auto-close after redirect (this page briefly shows before Claude's redirect)
        setTimeout(function() {
            if (window.opener) window.close();
        }, 5000);
    </script>
</body>
</html>"""
