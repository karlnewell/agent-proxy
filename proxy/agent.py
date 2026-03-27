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

KAGENT_URL              (required)
    URL of the kagent control plane this proxy registers with, e.g.
    http://kagent-controller.kagent-system.svc.cluster.local

REMOTE_AGENT_TOKEN      (optional)
    Bearer token included in every HTTP request to the remote agent,
    covering both the agent card fetch and task invocations.

PROXY_NAME              (optional, default: "a2a_proxy")
    ADK agent name exposed in the local agent card.

PROXY_DESCRIPTION       (optional)
    Free-text description forwarded in the local agent card.

PROXY_URL               (optional, default: http://localhost:<PORT>)
    Publicly accessible base URL of this proxy service, used in the agent
    card so kagent knows where to send inbound A2A requests.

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
from a2a.types import AgentCapabilities, AgentCard, AgentSkill
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from kagent.adk import KAgentApp

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------

REMOTE_AGENT_CARD_URL: str = os.environ["REMOTE_AGENT_CARD_URL"]
KAGENT_URL: str = os.environ["KAGENT_URL"]
REMOTE_AGENT_TOKEN: str | None = os.environ.get("REMOTE_AGENT_TOKEN")
PROXY_NAME: str = os.environ.get("PROXY_NAME", "a2a_proxy")
PROXY_DESCRIPTION: str = os.environ.get(
    "PROXY_DESCRIPTION",
    "Proxy agent that forwards tasks to a remote A2A-compliant agent.",
)
PROXY_URL: str = os.environ.get(
    "PROXY_URL",
    f"http://localhost:{os.environ.get('PORT', '8080')}",
)
# ADK requires valid Python identifiers (no hyphens); the agent card and
# kagent registration keep the original PROXY_NAME (e.g. "lg-proxy").
_ADK_AGENT_NAME: str = PROXY_NAME.replace("-", "_")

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

# RemoteA2aAgent used directly as the root agent — no LLM hop needed.
# It forwards every inbound A2A task straight to the remote endpoint.
root_agent = RemoteA2aAgent(
    name=_ADK_AGENT_NAME,
    description=PROXY_DESCRIPTION,
    agent_card=REMOTE_AGENT_CARD_URL,
    httpx_client=httpx_client,
)

# ---------------------------------------------------------------------------
# Remote agent card — fetch once at startup to mirror capabilities/skills
# ---------------------------------------------------------------------------

_remote_card: AgentCard | None = None
try:
    with httpx.Client(headers=_headers, timeout=10.0) as _sync_client:
        _resp = _sync_client.get(REMOTE_AGENT_CARD_URL)
        _resp.raise_for_status()
        _remote_card = AgentCard.model_validate(_resp.json())
    logger.info(
        "Mirroring remote agent card: %d skill(s), capabilities=%s",
        len(_remote_card.skills),
        _remote_card.capabilities,
    )
except Exception as exc:
    logger.warning("Could not fetch remote agent card (%s); using defaults", exc)

# ---------------------------------------------------------------------------
# Agent card — mirrors remote capabilities; proxy keeps its own identity
# ---------------------------------------------------------------------------

_fallback_skill = AgentSkill(
    id="proxy",
    name="Proxy",
    description=PROXY_DESCRIPTION,
    tags=["proxy"],
)

agent_card = AgentCard(
    name=PROXY_NAME,
    description=PROXY_DESCRIPTION,
    url=PROXY_URL,
    version=_remote_card.version if _remote_card else "1.0.0",
    skills=_remote_card.skills if _remote_card else [_fallback_skill],
    capabilities=_remote_card.capabilities if _remote_card else AgentCapabilities(),
    defaultInputModes=_remote_card.default_input_modes if _remote_card else ["text"],
    defaultOutputModes=_remote_card.default_output_modes if _remote_card else ["text"],
)

# ---------------------------------------------------------------------------
# KAgentApp — the inbound A2A server that kagent's controller registers
# ---------------------------------------------------------------------------

app = KAgentApp(
    root_agent_factory=lambda: root_agent,
    agent_card=agent_card,
    kagent_url=KAGENT_URL,
    app_name=_ADK_AGENT_NAME,
).build(local=True)
