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

# Copy uv — its resolver handles opentelemetry-instrumentation-* packages that
# only publish beta releases (fastapi, httpx, etc.) via --prerelease=if-necessary-or-explicit
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Non-root user for security
RUN useradd --create-home --shell /bin/bash app
USER app
WORKDIR /home/app

# Create a virtual environment owned by the app user
RUN uv venv /home/app/.venv

# Ensure the venv's bin is on PATH (scripts like kagent-a2a-proxy live here)
ENV PATH="/home/app/.venv/bin:$PATH"

# Install runtime dependencies + the proxy wheel.
#
# --prerelease=if-necessary-or-explicit: use a pre-release only when no stable
#   release satisfies the constraint (covers all opentelemetry-instrumentation-*
#   packages that ship exclusively as betas: fastapi, httpx, starlette, etc.)
#
# Explicit opentelemetry pins keep everything on the 1.38.x baseline:
#   - google-adk requires opentelemetry-api<1.39.0
#   - kagent-core 0.8.0 requires otlp-proto-grpc<1.39.0
#   - otlp-proto-http (from google-adk, no upper bound) must match grpc to share
#     opentelemetry-exporter-otlp-proto-common at the same version
#   - opentelemetry-instrumentation must stay at 0.59b0 (the 1.38.x release)
#   - kagent-adk <0.8.0 depends on opentelemetry-instrumentation-httpx>=0.52.0
#     which has no stable release; >=0.8.0 drops that requirement
COPY --chown=app:app --from=builder /build/wheels /tmp/wheels
RUN uv pip install \
    --prerelease=if-necessary-or-explicit \
    /tmp/wheels/*.whl \
    "kagent-adk>=0.8.0" \
    "google-adk>=1.22.1" \
    "uvicorn[standard]>=0.30.0" \
    "httpx>=0.27.0" \
    "opentelemetry-api>=1.36.0,<1.39.0" \
    "opentelemetry-sdk>=1.36.0,<1.39.0" \
    "opentelemetry-exporter-otlp-proto-http>=1.36.0,<1.39.0" \
    "opentelemetry-exporter-otlp-proto-grpc>=1.36.0,<1.39.0" \
    "opentelemetry-instrumentation-anthropic>=0.52.5,<0.53.0" \
    "opentelemetry-instrumentation>=0.59b0,<0.60b0" \
    && rm -rf /tmp/wheels

# ── Runtime configuration ─────────────────────────────────────────────────
# Required at runtime — override in your BYO deployment spec or Helm values:
#   REMOTE_AGENT_CARD_URL   full URL to the remote /.well-known/agent.json
#   KAGENT_URL              URL of the kagent control plane this proxy registers with
#   REMOTE_AGENT_TOKEN      bearer token (leave unset for unauthenticated)
#
# Optional:
#   PROXY_NAME              ADK agent name (default: a2a_proxy)
#   PROXY_DESCRIPTION       free-text description
#   PROXY_URL               public base URL of this service (used in agent card)
#   MODEL                   LLM model string (default: gemini-2.0-flash)
#   PORT                    listen port (default: 8080)
#   LOG_LEVEL               uvicorn/python log level (default: info)

ENV PORT=8080 \
    LOG_LEVEL=info

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')"

ENTRYPOINT ["kagent-a2a-proxy"]
