# kagent-a2a-proxy

A thin **BYO (Bring Your Own) agent** for [kagent](https://kagent.dev) that
proxies inbound A2A tasks to a remote A2A-compliant agent discovered via its
agent card URL.

Use this when you want to wire a kagent agent in one cluster to an agent
running in a separate kagent deployment (or any other A2A-compliant service)
without exposing the remote endpoint directly to your orchestrating agents.

## How it works

```
planning-agent  ──A2A──▶  wfo-proxy (this repo)  ──HTTPS──▶  remote kagent
 (local)                   KAgentApp + RemoteA2aAgent          /api/a2a/…
```

The proxy contains no business logic.  It uses Google ADK's `RemoteA2aAgent`
to fetch the remote agent card, then forwards every task verbatim and streams
the response back.  See [docs/architecture.md](docs/architecture.md) for a
full component diagram.

## Quick start

### 1. Build and push the image

```bash
docker build -t your-registry/kagent-a2a-proxy:latest .
docker push your-registry/kagent-a2a-proxy:latest
```

### 2. Create the token secret (if the remote agent requires auth)

```bash
kubectl create secret generic remote-agent-token \
  --from-literal=token=<your-bearer-token> \
  -n kagent
```

### 3. Edit and apply the BYO Agent manifest

```bash
# Set your image and remote agent card URL in deploy/agent.yaml, then:
kubectl apply -f deploy/agent.yaml
```

### 4. Verify registration

```bash
# The kagent controller should show the agent as Ready
kubectl get agent wfo-proxy -n kagent

# Fetch the local agent card via the kagent A2A router
kubectl port-forward svc/kagent-controller 8083:8083 -n kagent &
curl http://localhost:8083/api/a2a/kagent/wfo-proxy/.well-known/agent.json
```

### 5. Wire it into an orchestrating agent

See [deploy/orchestrator-example.yaml](deploy/orchestrator-example.yaml) for
an example `planning-agent` that lists `wfo-proxy` as an agent tool.

```yaml
tools:
  - type: Agent
    agent:
      name: wfo-proxy
      namespace: kagent
```

## Configuration

All configuration is via environment variables, set in `deploy/agent.yaml`.

| Variable | Required | Default | Description |
|---|---|---|---|
| `REMOTE_AGENT_CARD_URL` | ✅ | — | Full URL to the remote `/.well-known/agent.json` |
| `REMOTE_AGENT_TOKEN` | | — | Bearer token for outbound requests |
| `PROXY_NAME` | | `a2a_proxy` | ADK agent name in the local agent card |
| `PROXY_DESCRIPTION` | | _(see code)_ | Free-text description |
| `MODEL` | | `gemini-2.0-flash` | ADK model string (not used for inference) |
| `PORT` | | `8080` | Uvicorn listen port |
| `LOG_LEVEL` | | `info` | Python / uvicorn log level |

## Development

```bash
# Install with dev extras
pip install -e ".[dev]"

# Run tests
pytest tests/ -v

# Lint
ruff check proxy/ tests/
mypy proxy/
```

## Troubleshooting

**Agent card advertises `127.0.0.1`**
The remote kagent controller needs `--a2a-base-url` set to its reachable
external address.  See [docs/auth.md](docs/auth.md) for a client-side
workaround.

**Connection refused / timeout**
Check that `REMOTE_AGENT_CARD_URL` is reachable from inside the pod:
```bash
kubectl exec -n kagent deploy/wfo-proxy -- \
  python -c "import urllib.request; print(urllib.request.urlopen('$REMOTE_AGENT_CARD_URL').read())"
```

**Auth failures (401/403)**
Verify the secret exists and the token value is correct:
```bash
kubectl get secret remote-agent-token -n kagent -o jsonpath='{.data.token}' | base64 -d
```

## Documentation

- [Architecture](docs/architecture.md) — component diagram and data flow
- [Auth patterns](docs/auth.md) — bearer token, mTLS, OAuth 2.0

## License

Apache 2.0
