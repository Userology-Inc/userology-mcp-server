# Userology MCP Server — Current State

> **Last updated:** 2026-03-03

## What is this?

A remote [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that lets AI assistants (Claude, etc.) access Userology's research tools. Users connect via **Claude.ai → Settings → Connectors → Add Custom** using the URL `https://mcp.userology.co`.

## Architecture

```
Claude.ai ──HTTPS──▶ mcp.userology.co (Cloudflare DNS)
                         │
                    nginx (SSL termination, Let's Encrypt)
                         │
                    :8080 Docker container (FastMCP + Uvicorn)
                         │
                    EC2 instance: 52.33.203.230 (us-west-2)
```

## Tools Exposed (5)

| Tool | Description |
|------|-------------|
| `create_study` | Create a new UX research study |
| `list_studies` | List studies for an organization |
| `get_study_results` | Fetch results/insights for a study |
| `create_survey` | Create a survey with custom questions |
| `get_survey_responses` | Retrieve survey responses |

## Auth Flow

OAuth 2.1 with Firebase Authentication as the identity provider:

1. Claude discovers endpoints via `/.well-known/oauth-authorization-server`
2. Claude calls `/register` (dynamic client registration — **must be enabled**)
3. User is redirected to `/userology/login` — a branded page with **Google sign-in** and email/password
4. Firebase JS SDK authenticates the user → returns `id_token` + `refresh_token`
5. Server generates an auth code → redirects back to Claude
6. Claude exchanges code for access token at `/token`

**Key files:**
- `src/userology_mcp/oauth.py` — OAuth provider, login page HTML, token management
- `src/userology_mcp/server.py` — FastMCP server, tool definitions, login route

## Deployment

- **Host:** AWS EC2 `52.33.203.230` (Amazon Linux 2023, `t2.micro`)
- **Docker:** Single container `userology-mcp`, port 8080, `--restart unless-stopped`
- **SSL:** nginx reverse proxy with Let's Encrypt cert for `mcp.userology.co`
- **DNS:** `mcp.userology.co` → A record → `52.33.203.230` (Cloudflare)
- **Security Group:** `sg-0dfb7b1a7d93272e6` — ports 22, 80, 443, 8080 open to `0.0.0.0/0`

### Deploy a change

```bash
# From local machine:
scp -i MCP-anurag.pem src/userology_mcp/*.py ec2-user@52.33.203.230:~/userology-mcp-server/src/userology_mcp/

# On EC2:
cd ~/userology-mcp-server
sudo docker stop userology-mcp && sudo docker rm userology-mcp
sudo docker build -t userology-mcp .
sudo docker run -d --name userology-mcp --restart unless-stopped \
  --env-file .env.docker \
  -e MCP_SERVER_BASE_URL=https://mcp.userology.co \
  -p 8080:8080 userology-mcp
```

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `USEROLOGY_FIREBASE_API_KEY` | Firebase Web API key (enables OAuth) |
| `MCP_SERVER_BASE_URL` | Public URL, e.g. `https://mcp.userology.co` |

## Known Gotchas

- **`ClientRegistrationOptions(enabled=True)`** must be set in `AuthSettings` — the MCP SDK defaults to `False`, which causes Claude.ai to fail with a cryptic error
- **In-memory token storage** — all OAuth state (clients, tokens, auth codes) is lost on container restart. Needs Redis/DB for production scale
- **Firebase `authDomain`** is hardcoded to `userologyai.firebaseapp.com` in the login page HTML
- The login page HTML uses `__PLACEHOLDER__` style replacements (not Python `.format()`) to avoid conflicts with CSS/JS curly braces
