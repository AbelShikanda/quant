"""Phase 7 tests: governance report honesty, secret redaction, kill switch, read-only endpoint."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from goldbot import governance
from goldbot.live_dashboard import make_server as make_dashboard_server
from goldbot.policies import registry as policies
from tests.test_boundaries import FROZEN_SHA256


def test_governance_declares_no_ai_execution_authority_and_matches_frozen_surface() -> None:
    payload = governance.governance_payload()
    authority = payload["execution_authority"]
    assert authority["owner"] == "deterministic_engine"
    assert authority["ai_can_execute"] is False
    assert authority["ai_can_modify_scope"] is False
    assert authority["ai_can_modify_risk"] is False
    assert authority["human_confirmation_step"] is False
    assert set(governance.FROZEN_EXECUTION_SURFACE) == set(FROZEN_SHA256)
    assert authority["execution_surface_frozen_files"] == len(FROZEN_SHA256)
    assert payload["registry"]["application"]


def test_governance_never_leaks_api_key_and_reports_configuration_truthfully(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("QUANTMENT_LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("QUANTMENT_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("QUANTMENT_LLM_MODEL", "local-test-model")
    monkeypatch.setenv("QUANTMENT_LLM_API_KEY", "sk-super-secret-xyz")
    kill = tmp_path / "disabled"
    monkeypatch.setenv("QUANTMENT_LLM_KILL_SWITCH", str(kill))

    payload = governance.governance_payload()
    gateway = payload["model_gateway"]
    assert gateway["provider"] == "openai_compatible"
    assert gateway["model"] == "local-test-model"
    assert gateway["configured"] is True
    assert gateway["api_key_present"] is True
    assert gateway["base_url_configured"] is True
    assert gateway["kill_switch_engaged"] is False
    assert "sk-super-secret-xyz" not in json.dumps(payload)

    kill.write_text("stop", encoding="utf-8")
    assert governance.governance_payload()["model_gateway"]["kill_switch_engaged"] is True

    monkeypatch.setenv("QUANTMENT_LLM_PROVIDER", "none")
    monkeypatch.delenv("QUANTMENT_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("QUANTMENT_LLM_MODEL", raising=False)
    unconfigured = governance.governance_payload()["model_gateway"]
    assert unconfigured["configured"] is False
    assert unconfigured["provider"] == "none"


def test_governance_http_endpoint_is_read_only_and_reports_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy_store = tmp_path / "policies.sqlite"
    monkeypatch.setenv("QUANTMENT_POLICY_STORE", str(policy_store))
    monkeypatch.delenv("QUANTMENT_LLM_PROVIDER", raising=False)
    policies.ensure_registry(policy_store)
    ledger = tmp_path / "gov_ledger.sqlite"
    from tests.test_live_dashboard import _populate_ledger

    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_dashboard_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/governance", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert data["api"] == "v1"
            assert data["ok"] is True
            payload = data["data"]
            assert payload["execution_authority"]["ai_can_execute"] is False
            assert payload["active_policy"]["policy_id"] == "baseline-1"
            names = {item["name"] for item in payload["services"]}
            assert {"intelligence", "prediction", "research"} <= names
            assert payload["model_gateway"]["configured"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
