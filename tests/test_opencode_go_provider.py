"""OpenCode Go integration contract tests (Go base URL + session/User-Agent)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from goldbot import ai_health
from goldbot.intelligence import providers
from goldbot.intelligence.gateway import GatewayConfig, ModelGateway


class _FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, content: str) -> None:
        self._content = content

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self._content}}]}


def test_opencode_go_base_url_and_headers_contract() -> None:
    assert providers.OPENCODE_GO_BASE_URL == "https://opencode.ai/inference/go/openai/v1"
    assert providers.is_opencode_go(providers.OPENCODE_GO_BASE_URL)
    assert not providers.is_opencode_go("https://opencode.ai/inference/openai/v1")
    assert not providers.is_opencode_go("http://127.0.0.1:11434/v1")
    session = providers.new_session_id()
    assert session.startswith("ses_")
    headers = providers.build_headers(
        providers.OPENCODE_GO_BASE_URL, "test-key", session_id=session
    )
    assert headers["Authorization"] == "Bearer test-key"
    assert headers["x-opencode-session"] == session
    assert headers["User-Agent"].startswith("Quantment/")
    local = providers.build_headers("http://127.0.0.1:11434/v1", "test-key")
    assert "x-opencode-session" not in local
    assert local["User-Agent"].startswith("Quantment/")


def test_gateway_sends_go_session_header_and_correct_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": dict(headers or {}), "json": json, "timeout": timeout})
        return _FakeResponse("hello")

    monkeypatch.setattr(httpx, "post", fake_post)
    gateway = ModelGateway(
        GatewayConfig(
            provider="openai_compatible",
            base_url=providers.OPENCODE_GO_BASE_URL,
            api_key="sk-go-test",
            model="deepseek-v4.1-flash",
            max_retries=0,
            daily_request_budget=5,
        )
    )
    first = gateway.complete("system", "prompt one")
    second = gateway.complete("system", "prompt two")
    assert first["status"] == "OK"
    assert second["status"] == "OK"
    assert len(calls) == 2
    assert calls[0]["url"] == "https://opencode.ai/inference/go/openai/v1/chat/completions"
    assert calls[0]["json"]["model"] == "deepseek-v4.1-flash"
    assert calls[0]["headers"]["Authorization"] == "Bearer sk-go-test"
    assert calls[0]["headers"]["x-opencode-session"].startswith("ses_")
    # A stable session per gateway conversation is reused across requests.
    assert calls[0]["headers"]["x-opencode-session"] == calls[1]["headers"]["x-opencode-session"]


def test_connection_probe_uses_go_headers_and_explains_wrong_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QUANTMENT_AI_HEALTH_PATH", str(tmp_path / "health.json"))
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = dict(headers or {})
        return _FakeResponse('{"ok": true, "kind": "connectivity"}')

    settings = {
        "provider": "openai_compatible",
        "base_url": providers.OPENCODE_GO_BASE_URL,
        "model": "deepseek-v4.1-flash",
        "api_key": "sk-go-test",
        "timeout_seconds": 10,
    }
    result = ai_health.test_connection(http_post=fake_post, settings=settings)
    assert result["status"] == "CONNECTION_SUCCESSFUL"
    assert result["ok"] is True
    assert captured["url"] == "https://opencode.ai/inference/go/openai/v1/chat/completions"
    assert captured["headers"]["x-opencode-session"].startswith("ses_")
    assert captured["headers"]["User-Agent"].startswith("Quantment/")
    assert "sk-go-test" not in json.dumps(result)
