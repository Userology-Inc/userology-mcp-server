# ─────────────────────────────────────────────────────────────
# Userology MCP Server (Remote HTTP with OAuth)
# ─────────────────────────────────────────────────────────────
FROM python:3.12-slim AS base

# Prevent Python from writing .pyc files and enable unbuffered output
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# ── System dependencies (curl for health check) ────────────
RUN apt-get update && \
    apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

# ── Install the package ────────────────────────────────────
COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-cache-dir .

# ── Non-root user for security ──────────────────────────────
RUN useradd -m -u 1000 -s /bin/sh mcpuser

# ── Persistent token store directory ────────────────────────
RUN mkdir -p /data && chown mcpuser:mcpuser /data
VOLUME ["/data"]

# ── Health check ────────────────────────────────────────────
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# ── Drop privileges ─────────────────────────────────────────
USER mcpuser

# ── Entry point (SSE transport with OAuth) ──────────────────
CMD ["userology-mcp", "--transport", "sse", "--port", "8080"]
