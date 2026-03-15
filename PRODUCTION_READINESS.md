# Production Readiness Checklist

This guide covers everything needed to take the Userology MCP server from local development to production-ready for public use.

---

## 🔐 Problem 1: Token Expiration

### Current Situation
- Firebase ID tokens expire every **1 hour**
- Users must manually update tokens in their Claude Desktop config
- This creates a poor user experience

### Solution: Implement Automatic Token Refresh

Since the Userology platform uses **Firebase Authentication**, we can implement Firebase's refresh token flow.

#### How It Works
1. User provides a **refresh token** (long-lived, doesn't expire)
2. MCP server automatically requests new ID tokens before they expire
3. No manual intervention needed

#### Implementation Steps

**Step 1: Update Environment Configuration**

Update `.env.example` and `.env`:
```bash
# Auth Mode 1: User Token with Auto-Refresh (Recommended)
USEROLOGY_REFRESH_TOKEN=your-firebase-refresh-token-here

# Auth Mode 2: Firebase ID Token (expires in 1 hour, for testing only)
# USEROLOGY_ID_TOKEN=your-id-token-here
```

**Step 2: Add Firebase Admin SDK**

```bash
cd d:\Userology\userology-mcp-server
pip install firebase-admin
```

**Step 3: Update `pyproject.toml`**
Add to dependencies:
```toml
dependencies = [
    "mcp[cli]>=1.0.0",
    "httpx>=0.27.0",
    "python-dotenv>=1.0.0",
    "websockets>=12.0",
    "firebase-admin>=6.0.0",  # NEW
]
```

**Step 4: Create Token Refresh Manager**

Create new file: `src/userology_mcp/token_manager.py`

```python
"""Firebase token refresh manager."""
import os
import time
import threading
from typing import Optional
import firebase_admin
from firebase_admin import credentials, auth as firebase_auth

class TokenManager:
    def __init__(self, refresh_token: str):
        self.refresh_token = refresh_token
        self._id_token: Optional[str] = None
        self._expires_at: float = 0
        self._lock = threading.Lock()
       
        # Initialize Firebase Admin (for token verification only)
        if not firebase_admin._apps:
            cred = credentials.Certificate({
                "type": "service_account",
                # Minimal config - only needed for verification
            })
            firebase_admin.initialize_app(cred)
   
    def get_valid_token(self) -> str:
        """Get a valid ID token, refreshing if necessary."""
        with self._lock:
            # Check if current token is still valid (with 5-minute buffer)
            if self._id_token and time.time() < (self._expires_at - 300):
                return self._id_token
           
            # Refresh the token
            self._refresh_token_internal()
            return self._id_token
   
    def _refresh_token_internal(self):
        """Internal method to refresh the Firebase ID token."""
        # Use Firebase REST API to exchange refresh token for new ID token
        import requests
       
        response = requests.post(
            "https://securetoken.googleapis.com/v1/token",
            params={"key": os.getenv("FIREBASE_API_KEY", "")},
            json={
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token
            }
        )
       
        if response.status_code != 200:
            raise Exception(f"Token refresh failed: {response.text}")
       
        data = response.json()
        self._id_token = data["id_token"]
       
        # Tokens expire in 1 hour (3600 seconds)
        self._expires_at = time.time() + 3600
```

**Step 5: Update `auth.py`**

Modify to use token manager:

```python
from typing import Optional
from .token_manager import TokenManager

@dataclass
class AuthConfig:
    base_url: str
    tenant_id: str
    id_token: Optional[str] = None
    refresh_token: Optional[str] = None
    _token_manager: Optional[TokenManager] = None

    @staticmethod
    def from_env() -> "AuthConfig":
        refresh_token = os.environ.get("USEROLOGY_REFRESH_TOKEN")
        id_token = os.environ.get("USEROLOGY_ID_TOKEN")
       
        if not refresh_token and not id_token:
            raise ValueError("Either USEROLOGY_REFRESH_TOKEN or USEROLOGY_ID_TOKEN must be set")
       
        config = AuthConfig(
            base_url=os.environ.get("USEROLOGY_API_BASE_URL", "https://dev.userology.info/researcher/api"),
            tenant_id=os.environ["USEROLOGY_TENANT_ID"],
            refresh_token=refresh_token,
            id_token=id_token
        )
       
        # Initialize token manager if refresh token is provided
        if refresh_token:
            config._token_manager = TokenManager(refresh_token)
       
        return config
   
    def get_auth_headers(self) -> dict[str, str]:
        """Get authentication headers with auto-refreshed token."""
        if self._token_manager:
            token = self._token_manager.get_valid_token()
            return {"Authorization": f"Bearer {token}"}
        elif self.id_token:
            return {"Authorization": f"Bearer {self.id_token}"}
        return {}
```

**Step 6: Update Setup Guide**

Update `CLAUDE_DESKTOP_SETUP.md` to instruct users how to get their refresh token from Firebase.

---

## 📦 Problem 2: PyPI Publication

### Checklist

- [x] Package metadata updated (`pyproject.toml`)
- [x] LICENSE file added
- [x] README comprehensive
- [x] `.gitignore` prevents credential leaks
- [ ] Package built and tested locally
- [ ] Uploaded to TestPyPI
- [ ] Uploaded to production PyPI

**Next Steps:** Follow `PYPI_DEPLOYMENT.md`

---

## 🚀 Problem 3: Distribution & Onboarding

### Current State
- MCP servers only work with **desktop apps** (Claude Desktop, Cursor, Windsurf)
- Web versions of ChatGPT/Claude **do not support MCP**

### Distribution Options

#### Option A: PyPI Package (Recommended)
**Status:** Ready to publish

**User Installation:**
```bash
pip install userology-mcp-server
```

**Pros:**
- ✅ Easy installation
- ✅ Version management
- ✅ Widely adopted distribution method

**Cons:**
- ❌ Still requires manual Claude Desktop config
- ❌ Each user needs their own credentials

#### Option B: Pre-configured Installer Script
Create an installer that automates setup:

```bash
# userology-mcp-install.ps1 (Windows PowerShell)
# Downloads package, configures Claude Desktop, prompts for credentials

pip install userology-mcp-server

Write-Host "Please enter your Userology credentials:"
$tenantId = Read-Host "Tenant ID"
$refreshToken = Read-Host "Refresh Token" -AsSecureString

# Update Claude Desktop config
$config = Get-Content "$env:APPDATA\Claude\claude_desktop_config.json" | ConvertFrom-Json
$config.mcpServers.userology = @{
    command = "userology-mcp"
    env = @{
        USEROLOGY_TENANT_ID = $tenantId
        USEROLOGY_REFRESH_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($refreshToken))
    }
}
$config | ConvertTo-Json -Depth 10 | Set-Content "$env:APPDATA\Claude\claude_desktop_config.json"

Write-Host "✅ Installation complete! Please restart Claude Desktop."
```

---

## 📚 Problem 4: Documentation for Users

### Required Documentation

**1. Getting Started Guide** (for non-technical users)
- How to get Userology credentials
- How to find tenant ID
- How to get refresh token
- Step-by-step installation with screenshots

**2. Troubleshooting Guide**
- "Claude can't find tools" → Check config location
- "Authentication failed" → Token expired or invalid
- "Connection refused" → Check API base URL

**3. Video Walkthrough** (5-minute demo)
- Installing the package
- Configuring Claude Desktop
- Creating a study via AI
- Viewing analytics

---

## 🔒 Problem 5: Security & Compliance

### Token Security
- [x] No hardcoded tokens in source code
- [x] `.env` in `.gitignore`
- [ ] Document token rotation best practices
- [ ] Add token validation on startup

### Data Privacy
- [ ] Document what data is sent to AI providers (via Portkey)
- [ ] GDPR compliance statement
- [ ] Terms of service for MCP users

---

## 🎯 Production Go-Live Checklist

### Phase 1: Core Functionality (Week 1)
- [ ] Implement automatic token refresh
- [ ] Test with 5 beta users
- [ ] Publish to TestPyPI
- [ ] Create installation video

### Phase 2: Polish & Documentation (Week 2)
- [ ] Write comprehensive user guide
- [ ] Create troubleshooting FAQ
- [ ] Set up support channel (Discord/Slack)
- [ ] Publish to production PyPI

### Phase 3: Scale & Monitor (Week 3+)
- [ ] Monitor error rates (Datadog/Sentry)
- [ ] Collect user feedback
- [ ] Iterate on UX improvements
- [ ] Consider building web UI alternative

---

## 💡 Future Enhancements

1. **OAuth Flow** - Instead of manual token copy/paste, implement proper OAuth
2. **GUI Installer** - Electron app that handles entire setup
3. **Web Dashboard** - For users who can't use desktop apps
4. **Team Sharing** - Shared tenant credentials for organizations

---

## ✅ Immediate Next Steps

1. **Implement token refresh** (2-3 hours)
2. **Test locally** with refresh token flow
3. **Publish to PyPI** (followuse `PYPI_DEPLOYMENT.md`)
4. **Create user guide** with credential instructions
5. **Beta test** with 3-5 researchers

**Estimated Time to Production:** 1-2 weeks
