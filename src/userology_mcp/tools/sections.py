"""Section / task management tools for the Userology MCP server."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


def register_section_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register all section/task-related MCP tools."""

    @server.tool()
    async def create_section(
        study_id: str,
        section_type: str,
        index: int = 0,
    ) -> str:
        """Add a new section to a study.

        REQUIRED NEXT STEPS after calling this — do not skip:
        1. Call update_section to set the section's name and description.
        2. Call generate_guide to create the AI interview guide.
        3. Present the generated guide to the user for review.

        SECTION TYPES:
        - "prototype": Testing interactive Figma prototypes
        - "conceptTesting": Feedback on mockups or early-stage concepts
        - "voiceInterview": Open-ended discussion, no visual stimulus
        - "liveProductResearch": Testing against a live product URL

        Returns: New section object with id, type, and index.

        Args:
            study_id: The unique identifier of the study.
            section_type: One of 'prototype', 'conceptTesting', 'voiceInterview',
                          'liveProductResearch'.
            index: Zero-based position for the new section (default: 0).
        """
        body: dict[str, Any] = {"type": section_type, "index": index}
        try:
            result = await client.post(f"study/{study_id}/create-task", body=body)
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error creating section: {e.message}"

    @server.tool()
    async def get_sections(study_id: str) -> str:
        """List all sections (tasks) in a study with their types, names, and IDs.

        Use this to find section_id values needed for get_section, update_section,
        delete_section, generate_guide, and update_interview_guide.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"study/{study_id}")
            study = result.get("study", result.get("data", result))
            tasks = study.get("tasks", [])
            return json.dumps(tasks, indent=2)
        except APIError as e:
            return f"Error listing sections: {e.message}"

    @server.tool()
    async def get_section(study_id: str, section_id: str) -> str:
        """Get full details of a specific section including its configuration and settings.

        Call get_sections first if you need to find the section_id.

        Args:
            study_id: The unique identifier of the study.
            section_id: The unique identifier of the section/task.
        """
        try:
            result = await client.get(f"study/{study_id}")
            study = result.get("study", result.get("data", result))
            tasks = study.get("tasks", [])
            task = next((t for t in tasks if t.get("id") == section_id), None)
            if task is None:
                return f"Error getting section: section '{section_id}' not found in study '{study_id}'"
            return json.dumps(task, indent=2)
        except APIError as e:
            return f"Error getting section: {e.message}"

    @server.tool()
    async def update_section(
        study_id: str,
        section_id: str,
        name: str = "",
        description: str = "",
        prototype_link: str = "",
        figma_link: str = "",
    ) -> str:
        """Update a section's name, description, prototype link, or Figma link.

        Args:
            study_id: The unique identifier of the study.
            section_id: The unique identifier of the section/task.
            name: New name for the section.
            description: New description for the section.
            prototype_link: URL of the prototype associated with this section.
            figma_link: Figma file URL for the section.
        """
        body: dict[str, Any] = {}
        if name:
            body["name"] = name
        if description:
            body["description"] = description
        if prototype_link:
            body["prototypeLink"] = prototype_link
        if figma_link:
            body["figmaLink"] = figma_link
        try:
            result = await client.post(
                f"study/{study_id}/{section_id}/update-task", body=body
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error updating section: {e.message}"

    @server.tool()
    async def delete_section(study_id: str, section_id: str) -> str:
        """DESTRUCTIVE: Permanently remove a section from a study.

        This deletes the section, its interview guide, and all associated
        configuration. This cannot be undone.

        Do NOT call this tool in the same turn as the deletion request. First respond
        with: "Are you sure you want to delete section '[name]'? This cannot be
        undone." Only call this tool after the user confirms in a follow-up message.

        Args:
            study_id: The unique identifier of the study.
            section_id: The unique identifier of the section/task to delete.
        """
        try:
            result = await client.delete(f"study/{study_id}/{section_id}/delete-task")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error deleting section: {e.message}"
