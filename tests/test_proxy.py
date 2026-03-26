"""
Tests for the kagent A2A proxy.

Run with:
    pytest tests/ -v
"""

from __future__ import annotations

import os
import pytest


# ── helpers ──────────────────────────────────────────────────────────────


def _set_env(**kwargs: str) -> None:
    for k, v in kwargs.items():
        os.environ[k] = v


def _clear_env(*keys: str) -> None:
    for k in keys:
        os.environ.pop(k, None)


# ── tests ─────────────────────────────────────────────────────────────────


class TestEnvironmentConfig:
    """Ensure the proxy fails fast on missing required config."""

    def test_missing_remote_url_raises(self) -> None:
        _clear_env("REMOTE_AGENT_CARD_URL")
        with pytest.raises(KeyError):
            # Re-import triggers module-level os.environ["REMOTE_AGENT_CARD_URL"]
            import importlib
            import proxy.agent as agent_mod
            importlib.reload(agent_mod)

    def test_optional_token_defaults_to_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REMOTE_AGENT_CARD_URL", "http://example.com/.well-known/agent.json")
        monkeypatch.delenv("REMOTE_AGENT_TOKEN", raising=False)

        import importlib
        import proxy.agent as agent_mod
        importlib.reload(agent_mod)

        assert agent_mod.REMOTE_AGENT_TOKEN is None

    def test_custom_proxy_name(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REMOTE_AGENT_CARD_URL", "http://example.com/.well-known/agent.json")
        monkeypatch.setenv("PROXY_NAME", "my_custom_proxy")

        import importlib
        import proxy.agent as agent_mod
        importlib.reload(agent_mod)

        assert agent_mod.PROXY_NAME == "my_custom_proxy"
        assert agent_mod.root_agent.name == "my_custom_proxy"


class TestHttpxClient:
    """Verify that auth headers are set correctly."""

    def test_bearer_token_in_headers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REMOTE_AGENT_CARD_URL", "http://example.com/.well-known/agent.json")
        monkeypatch.setenv("REMOTE_AGENT_TOKEN", "test-token-123")

        import importlib
        import proxy.agent as agent_mod
        importlib.reload(agent_mod)

        auth = agent_mod.httpx_client.headers.get("authorization")
        assert auth == "Bearer test-token-123"

    def test_no_auth_header_without_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REMOTE_AGENT_CARD_URL", "http://example.com/.well-known/agent.json")
        monkeypatch.delenv("REMOTE_AGENT_TOKEN", raising=False)

        import importlib
        import proxy.agent as agent_mod
        importlib.reload(agent_mod)

        assert "authorization" not in agent_mod.httpx_client.headers
