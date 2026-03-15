"""Synthesis Studio (AI chat) tools for the Userology MCP server."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


def register_synthesis_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register all Synthesis Studio AI chat tools."""

    @server.tool()
    async def create_synthesis_chat(
        study_id: str, title: str = ""
    ) -> str:
        """Start a new Synthesis Studio AI analysis chat for a study.

        Synthesis Studio lets you have an AI-powered conversation to explore
        research findings, ask follow-up questions, and generate new insights.

        Best used after the study has collected participant sessions — the AI
        analyzes the actual session data to answer questions. Analytics do not
        need to be pre-generated; Synthesis Studio works directly from session data.

        After creating, use send_synthesis_message to ask questions.

        Args:
            study_id: The unique identifier of the study to analyze.
            title: Optional title for the chat session.
        """
        body = {"studyId": study_id}
        if title:
            body["title"] = title
        try:
            result = await client.post("synthesis-studio/chats", body=body)
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error creating chat: {e.message}"

    @server.tool()
    async def list_synthesis_chats() -> str:
        """List all Synthesis Studio AI chats across all studies.

        Returns chat IDs, titles, and associated study IDs. Use this to find
        existing chats to resume with get_synthesis_chat, or to show the user
        their analysis history before creating a new one.
        """
        try:
            result = await client.get("synthesis-studio/chats")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error listing chats: {e.message}"

    @server.tool()
    async def get_synthesis_chat(chat_id: str) -> str:
        """Get a specific Synthesis Studio chat with its full message history.

        Use this to review a previous conversation, show the user what questions
        have already been asked, or pick up where an analysis session left off.

        Args:
            chat_id: The unique identifier of the chat.
        """
        try:
            result = await client.get(f"synthesis-studio/chats/{chat_id}")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting chat: {e.message}"

    @server.tool()
    async def send_synthesis_message(
        chat_id: str, message: str
    ) -> str:
        """Send a message to a Synthesis Studio AI chat and receive an analysis response.

        Use this to ask questions about research data, explore themes, request
        comparisons across participants, or generate new insights from the data.

        ⏱️ Responses take 30–90 seconds depending on query complexity. Warn the user.

        Returns: AI analyst's response text with findings, patterns, or answers
        based on the study's session data.

        Args:
            chat_id: The unique identifier of the chat (from create_synthesis_chat).
            message: The question or request to send to the AI analyst.
        """
        try:
            result = await client.post(
                f"synthesis-studio/chats/{chat_id}/messages",
                body={"message": message},
                timeout=120.0,
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error sending message: {e.message}"

    @server.tool()
    async def delete_synthesis_chat(chat_id: str) -> str:
        """DESTRUCTIVE: Delete a Synthesis Studio chat and its entire message history.

        Do NOT call this tool in the same turn as the deletion request. First respond
        with: "Are you sure you want to delete this analysis chat? The full
        conversation history will be permanently lost." Only call this tool after
        the user confirms in a follow-up message.

        Args:
            chat_id: The unique identifier of the chat to delete.
        """
        try:
            result = await client.delete(f"synthesis-studio/chats/{chat_id}")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error deleting chat: {e.message}"

    @server.tool()
    async def share_synthesis_chat(chat_id: str) -> str:
        """Enable public sharing for a Synthesis Studio chat.

        Returns a shareable link that anyone can access without authentication.

        Args:
            chat_id: The unique identifier of the chat to share.
        """
        try:
            result = await client.post(f"synthesis-studio/chats/{chat_id}/share")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error sharing chat: {e.message}"
