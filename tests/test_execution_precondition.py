"""Phase 11 tests: server-side execute precondition and request-size hardening."""

from __future__ import annotations

import http.client
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from goldbot import live_dashboard
from goldbot.live_dashboard import _execute_precondition, make_server
from tests.test_live_dashboard import _populate_ledger, _post


def _ready_state() -> dict:
    return {
        "ok": True,
        "stale": False,
        "latest_decision": {"decision_type": "ENTER_LONG"},
        "fusion": {"entry_candidate": True},
        "kill_switch": False,
        "daily_halt": False,
        "max_drawdown_halt": False,
    }


def test_ready_state_passes_precondition() -> None:
    assert _execute_precondition(_ready_state()) == []


def test_stale_or_non_actionable_state_is_rejected() -> None:
    state = _ready_state()
    state["latest_decision"] = {"decision_type": "NO_TRADE"}
    state["fusion"] = {"entry_candidate": False}
    state["stale"] = True
    problems = _execute_precondition(state)
    assert any("not ENTER_LONG" in item for item in problems)
    assert any("entry_candidate" in item for item in problems)
    assert any("stale" in item for item in problems)


def test_risk_halts_block_execute() -> None:
    state = _ready_state()
    state["kill_switch"] = True
    state["daily_halt"] = True
    state["max_drawdown_halt"] = True
    problems = _execute_precondition(state)
    assert "kill switch is engaged" in problems
    assert "daily loss halt is engaged" in problems
    assert "max drawdown halt is engaged" in problems


def test_missing_state_fails_closed_and_override_is_explicit() -> None:
    assert _execute_precondition({})  # missing decision/candidate fails
    assert _execute_precondition({"ok": False})  # unreadable ledger fails
    state = _ready_state()
    state["latest_decision"] = {"decision_type": "NO_TRADE"}
    assert _execute_precondition(state, override=True) == []


def test_http_execute_rejects_stale_ledger_without_spawning(tmp_path: Path) -> None:
    path = tmp_path / "exec-pre.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _post(base + "/api/agent/execute", {"confirm": "SEND DEMO ORDER"})
        assert exc_info.value.code == 409
        payload = json.loads(exc_info.value.read().decode("utf-8"))
        assert payload["ok"] is False
        assert payload["code"] == "precondition_failed"
        assert payload["problems"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_oversized_request_is_rejected_before_body_read(tmp_path: Path) -> None:
    path = tmp_path / "exec-big.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.putrequest("POST", "/api/agent/execute")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(live_dashboard.MAX_REQUEST_BODY_BYTES + 1))
        connection.endheaders()
        response = connection.getresponse()
        assert response.status == 413
        body = json.loads(response.read().decode("utf-8"))
        assert body["ok"] is False
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_invalid_content_length_is_400(tmp_path: Path) -> None:
    path = tmp_path / "exec-badlen.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        connection.putrequest("POST", "/api/agent/execute")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", "not-a-number")
        connection.endheaders()
        response = connection.getresponse()
        assert response.status == 400
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
