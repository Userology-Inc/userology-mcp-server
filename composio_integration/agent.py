"""Gemini-powered agent demo using Composio + Userology tools.

This script shows two ways to use the Userology tools:

  Mode 1 — MCP URL (zero install for end users):
    Prints the hosted MCP URL. Users plug this into Claude Desktop,
    Cursor, or any MCP-compatible client.

  Mode 2 — Native Gemini tool calling:
    Runs an interactive REPL where you chat with Gemini and it
    calls Userology tools on your behalf.

Usage:
    # Interactive Gemini agent
    python agent.py

    # Just print the MCP URL
    python agent.py --mcp-url

"""

from __future__ import annotations

import argparse
import json
import logging
import sys

import google.generativeai as genai

from .config import Config
from .tools import init as init_tools, get_composio

logging.basicConfig(
    level=logging.INFO,
    format="%(name)s — %(message)s",
)
logger = logging.getLogger("userology.agent")


def build_agent(config: Config):
    """Initialize tools and return a configured Gemini GenerativeModel."""
    composio = init_tools(config)

    if not config.google_api_key:
        raise ValueError(
            "GOOGLE_API_KEY is required to run the Gemini agent. "
            "Get one at https://aistudio.google.com/app/apikey"
        )

    # Create a Composio session for this user (user_id can be anything)
    session = composio.create(user_id="userology-admin")

    # Get tools in Gemini-native format
    tools = session.tools()

    genai.configure(api_key=config.google_api_key)
    model = genai.GenerativeModel(
        model_name="gemini-2.0-flash",
        tools=tools,
        system_instruction=(
            "You are a helpful UX research assistant with access to the Userology platform. "
            "You can list studies, get study details and summaries, and check analytics status. "
            "Always use the available tools to answer questions about UX studies. "
            "When listing studies, format them clearly with IDs and names."
        ),
    )
    return model, session


def print_mcp_url(config: Config) -> None:
    """Print the hosted Composio MCP URL for this user."""
    composio = init_tools(config)
    session = composio.create(user_id="userology-admin")
    mcp_url = session.mcp.url
    headers = session.mcp.headers

    print("\n" + "=" * 60)
    print("🔗  COMPOSIO HOSTED MCP URL")
    print("=" * 60)
    print(f"\nURL: {mcp_url}")
    if headers:
        print(f"\nHeaders required:")
        for k, v in headers.items():
            print(f"  {k}: {v[:30]}..." if len(str(v)) > 30 else f"  {k}: {v}")
    print("\nUse this URL in:")
    print("  • Claude Desktop → claude_desktop_config.json")
    print("  • Cursor → .cursor/mcp.json")
    print("  • Any MCP-compatible client")
    print("\nExample Claude Desktop config:")
    print(json.dumps({
        "mcpServers": {
            "userology": {
                "url": mcp_url,
                "headers": headers or {},
            }
        }
    }, indent=2))
    print("=" * 60 + "\n")
    
    print("🚀 Server is running! Keep this terminal open to handle tool calls.")
    try:
        input("Press Enter to stop the server...\n")
    except (KeyboardInterrupt, EOFError):
        print("\nStopping server...")


def run_agent_repl(config: Config) -> None:
    """Run an interactive Gemini agent that calls Userology tools."""
    print("\n" + "=" * 60)
    print("🔬  Userology AI Assistant (powered by Gemini + Composio)")
    print("=" * 60)
    print("Ask questions about your UX research studies.")
    print("Examples:")
    print("  • 'List all my studies'")
    print("  • 'What is study stdy-abc123 about?'")
    print("  • 'Show me the summary for study X'")
    print("  • 'Are the analytics ready for study Y?'")
    print("\nType 'exit' to quit.\n")

    model, session = build_agent(config)
    chat = model.start_chat(enable_automatic_function_calling=True)

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if user_input.lower() in ("exit", "quit", "q"):
            print("Goodbye!")
            break

        if not user_input:
            continue

        print("Assistant: ", end="", flush=True)
        try:
            response = chat.send_message(user_input)
            print(response.text)
        except Exception as exc:
            print(f"\n[Error]: {exc}")

    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Userology AI agent powered by Gemini + Composio"
    )
    parser.add_argument(
        "--mcp-url",
        action="store_true",
        help="Print the hosted Composio MCP URL and exit",
    )
    args = parser.parse_args()

    try:
        config = Config.from_env()
    except ValueError as exc:
        print(f"❌ Configuration error: {exc}", file=sys.stderr)
        print("   Copy composio_integration/.env.example to a .env file and fill in your values.")
        sys.exit(1)

    if args.mcp_url:
        print_mcp_url(config)
    else:
        run_agent_repl(config)


if __name__ == "__main__":
    main()
