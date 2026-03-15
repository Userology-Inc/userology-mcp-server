"""Study management tools for the Userology MCP server."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError


# Fields to keep in list_studies (everything else is infra noise at this level)
_LIST_STUDY_FIELDS = {
    "studyId", "id", "name", "status", "responses", "maxResponses",
    "types", "type", "createdAt", "updatedAt", "objectives",
}

# Heavy infrastructure fields irrelevant to research analysis
_STUDY_NOISE_FIELDS = {
    "retellConfig", "predefinedMessages", "automations",
    "respondentAutomation", "names", "guideVersion", "screens",
}


def _slim_study_for_list(study: Any) -> dict:
    """Return only the lightweight fields needed for a study list entry."""
    if not isinstance(study, dict):
        return study
    return {k: v for k, v in study.items() if k in _LIST_STUDY_FIELDS}


def _strip_study_noise(study: Any) -> dict:
    """Remove infra/tuning fields from a full study object."""
    if not isinstance(study, dict):
        return study
    return {k: v for k, v in study.items() if k not in _STUDY_NOISE_FIELDS}


def _format_study_summary(data: dict) -> str:
    """Format study data into a human-readable summary."""
    study = data.get("data", data)

    lines = []
    lines.append(f"# Study Created Successfully")
    lines.append("")

    study_id = study.get("studyId", "unknown")
    name = study.get("name", "Untitled")
    status = study.get("status", "Draft")
    objectives = study.get("objectives", "")
    user_details = study.get("userDetails", "")

    lines.append(f"**Study ID:** `{study_id}`")
    lines.append(f"**Name:** {name}")
    lines.append(f"**Status:** {status}")
    lines.append("")

    if objectives:
        lines.append(f"## Research Objective")
        lines.append(objectives)
        lines.append("")

    if user_details:
        lines.append(f"## Target User Persona")
        lines.append(user_details)
        lines.append("")

    # Extract sections/tasks
    tasks = study.get("tasks", [])
    if tasks:
        lines.append(f"## Sections ({len(tasks)} generated)")
        if isinstance(tasks, list):
            for i, task in enumerate(tasks):
                task_type = task.get("type", "unknown")
                task_name = task.get("name", f"Section {i+1}")
                task_id = task.get("id", "")
                task_desc = task.get("taskDescription", "")
                lines.append(f"")
                lines.append(f"### {i+1}. {task_name}")
                lines.append(f"- **Type:** {task_type}")
                lines.append(f"- **Section ID:** `{task_id}`")
                if task_desc:
                    lines.append(f"- **Description:** {task_desc}")
        elif isinstance(tasks, dict):
            for i, (tid, task) in enumerate(tasks.items()):
                task_type = task.get("type", "unknown")
                task_name = task.get("name", f"Section {i+1}")
                task_desc = task.get("description", "")
                lines.append(f"")
                lines.append(f"### {i+1}. {task_name}")
                lines.append(f"- **Type:** {task_type}")
                lines.append(f"- **Section ID:** `{tid}`")
                if task_desc:
                    lines.append(f"- **Description:** {task_desc}")

    lines.append("")
    lines.append("---")
    lines.append("*Interview guides have been automatically generated for all sections.*")
    lines.append("*Use `get_interview_guides` to view them, or `get_study_summary` for a full overview.*")

    return "\n".join(lines)


def register_study_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register all study-related MCP tools."""

    @server.tool()
    async def create_study(description: str) -> str:
        """Create a new UX research study using AI-powered generation.

        ⏱️ IMPORTANT: This takes 30-90 seconds. Tell the user it will take about
        a minute and ask them to wait while the AI generates the study.

        This is the PRIMARY way to create studies. The AI will automatically:
        1. Generate a study name from the description
        2. Define research objectives
        3. Identify the target user persona
        4. Create appropriate sections (voice interview, prototype testing, etc.)
        5. Generate interview guides for each section

        After creation, ALWAYS present the study summary to the user showing what
        was generated (name, objectives, persona, sections).

        For best results, the description should include:
        - The product or feature being tested
        - The target user persona (e.g., "B2B SaaS power users", "first-time mobile shoppers")
        - The research goals (usability, satisfaction, discovery, etc.)
        - Any specific tasks or flows to test
        - Prototype or Figma URLs if testing a design

        Args:
            description: Natural language description of the research study to create.
                         Include details about what you want to research, the product,
                         target users, and any specific methodologies needed.
        """
        try:
            result = await client.post("study/setup/web", body={
                "data": description,
                "uploadedLinks": [],
                "figmaUrls": [],
                "webUrls": [],
            }, timeout=120.0)
            return _format_study_summary(result)
        except APIError as e:
            return f"Error creating study: {e.message}"

    @server.tool()
    async def get_study(study_id: str) -> str:
        """Fetch the full configuration of a study including all sections, status,
        objectives, persona, product overview, and metadata.

        Use this when you need raw study data for programmatic processing or
        to check specific field values.

        For a human-readable overview to present to the user, prefer get_study_summary.

        Returns: Full study object with fields: id, name, status, objective,
        user_details, product_overview, sections (list of section objects).

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"study/{study_id}")
            # API returns {"success": ..., "message": ..., "study": {...study fields...}}
            study = result.get("study", result.get("data", result))
            cleaned = _strip_study_noise(study)
            return json.dumps({"data": cleaned}, indent=2)
        except APIError as e:
            return f"Error getting study: {e.message}"

    @server.tool()
    async def get_study_summary(study_id: str) -> str:
        """Get a formatted, human-readable summary of a study.

        Use this to present study details to the user after creation or modification.
        Do NOT use this for programmatic field access — use get_study instead.

        Returns: Formatted text showing study name, status, objectives,
        target persona, and a list of all sections with their types and names.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            study_data = await client.get(f"study/{study_id}")

            # API returns {"success": ..., "message": ..., "study": {...study fields...}}
            study = study_data.get("study", study_data.get("data", study_data))

            lines = []
            name = study.get("name", "Untitled")
            status = study.get("status", "Unknown")
            objectives = study.get("objectives", "Not set")
            user_details = study.get("userDetails", "Not set")
            product_context = study.get("productContext", "")

            lines.append(f"# {name}")
            lines.append(f"**Study ID:** `{study_id}`")
            lines.append(f"**Status:** {status}")
            lines.append("")

            lines.append("## Research Objective")
            lines.append(objectives)
            lines.append("")

            lines.append("## Target User Persona")
            lines.append(user_details)
            lines.append("")

            if product_context:
                lines.append("## Product Context")
                lines.append(product_context)
                lines.append("")

            # Sections — embedded in the study object
            tasks = study.get("tasks", [])
            if isinstance(tasks, list) and tasks:
                lines.append(f"## Sections ({len(tasks)})")
                for i, task in enumerate(tasks):
                    task_type = task.get("type", "unknown")
                    task_name = task.get("name", f"Section {i+1}")
                    task_id = task.get("id", "")
                    task_desc = task.get("taskDescription", "")
                    lines.append(f"")
                    lines.append(f"### {i+1}. {task_name}")
                    lines.append(f"- **Type:** {task_type}")
                    lines.append(f"- **ID:** `{task_id}`")
                    if task_desc:
                        lines.append(f"- **Description:** {task_desc}")

            # Device settings
            test_settings = study.get("testSettings", {})
            supported_devices = test_settings.get("supportedDevice", [])
            if supported_devices:
                lines.append("")
                lines.append("## Device Settings")
                lines.append(f"- **Supported Devices:** {', '.join(supported_devices)}")

            return "\n".join(lines)
        except APIError as e:
            return f"Error getting study summary: {e.message}"

    @server.tool()
    async def list_studies() -> str:
        """List all studies for the current tenant/organization.

        Start here when no study_id is provided. Returns IDs, names, and statuses
        for all studies. After listing, ask the user which study they'd like to
        work with, then call get_study_summary for a human-readable overview or
        get_study for the full raw config.
        """
        try:
            result = await client.get("study/all")
            # API returns {"success": ..., "message": ..., "study": {studyId: studyObj, ...}}
            # The study ID is the dict key, not a field inside the object — inject it.
            studies_map = result.get("study", result.get("data", {}))
            if isinstance(studies_map, list):
                # Already a list (future-proof)
                slim = [_slim_study_for_list(s) for s in studies_map if isinstance(s, dict)]
            elif isinstance(studies_map, dict):
                slim = [
                    _slim_study_for_list({**study_obj, "studyId": sid})
                    for sid, study_obj in studies_map.items()
                    if isinstance(study_obj, dict) and "name" in study_obj
                ]
            else:
                slim = []
            if slim:
                return json.dumps({"data": slim}, indent=2)
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error listing studies: {e.message}"

    @server.tool()
    async def update_study_name(study_id: str, name: str) -> str:
        """Rename a study.

        Args:
            study_id: The unique identifier of the study.
            name: The new name for the study.
        """
        try:
            result = await client.post(f"study/{study_id}/name", body={"name": name})
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error updating study name: {e.message}"

    @server.tool()
    async def update_study_details(
        study_id: str,
        objective: str = "",
        user_details: str = "",
        product_overview: str = "",
    ) -> str:
        """Update study details such as objective, user details, and product overview.

        Args:
            study_id: The unique identifier of the study.
            objective: The research objective or goal.
            user_details: Description of the target user/persona.
            product_overview: Overview of the product being researched.
        """
        body: dict[str, Any] = {}
        if objective:
            body["objective"] = objective
        if user_details:
            body["userDetails"] = user_details
        if product_overview:
            body["productOverview"] = product_overview
        try:
            result = await client.post(f"study/{study_id}/details", body=body)
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error updating study: {e.message}"

    @server.tool()
    async def update_study_status(study_id: str, status: str) -> str:
        """Change the status of a study.

        Args:
            study_id: The unique identifier of the study.
            status: New status — one of 'Draft', 'Active', 'Paused', 'Completed'.
        """
        try:
            result = await client.post(f"study/{study_id}/status", body={"status": status})
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error updating status: {e.message}"

    @server.tool()
    async def copy_study(study_id: str) -> str:
        """Duplicate an existing study and all its sections.

        Creates a new study with the same objectives, persona, sections, and interview
        guides. The copy starts in Draft status with no participant sessions. Useful
        for iterating on a study template without modifying the original.

        Args:
            study_id: The unique identifier of the study to copy.
        """
        try:
            result = await client.post(f"study/{study_id}/copy")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error copying study: {e.message}"

    @server.tool()
    async def delete_study(study_id: str) -> str:
        """DESTRUCTIVE: Permanently delete a study and ALL its associated data.

        This cannot be undone. It deletes all participant sessions, recordings,
        transcripts, analytics, and interview guides for this study.

        Do NOT call this tool in the same turn as the deletion request. First respond
        with: "Are you sure you want to permanently delete '[study name]' and all its
        data? This cannot be undone." Only call this tool after the user confirms
        in a follow-up message.

        Args:
            study_id: The unique identifier of the study to delete.
        """
        try:
            result = await client.delete(f"study/{study_id}")
            return json.dumps(result, indent=2)
        except APIError as e:
            return f"Error deleting study: {e.message}"
