"""Register Userology tools as Composio custom tools.

This module is the heart of the Composio integration. Each function decorated
with @composio.tools.custom_tool becomes a hosted tool accessible via:
  - session.tools()          → native tools for any AI framework
  - session.mcp.url          → MCP protocol URL for Claude Desktop, Cursor, etc.

MVP: 4 tools
  1. list_studies            → list all studies
  2. get_study               → raw study details by ID
  3. get_study_summary       → human-readable study summary
  4. get_analytics_status    → analytics generation status for a study
"""


import json
import logging
from pydantic import BaseModel, Field

from composio import Composio

from .config import Config
from .userology_api import build_client_from_config, UserologyAPIError

logger = logging.getLogger("userology.tools")


# ── Shared state (initialized once at startup) ────────────────────────────────

_composio: Composio | None = None
_config: Config | None = None


def init(config: Config) -> Composio:
    """Initialize Composio and register all Userology tools.

    Call this once at application startup before using any tools.

    Returns the initialized Composio client.
    """
    global _composio, _config
    _config = config
    _composio = Composio(api_key=config.composio_api_key)

    # Build the Userology API client we'll use inside each tool
    api_client = build_client_from_config(config)

    # ── Tool input schemas ─────────────────────────────────────────────────

    class ListStudiesInput(BaseModel):
        pass  # No inputs needed — lists all studies for the tenant

    class GetStudyInput(BaseModel):
        study_id: str = Field(
            ...,
            description="The unique identifier of the study (e.g. 'stdy-abc123')",
        )

    class GetStudySummaryInput(BaseModel):
        study_id: str = Field(
            ...,
            description="The unique identifier of the study to summarize",
        )

    class GetAnalyticsStatusInput(BaseModel):
        study_id: str = Field(
            ...,
            description="The unique identifier of the study to check analytics status for",
        )

    # ── Tool definitions ───────────────────────────────────────────────────

    @_composio.tools.custom_tool
    def list_studies(request: ListStudiesInput) -> dict:
        """List all UX research studies for the current organization.

        Returns a list of all studies with their IDs, names, statuses,
        and basic metadata. Use this to discover what studies exist before
        looking up specific studies or analytics.
        """
        try:
            result = api_client.get("study/all")
            return {"success": True, "data": result}
        except UserologyAPIError as e:
            return {"success": False, "error": e.message, "status_code": e.status_code}

    @_composio.tools.custom_tool
    def get_study(request: GetStudyInput) -> dict:
        """Get the full raw details of a UX research study by its ID.

        Returns the complete study configuration including: research objective,
        user persona, product context, sections/tasks, status, and all settings.
        For a human-readable version, use get_study_summary instead.

        Args:
            study_id: The unique ID of the study.
        """
        try:
            result = api_client.get(f"study/{request.study_id}")
            return {"success": True, "data": result}
        except UserologyAPIError as e:
            return {"success": False, "error": e.message, "status_code": e.status_code}

    @_composio.tools.custom_tool
    def get_study_summary(request: GetStudySummaryInput) -> dict:
        """Get a human-readable summary of a UX research study.

        Returns a structured summary including: study name, status, research
        objectives, target user persona, product context, and a list of sections
        with their types and descriptions.

        Use this when the user asks 'what's in this study?' or wants to understand
        a study's structure.

        Args:
            study_id: The unique ID of the study.
        """
        try:
            study_data = api_client.get(f"study/{request.study_id}")
            sections_data = api_client.get("task", params={"studyId": request.study_id})

            study = study_data.get("data", study_data)

            summary = {
                "name": study.get("name", "Untitled"),
                "study_id": request.study_id,
                "status": study.get("status", "Unknown"),
                "objectives": study.get("objectives", "Not set"),
                "user_details": study.get("userDetails", "Not set"),
                "product_context": study.get("productContext", ""),
            }

            # Parse sections
            tasks = sections_data.get("data", sections_data)
            if isinstance(tasks, list):
                summary["sections"] = [
                    {
                        "index": i + 1,
                        "name": t.get("name", f"Section {i+1}"),
                        "type": t.get("type", "unknown"),
                        "id": t.get("id", ""),
                        "description": t.get("taskDescription", ""),
                    }
                    for i, t in enumerate(tasks)
                ]
            else:
                summary["sections"] = []

            return {"success": True, "data": summary}
        except UserologyAPIError as e:
            return {"success": False, "error": e.message, "status_code": e.status_code}

    @_composio.tools.custom_tool
    def get_analytics_status(request: GetAnalyticsStatusInput) -> dict:
        """Check the status of analytics generation for a UX research study.

        Returns the generation status for each analytics component:
        qualitative insights, quantitative data, Q&A analysis, summary,
        overall insights, and the full study report.

        Use this to check if analytics are ready before trying to fetch them.

        Args:
            study_id: The unique ID of the study.
        """
        try:
            result = api_client.get(f"analytics/{request.study_id}/status")
            return {"success": True, "data": result}
        except UserologyAPIError as e:
            return {"success": False, "error": e.message, "status_code": e.status_code}

    logger.info(
        "✅ Registered 4 Userology tools with Composio: "
        "list_studies, get_study, get_study_summary, get_analytics_status"
    )
    return _composio


def get_composio() -> Composio:
    """Return the initialized Composio client (call init() first)."""
    if _composio is None:
        raise RuntimeError("Composio not initialized — call init(config) first")
    return _composio
