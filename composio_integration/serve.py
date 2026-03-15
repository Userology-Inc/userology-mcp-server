"""Production entry point for the Composio MCP server.

Starts the Composio session, registers Userology tools, and keeps
the process alive with a health-check HTTP server and periodic
session keepalive pings.

Usage:
    python -m composio_integration.serve

Environment variables: see .env.example
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import sys
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler

from .config import Config
from .tools import init as init_tools

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("userology.serve")

# ---------------------------------------------------------------------------
# Health check HTTP server
# ---------------------------------------------------------------------------

_health_status: dict = {"status": "starting", "mcp_url": None}


class _HealthHandler(BaseHTTPRequestHandler):
    """Tiny HTTP handler that exposes /health for container health checks."""

    def do_GET(self):
        if self.path == "/health":
            body = json.dumps(_health_status).encode()
            self.send_response(200 if _health_status["status"] == "healthy" else 503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    # Silence per-request logs
    def log_message(self, format, *args):
        pass


def _run_health_server(port: int) -> None:
    """Run the health-check HTTP server in a background thread."""
    server = HTTPServer(("0.0.0.0", port), _HealthHandler)
    logger.info("Health-check server listening on :%s", port)
    server.serve_forever()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    health_port = int(os.environ.get("HEALTH_PORT", "8080"))

    # ── 1. Start health-check server ────────────────────────────────────
    health_thread = threading.Thread(
        target=_run_health_server,
        args=(health_port,),
        daemon=True,
    )
    health_thread.start()

    # ── 2. Initialize Composio + register tools ─────────────────────────
    try:
        config = Config.from_env()
        logger.info("Configuration loaded (tenant=%s)", config.userology_tenant_id)
    except ValueError as exc:
        logger.error("Configuration error: %s", exc)
        logger.error("Copy .env.example to .env and fill in your values.")
        sys.exit(1)

    try:
        # Redirect init-time print output to stderr so it doesn't interfere
        with contextlib.redirect_stdout(sys.stderr):
            composio = init_tools(config)
    except Exception:
        logger.exception("Failed to initialize Composio tools")
        sys.exit(1)

    # ── 3. Create session and get MCP URL ───────────────────────────────
    user_id = os.environ.get("COMPOSIO_USER_ID", "userology-production")
    try:
        session = composio.create(user_id=user_id)
        mcp_url = session.mcp.url
    except Exception:
        logger.exception("Failed to create Composio session")
        sys.exit(1)

    _health_status["status"] = "healthy"
    _health_status["mcp_url"] = mcp_url

    logger.info("=" * 60)
    logger.info("🚀  COMPOSIO MCP SERVER RUNNING")
    logger.info("=" * 60)
    logger.info("MCP URL: %s", mcp_url)
    logger.info("Health:  http://0.0.0.0:%s/health", health_port)
    logger.info("User ID: %s", user_id)
    logger.info("=" * 60)

    # Print raw URL to stdout for easy extraction from deploy logs
    print(mcp_url, flush=True)

    # ── 4. Keepalive loop ───────────────────────────────────────────────
    shutdown = threading.Event()

    def _handle_signal(signum, frame):
        logger.info("Received signal %s — shutting down", signum)
        shutdown.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    keepalive_interval = int(os.environ.get("KEEPALIVE_INTERVAL", "300"))  # 5 min
    logger.info("Keepalive loop started (interval=%ss)", keepalive_interval)

    while not shutdown.is_set():
        shutdown.wait(timeout=keepalive_interval)
        if shutdown.is_set():
            break
        # Periodic status log (acts as heartbeat in CloudWatch)
        logger.info("💓 Alive | session=%s | uptime=%.0fs", user_id, time.time())

    logger.info("Server stopped.")


if __name__ == "__main__":
    main()
