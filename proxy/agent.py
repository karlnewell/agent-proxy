"""
kagent A2A proxy agent.

This module implements a thin BYO agent for kagent that proxies all
inbound A2A tasks to a remote A2A-compliant agent (e.g. a second
kagent deployment) discovered via its agent card URL.

Environment variables
---------------------
REMOTE_AGENT_CARD_URL   (required)
    Full URL to the remote agent's well-known agent card, e.g.
    https://remote-kagent.example.com/api/a2a/<ns>/<name>/.well-known/agent.json

REMOTE_AGENT_TOKEN      (optional)
    Bearer token included in every HTTP request to the remote agent,
    covering both the agent card fetch and task invocations.

PROXY_NAME              (optional, default: "a2a_proxy")
    ADK agent name exposed in the local agent card.

PROXY_DESCRIPTION       (optional)
    Free-text description forwarded in the local agent card.

MODEL                   (optional, default: "gemini-2.0-flash")
    LLM model string passed to the ADK root agent.  The proxy does not
    actually call the model for inference — ADK still requires the field.
    Any Gemini or OpenAI-compatible model name accepted by your kagent
    ModelConfig is fine here.
"""

from __future__ import annotations

import logging
import os

import httpx
from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from kagent.adk import KAgentApp

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------

REMOTE_AGENT_CARD_URL: str = os.environ["REMOTE_AGENT_CARD_URL"]
REMOTE_AGENT_TOKEN: str | None = os.environ.get("REMOTE_AGENT_TOKEN")
PROXY_NAME: str = os.environ.get("PROXY_NAME", "a2a_proxy")
PROXY_DESCRIPTION: str = os.environ.get(
    "PROXY_DESCRIPTION",
    "Proxy agent that forwards tasks to a remote A2A-compliant agent.",
)
MODEL: str = os.environ.get("MODEL", "gemini-2.0-flash")

# ---------------------------------------------------------------------------
# Build the outbound HTTP client (carries auth if a token is configured)
# ---------------------------------------------------------------------------

_headers: dict[str, str] = {}
if REMOTE_AGENT_TOKEN:
    _headers["Authorization"] = f"Bearer {REMOTE_AGENT_TOKEN}"
    logger.info("Remote agent auth: Bearer token configured")
else:
    logger.info("Remote agent auth: none (unauthenticated)")

httpx_client = httpx.AsyncClient(
    headers=_headers,
    # Increase default timeout for long-running network tasks
    timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0),
)

# ---------------------------------------------------------------------------
# RemoteA2aAgent — discovers remote capabilities and forwards tasks
# ---------------------------------------------------------------------------

logger.info("Connecting to remote agent card: %s", REMOTE_AGENT_CARD_URL)

remote_agent = RemoteA2aAgent(
    name="remote_agent",
    description=PROXY_DESCRIPTION,
    agent_card=REMOTE_AGENT_CARD_URL,
    httpx_client=httpx_client,
)

# ---------------------------------------------------------------------------
# Root agent — the entry point kagent calls via its local A2A endpoint
# ---------------------------------------------------------------------------

root_agent = Agent(
    name=PROXY_NAME,
    model=MODEL,
    instruction=(
        "You are a pass-through proxy. "
        "Delegate every request verbatim to the remote_agent sub-agent "
        "and return its response unchanged."
    ),
    description=PROXY_DESCRIPTION,
    sub_agents=[remote_agent],
)

# ---------------------------------------------------------------------------
# KAgentApp — the inbound A2A server that kagent's controller registers
# ---------------------------------------------------------------------------

app = KAgentApp(root_agent)
