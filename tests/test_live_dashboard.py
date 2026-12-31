from __future__ import annotations

import hashlib
import json
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from goldbot.contracts import (
    FundamentalView,
    FusionView,
    OverseerDecision,
    StrategyDecision,
    TechnicalView,
)
from goldbot import account_settings
from goldbot.cli import build_parser
from goldbot.ledger import Ledger
from goldbot.live_dashboard import (
    LiveDashboardHandler,
    _agent_command,
    _json_response,
    _payload_flag,
    load_state,
    make_server,
)
from goldbot.live_dashboard_ui import (
    render_live_trading_page,
    render_page,
    render_setup_page,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "config" / "storage.schema.sql"


def _decision(as_of: datetime) -> StrategyDecision:
    return StrategyDecision(
        decision_id=f"gold.v1:{as_of.isoformat()}",
        as_of_utc=as_of,
        decision_type="ENTER_LONG",
        side="LONG",
        confidence=0.8,
        combined_score=0.45,
        fundamental=FundamentalView(
            as_of_utc=as_of,
            score=0.5,
            components={},
            diagnostics={},
            source_versions={"DFII10": "vintage-1"},
        ),
        technical=TechnicalView(
            as_of_utc=as_of,
            score=0.4,
            components={},
            indicators={"atr": 1.25},
            entry_triggers={},
            is_valid=True,
        ),
        fusion=FusionView(
            as_of_utc=as_of,
            combined_score=0.45,
            fundamental_contribution=0.3,
            technical_contribution=0.15,
            entry_candidate=True,
            conflict=False,
        ),
        overseer=OverseerDecision(
            as_of_utc=as_of,
            decision="ENTER_LONG",
            side="LONG",
            confidence=0.8,
            verdict="approved",
        ),
        exit_decision=None,
        position_size=0.01,
        stop_loss=4100.0,
        take_profit=4130.0,
        reasons=["entry approved", "sizing: minimum lot"],
    )


def _market() -> dict:
    return {
        "risk_state": {
            "equity": 1002.55,
            "starting_equity": 1000.0,
            "daily_start_equity": 1000.0,
            "peak_equity": 1002.55,
            "daily_pnl": 2.55,
            "current_drawdown_pct": 0.0,
            "daily_halt": False,
            "max_drawdown_halt": False,
            "kill_switch": False,
        },
        "spread": 0.2,
        "symbol_tick": {"bid": 4114.1, "ask": 4114.3, "time": 1737316800},
    }


def _populate_ledger(path: Path, *, finished: bool, mode: str) -> datetime:
    started = datetime(2026, 1, 19, 15, 15, tzinfo=timezone.utc)
    with Ledger(path, schema_path=SCHEMA) as ledger:
        ledger.start_run(
            run_id="run-live-dashboard",
            scope_id="gold.v1",
            manifest_hash="manifest-abc",
            started_at_utc=started,
            summary={
                "mode": mode,
                "account_profile": "standard_1k",
                "account_profile_description": "standard profile",
                "high_risk_override": False,
                "promotion_eligible": True,
                "initial_equity": 1000.0,
            },
        )
        decision = _decision(started)
        ledger.record_decision(
            decision,
            scope_id="gold.v1",
            market=_market(),
        )
        ledger.record_order(
            order_id="ord-1",
            decision_id=decision.decision_id,
            submitted_at_utc=started,
            symbol="XAUUSD",
            side="LONG",
            order_type="MARKET",
            volume=0.01,
            price=4114.0,
            stop_loss=4100.0,
            take_profit=4130.0,
            state="FILLED" if mode == "demo_live" else "PAPER_FILLED",
            broker_order_ticket=123 if mode == "demo_live" else None,
            idempotency_key="ord-1",
            raw_request={"mode": mode},
            raw_response={"state": "ok"},
        )
        ledger.record_fill(
            fill_id="fill-1",
            order_id="ord-1",
            filled_at_utc=started,
            symbol="XAUUSD",
            side="LONG",
            volume=0.01,
            price=4114.2,
            commission=0.0,
            broker_deal_ticket=456 if mode == "demo_live" else None,
            raw_deal={"mode": mode},
        )
        ledger.record_position(
            position_id="pos-1",
            symbol="XAUUSD",
            side="LONG",
            volume=0.01,
            open_price=4114.2,
            open_time_utc=started,
            stop_loss=4100.0,
            take_profit=4130.0,
            broker_position_ticket=789 if mode == "demo_live" else None,
            state="OPEN" if mode == "demo_live" else "PAPER_OPEN",
            raw_position={"mode": mode},
        )
        ledger.log_event(
            level="INFO",
            component="test_runtime",
            event_type="smoke",
            message="hello from the test ledger",
            correlation_id="run-live-dashboard",
            logged_at_utc=started,
        )
        if finished:
            ledger.finish_run(
                run_id="run-live-dashboard",
                finished_at_utc=started,
                summary={
                    "mode": mode,
                    "account_profile": "standard_1k",
                    "account_profile_description": "standard profile",
                    "high_risk_override": False,
                    "promotion_eligible": True,
                    "initial_equity": 1000.0,
                    "final_equity": 1002.55,
                    "trade_count": 1,
                    "decision_count": 1,
                    "order_count": 1,
                    "fill_count": 1,
                },
            )
    return started


def test_missing_ledger_is_reported_without_creating_it(tmp_path: Path) -> None:
    path = tmp_path / "missing.sqlite"
    state = load_state(path)
    assert state["ok"] is False
    assert state["ledger_exists"] is False
    assert state["read_only"] is True
    assert state["no_mt5_connection"] is True
    assert "not found" in state["message"].lower()
    assert not path.exists()


def test_load_state_reads_live_demo_run(tmp_path: Path) -> None:
    path = tmp_path / "live.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")
    state = load_state(
        path,
        max_rows=5,
        now=started + timedelta(seconds=5),
        stale_after_seconds=60,
    )
    assert state["ok"] is True
    assert state["mode"] == "demo_live"
    assert state["account_profile"] == "standard_1k"
    assert state["promotion_eligible"] is True
    assert state["high_risk_override"] is False
    assert state["equity"] == 1002.55
    assert state["daily_pnl"] == 2.55
    assert state["open_position"]["position_id"] == "pos-1"
    assert state["open_position"]["broker_position_ticket"] == 789
    assert state["counts"]["orders"] == 1
    assert state["counts"]["fills"] == 1
    assert state["counts"]["strategy_decisions"] == 1
    assert state["latest_decision"]["overseer_verdict"] == "approved"
    assert state["fusion"]["fundamental_weight"] == 0.6
    assert state["fusion"]["technical_weight"] == 0.4
    assert state["fusion"]["entry_threshold"] == 0.2
    assert state["stale"] is False
    assert state["last_activity_age_seconds"] == 5
    assert state["errors"] == []


def test_load_state_uses_mt5_account_when_agent_ledger_has_no_risk_state(tmp_path: Path) -> None:
    path = tmp_path / "account_only.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "UPDATE strategy_runs SET summary_json = ?",
            (json.dumps({"mode": "agent", "scope_id": "gold.v1", "equity": 996.58}),),
        )
        connection.execute(
            "UPDATE snapshots SET market_json = ?",
            (
                json.dumps(
                    {
                        "mode": "agent",
                        "account": {
                            "login": 106806652,
                            "trade_mode": 0,
                            "balance": 996.58,
                            "equity": 997.10,
                            "profit": 0.52,
                        },
                        "terminal": {"connected": True},
                    }
                ),
            ),
        )
        connection.commit()
    finally:
        connection.close()
    state = load_state(
        path,
        max_rows=5,
        now=started + timedelta(seconds=5),
        stale_after_seconds=60,
    )
    assert state["account_balance"] == 996.58
    assert state["account_equity"] == 997.10
    assert state["equity"] == 997.10
    assert state["initial_equity"] == 996.58
    assert state["daily_pnl"] == 0.52
    assert state["current_drawdown_pct"] == 0.0


def test_load_state_reads_newest_chart_bars(tmp_path: Path) -> None:
    """Regression: the chart must show the newest bars, not a frozen oldest slice."""
    from goldbot.contracts import Bar

    path = tmp_path / "bars.sqlite"
    started = datetime(2026, 1, 19, 0, 0, tzinfo=timezone.utc)
    with Ledger(path, schema_path=SCHEMA) as ledger:
        bars = [
            Bar(
                time_utc=started + timedelta(minutes=15 * i),
                open=100.0 + i,
                high=101.0 + i,
                low=99.0 + i,
                close=100.5 + i,
                tick_volume=10,
            )
            for i in range(250)  # more than the 200-bar display limit
        ]
        ledger.record_chart_bars(
            scope_id="gold.v1",
            timeframe="M15",
            bars=bars,
            recorded_at_utc=started + timedelta(days=1),
        )

    state = load_state(path, max_rows=5)
    shown = state["chart_bars"]
    assert len(shown) == 200
    # Newest 200 bars are indices 50..249; first shown is index 50.
    assert shown[0]["time"] == bars[50].time_utc.isoformat()
    assert shown[-1]["time"] == bars[249].time_utc.isoformat()
    assert state["counts"]["chart_bars"] == 250


def test_position_trace_records_ledger_steps(tmp_path: Path) -> None:
    path = tmp_path / "trace.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")
    state = load_state(path, max_rows=5, now=started + timedelta(seconds=5))

    traces = state["position_traces"]
    assert len(traces) == 1
    assert traces[0]["position_id"] == "pos-1"
    keys = [step["key"] for step in traces[0]["steps"]]
    assert keys == ["OPEN", "DECISION", "ORDER", "FILL", "CLOSE"]
    assert all(step["missing"] is False for step in traces[0]["steps"])
    assert traces[0]["steps"][2]["detail"].startswith("FILLED")


def test_position_trace_flags_missing_order_rows(tmp_path: Path) -> None:
    path = tmp_path / "orphan.sqlite"
    opened = datetime(2026, 1, 19, 15, 15, tzinfo=timezone.utc)
    with Ledger(path, schema_path=SCHEMA) as ledger:
        ledger.record_position(
            position_id="broker-2151174520",
            symbol="XAUUSD",
            side="LONG",
            volume=0.01,
            open_price=3867.03,
            open_time_utc=opened,
            close_price=3865.49,
            close_time_utc=opened + timedelta(hours=2),
            close_reason="operator request",
            realized_pnl=-1.54,
            broker_position_ticket=2151174520,
            state="DEMO_CLOSED",
            raw_position={"comment": "goldbot DEMO OVERRIDE"},
        )

    state = load_state(path, max_rows=5)
    trace = state["position_traces"][0]
    order_step = next(step for step in trace["steps"] if step["key"] == "ORDER")
    assert order_step["missing"] is True
    assert "guarded order path" in order_step["detail"]
    assert state["position_aggregate"]["closed_count"] == 1
    assert state["position_aggregate"]["realized_pnl"] == pytest.approx(-1.54)


def test_load_state_reports_upstream_heartbeat(tmp_path: Path) -> None:
    path = tmp_path / "upstream.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")
    running_agent = {
        "running": True,
        "started_at_utc": started.isoformat(),
        "log_lines": 0,
    }

    state = load_state(
        path,
        max_rows=5,
        now=started + timedelta(seconds=5),
        agent_status=running_agent,
    )
    upstream = state["upstream"]
    assert upstream["state"] == "live"
    assert upstream["age_seconds"] == 5
    assert upstream["last_write_utc"] is not None
    assert upstream["seq"]
    assert upstream["bid"] == pytest.approx(4114.1)
    assert upstream["ask"] == pytest.approx(4114.3)

    state_stale = load_state(
        path,
        max_rows=5,
        now=started + timedelta(seconds=3601),
        agent_status=running_agent,
    )
    assert state_stale["upstream"]["state"] == "stale"

    state_idle = load_state(
        path,
        max_rows=5,
        now=started + timedelta(seconds=5),
    )
    assert state_idle["upstream"]["state"] == "idle"


def test_load_state_uses_chart_bar_write_heartbeat_for_staleness(tmp_path: Path) -> None:
    """Regression: bar-close timestamps must not flip `stale` while the agent is writing.

    The agent evaluates the same closed M15 bar every few seconds, recording
    `as_of_utc`/`captured_at_utc` at bar close. `chart_bars.recorded_at_utc` is the
    wall-clock write heartbeat; staleness must follow it.
    """
    from goldbot.contracts import Bar

    path = tmp_path / "heartbeat.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")

    # No chart bars yet: the newest activity is the bar-close record -> stale.
    before = load_state(
        path,
        max_rows=5,
        now=started + timedelta(minutes=7),
        stale_after_seconds=60,
    )
    assert before["stale"] is True

    with Ledger(path, schema_path=SCHEMA) as ledger:
        ledger.record_chart_bars(
            scope_id="gold.v1",
            timeframe="M15",
            bars=[
                Bar(
                    time_utc=started,
                    open=100.0,
                    high=101.0,
                    low=99.0,
                    close=100.5,
                    tick_volume=10,
                )
            ],
            recorded_at_utc=started + timedelta(minutes=7),
        )

    after = load_state(
        path,
        max_rows=5,
        now=started + timedelta(minutes=7, seconds=5),
        stale_after_seconds=60,
    )
    assert after["stale"] is False
    assert after["last_activity_age_seconds"] == 5
    assert after["last_activity_utc"] == (started + timedelta(minutes=7)).isoformat()


def test_load_state_marks_completed_paper_run_not_stale(tmp_path: Path) -> None:
    path = tmp_path / "paper.sqlite"
    started = _populate_ledger(path, finished=True, mode="paper_replay")
    state = load_state(
        path,
        now=started + timedelta(days=1),
        stale_after_seconds=60,
    )
    assert state["ok"] is True
    assert state["mode"] == "paper_replay"
    assert state["is_finished"] is True
    assert state["stale"] is False
    assert state["final_equity"] == 1002.55
    page = render_live_trading_page(state, refresh_seconds=2)
    assert "Paper Replay" in page
    assert "GOLD BOT" in page
    assert "GOLD BOT" in render_page(state, refresh_seconds=2)


def test_read_only_state_does_not_change_ledger_bytes(tmp_path: Path) -> None:
    path = tmp_path / "readonly.sqlite"
    _populate_ledger(path, finished=True, mode="paper_replay")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    state = load_state(path)
    after = hashlib.sha256(path.read_bytes()).hexdigest()
    assert state["ok"] is True
    assert before == after


def test_read_only_connection_works_while_writer_is_open(tmp_path: Path) -> None:
    path = tmp_path / "writer-open.sqlite"
    started = datetime(2026, 1, 19, 15, 15, tzinfo=timezone.utc)
    with Ledger(path, schema_path=SCHEMA) as ledger:
        ledger.start_run(
            run_id="run-open",
            scope_id="gold.v1",
            manifest_hash="manifest-abc",
            started_at_utc=started,
            summary={"mode": "demo_live", "initial_equity": 1000.0},
        )
        ledger.log_event(
            level="INFO",
            component="test",
            event_type="open-writer",
            message="writer still open",
            logged_at_utc=started,
        )
        state = load_state(path, now=started + timedelta(seconds=1))
        assert state["ok"] is True
        assert state["mode"] == "demo_live"
        assert state["counts"]["logs"] == 1


def test_render_page_is_agentic_and_has_agent_markup(tmp_path: Path) -> None:
    path = tmp_path / "render.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")
    state = load_state(path, now=started + timedelta(seconds=1))
    page = render_page(state, refresh_seconds=2)
    live = render_live_trading_page(state, refresh_seconds=2)
    setup = render_setup_page(state, refresh_seconds=2)
    assert "GOLD BOT" in page
    assert "Agent Terminal" in live
    assert "XAUUSD" in live
    assert 'id="startAgentBtn"' in page
    assert 'id="stopAgentBtn"' in page
    assert 'id="priceChart"' in live
    assert 'id="terminal"' in live
    assert 'id="acceptBtn"' in live
    assert "<script" in page.lower()
    assert 'Accept &amp; Execute' in live
    # feedback moved to its own page
    assert 'id="feedbackSection"' not in page
    assert 'href="/feedback"' in page
    # auto-execution is on by default and can be turned off before starting
    assert 'id="autoExecuteToggle"' in page
    assert 'id="autoExecuteToggle" checked' in page
    assert 'AUTO EXECUTE' in page
    assert '{auto_execute: autoExecute}' in page
    # account/login details are editable and persisted on the Setup page
    assert 'id="accountPanel"' not in page
    assert 'id="accountPanel"' in setup
    assert 'id="expectedLoginInput"' in setup
    assert 'id="brokerOffsetInput"' in setup
    assert 'id="accountSaveBtn"' in setup
    assert 'Account &amp; Login' in setup


def test_agent_command_auto_execute_defaults_on_and_can_be_disabled() -> None:
    common = dict(
        profile_rel="config/profiles/micro_50.yaml",
        macro_dir="data/raw/macro",
        ledger_path="reports/demo.execution.ledger.sqlite",
        manifest_rel="config/scope.gold.v1.yaml",
        broker_utc_offset_minutes=120,
        expected_login=106806652,
        interval_seconds=15.0,
        bars=1600,
        context_bars=500,
        stop_file=None,
    )
    assert "--auto-execute" in _agent_command(**common)
    assert "--auto-execute" not in _agent_command(**common, auto_execute=False)


def test_payload_flag_defaults_on_and_parses_false_strings() -> None:
    assert _payload_flag({}, "auto_execute") is True
    assert _payload_flag({"auto_execute": True}, "auto_execute") is True
    assert _payload_flag({"auto_execute": False}, "auto_execute") is False
    assert _payload_flag({"auto_execute": "false"}, "auto_execute") is False
    assert _payload_flag({"auto_execute": "off"}, "auto_execute") is False
    assert _payload_flag({"auto_execute": "true"}, "auto_execute") is True
    assert _payload_flag({"auto_execute": None}, "auto_execute") is True


def test_copy_logs_reports_success_and_empty_terminal() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "flashCopyButton('Nothing to copy', false)" in page
    assert "flashCopyButton('\\u2713 Copied', true)" in page
    assert "flashCopyButton('Copy failed', false)" in page
    assert "toast('Copied ' + lines" in page


def test_latest_decisions_are_bounded_and_scrollable() -> None:
    page = render_page({}, refresh_seconds=0)
    assert "#latestDecisions{display:flex" in page
    assert "max-height:132px" in page
    assert "overflow-y:auto" in page
    assert "overscroll-behavior:contain" in page


def test_candlestick_refresh_button_reports_freshness() -> None:
    page = render_live_trading_page({}, refresh_seconds=0)
    assert 'id="refreshChartBtn"' in page
    assert 'id="chartRefreshNote"' in page
    assert "byId('refreshChartBtn').addEventListener('click'" in page
    assert "getJson('/api/state'" in page
    assert 'function describeChartFreshness' in page
    assert "' - current'" in page
    assert "' - stale, waiting on the agent'" in page
    assert 'start the agent' in page


def test_position_aggregate_sits_below_positions() -> None:
    page = render_live_trading_page({}, refresh_seconds=0)
    assert page.index('id="recentPositions"') < page.index('id="positionAggregate"')


def test_feedback_page_renders_form_and_list() -> None:
    from goldbot.live_dashboard_ui import render_feedback_page

    page = render_feedback_page()
    assert "GOLD BOT" in page
    assert 'id="feedbackSection"' in page
    assert 'id="feedbackForm"' in page
    assert 'id="feedbackList"' in page
    assert "Copy as Markdown" in page
    assert 'href="/"' in page
    assert "<script" in page.lower()


def test_http_server_serves_page_and_state(tmp_path: Path) -> None:
    path = tmp_path / "server.sqlite"
    started = _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/", timeout=5) as response:
            page = response.read().decode("utf-8")
            assert response.status == 200
            assert "text/html" in response.headers["Content-Type"]
            assert "GOLD BOT" in page
        with urllib.request.urlopen(base + "/feedback", timeout=5) as response:
            feedback_page = response.read().decode("utf-8")
            assert response.status == 200
            assert "Feedback &amp; Issues" in feedback_page
            assert 'id="feedbackForm"' in feedback_page
        with urllib.request.urlopen(base + "/api/state", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert payload["v"] == 1
            assert payload["state"]["mode"] == "demo_live"
            assert payload["state"]["open_position"]["position_id"] == "pos-1"
        with urllib.request.urlopen(base + "/health", timeout=5) as response:
            health = json.loads(response.read().decode("utf-8"))
            assert health == {
                "v": 1,
                "ok": True,
                "read_only": True,
                "no_mt5_connection": True,
                "feedback_store": "local sqlite (separate from ledger)",
            }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_dashboard_server_rejects_non_loopback_host(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="loopback only"):
        make_server(ledger_path=tmp_path / "ledger.sqlite", host="0.0.0.0")


def test_cli_parser_wires_dashboard_live() -> None:
    args = build_parser().parse_args(
        [
            "dashboard-live",
            "--ledger",
            "reports/example.sqlite",
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--refresh-seconds",
            "1.5",
            "--max-rows",
            "10",
        ]
    )
    assert args.func.__name__ == "_cmd_dashboard_live"
    assert args.ledger == "reports/example.sqlite"
    assert args.port == 0
    assert args.refresh_seconds == 1.5
    assert args.max_rows == 10
    assert args.expected_login is None
    assert args.broker_utc_offset_minutes is None


def test_account_settings_round_trip_and_validation(tmp_path: Path) -> None:
    settings_path = tmp_path / "account.json"
    defaults = account_settings.load_account_settings(settings_path)
    assert defaults["source"] == "default"
    assert defaults["expected_login"] == account_settings.DEFAULT_EXPECTED_LOGIN
    assert (
        defaults["broker_utc_offset_minutes"]
        == account_settings.DEFAULT_BROKER_UTC_OFFSET_MINUTES
    )

    saved = account_settings.save_account_settings(
        {"expected_login": "12345678", "broker_utc_offset_minutes": "180"},
        path=settings_path,
    )
    assert saved["source"] == "saved"
    loaded = account_settings.load_account_settings(settings_path)
    assert loaded["source"] == "saved"
    assert loaded["expected_login"] == 12345678
    assert loaded["broker_utc_offset_minutes"] == 180
    assert "password" not in settings_path.read_text(encoding="utf-8").lower()

    with pytest.raises(account_settings.AccountSettingsError):
        account_settings.save_account_settings(
            {"expected_login": "not-a-number", "broker_utc_offset_minutes": "120"},
            path=settings_path,
        )
    with pytest.raises(account_settings.AccountSettingsError):
        account_settings.save_account_settings(
            {"expected_login": "12345678", "broker_utc_offset_minutes": "9999"},
            path=settings_path,
        )


def test_account_settings_resolution_prefers_explicit_cli_flags(tmp_path: Path) -> None:
    settings_path = tmp_path / "account.json"
    account_settings.save_account_settings(
        {"expected_login": "12345678", "broker_utc_offset_minutes": "180"},
        path=settings_path,
    )
    resolved = account_settings.resolve_account_settings(
        expected_login=87654321,
        path=settings_path,
    )
    assert resolved["expected_login"] == 87654321
    assert resolved["broker_utc_offset_minutes"] == 180
    assert resolved["source"] == "cli"


def test_account_settings_endpoint_persists_and_updates_state(tmp_path: Path) -> None:
    path = tmp_path / "account.sqlite"
    settings_path = tmp_path / "account.json"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(
        ledger_path=path,
        host="127.0.0.1",
        port=0,
        max_rows=5,
        expected_login=11111111,
        broker_utc_offset_minutes=60,
        settings_path=settings_path,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        response = _post(
            base + "/api/account/settings",
            {"expected_login": "22222222", "broker_utc_offset_minutes": "-300"},
        )
        payload = json.loads(response.read().decode("utf-8"))
        assert payload["ok"] is True
        assert payload["account_settings"]["expected_login"] == 22222222
        assert payload["account_settings"]["broker_utc_offset_minutes"] == -300
        assert server.expected_login == 22222222
        assert server.broker_utc_offset_minutes == -300
        assert settings_path.exists()
        with urllib.request.urlopen(base + "/api/state", timeout=5) as state_response:
            state = json.loads(state_response.read().decode("utf-8"))["state"]
            assert state["expected_login"] == 22222222
            assert state["broker_utc_offset_minutes"] == -300
            assert state["account_settings"]["source"] == "saved"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_account_settings_endpoint_rejects_while_agent_is_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "account-running.sqlite"
    settings_path = tmp_path / "account-running.json"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(
        ledger_path=path,
        host="127.0.0.1",
        port=0,
        max_rows=5,
        settings_path=settings_path,
    )
    monkeypatch.setattr(
        "goldbot.live_dashboard._agent_status",
        lambda: {"running": True},
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _post(
                base + "/api/account/settings",
                {"expected_login": "22222222", "broker_utc_offset_minutes": "120"},
            )
        assert exc_info.value.code == 409
        assert not settings_path.exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _post(url: str, payload, *, content_type: str = "application/json"):
    data = json.dumps(payload).encode("utf-8") if not isinstance(payload, (bytes, str)) else payload
    if isinstance(data, str):
        data = data.encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": content_type}, method="POST")
    return urllib.request.urlopen(req, timeout=15)


def test_no_mt5_import_in_live_dashboard() -> None:
    source = Path("goldbot/live_dashboard.py").read_text(encoding="utf-8")
    assert "MetaTrader5" not in source


def test_execute_requires_send_demo_order_phrase(tmp_path: Path) -> None:
    path = tmp_path / "exec.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _post(base + "/api/agent/execute", {"confirm": "send demo order"})
        assert exc_info.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_decline_logs_reason(tmp_path: Path) -> None:
    path = tmp_path / "decline.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        response = _post(base + "/api/agent/decline", {"reason": "fundamental gate still failing"})
        payload = json.loads(response.read().decode("utf-8"))
        assert payload["ok"] is True
        state = load_state(path)
        assert any(log["message"] == "fundamental gate still failing" for log in state["logs"])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_post_requires_json_content_type(tmp_path: Path) -> None:
    path = tmp_path / "decline2.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _post(base + "/api/agent/decline", b"reason=test", content_type="application/x-www-form-urlencoded")
        assert exc_info.value.code == 415
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_shutdown_endpoint_stops_server(tmp_path: Path) -> None:
    path = tmp_path / "shutdown.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        payload = json.dumps({"confirm": "SHUT DASHBOARD"}).encode("utf-8")
        req = urllib.request.Request(
            base + "/api/server/shutdown",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as response:
            body = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert body["v"] == 1
            assert body["ok"] is True
            assert body["shutdown"] is True
        thread.join(timeout=5)
        assert not thread.is_alive()
    finally:
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001 - server may already be stopped
            pass
        server.server_close()


def test_restart_argv_reuses_same_host_port_ledger_and_profile(tmp_path: Path) -> None:
    from goldbot import live_dashboard as ld

    path = tmp_path / "restart-argv.sqlite"
    server = make_server(
        ledger_path=path,
        host="127.0.0.1",
        port=0,
        max_rows=5,
        profile="config/profiles/micro_100.yaml",
        refresh_seconds=3.0,
    )
    try:
        argv = ld._restart_argv(server)
        assert argv[1:4] == ["-m", "goldbot.cli", "dashboard-live"]
        assert argv[argv.index("--ledger") + 1] == str(path.resolve())
        assert argv[argv.index("--host") + 1] == "127.0.0.1"
        assert argv[argv.index("--port") + 1] == str(server.server_address[1])
        assert argv[argv.index("--profile") + 1].endswith("config\\profiles\\micro_100.yaml") or argv[argv.index("--profile") + 1].endswith("config/profiles/micro_100.yaml")
        assert argv[argv.index("--refresh-seconds") + 1] == "3.0"
        assert argv[argv.index("--max-rows") + 1] == "5"
        assert "--open" not in argv
    finally:
        server.server_close()


def test_restart_endpoint_requires_confirm_and_spawns_replacement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from goldbot import live_dashboard as ld

    path = tmp_path / "restart.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    spawned: list[object] = []
    monkeypatch.setattr(ld, "_spawn_restart_process", lambda srv: spawned.append(srv) or object())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        bad = json.dumps({"confirm": "restart"}).encode("utf-8")
        req = urllib.request.Request(base + "/api/server/restart", data=bad, headers={"Content-Type": "application/json"}, method="POST")
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req, timeout=3)
        assert exc_info.value.code == 400

        good = json.dumps({"confirm": "RESTART SERVER"}).encode("utf-8")
        req = urllib.request.Request(base + "/api/server/restart", data=good, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=3) as response:
            body = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert body["v"] == 1
            assert body["ok"] is True
            assert body["restarting"] is True
        thread.join(timeout=5)
        assert not thread.is_alive()
        deadline = time.time() + 3.0
        while not spawned and time.time() < deadline:
            time.sleep(0.05)
        assert spawned == [server]
    finally:
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001 - server may already be stopped
            pass
        server.server_close()


def test_profile_selection_endpoint_returns_specs_and_updates_state(tmp_path: Path) -> None:
    path = tmp_path / "profile.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(
        ledger_path=path,
        host="127.0.0.1",
        port=0,
        max_rows=5,
        profile="config/profiles/micro_50.yaml",
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/state", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            spec = payload["state"]["profile_spec"]
            assert spec["key"] == "micro_50"
            assert spec["high_risk_override"] is True
            assert spec["promotion_eligible"] is False
            assert any(row["label"] == "Bot leverage cap" for row in spec["spec_rows"])
            assert payload["state"]["selected_profile"] == "micro_50"

        req = urllib.request.Request(
            base + "/api/agent/profile",
            data=json.dumps({"profile": "standard_1k"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert payload["ok"] is True
            assert payload["profile"]["key"] == "standard_1k"
            assert payload["profile"]["promotion_eligible"] is True
            assert payload["profile"]["high_risk_override"] is False

        with urllib.request.urlopen(base + "/api/state", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert payload["state"]["selected_profile"] == "standard_1k"
            assert payload["state"]["profile_spec"]["key"] == "standard_1k"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_profile_selection_endpoint_rejects_unknown_profile(tmp_path: Path) -> None:
    path = tmp_path / "profile2.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        req = urllib.request.Request(
            base + "/api/agent/profile",
            data=json.dumps({"profile": "does_not_exist"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req, timeout=5)
        assert exc_info.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class _AbortingWriter:
    def write(self, _data) -> None:
        raise ConnectionAbortedError(10053, "client aborted the response")

    def flush(self) -> None:
        raise ConnectionAbortedError(10053, "client aborted the response")


class _DummyHandler:
    def __init__(self) -> None:
        self.wfile = _AbortingWriter()
        self.status = None

    def send_response(self, status) -> None:
        self.status = status

    def send_header(self, _key, _value) -> None:
        return None

    def end_headers(self) -> None:
        return None


def test_html_and_json_responses_swallow_client_disconnects() -> None:
    handler = _DummyHandler()
    LiveDashboardHandler._send_html(handler, b"body")
    _json_response(handler, HTTPStatus.OK, {"ok": True})
    assert handler.status == HTTPStatus.OK


def test_handle_error_suppresses_disconnects_but_surfaces_real_faults(tmp_path: Path, monkeypatch) -> None:
    server = make_server(ledger_path=tmp_path / "errors.sqlite", host="127.0.0.1", port=0)
    surfaced = []

    def fake_handle_error(self, request, client_address) -> None:
        surfaced.append((request, client_address))

    monkeypatch.setattr(ThreadingHTTPServer, "handle_error", fake_handle_error)
    try:
        try:
            raise ConnectionAbortedError(10053, "client aborted")
        except ConnectionAbortedError:
            server.handle_error(None, ("127.0.0.1", 1234))
        assert surfaced == []

        try:
            raise RuntimeError("real server fault")
        except RuntimeError:
            server.handle_error(None, ("127.0.0.1", 1234))
        assert len(surfaced) == 1
    finally:
        server.server_close()


def test_server_keeps_serving_after_aborted_client(tmp_path: Path) -> None:
    path = tmp_path / "abort.sqlite"
    _populate_ledger(path, finished=False, mode="demo_live")
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        sock.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        sock.close()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            assert response.status == 200
            assert json.loads(response.read().decode("utf-8"))["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_state_read_failure_degrades_instead_of_raising(tmp_path: Path, monkeypatch) -> None:
    server = make_server(ledger_path=tmp_path / "broken.sqlite", host="127.0.0.1", port=0)
    handler = LiveDashboardHandler.__new__(LiveDashboardHandler)
    handler.server = server

    def broken_load_state(*_args, **_kwargs):
        raise RuntimeError("ledger read exploded")

    monkeypatch.setattr("goldbot.live_dashboard.load_state", broken_load_state)
    state = handler._state()
    assert state["ok"] is False
    assert "state read failed" in state["message"]
    assert "ledger read exploded" in state["errors"][0]
    assert state["agent"]["running"] is False
    server.server_close()


def test_dashboard_communicates_a_lost_server_connection() -> None:
    page = render_page({}, refresh_seconds=0)
    assert 'id="connBanner"' in page
    assert "Dashboard server unreachable" in page
    assert "checkConnectionHealth" in page
    assert "source.onerror" in page
    assert "Dashboard connection lost" in page

