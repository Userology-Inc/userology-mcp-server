"""Figma integration tools for the Userology MCP server."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


def register_figma_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register Figma-related MCP tools."""

    @server.tool()
    async def get_figma_context(
        user_id: str, figma_link: str
    ) -> str:
        """Analyze a Figma prototype and extract screen context for UX research.

        This fetches the Figma file, extracts screen information, and returns
        structured data about the prototype's pages and frames.

        Args:
            user_id: The Userology user ID of the person requesting Figma access. This is
                the account owner's UID — if unknown, ask the user to provide it or check
                their Userology profile settings. Note: this is NOT the study_id.
            figma_link: The Figma file URL to analyze.
        """
        try:
            result = await client.post(
                f"study/{user_id}/figma-context",
                body={"figmaLink": figma_link},
                timeout=60.0,
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting Figma context: {e.message}"
