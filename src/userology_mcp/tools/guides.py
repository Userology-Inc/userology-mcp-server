"""Interview guide tools for the Userology MCP server."""

from __future__ import annotations

import asyncio
import json
import os

import websockets

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


def register_guide_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register all interview-guide-related MCP tools."""

    @server.tool()
    async def get_interview_guides(study_id: str) -> str:
        """Get all interview guides for every section in a study.

        Returns the full guide content (markdown) for each section that has one.
        Use this after study creation to see the AI-generated interview guides.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"study/{study_id}/interview-guide/")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting guides: {e.message}"

    @server.tool()
    async def update_interview_guide(
        study_id: str,
        section_id: str,
        guide_content: str,
    ) -> str:
        """Replace the interview guide content for a specific section.

        Users should FIRST generate a guide using generate_guide, then edit it
        using this tool if changes are needed. Do NOT write guides from scratch.

        Args:
            study_id: The unique identifier of the study.
            section_id: The unique identifier of the section/task.
            guide_content: The full guide content in markdown format.
        """
        try:
            result = await client.post(
                f"study/{study_id}/interview-guide/{section_id}",
                body={"guide": guide_content},
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error updating guide: {e.message}"

    @server.tool()
    async def generate_guide(study_id: str, section_id: str) -> str:
        """Generate an AI-powered interview guide for a section using the study's
        objectives, target persona, and section configuration.

        ⚠️ PREREQUISITES: The study must have objectives and persona set, and the
        section must have a name and description. Call update_study_details and
        update_section first if these are not yet configured.

        ⏱️ This takes 30–90 seconds. Warn the user before calling.

        After generation, present the guide to the user for review. If they
        request changes, use update_interview_guide — do NOT regenerate from scratch.

        Returns: The full guide content in markdown format.

        Args:
            study_id: The unique identifier of the study.
            section_id: The unique identifier of the section.
        """
        # Extract per-request token (OAuth/SSE mode) or fall back to config (stdio mode)
        firebase_id_token = client.config.id_token
        tenant_id = client.config.tenant_id
        try:
            from ..oauth import _firebase_request_auth
            auth = _firebase_request_auth.get()
            if auth is not None:
                firebase_id_token, tenant_id = auth
        except (ImportError, LookupError):
            pass

        base_url = client.config.base_url

        # Derive WebSocket URL from base URL
        # base_url is like https://dev.userology.info/researcher/api
        # ws_url should be wss://dev.userology.info/researcher/ws/guide
        ws_host = base_url.replace("https://", "").replace("http://", "")
        ws_host = ws_host.split("/researcher")[0]
        ws_url = f"wss://{ws_host}/researcher/ws/guide?studyId={study_id}&tenantId={tenant_id}"

        ws_headers: dict[str, str] = {}
        if firebase_id_token:
            ws_headers["Authorization"] = f"Bearer {firebase_id_token}"

        try:
            async with websockets.connect(
                ws_url,
                additional_headers=ws_headers,
                ping_interval=20,
                ping_timeout=30,
            ) as websocket:
                # Wait for initial connection message
                connection_response = await asyncio.wait_for(
                    websocket.recv(), timeout=10.0
                )
                connection_data = json.loads(connection_response)

                if connection_data.get("event") != "connected":
                    return f"Error: Failed to establish WebSocket connection: {json.dumps(connection_data)}"

                # Send guide preparation event
                guide_prep_event = {
                    "event": "guide_preparation",
                    "studyId": study_id,
                    "taskId": section_id,
                }
                await websocket.send(json.dumps(guide_prep_event))

                # Collect all guide generation events, wait for completion
                guide_content = ""
                while True:
                    try:
                        response = await asyncio.wait_for(
                            websocket.recv(), timeout=120.0
                        )
                        event_data = json.loads(response)

                        # Check if guide generation is completed
                        if (
                            event_data.get("event") == "success"
                            and event_data.get("data", {}).get("type")
                            == "guide_preparation_completed"
                        ):
                            guide_content = (
                                event_data.get("data", {}).get("prevStageOutput", "")
                            )
                            break

                        # Check for errors
                        if event_data.get("event") == "error":
                            return f"Error generating guide: {json.dumps(event_data)}"

                    except asyncio.TimeoutError:
                        return "Error: Guide generation timed out after 120 seconds. The backend may still be processing. Try get_interview_guides later."

            if guide_content:
                lines = []
                lines.append("# Interview Guide Generated Successfully")
                lines.append("")
                lines.append(f"**Study ID:** `{study_id}`")
                lines.append(f"**Section ID:** `{section_id}`")
                lines.append("")
                lines.append("## Guide Content")
                lines.append("")
                lines.append(guide_content)
                lines.append("")
                lines.append("---")
                lines.append(
                    "*Use `update_interview_guide` if the user wants to edit this guide.*"
                )
                return "\n".join(lines)
            else:
                return "Guide generation completed but no content was returned. Use get_interview_guides to check."

        except websockets.exceptions.InvalidStatusCode as e:
            return f"Error connecting to guide WebSocket (HTTP {e.status_code}). Token may be expired."
        except Exception as e:
            # Fallback to REST trigger if WebSocket fails
            try:
                result = await client.post(
                    f"study/{study_id}/{section_id}/trigger-task-scope",
                    timeout=120.0,
                )
                return (
                    "Guide generation triggered via REST fallback. "
                    "The guide is being generated in the background. "
                    "Use get_interview_guides in 30-60 seconds to check the result.\n\n"
                    f"Trigger response: {json.dumps(result, indent=2)}"
                )
            except APIError as api_err:
                return f"Error generating guide: {str(e)} (REST fallback also failed: {api_err.message})"
