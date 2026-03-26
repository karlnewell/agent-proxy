# Authentication patterns

## Bearer token (default)

Set `REMOTE_AGENT_TOKEN` to a static token.  The proxy injects it as an
`Authorization: Bearer <token>` header on every outbound request, including
the agent card fetch and all task calls.

```yaml
env:
  - name: REMOTE_AGENT_TOKEN
    valueFrom:
      secretKeyRef:
        name: remote-agent-token
        key: token
```

---

## No authentication

Leave `REMOTE_AGENT_TOKEN` unset (or set `optional: true` on the secret
reference).  Suitable for intra-cluster communication where network policy
provides the trust boundary.

---

## Overriding the task URL (agent card URL bug workaround)

If the remote agent card advertises `http://127.0.0.1:8083` as its `url`
(a known issue in some kagent versions), you can bypass card-based URL
discovery by building the client manually in `proxy/agent.py`:

```python
from a2a.client import A2AClient
import httpx

# Build a client that always POSTs to the known reachable URL,
# ignoring whatever url the agent card says.
_base_url = "https://remote-kagent.example.com/api/a2a/ns/wfo-agent/"

httpx_client = httpx.AsyncClient(
    headers={"Authorization": f"Bearer {REMOTE_AGENT_TOKEN}"},
    base_url=_base_url,
)

# Pass the client directly — RemoteA2aAgent will still fetch the card
# for capability discovery but will use _base_url for task requests.
remote_agent = RemoteA2aAgent(
    name="remote_agent",
    description=PROXY_DESCRIPTION,
    agent_card=REMOTE_AGENT_CARD_URL,
    httpx_client=httpx_client,
)
```

---

## mTLS

Replace the default `httpx.AsyncClient` with one configured for client
certificates:

```python
import ssl, httpx

ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
ctx.load_cert_chain("/run/secrets/tls/tls.crt", "/run/secrets/tls/tls.key")
ctx.load_verify_locations("/run/secrets/ca/ca.crt")

httpx_client = httpx.AsyncClient(verify=ctx)
```

Mount the certificate files via a Kubernetes volume in `deploy/agent.yaml`.

---

## OAuth 2.0 client credentials

For remote agents that require an OAuth access token rather than a static
bearer token, use `httpx-auth` or a custom `httpx.Auth` subclass:

```python
import httpx
from httpx_auth import OAuth2ClientCredentials

auth = OAuth2ClientCredentials(
    token_url="https://idp.example.com/token",
    client_id=os.environ["CLIENT_ID"],
    client_secret=os.environ["CLIENT_SECRET"],
)

httpx_client = httpx.AsyncClient(auth=auth)
```

The client will automatically refresh the token before each request.
