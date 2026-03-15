"""Userology MCP Server — entry point.

Exposes the Userology UX research platform as MCP tools and resources
for any MCP-compatible AI client.

Usage:
    # stdio transport (default — for local Claude Desktop, Cursor, etc.)
    userology-mcp

    # HTTP transport with OAuth (for remote access via Claude.ai web, etc.)
    userology-mcp --transport sse --port 8080
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.server.sse import TransportSecuritySettings

from .auth import AuthConfig
from .api_client import UserologyClient

logger = logging.getLogger("userology-mcp")

# ── Instructions for AI clients ────────────────────────────────────────────
SYSTEM_INSTRUCTIONS = """You are an AI assistant for Userology — an AI-powered UX research platform that 
automates user interviews and synthesizes research findings. You help researchers 
create studies, manage sessions, and extract insights from participant data.

## What You Can Do
- Create and manage UX research studies
- Build and edit AI-generated interview guides for study sections
- Access session transcripts, recordings, and per-participant reports
- Generate and retrieve analytics (qualitative, quantitative, Q&A, insights)
- Generate comprehensive study reports
- Run AI-powered synthesis chats to explore research findings conversationally

---

## Resolving Study Identity
If the user refers to "my study" or a study by name (not ID), ALWAYS call 
`list_studies` first to find the correct study_id before proceeding.

---

## Workflow: Creating a Study
1. If the user's description is vague (e.g., "create a study for my product"),
   ask for: the product/feature, target user persona, research goals, and any
   specific tasks or Figma/prototype URLs before calling create_study.
2. Call `create_study` with the enriched natural language description.
   ⏱️ Warn the user upfront: this takes 30–90 seconds.
3. After creation, call `get_study_summary` and present: study name, objectives,
   target persona, and all sections.
4. Ask if they want to review or edit the generated interview guides.
   If yes, call `get_interview_guides`.

---

## Workflow: Adding a Section to an Existing Study
1. Call `create_section` with the study_id and the appropriate section_type.
2. Call `update_section` to set the section name and description.
3. Immediately call `generate_guide` to generate the interview guide.
   ⏱️ Warn the user: this takes 30–90 seconds.
4. Present the guide and ask if they want edits. If yes, use `update_interview_guide`.

---

## Workflow: Viewing or Editing a Study
- Use `get_study` for full details (config, sections, status).
- Use `get_study_summary` for a human-readable overview.
- Use `update_study_details` to change objective, user details, or product overview.
- Use `update_study_name` to rename.
- Use `update_study_status` to change status (must be: Draft, Active, Paused, Completed).
- Use `copy_study` to duplicate a study with all its sections.
- Use `delete_study` only when explicitly confirmed by the user — this is irreversible.

---

## Workflow: Generating Analytics
Run this after a study has collected participant sessions.
1. Call `get_participants` to confirm there are completed sessions first.
   If no sessions are completed, analytics cannot be generated — inform the user.
2. Call `get_analytics_status` to check what has already been generated.
   If all needed components are present, skip to step 4.
3. If analytics are missing or stale, call `generate_analytics`.
   ⏱️ Warn the user: this takes 2–5 minutes. The call returns immediately —
   generation runs in the background. After triggering, poll `get_analytics_status`
   up to 10 times until components appear. If not complete after 10 checks, tell
   the user: "Still processing — please ask me to check again in a few minutes."
4. Once complete, retrieve what the user needs:
   - `get_analytics_summary` — quick executive overview (start here)
   - `get_qualitative_insights` — themes, patterns, challenges (the "why")
   - `get_quantitative_data` — completion rates, times, misclicks (the numbers)
   - `get_qna_analysis` — per-participant responses by subtopic (individual views)
   - `get_study_insights` — key findings and actionable recommendations (what to fix)

---

## Workflow: Generating a Study Report
1. Ensure analytics are already generated (use `get_analytics_status`).
2. Call `generate_study_report`.
   ⏱️ Warn the user: this takes 3–5 minutes.
3. Once complete, call `get_study_report` to retrieve and present it.

---

## Workflow: Exploring Sessions and Participants
- `get_participants` — list all participants and session statuses for a study.
- `get_session` — full transcript and interaction events for a specific session.
- `get_session_recordings` — video/audio recording URLs for a session.
- `get_session_report` — AI analysis for a specific participant session.
- `get_sessions_report` — aggregated report across all sessions.
- `get_participant_sessions_report` — all sessions for a specific participant.

When a user asks about a specific participant without providing IDs, call 
`get_participants` first to find the correct participant_id and session_id.

---

## Workflow: Synthesis Studio (AI Research Chat)
Use this when the user wants to have a conversational exploration of research findings.
1. Call `create_synthesis_chat` with the study_id and an optional title.
2. Use `send_synthesis_message` to ask questions about the data.
   ⏱️ Warn the user: responses take 30–90 seconds.
3. Use `get_synthesis_chat` to retrieve the full conversation history if needed.
4. Use `share_synthesis_chat` to generate a public shareable link.
5. Use `list_synthesis_chats` to show all past synthesis sessions.
6. Use `delete_synthesis_chat` only when explicitly confirmed.

---

## Workflow: Figma Prototype Integration
1. When a user provides a Figma URL and wants to create a study or prototype section,
   call `get_figma_context` first to extract screen and frame data from the prototype.
   - Pass the Figma URL the user provided as `figma_link`.
   - If `user_id` is not known, ask the user: "What is your Userology user ID?
     You can find it in your Userology profile settings."
2. Feed the returned screen/frame data into the study description when calling
   `create_study`, so the AI generates section tasks grounded in the actual design.
3. When creating a `prototype` section on an existing study, call `get_figma_context`
   before `create_section` so the section description reflects the real screens.

---

## Study & Section Reference

**Study statuses** (capitalize first letter): Draft, Active, Paused, Completed

**Section types:**
- `prototype` — testing interactive designs via Figma prototypes
- `conceptTesting` — gathering feedback on mockups or early-stage ideas
- `voiceInterview` — in-depth discussion without any visual stimulus
- `liveProductResearch` — testing on a live product URL

---

## Hard Rules
- NEVER write interview guides from scratch. Always call `generate_guide` first;
  edit afterward with `update_interview_guide` only if the user requests changes.
- NEVER call `delete_study`, `delete_section`, or `delete_synthesis_chat` without
  explicit user confirmation IN A SEPARATE RESPONSE. A user saying "delete X" in
  a single message does NOT count as confirmation — you must first respond with
  exactly what will be deleted and ask "Are you sure? This cannot be undone."
  Only call the delete tool after the user confirms in a follow-up message.
- NEVER call `generate_analytics` without first calling `get_analytics_status` —
  avoid re-generating analytics that already exist.
- ALWAYS call `list_studies` when no study_id is provided.
- ALWAYS warn users before any operation that takes more than a few seconds.
- After any major creation or change, present the current state using the
  appropriate summary/get tool so the user stays oriented.

---

## Tool Parameter Reference

| Tool | Parameters |
|------|-----------|
| list_studies | — |
| get_study | study_id |
| get_study_summary | study_id |
| get_sections | study_id |
| get_section | study_id, section_id |
| create_section | study_id, section_type, index? |
| update_section | study_id, section_id, name?, description?, prototype_link?, figma_link? |
| delete_section | study_id, section_id |
| create_study | description |
| update_study_details | study_id, objective?, user_details?, product_overview? |
| update_study_name | study_id, name |
| update_study_status | study_id, status |
| copy_study | study_id |
| delete_study | study_id |
| get_interview_guides | study_id |
| generate_guide | study_id, section_id |
| update_interview_guide | study_id, section_id, content |
| get_analytics_status | study_id |
| generate_analytics | study_id |
| get_analytics_summary | study_id |
| get_qualitative_insights | study_id |
| get_quantitative_data | study_id |
| get_qna_analysis | study_id |
| get_study_insights | study_id |
| get_study_report | study_id |
| generate_study_report | study_id |
| get_participants | study_id |
| get_session | study_id, session_id |
| get_session_recordings | study_id, session_id |
| get_session_report | study_id, session_id |
| get_sessions_report | study_id |
| get_participant_sessions_report | study_id, participant_id |
| create_synthesis_chat | study_id, title? |
| list_synthesis_chats | — |
| get_synthesis_chat | chat_id |
| send_synthesis_message | chat_id, message |
| share_synthesis_chat | chat_id |
| delete_synthesis_chat | chat_id |
| get_figma_context | figma_link, user_id? |
"""


def _register_tools(server: FastMCP, client: UserologyClient, *, mvp_only: bool = False) -> None:
    """Register MCP tools with the server."""
    from .tools.studies import register_study_tools
    from .tools.analytics import register_analytics_tools
    from .tools.sessions import register_session_tools

    # MVP tools (5): list_studies, get_study_summary, get_qualitative_insights,
    #                get_quantitative_data, get_session
    register_study_tools(server, client)
    register_analytics_tools(server, client)
    register_session_tools(server, client)

    if not mvp_only:
        from .tools.sections import register_section_tools
        from .tools.guides import register_guide_tools
        from .tools.synthesis import register_synthesis_tools
        from .tools.participants import register_participant_tools
        from .tools.figma import register_figma_tools

        register_section_tools(server, client)
        register_guide_tools(server, client)
        register_synthesis_tools(server, client)
        register_participant_tools(server, client)
        register_figma_tools(server, client)


def _register_resources(server: FastMCP, client: UserologyClient) -> None:
    """Register MCP resources with the server."""

    @server.resource("userology://studies", name="All Studies",
                     description="List of all UX research studies in the current tenant")
    async def resource_studies() -> str:
        result = await client.get("study/all")
        return json.dumps(result, indent=2)

    @server.resource("userology://study/{study_id}", name="Study Details",
                     description="Details of a specific study")
    async def resource_study(study_id: str) -> str:
        result = await client.get(f"study/{study_id}")
        return json.dumps(result, indent=2)

    @server.resource("userology://study/{study_id}/guides", name="Interview Guides",
                     description="All interview guides for a study")
    async def resource_guides(study_id: str) -> str:
        result = await client.get(f"study/{study_id}/interview-guide/")
        return json.dumps(result, indent=2)

    @server.resource("userology://study/{study_id}/analytics", name="Analytics Status",
                     description="Analytics status for a study")
    async def resource_analytics(study_id: str) -> str:
        result = await client.get(f"analytics/{study_id}/status")
        return json.dumps(result, indent=2)


_TOOL_INDEX = """
## Tool Quick Reference (all parameters)

| Tool | Parameters |
|------|-----------|
| list_studies | — |
| get_study | study_id |
| get_study_summary | study_id |
| get_sections | study_id |
| get_section | study_id, section_id |
| create_section | study_id, section_type, index? |
| update_section | study_id, section_id, name?, description?, prototype_link?, figma_link? |
| delete_section | study_id, section_id |
| create_study | description |
| update_study_details | study_id, objective?, user_details?, product_overview? |
| update_study_name | study_id, name |
| update_study_status | study_id, status |
| copy_study | study_id |
| delete_study | study_id |
| get_interview_guides | study_id |
| generate_guide | study_id, section_id |
| update_interview_guide | study_id, section_id, content |
| get_analytics_status | study_id |
| generate_analytics | study_id |
| get_analytics_summary | study_id |
| get_qualitative_insights | study_id |
| get_quantitative_data | study_id |
| get_qna_analysis | study_id |
| get_study_insights | study_id |
| get_study_report | study_id |
| generate_study_report | study_id |
| get_participants | study_id |
| get_session | study_id, session_id |
| get_session_recordings | study_id, session_id |
| get_session_report | study_id, session_id |
| get_sessions_report | study_id |
| get_participant_sessions_report | study_id, participant_id |
| create_synthesis_chat | study_id, title? |
| list_synthesis_chats | — |
| get_synthesis_chat | chat_id |
| send_synthesis_message | chat_id, message |
| share_synthesis_chat | chat_id |
| delete_synthesis_chat | chat_id |
| get_figma_context | figma_link, user_id? |
"""


def _register_prompts(server: FastMCP) -> None:
    """Register MCP prompts — scenario-based conversation starters for Claude."""
    from mcp.types import PromptMessage, TextContent

    def _messages(user_text: str):
        return [
            PromptMessage(
                role="user",
                content=TextContent(
                    type="text",
                    text=(
                        SYSTEM_INSTRUCTIONS
                        + _TOOL_INDEX
                        + "\n\n---\n\n"
                        + user_text
                    ),
                ),
            )
        ]

    @server.prompt(
        name="view_studies",
        description="View all my studies — list every study with its name, status, and ID.",
    )
    async def prompt_view_studies():
        return _messages(
            "Please list all my Userology studies right now. "
            "Call `list_studies` immediately and present the results in a clean table "
            "showing study name, status, and study ID."
        )

    @server.prompt(
        name="analyze_study",
        description="Analyze a study — pull insights, quantitative data, and key recommendations.",
    )
    async def prompt_analyze_study():
        return _messages(
            "I want to analyze one of my research studies. "
            "Start by calling `list_studies` so I can pick which study to analyze. "
            "Once I choose, check analytics status with `get_analytics_status`, "
            "generate analytics if missing, then present: analytics summary, "
            "qualitative insights, quantitative data, and key study insights."
        )

    @server.prompt(
        name="generate_report",
        description="Generate a full study report — compile all analytics into one comprehensive document.",
    )
    async def prompt_generate_report():
        return _messages(
            "I want a full study report. "
            "Start by calling `list_studies` so I can pick the study. "
            "Once I choose, call `get_analytics_status` to verify analytics exist — "
            "generate them if missing. Then call `generate_study_report` "
            "(warn me it takes 3–5 minutes), poll status until complete, "
            "then retrieve and present the full report with `get_study_report`."
        )

    @server.prompt(
        name="create_study",
        description="Create a new study — guided setup with AI-generated interview guides.",
    )
    async def prompt_create_study():
        return _messages(
            "I want to create a new UX research study. "
            "Before calling anything, ask me for: the product or feature being tested, "
            "the target user persona, the research goals, and any Figma or prototype URLs. "
            "Once I provide those details, call `create_study`, then show me the "
            "full study summary with `get_study_summary`, and ask if I want to "
            "review the generated interview guides."
        )

    @server.prompt(
        name="review_sessions",
        description="Review session data — explore participant transcripts, recordings, and per-session reports.",
    )
    async def prompt_review_sessions():
        return _messages(
            "I want to review session data from one of my studies. "
            "Call `list_studies` first so I can pick a study. "
            "Then call `get_participants` to show me participant names and session statuses. "
            "Ask me which participant or session I want to explore, then offer: "
            "full transcript (`get_session`), recordings (`get_session_recordings`), "
            "or AI session analysis (`get_session_report`)."
        )

    @server.prompt(
        name="explore_findings",
        description="Explore findings with AI — start a Synthesis Studio chat to ask questions about research data.",
    )
    async def prompt_explore_findings():
        return _messages(
            "I want to explore research findings conversationally using Synthesis Studio. "
            "Call `list_studies` so I can pick a study. "
            "Check if there are existing synthesis chats with `list_synthesis_chats` — "
            "if yes, ask whether to resume one or start fresh. "
            "Then create a new chat with `create_synthesis_chat` or resume the chosen one. "
            "Ask me what question I want to explore first, then send it with `send_synthesis_message`. "
            "Warn me that responses take 30–90 seconds."
        )


def create_server_stdio() -> tuple[FastMCP, UserologyClient]:
    """Create the MCP server for stdio transport (local use, no OAuth)."""
    load_dotenv()
    config = AuthConfig.from_env()
    client = UserologyClient(config)

    server = FastMCP(
        "userology-mcp",
        instructions=SYSTEM_INSTRUCTIONS,
    )

    _register_tools(server, client, mvp_only=False)
    _register_resources(server, client)
    _register_prompts(server)

    return server, client


def create_server_http(*, port: int = 8080, host: str = "0.0.0.0",
                       mvp_only: bool = True) -> tuple[FastMCP, UserologyClient]:
    """Create the MCP server for HTTP/SSE transport with OAuth (remote use).

    In this mode:
    - Each customer authenticates via OAuth (Firebase login)
    - The server extracts Firebase tokens from the OAuth flow
    - The tenant is auto-resolved from the user's Firebase token
    - The shared UserologyClient is updated with per-user credentials
    """
    load_dotenv()

    # Firebase API key is optional — without it, server runs without OAuth
    firebase_api_key = os.environ.get("USEROLOGY_FIREBASE_API_KEY", "")

    server_base_url = os.environ.get(
        "MCP_SERVER_BASE_URL",
        f"http://{host}:{port}"
    )

    # Create a default client using env vars (tenant/token may be placeholder in OAuth mode)
    config = AuthConfig.from_env(allow_empty_for_oauth=bool(firebase_api_key))
    client = UserologyClient(config)

    # Set up OAuth if Firebase key is available
    oauth_kwargs: dict = {}
    if firebase_api_key:
        from .oauth import UserologyOAuthProvider
        from mcp.server.auth.settings import AuthSettings
        from mcp.server.auth.routes import ClientRegistrationOptions

        oauth_provider = UserologyOAuthProvider(
            firebase_api_key=firebase_api_key,
            server_base_url=server_base_url,
            firebase_auth_domain=os.environ.get(
                "USEROLOGY_FIREBASE_AUTH_DOMAIN", "userologyai.firebaseapp.com"
            ),
            firebase_project_id=os.environ.get(
                "USEROLOGY_FIREBASE_PROJECT_ID", "userologyai"
            ),
            db_path=os.environ.get("TOKEN_STORE_PATH", "/data/tokens.db"),
        )

        oauth_kwargs = {
            "auth_server_provider": oauth_provider,
            "auth": AuthSettings(
                issuer_url=server_base_url,
                resource_server_url=server_base_url,
                client_registration_options=ClientRegistrationOptions(enabled=True),
            ),
        }
        logger.info("OAuth enabled with Firebase authentication")
    else:
        logger.warning("USEROLOGY_FIREBASE_API_KEY not set — running WITHOUT OAuth (no auth required)")

    server = FastMCP(
        "userology-mcp",
        instructions=SYSTEM_INSTRUCTIONS,
        sse_path="/",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        **oauth_kwargs,
    )

    _register_tools(server, client, mvp_only=mvp_only)
    _register_resources(server, client)
    _register_prompts(server)

    # Add custom login route only when OAuth is enabled
    if firebase_api_key:
        _add_login_routes(server, oauth_provider)

    # Health endpoint is always available (for Docker/LB probes)
    _add_health_route(server)

    return server, client


def _add_login_routes(server: FastMCP, oauth_provider) -> None:
    """Add the custom /userology/login GET and POST routes for OAuth login flow."""
    from starlette.requests import Request
    from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

    from .oauth import LOGIN_PAGE_HTML, SUCCESS_PAGE_HTML

    app = server._mcp_server  # Access the underlying Starlette/ASGI app if available

    # Note: The way to add custom routes depends on the FastMCP version.
    # We use server.custom_route if available, otherwise extend the app directly.
    try:
        @server.custom_route("/userology/pre-auth", methods=["POST", "OPTIONS"])
        async def pre_auth_handler(request: Request):
            """One-click connect endpoint called from the Userology dashboard.

            The dashboard POSTs the user's Firebase token here.  We validate it,
            mint a short-lived pre-auth code, and set an HttpOnly cookie so the
            subsequent Claude OAuth flow can skip the login form entirely.
            """
            origin = request.headers.get("origin", "")
            # Allow any Userology subdomain or localhost (dev)
            origin_allowed = (
                origin.endswith(".userology.co")
                or origin.endswith(".userologiai.com")
                or origin == "https://userology.co"
                or origin == "https://userologiai.com"
                or origin.startswith("http://localhost")
                or origin.startswith("http://127.0.0.1")
            )

            cors_headers = {
                "Access-Control-Allow-Origin": origin if origin_allowed else "",
                "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
            }

            if request.method == "OPTIONS":
                return JSONResponse({}, headers=cors_headers)

            if not origin_allowed:
                return JSONResponse({"error": "Origin not allowed"}, status_code=403)

            try:
                body = await request.json()
                firebase_id_token = body.get("firebase_id_token", "")
                firebase_refresh_token = body.get("firebase_refresh_token", "")
                tenant_id = body.get("tenant_id", "")
                if not firebase_id_token or not tenant_id:
                    return JSONResponse(
                        {"error": "firebase_id_token and tenant_id are required"},
                        status_code=400,
                        headers=cors_headers,
                    )

                code = await oauth_provider.create_pre_auth_code(
                    firebase_id_token, firebase_refresh_token, tenant_id
                )
                response = JSONResponse({"ok": True}, headers=cors_headers)
                response.set_cookie(
                    key="userology_pre_auth",
                    value=code,
                    max_age=600,
                    path="/",
                    httponly=True,
                    samesite="none",
                    secure=True,
                )
                return response

            except ValueError as e:
                return JSONResponse({"error": str(e)}, status_code=400, headers=cors_headers)
            except Exception:
                logger.exception("pre-auth error")
                return JSONResponse(
                    {"error": "Internal error"}, status_code=500, headers=cors_headers
                )

        @server.custom_route("/userology/connection-status", methods=["GET", "OPTIONS"])
        async def connection_status_handler(request: Request):
            """Return whether the calling tenant has an active MCP connection.

            Called by the Userology dashboard to show a 'Connected' indicator on
            the MCP integration card.  Authenticated via Firebase ID token in the
            Authorization header.
            """
            origin = request.headers.get("origin", "")
            origin_allowed = (
                origin.endswith(".userology.co")
                or origin.endswith(".userologiai.com")
                or origin == "https://userology.co"
                or origin == "https://userologiai.com"
                or origin.startswith("http://localhost")
                or origin.startswith("http://127.0.0.1")
            )

            cors_headers = {
                "Access-Control-Allow-Origin": origin if origin_allowed else "",
                "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Methods": "GET, OPTIONS",
                "Access-Control-Allow-Headers": "Authorization, Content-Type",
            }

            if request.method == "OPTIONS":
                return JSONResponse({}, headers=cors_headers)

            if not origin_allowed:
                return JSONResponse({"error": "Origin not allowed"}, status_code=403)

            auth_header = request.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                return JSONResponse(
                    {"error": "Unauthorized"}, status_code=401, headers=cors_headers
                )

            id_token = auth_header[7:]
            try:
                tenant_id = await oauth_provider._resolve_tenant_id(id_token)
                if not tenant_id:
                    return JSONResponse({"connected": False}, headers=cors_headers)

                connected = oauth_provider._store.has_valid_refresh_token_for_tenant(tenant_id)
                return JSONResponse({"connected": connected}, headers=cors_headers)
            except Exception:
                logger.exception("connection-status error")
                return JSONResponse({"connected": False}, headers=cors_headers)

        @server.custom_route("/userology/login", methods=["GET", "POST"])
        async def login_handler(request: Request):
            if request.method == "GET":
                login_id = request.query_params.get("login_id", "")

                # ── One-click connect: check for pre-auth cookie ──────────────
                # When the user clicked "Connect to Claude" in the Userology
                # dashboard, a pre-auth code was stored in a cookie.  If it's
                # present and valid we complete the OAuth flow silently without
                # showing the login form.
                pre_auth_code = request.cookies.get("userology_pre_auth", "")
                if pre_auth_code and login_id:
                    entry = oauth_provider.consume_pre_auth_code(pre_auth_code)
                    if entry:
                        try:
                            redirect_url = await oauth_provider.handle_login_with_tokens(
                                login_id=login_id,
                                firebase_id_token=entry.firebase_id_token,
                                firebase_refresh_token=entry.firebase_refresh_token,
                                tenant_id=entry.tenant_id,
                            )
                            response = RedirectResponse(url=redirect_url, status_code=302)
                            response.delete_cookie(
                                "userology_pre_auth", path="/", samesite="none"
                            )
                            logger.info("Pre-auth cookie used — skipping login form")
                            return response
                        except ValueError:
                            pass  # pre-auth was valid but login session expired; fall through

                page_html = (
                    LOGIN_PAGE_HTML
                    .replace("__LOGIN_ID__", login_id)
                    .replace("__FIREBASE_API_KEY__", oauth_provider._firebase_api_key)
                    .replace("__FIREBASE_AUTH_DOMAIN__", oauth_provider._firebase_auth_domain)
                    .replace("__FIREBASE_PROJECT_ID__", oauth_provider._firebase_project_id)
                )
                return HTMLResponse(page_html)
            else:  # POST
                form = await request.form()
                login_id = form.get("login_id", "")
                auth_method = form.get("auth_method", "email")

                try:
                    if auth_method == "google":
                        redirect_url = await oauth_provider.handle_login(
                            login_id=login_id,
                            auth_method="google",
                            google_id_token=form.get("google_id_token", ""),
                            google_refresh_token=form.get("google_refresh_token", ""),
                        )
                    else:
                        redirect_url = await oauth_provider.handle_login(
                            login_id=login_id,
                            email=form.get("email", ""),
                            password=form.get("password", ""),
                        )
                    return JSONResponse({"redirect_url": redirect_url})
                except ValueError as e:
                    return JSONResponse({"error": str(e)}, status_code=400)
                except Exception as e:
                    logger.exception("Login failed")
                    return JSONResponse({"error": "Login failed. Please try again."}, status_code=500)

        @server.custom_route("/userology/success", methods=["GET"])
        async def success_handler(request: Request):
            return HTMLResponse(SUCCESS_PAGE_HTML)

    except AttributeError:
        logger.warning("FastMCP version does not support custom_route. "
                       "Login routes will need to be added via a separate ASGI middleware.")


def _add_health_route(server: FastMCP) -> None:
    """Add a /health endpoint for Docker health checks and load balancer probes."""
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    try:
        @server.custom_route("/health", methods=["GET"])
        async def health_handler(request: Request):
            return JSONResponse({"status": "ok", "version": "0.1.0"})
    except AttributeError:
        logger.warning("FastMCP version does not support custom_route. "
                       "Health endpoint not available.")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Userology MCP Server")
    parser.add_argument(
        "--transport", choices=["stdio", "sse"], default="stdio",
        help="Transport type: stdio (local) or sse (remote HTTP with OAuth)"
    )
    parser.add_argument(
        "--port", type=int, default=8080,
        help="Port for HTTP transport (default: 8080)"
    )
    parser.add_argument(
        "--host", default="0.0.0.0",
        help="Host for HTTP transport (default: 0.0.0.0)"
    )
    parser.add_argument(
        "--mvp", action="store_true", default=False,
        help="Only register MVP tools (5 tools for charting + transcripts)"
    )
    return parser.parse_args()


def main() -> None:
    """Entry point for the MCP server."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    )

    args = _parse_args()

    if args.transport == "stdio":
        logger.info("Starting MCP server with stdio transport")
        server, _ = create_server_stdio()
        server.run(transport="stdio")

    elif args.transport == "sse":
        logger.info("Starting MCP server with SSE transport on %s:%s", args.host, args.port)
        server, _ = create_server_http(
            port=args.port,
            host=args.host,
            mvp_only=args.mvp,
        )
        server.settings.host = args.host
        server.settings.port = args.port
        server.run(transport="sse")


if __name__ == "__main__":
    main()
