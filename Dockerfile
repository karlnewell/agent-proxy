# ── Stage 1: build wheel ──────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build tooling
RUN pip install --no-cache-dir hatchling

# Copy only the files needed to build the wheel
COPY pyproject.toml README.md ./
COPY proxy/ proxy/

RUN pip wheel --no-cache-dir --no-deps --wheel-dir /build/wheels .


# ── Stage 2: runtime image ────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="kagent-a2a-proxy"
LABEL org.opencontainers.image.description="BYO proxy agent for kagent — forwards A2A tasks to a remote agent"
LABEL org.opencontainers.image.source="https://github.com/your-org/kagent-a2a-proxy"

# Non-root user for security
RUN useradd --create-home --shell /bin/bash app
USER app
WORKDIR /home/app

# Install runtime dependencies + the proxy wheel
COPY --from=builder /build/wheels /tmp/wheels
RUN pip install --no-cache-dir --user /tmp/wheels/*.whl \
    "kagent-adk>=0.1.0" \
    "google-adk>=1.22.1" \
    "uvicorn[standard]>=0.30.0" \
    "httpx>=0.27.0" \
    && rm -rf /tmp/wheels

# Ensure user-installed scripts are on PATH
ENV PATH="/home/app/.local/bin:$PATH"

# ── Runtime configuration ─────────────────────────────────────────────────
# Required at runtime — override in your BYO deployment spec or Helm values:
#   REMOTE_AGENT_CARD_URL   full URL to the remote /.well-known/agent.json
#   REMOTE_AGENT_TOKEN      bearer token (leave unset for unauthenticated)
#
# Optional:
#   PROXY_NAME              ADK agent name (default: a2a_proxy)
#   PROXY_DESCRIPTION       free-text description
#   MODEL                   LLM model string (default: gemini-2.0-flash)
#   PORT                    listen port (default: 8080)
#   LOG_LEVEL               uvicorn/python log level (default: info)

ENV PORT=8080 \
    LOG_LEVEL=info

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')"

ENTRYPOINT ["kagent-a2a-proxy"]
