# Token Refresh Guide

## Problem: Firebase JWT Tokens Expire

Firebase ID tokens expire after **1 hour**. When this happens, all MCP tool calls will fail with authentication errors.

---

## Quick Fix: Manual Token Refresh

### Step 1: Get a Fresh Token

1. Open the Userology researcher app in your browser
2. Open DevTools (F12)
3. Go to **Application** → **Local Storage**
4. Find and copy the `authToken` or similar field (the JWT token)

### Step 2: Update Claude Desktop Config

Edit `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "userology": {
      "command": "python",
      "args": ["-m", "userology_mcp.server"],
      "env": {
        "USEROLOGY_TENANT_ID": "org-447b59a3-c5ec-4764-b21f-6c4d970143a8",
        "USEROLOGY_ID_TOKEN": "NEW_TOKEN_HERE"  // ← Paste fresh token
      }
    }
  }
}
```

### Step 3: Restart Claude Desktop

Completely quit and reopen Claude Desktop.

---

## Better Solution: Use Service API Keys (Recommended)

Service API keys **don't expire** and are better for MCP servers.

### How to Get Service Keys

1. Contact your Userology admin or support to provision service API keys
2. You'll receive:
   - `USEROLOGY_SERVICE_API_KEY` (starts with `sk_...`)
   - `USEROLOGY_SERVICE_API_SECRET`

### Update Claude Desktop Config

```json
{
  "mcpServers": {
    "userology": {
      "command": "python",
      "args": ["-m", "userology_mcp.server"],
      "env": {
        "USEROLOGY_API_BASE_URL": "https://dev.userology.info/researcher/api",
        "USEROLOGY_TENANT_ID": "org-447b59a3-c5ec-4764-b21f-6c4d970143a8",
        "USEROLOGY_SERVICE_API_KEY": "sk_your_key_here",
        "USEROLOGY_SERVICE_API_SECRET": "your_secret_here"
      }
    }
  }
}
```

**Remove** the `USEROLOGY_ID_TOKEN` line — the auth manager will automatically use service keys when present.

---

## Automatic Token Refresh (Future Enhancement)

**Not yet implemented**, but possible via:

1. **OAuth refresh token flow** — Store refresh token, auto-renew before expiry
2. **Token refresh endpoint** — Hit an endpoint to get a new token when the current one is close to expiring
3. **Session extension** — Extend the session on each successful API call

For now, **use service API keys** to avoid this issue entirely.
