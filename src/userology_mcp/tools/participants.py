"""Participant management tools for the Userology MCP server."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


def register_participant_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register participant management MCP tools."""

    @server.tool()
    async def get_participant_sessions_report(
        study_id: str, participant_id: str
    ) -> str:
        """Get an aggregated report for all sessions completed by a specific participant.

        Use when the user wants to understand one person's overall experience or
        performance across multiple sessions in the same study.

        For reports across ALL participants, use get_sessions_report.
        For a single specific session, use get_session_report.

        ⚠️ PREREQUISITE: Analytics should be generated first for best results (use
        generate_analytics + poll get_analytics_status until complete). Call
        get_participants first to find the correct participant_id.

        Args:
            study_id: The unique identifier of the study.
            participant_id: The unique identifier of the participant.
        """
        try:
            result = await client.get(
                f"analytics/{study_id}/{participant_id}/sessionsReport"
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting participant report: {e.message}"

    @server.tool()
    async def get_study_tags(study_id: str) -> str:
        """Get all tags assigned to a study, useful for organizing and filtering studies.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"study/{study_id}/tags")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting tags: {e.message}"

    @server.tool()
    async def update_study_tags(study_id: str, tags: str) -> str:
        """Update the tags for a study. Provide tags as a comma-separated string.

        Args:
            study_id: The unique identifier of the study.
            tags: Comma-separated list of tags (e.g., "usability,checkout,mobile").
        """
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        try:
            result = await client.post(
                f"study/{study_id}/tags", body={"tags": tag_list}
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error updating tags: {e.message}"
