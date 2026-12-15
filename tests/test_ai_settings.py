"""Tests for local AI integration settings UI/API/store (advisory only)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from goldbot import ai_health, ai_settings
from goldbot.intelligence.gateway import GatewayConfig
from goldbot.live_dashboard import make_server
from goldbot.live_dashboard_ui import (
    render_feedback_page,
    render_operations_page,
    render_settings_page,
)
from tests.test_live_dashboard import _populate_ledger, _post


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text or json.dumps(payload or {})

    def json(self) -> dict:
        if self._payload is None:
            raise ValueError("invalid json")
        return self._payload


def _chat_response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def _isolate_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "ai_settings.json"
    monkeypatch.setenv("QUANTMENT_AI_SETTINGS_PATH", str(path))
    monkeypatch.setenv("QUANTMENT_AI_HEALTH_PATH", str(tmp_path / "ai_health.json"))
    for key in (
        "QUANTMENT_LLM_PROVIDER",
        "QUANTMENT_LLM_BASE_URL",
        "QUANTMENT_LLM_MODEL",
        "QUANTMENT_LLM_API_KEY",
        "QUANTMENT_LLM_TIMEOUT_SECONDS",
        "QUANTMENT_LLM_MAX_RETRIES",
        "QUANTMENT_LLM_DAILY_BUDGET",
    ):
        monkeypatch.delenv(key, raising=False)
    return path


def test_settings_page_is_discoverable_and_has_no_secret_defaults() -> None:
    page = render_settings_page()
    assert "AI Integration Settings" in page
    assert 'id="aiSettingsForm"' in page
    assert 'id="aiProvider"' in page
    assert 'id="aiBaseUrl"' in page
    assert 'id="aiModel"' in page
    assert 'id="aiApiKey"' in page
    assert 'type="password"' in page
    assert 'id="aiSettingsSaveBtn"' in page
    assert 'id="aiTestConnectionBtn"' in page
    assert "Test AI Connection" in page
    assert 'id="aiTestResult"' in page
    assert "/api/v1/ai/test-connection" in page
    assert "/api/v1/ai/settings" in page
    assert "ADVISORY ONLY" in page
    assert "never returned by an API" in page
    assert "never affects entries, exits, sizing or risk" in page
    assert "sk-" not in page
    operations = render_operations_page()
    assert 'id="operationsSection"' in operations
    assert "System Operations" in operations
    assert "READ ONLY" in operations
    for page in (page, operations, render_feedback_page()):
        assert 'class="cq-sidebar"' in page
        assert 'id="cqSidebarToggle"' in page
        assert "cq.sidebar.collapsed" in page
        assert "cq-sidebar-collapsed" in page


def test_save_settings_masks_key_and_never_returns_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _isolate_settings(tmp_path, monkeypatch)
    saved = ai_settings.save_settings(
        {
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "local-model",
            "api_key": "sk-local-secret-123456",
            "timeout_seconds": 12,
            "max_retries": 2,
            "daily_request_budget": 25,
        }
    )
    assert saved["status"] == "CONFIGURED"
    assert saved["api_key_configured"] is True
    assert "sk-local-secret-123456" not in json.dumps(saved)
    assert path.exists()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["api_key"] == "sk-local-secret-123456"

    # Blank key on a later save keeps the existing server-side key.
    updated = ai_settings.save_settings({"provider": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1", "model": "other-model", "api_key": ""})
    assert updated["api_key_configured"] is True
    assert json.loads(path.read_text(encoding="utf-8"))["api_key"] == "sk-local-secret-123456"

    cleared = ai_settings.save_settings({"clear_api_key": True})
    assert cleared["api_key_configured"] is False
    assert json.loads(path.read_text(encoding="utf-8"))["api_key"] is None


def test_invalid_settings_are_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_settings(tmp_path, monkeypatch)
    with pytest.raises(ai_settings.SettingsError):
        ai_settings.save_settings({"provider": "evil"})
    with pytest.raises(ai_settings.SettingsError):
        ai_settings.save_settings({"provider": "openai_compatible", "base_url": "ftp://x", "model": "m"})
    with pytest.raises(ai_settings.SettingsError):
        ai_settings.save_settings({"provider": "openai_compatible", "base_url": "https://x", "model": ""})
    with pytest.raises(ai_settings.SettingsError):
        ai_settings.save_settings({"provider": "none", "timeout_seconds": 999})
    with pytest.raises(ai_settings.SettingsError):
        ai_settings.save_settings({"auto_execute": True})


def test_connection_probe_outcomes_are_honest_and_never_leak_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_settings(tmp_path, monkeypatch)
    monkeypatch.setenv("QUANTMENT_AI_HEALTH_PATH", str(tmp_path / "ai_health.json"))
    settings = {
        "provider": "openai_compatible",
        "base_url": "https://api.example.test/v1",
        "model": "test-model",
        "api_key": "sk-secret-probe-key",
        "timeout_seconds": 5,
    }
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["auth"] = (headers or {}).get("Authorization")
        return _FakeResponse(200, _chat_response('{"ok": true, "kind": "connectivity"}'))

    result = ai_health.test_connection(http_post=fake_post, settings=settings)
    assert result["status"] == "CONNECTION_SUCCESSFUL"
    assert result["ok"] is True
    assert result["structured_output_ok"] is True
    assert result["http_status"] == 200
    assert captured["url"] == "https://api.example.test/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-secret-probe-key"
    assert "sk-secret-probe-key" not in json.dumps(result)
    assert ai_health.last_test()["status"] == "CONNECTION_SUCCESSFUL"

    def post_status(code, text=""):
        return lambda *a, **k: _FakeResponse(code, {"error": text}, text=text)

    assert ai_health.test_connection(http_post=post_status(401), settings=settings)["status"] == "AUTHENTICATION_FAILED"
    assert ai_health.test_connection(http_post=post_status(402, "payment required"), settings=settings)["status"] == "PROVIDER_UNAVAILABLE"
    assert ai_health.test_connection(http_post=post_status(429), settings=settings)["status"] == "RATE_LIMITED"
    invalid = ai_health.test_connection(
        http_post=lambda *a, **k: _FakeResponse(200, _chat_response("not json")),
        settings=settings,
    )
    assert invalid["status"] == "UNSUPPORTED_CAPABILITY"
    assert invalid["ok"] is False

    def timeout_post(*a, **k):
        raise TimeoutError("timed out")

    assert ai_health.test_connection(http_post=timeout_post, settings=settings)["status"] == "TIMEOUT"

    not_configured = ai_health.test_connection(
        http_post=fake_post, settings={"provider": "none", "base_url": None, "model": None}
    )
    assert not_configured["status"] == "NOT_CONFIGURED"


def test_gateway_reads_saved_settings_but_environment_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_settings(tmp_path, monkeypatch)
    assert GatewayConfig.from_env().provider == "none"
    ai_settings.save_settings(
        {
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "saved-model",
            "api_key": "saved-key",
            "timeout_seconds": 15,
            "max_retries": 2,
            "daily_request_budget": 7,
        }
    )
    config = GatewayConfig.from_env()
    assert config.provider == "openai_compatible"
    assert config.base_url == "http://127.0.0.1:11434/v1"
    assert config.model == "saved-model"
    assert config.api_key == "saved-key"
    assert config.timeout_seconds == 15
    assert config.max_retries == 2
    assert config.daily_request_budget == 7
    monkeypatch.setenv("QUANTMENT_LLM_PROVIDER", "none")
    assert GatewayConfig.from_env().provider == "none"
    monkeypatch.setenv("QUANTMENT_LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("QUANTMENT_LLM_MODEL", "env-model")
    assert GatewayConfig.from_env().model == "env-model"


def test_settings_http_api_roundtrip_and_pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_settings(tmp_path, monkeypatch)
    ledger = tmp_path / "settings.sqlite"
    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/settings", timeout=5) as response:
            page = response.read().decode("utf-8")
            assert "AI Integration Settings" in page
            assert "/api/v1/ai/settings" in page
        with urllib.request.urlopen(base + "/operations", timeout=5) as response:
            assert "System Operations" in response.read().decode("utf-8")
        with urllib.request.urlopen(base + "/api/v1/ai/settings", timeout=5) as response:
            initial = json.loads(response.read().decode("utf-8"))
            assert initial["ok"] is True
            assert initial["data"]["status"] == "NOT_CONFIGURED"
            assert initial["data"]["api_key_configured"] is False
        response = _post(
            base + "/api/v1/ai/settings",
            {
                "provider": "openai_compatible",
                "base_url": "https://api.example.test/v1",
                "model": "demo-model",
                "api_key": "super-secret-test-key",
                "timeout_seconds": 20,
                "max_retries": 1,
                "daily_request_budget": 50,
                "clear_api_key": False,
            },
        )
        saved = json.loads(response.read().decode("utf-8"))
        assert saved["ok"] is True
        assert saved["data"]["status"] == "CONFIGURED"
        assert saved["data"]["api_key_configured"] is True
        raw_body = json.dumps(saved)
        assert "super-secret-test-key" not in raw_body
        with urllib.request.urlopen(base + "/api/v1/ai/settings", timeout=5) as response:
            again = response.read().decode("utf-8")
            assert "super-secret-test-key" not in again
            assert json.loads(again)["data"]["provider"] == "openai_compatible"
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _post(base + "/api/v1/ai/settings", {"provider": "invalid"})
        assert exc_info.value.code == 400
        # Test-connection endpoint uses the configured saved settings via the isolateable module.
        monkeypatch.setattr(
            ai_health,
            "test_connection",
            lambda **kwargs: {
                "status": "CONNECTION_SUCCESSFUL",
                "ok": True,
                "message": "fake test",
                "advisory_only": True,
                "tested_at_utc": "2026-12-15T00:00:00Z",
            },
        )
        response = _post(base + "/api/v1/ai/test-connection", {})
        tested = json.loads(response.read().decode("utf-8"))
        assert tested["ok"] is True
        assert tested["data"]["status"] == "CONNECTION_SUCCESSFUL"
        # AI settings must not alter the trade ledger.
        assert ledger.stat().st_size > 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
