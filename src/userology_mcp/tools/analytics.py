"""Analytics and report tools for the Userology MCP server."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from ..api_client import UserologyClient, APIError

_NOT_GENERATED = json.dumps({
    "success": False,
    "error": "analytics_not_generated",
    "message": "Analytics have not been generated for this study yet.",
    "next_step": (
        "Call generate_analytics first, then poll get_analytics_status until "
        "all components show as complete, then retry this tool."
    ),
}, indent=2)

_NO_PERMISSION = json.dumps({
    "success": False,
    "error": "insufficient_permissions",
    "message": "This account does not have permission to access analytics for this study.",
    "next_step": (
        "Verify the study_id is correct and that the authenticated user has "
        "analytics access. Contact support if the issue persists."
    ),
}, indent=2)


def _api_error_response(e: APIError) -> str:
    if e.status_code in (401, 403):
        return _NO_PERMISSION
    return json.dumps({
        "success": False,
        "error": "api_error",
        "status_code": e.status_code,
        "message": e.message,
        "next_step": "Check that study_id is correct and the study has completed sessions.",
    }, indent=2)


def _unexpected_error_response(e: Exception) -> str:
    return json.dumps({
        "success": False,
        "error": "unexpected_error",
        "message": str(e),
        "next_step": (
            "This may be a temporary issue. Check get_analytics_status to verify "
            "analytics exist, then retry. Contact support if it persists."
        ),
    }, indent=2)


# Fields to strip from overallReport and each sectionReport entry
_REPORT_NOISE = {
    "timedTranscript",
    "timedTranscriptWithoutInteractions",
    "transcript",         # Plain transcript (~42 KB) — raw data via get_session
}

# Top-level session-report fields to drop entirely (infra/click metadata)
_SESSION_DATA_NOISE = {
    "transcriptData",     # Raw transcript (~40 KB) — available via get_session
    "sessionData",        # Click/device infra (~39 KB): clicksData, missClicksData, etc.
}


def _strip_section_report(section: dict) -> dict:
    """Remove heavy duplicate transcript fields from a single section report."""
    return {k: v for k, v in section.items() if k not in _REPORT_NOISE}


def _strip_session_report(result: dict) -> dict:
    """Strip bulk transcript and infra fields from get_session_report response.

    Removes transcriptData and sessionData entirely (raw data available via
    get_session), and strips transcript/timedTranscript fields from overallReport
    and each sectionReport.
    Reduces response size from ~1000 KB to ~20 KB.
    """
    data = result.get("data")
    if not isinstance(data, dict):
        return result

    cleaned = dict(data)
    # Drop heavy top-level keys entirely
    for key in _SESSION_DATA_NOISE:
        cleaned.pop(key, None)
    # Strip noisy fields from overallReport
    if isinstance(cleaned.get("overallReport"), dict):
        cleaned["overallReport"] = {
            k: v for k, v in cleaned["overallReport"].items()
            if k not in _REPORT_NOISE
        }
    # Strip noisy fields from each sectionReport
    if isinstance(cleaned.get("sectionReports"), list):
        cleaned["sectionReports"] = [
            _strip_section_report(s) if isinstance(s, dict) else s
            for s in cleaned["sectionReports"]
        ]

    return {**result, "data": cleaned}


def register_analytics_tools(server: FastMCP, client: UserologyClient) -> None:
    """Register all analytics and reporting MCP tools."""

    @server.tool()
    async def get_analytics_status(study_id: str) -> str:
        """Check what analytics have been generated for a study.

        Returns the status of each analytics component (qual, quant, QnA, summary,
        insights, report). Use the result to decide next steps:
        - If all needed components are present: call the read tools directly.
        - If analytics are missing or stale: call generate_analytics first (takes
          2-5 min), then call the read tools once generation is complete.

        Always call this before generate_analytics to avoid re-generating unnecessarily.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/status")
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def generate_analytics(study_id: str) -> str:
        """Trigger AI-powered analytics generation for a study.

        ⚠️ PREREQUISITE: The study must have at least one completed participant session.
        Call get_participants first — if no sessions are completed, analytics cannot
        be generated. Also call get_analytics_status first to avoid redundant generation.

        ⏱️ This takes 2-5 minutes depending on the number of sessions. Inform the
        user this will take several minutes.

        This generates all analytics components: qualitative insights, quantitative
        data, Q&A analysis, summary, and overall insights.

        This call returns immediately — generation runs in the background. After
        calling this, poll get_analytics_status to monitor progress:
        - Call get_analytics_status up to 10 times to check for completion.
        - If still not complete after 10 checks, tell the user: "Analytics generation
          is still in progress. Please ask me to check again in a few minutes."
        - Once complete, call the appropriate read tools for what the user needs.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.post(f"analytics/{study_id}", timeout=180.0)
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_qualitative_insights(study_id: str) -> str:
        """Get qualitative analysis for a study — themes, patterns, and insights.

        Use this when the user wants to understand the "why" behind participant
        behavior: recurring themes, usability friction points, and positive findings
        across sessions.

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if components are missing, call generate_analytics and wait for completion.

        Includes overview, positive findings, and challenges discovered across
        participant sessions.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/qual")
            if result.get("data") is None:
                return _NOT_GENERATED
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_quantitative_data(study_id: str) -> str:
        """Get quantitative metrics for a study — task completion rates, times,
        misclicks, and other measurable data.

        Use this when the user wants numbers: "how many people completed the task",
        "what was the average time", or "where did people click most". Most relevant
        for prototype and conceptTesting sections that capture interaction data.

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if components are missing, call generate_analytics and wait for completion.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/quant")
            if result.get("data") is None:
                return _NOT_GENERATED
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_qna_analysis(study_id: str) -> str:
        """Get per-participant Q&A analysis — each participant's responses organized
        by subtopic across all study sections.

        Use this when the user wants to compare how different participants answered
        the same questions, or to see individual-level responses side by side.

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if components are missing, call generate_analytics and wait for completion.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/QnA")
            if result.get("data") is None:
                return _NOT_GENERATED
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_analytics_summary(study_id: str) -> str:
        """Get a short, concise AI-generated text summary of the study's overall findings.

        Use this first when a user asks for a quick overview of study results. If
        they want to go deeper, follow up with the appropriate tool:
        - get_qualitative_insights: themes and patterns (the "why")
        - get_quantitative_data: metrics and completion rates (the "how many")
        - get_qna_analysis: per-participant Q&A breakdown (individual responses)
        - get_study_insights: actionable recommendations (what to fix)

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if components are missing, call generate_analytics and wait for completion.

        Returns: Short summary text (typically 200–400 words) of key findings.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/summary")
            if result.get("data") is None:
                return _NOT_GENERATED
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_study_insights(study_id: str) -> str:
        """Get overall and per-section insights for a study, including key findings
        and actionable recommendations.

        Use this when the user asks "what should we fix", "what are the main issues",
        or wants prioritized action items broken down by study section.

        For a shorter executive summary, use get_analytics_summary instead.
        For the full combined report, call generate_study_report then get_study_report.

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if components are missing, call generate_analytics and wait for completion.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/insights")
            if result.get("data") is None:
                return _NOT_GENERATED
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_study_report(study_id: str) -> str:
        """Retrieve the full comprehensive study report combining all analytics.

        This report must be generated first using generate_study_report.
        Call get_analytics_status to verify the report component exists before fetching.

        If this returns empty or a "not found" response, the report has not been
        generated yet. Recovery path:
        1. Call get_analytics_status — if analytics components are missing,
           call generate_analytics first and wait for completion.
        2. Then call generate_study_report (takes 3-5 min), polling
           get_analytics_status until the report component shows complete.
        3. Then call this tool again to retrieve the result.

        Returns: Complete report document in markdown/structured format covering
        qualitative insights, quantitative data, Q&A analysis, and recommendations.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/studyReport")
            if result.get("data") is None:
                return json.dumps({
                    "success": False,
                    "error": "report_not_generated",
                    "message": "The study report has not been generated yet.",
                    "next_step": (
                        "1. Call get_analytics_status — if analytics are missing, "
                        "call generate_analytics first. "
                        "2. Then call generate_study_report and poll get_analytics_status "
                        "until the report component shows complete. "
                        "3. Then retry get_study_report."
                    ),
                }, indent=2)
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def generate_study_report(study_id: str) -> str:
        """Trigger generation of the comprehensive study report.

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if analytics are missing, call generate_analytics and wait for completion
        before calling this.

        ⏱️ This takes 3-5 minutes. Inform the user this will take several minutes.

        This call returns immediately — report generation runs in the background.
        After calling this, poll get_analytics_status to check the report component:
        - Call get_analytics_status up to 10 times to check for completion.
        - If still not complete after 10 checks, tell the user: "Report generation
          is still in progress. Please ask me to check again in a few minutes."
        - Once the report component shows as complete, call get_study_report.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.post(
                f"analytics/{study_id}/studyReport", timeout=180.0
            )
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_session_report(
        study_id: str, participant_id: str, session_id: str
    ) -> str:
        """Get the AI analysis report for a single participant's session.

        Use this when investigating one specific participant's performance,
        responses, or behavior in detail.

        ⚠️ PREREQUISITE: Analytics must be generated first (use generate_analytics +
        poll get_analytics_status until complete). Call get_participants first to
        get the correct participant_id and session_id.

        Returns: Session report with transcript highlights, task performance,
        key quotes, and AI-generated observations for this participant.

        Args:
            study_id: The unique identifier of the study.
            participant_id: The unique identifier of the participant.
            session_id: The unique identifier of the session.
        """
        try:
            result = await client.get(
                f"analytics/{study_id}/{participant_id}/{session_id}/report"
            )
            if result.get("data") is None:
                return _NOT_GENERATED
            return json.dumps(_strip_session_report(result), indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)

    @server.tool()
    async def get_ui_annotations(study_id: str) -> str:
        """Get UI annotation data (heatmaps, click data) for a study.

        Most relevant for studies with prototype or conceptTesting sections —
        these capture click interactions that appear as heatmaps and misclick data.
        For voice interview sections, this data may be sparse or empty.

        ⚠️ PREREQUISITE: Analytics must be generated first. Call get_analytics_status
        — if components are missing, call generate_analytics and wait for completion.

        Args:
            study_id: The unique identifier of the study.
        """
        try:
            result = await client.get(f"analytics/{study_id}/uiAnnotations")
            return json.dumps(result, indent=2)
        except APIError as e:
            return _api_error_response(e)
        except Exception as e:
            return _unexpected_error_response(e)
