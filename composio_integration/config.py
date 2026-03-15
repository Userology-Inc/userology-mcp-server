"""Configuration loader for the Composio + Userology integration."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load .env from the composio_integration dir OR the parent userology-mcp-server dir
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))


@dataclass
class Config:
    """All configuration required to run the integration."""

    # ── Composio ──────────────────────────────────────────
    composio_api_key: str

    # ── Userology API ─────────────────────────────────────
    userology_base_url: str
    userology_tenant_id: str
    service_api_key: str | None
    service_api_secret: str | None

    # ── Firebase auth (at least one of these must be set) ─
    firebase_api_key: str | None   # Firebase Web API key (for refresh flow)
    refresh_token: str | None      # Long-lived refresh token
    id_token: str | None           # Short-lived ID token (fallback)

    # ── Google Gemini ─────────────────────────────────────
    google_api_key: str | None

    @classmethod
    def from_env(cls) -> "Config":
        """Load config from environment variables."""
        composio_api_key = os.environ.get("COMPOSIO_API_KEY", "")
        if not composio_api_key:
            raise ValueError("COMPOSIO_API_KEY must be set")

        base_url = os.environ.get("USEROLOGY_API_BASE_URL", "https://dev.userology.info/researcher/api")
        tenant_id = os.environ.get("USEROLOGY_TENANT_ID", "")
        if not tenant_id:
            raise ValueError("USEROLOGY_TENANT_ID must be set")

        service_api_key = os.environ.get("USEROLOGY_SERVICE_API_KEY")
        service_api_secret = os.environ.get("USEROLOGY_SERVICE_API_SECRET")

        firebase_api_key = os.environ.get("USEROLOGY_FIREBASE_API_KEY")
        refresh_token = os.environ.get("USEROLOGY_REFRESH_TOKEN")
        id_token = os.environ.get("USEROLOGY_ID_TOKEN")

        if not any([service_api_key, refresh_token, id_token]):
            raise ValueError(
                "No auth credentials found. Set USEROLOGY_SERVICE_API_KEY (preferred), "
                "or USEROLOGY_REFRESH_TOKEN/USEROLOGY_ID_TOKEN."
            )

        google_api_key = os.environ.get("GOOGLE_API_KEY")

        return cls(
            composio_api_key=composio_api_key,
            userology_base_url=base_url.rstrip("/"),
            userology_tenant_id=tenant_id,
            service_api_key=service_api_key,
            service_api_secret=service_api_secret,
            firebase_api_key=firebase_api_key,
            refresh_token=refresh_token,
            id_token=id_token,
            google_api_key=google_api_key,
        )
