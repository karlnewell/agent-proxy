# Architecture

## Overview

`kagent-a2a-proxy` is a **BYO (Bring Your Own) agent** for [kagent](https://kagent.dev) that acts as a transparent bridge to any remote A2A-compliant agent running outside your local cluster.

```
┌──────────────────────────────────────────────────────────────────┐
│  Local kagent cluster                                            │
│                                                                  │
│  ┌─────────────────┐        ┌──────────────────────────────┐    │
│  │ planning-agent  │        │  wfo-proxy  (BYO)            │    │
│  │ (Declarative)   │─ A2A ─▶│  KAgentApp  (port 8080)      │    │
│  └─────────────────┘        │  RemoteA2aAgent               │    │
│                             └──────────┬─────────────────────┘   │
└──────────────────────────────────────────────────────────────────┘
                                         │  HTTPS + Bearer token
                                         ▼
                             ┌───────────────────────────┐
                             │  Remote kagent cluster     │
                             │  (e.g. SURF WFO instance)  │
                             │                            │
                             │  kagent-controller:8083    │
                             │  /api/a2a/<ns>/<name>/     │
                             └───────────────────────────┘
```

## Components

### `KAgentApp` (inbound)

Provided by `kagent-adk`. Starts a FastAPI + uvicorn server on port 8080 that:

- Exposes `/.well-known/agent.json` (the local agent card)
- Accepts incoming A2A task requests from the kagent controller
- Manages session state back to the kagent controller's database

The kagent controller discovers this server automatically when you apply the `type: BYO` Agent manifest.

### `RemoteA2aAgent` (outbound)

Provided by `google-adk`. On startup it:

1. Fetches the remote agent card from `REMOTE_AGENT_CARD_URL`
2. Reads the `url` field from that card to determine where to POST tasks
3. Forwards every incoming task to the remote agent over A2A
4. Streams the response back to the caller unchanged

Because it works at the A2A protocol level, it is framework-agnostic — the remote agent can be another kagent deployment, an ADK agent, CrewAI, LangGraph, or any other A2A-compliant service.

### Root `Agent` (glue)

A minimal ADK `Agent` that acts as the entry point. Its only job is to hold `RemoteA2aAgent` as a sub-agent and instruct the LLM to delegate unconditionally. The model is never actually called for inference in normal operation — the `instruction` is there to satisfy ADK's API contract.

## Data flow

```
User / orchestrator
      │
      │  A2A task (JSON-RPC over HTTP)
      ▼
kagent controller (:8083)
      │
      │  routes to BYO pod (:8080)
      ▼
KAgentApp  (proxy/agent.py)
      │
      │  wraps as ADK invocation
      ▼
root_agent (Agent)
      │
      │  delegates to sub-agent
      ▼
RemoteA2aAgent
      │
      │  A2A task (HTTPS + Bearer)
      ▼
Remote agent (.well-known/agent.json → task URL)
      │
      │  A2A response (streaming SSE or sync)
      ▼
(back through the same chain)
```

## Agent card URL gotcha

The remote agent card contains a `url` field that the `RemoteA2aAgent` uses to POST tasks. If the remote kagent deployment serves `http://127.0.0.1:8083` in that field (a known issue: [#536](https://github.com/kagent-dev/kagent/issues/536)) the outbound connection will fail.

**Fix on the remote side:** start the remote kagent controller with `--a2a-base-url https://remote-kagent.example.com` so the card advertises a reachable URL.

**Fix on the proxy side:** if you can't change the remote, patch `RemoteA2aAgent` to pass the base URL directly instead of trusting the card's `url` field — see `docs/auth.md` for an example.

## Security boundary

- The proxy only carries the credentials configured in `REMOTE_AGENT_TOKEN`. It does not forward any headers from inbound callers to the remote agent.
- If the remote agent requires mutual TLS or OAuth 2.0 client credentials, extend `httpx_client` in `proxy/agent.py` accordingly (see `docs/auth.md`).
