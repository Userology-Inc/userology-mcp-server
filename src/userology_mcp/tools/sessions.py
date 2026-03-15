"""Session and participant data tools for the Userology MCP server."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


def register_session_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register session and participant data retrieval tools."""

    @server.tool()
    async def get_participants(study_id: str) -> str:
        """List all participants in a study, including their session status and metadata.

        Call this first whenever you need participant_id or session_id values.
        These IDs are required by get_session, get_session_report,
        get_session_recordings, and get_participant_sessions_report.

        Returns each participant's ID, name (if available), session IDs, and
        completion status (e.g., completed, in-progress, invited).

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"study/{study_id}/participants")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting participants: {e.message}"

    @server.tool()
    async def get_session(
        study_id: str, participant_id: str, session_id: str
    ) -> str:
        """Get raw transcript and interaction events for a single participant session.

        Use this when the user wants to read what a participant actually said verbatim,
        or review the full unprocessed interaction log.

        For an AI-analyzed summary with themes, key quotes, and task performance
        assessment, use get_session_report instead.

        Call get_participants first to find the correct participant_id and session_id.

        Args:
            study_id: The unique identifier of the study.
            participant_id: The unique identifier of the participant.
            session_id: The unique identifier of the session.
        """
        try:
            result = await client.get(
                f"study/{study_id}/participants/{participant_id}/sessions/{session_id}"
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting session: {e.message}"

    @server.tool()
    async def get_session_recordings(
        study_id: str, participant_id: str, session_id: str
    ) -> str:
        """Get recording URLs (video/audio) for a specific session.

        Returns video and/or audio stream/download links for the session recording.
        Call get_participants first to find the correct participant_id and session_id.

        Args:
            study_id: The unique identifier of the study.
            participant_id: The unique identifier of the participant.
            session_id: The unique identifier of the session.
        """
        try:
            result = await client.get(
                f"study/{study_id}/participants/{participant_id}/sessions/{session_id}/recording"
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting recordings: {e.message}"

    @server.tool()
    async def get_sessions_report(study_id: str) -> str:
        """Get an aggregated analysis report across ALL sessions in a study.

        Use this for study-level synthesis: overall patterns, common findings,
        aggregate completion rates.

        For a single participant's session, use get_session_report(study_id, participant_id, session_id).
        For all sessions by one participant, use get_participant_sessions_report(study_id, participant_id).

        Returns: Aggregated report object with overall findings, patterns,
        and per-section summaries across all participants.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/sessionsReport")
            # Strip duplicate `report` field per participant (identical to `sessionReport`).
            # Walk all list values in the response looking for participant arrays.
            def _dedup_participants(obj: object) -> None:
                if isinstance(obj, list):
                    for item in obj:
                        if isinstance(item, dict) and "report" in item and "sessionReport" in item:
                            del item["report"]
                        else:
                            _dedup_participants(item)
                elif isinstance(obj, dict):
                    for v in obj.values():
                        _dedup_participants(v)
            _dedup_participants(result)
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error getting sessions report: {e.message}"
