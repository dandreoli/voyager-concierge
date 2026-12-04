# syntax=docker/dockerfile:1.7

# =============================================================================
# Stage 1: Build virtual environment with locked dependencies via uv
# =============================================================================
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY voyager_concierge ./voyager_concierge
RUN uv sync --frozen --no-dev

# =============================================================================
# Stage 2: Minimal non-root runtime image (Cloud Run compatible)
# =============================================================================
FROM python:3.12-slim AS runtime

RUN groupadd --system appgroup && useradd --system --gid appgroup appuser

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    SESSION_DB_URL="sqlite+aiosqlite:////tmp/voyager_sessions.db"

COPY --from=builder --chown=appuser:appgroup /app/.venv /app/.venv
COPY --from=builder --chown=appuser:appgroup /app/voyager_concierge /app/voyager_concierge

USER appuser
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/list-apps', timeout=3)" || exit 1

CMD ["sh", "-c", "adk api_server --host 0.0.0.0 --port ${PORT:-8080} --session_service_uri ${SESSION_DB_URL} /app"]
