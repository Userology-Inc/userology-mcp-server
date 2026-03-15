"""Authentication configuration for the Userology API."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class AuthConfig:
    """Immutable authentication configuration loaded from environment."""

    base_url: str
    tenant_id: str
    # Either user-token mode or service-key mode
    id_token: str | None = None
    service_api_key: str | None = None
    service_api_secret: str | None = None

    @classmethod
    def from_env(cls, allow_empty_for_oauth: bool = False) -> "AuthConfig":
        """Build config from environment variables.

        Priority: service API keys > user ID token.

        Args:
            allow_empty_for_oauth: If True, don't raise errors for missing
                tenant_id or auth tokens (they'll be injected at runtime
                via the OAuth flow).
        """
        base_url = os.environ.get("USEROLOGY_API_BASE_URL", "https://dev.userology.info/researcher/api")
        tenant_id = os.environ.get("USEROLOGY_TENANT_ID", "")
        if not tenant_id and not allow_empty_for_oauth:
            raise ValueError("USEROLOGY_TENANT_ID environment variable is required")

        service_key = os.environ.get("USEROLOGY_SERVICE_API_KEY")
        service_secret = os.environ.get("USEROLOGY_SERVICE_API_SECRET")
        id_token = os.environ.get("USEROLOGY_ID_TOKEN")

        if not service_key and not id_token and not allow_empty_for_oauth:
            raise ValueError(
                "Either USEROLOGY_ID_TOKEN or both USEROLOGY_SERVICE_API_KEY and "
                "USEROLOGY_SERVICE_API_SECRET must be set"
            )

        return cls(
            base_url=base_url.rstrip("/"),
            tenant_id=tenant_id,
            id_token=id_token,
            service_api_key=service_key,
            service_api_secret=service_secret,
        )

    @property
    def headers(self) -> dict[str, str]:
        """Return authentication headers for the researcher-service API."""
        hdrs: dict[str, str] = {"tenantid": self.tenant_id}
        if self.service_api_key and self.service_api_secret:
            hdrs["x-service-api-key"] = self.service_api_key
            hdrs["x-service-api-secret"] = self.service_api_secret
        elif self.id_token:
            hdrs["Authorization"] = f"Bearer {self.id_token}"
        return hdrs
