"""Regression tests for the agent's auto-execute path.

The 2026-12-08 incident: the agent held the ledger's single-writer lock for its
whole run, then auto-execute called ``run_demo_order`` without reusing that
ledger, so every attempt raised ``LedgerLockError``. ``run_demo_order`` also
opened its own ``MT5DataFeed`` and called ``mt5.shutdown()`` on the way out,
blinding the agent's live feed for ~10 hours while the dashboard kept showing
the last ENTER_LONG decision.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from goldbot.agent import run_agent_loop
from goldbot.data import make_synthetic_bars
from goldbot.ledger import Ledger
from goldbot.profiles import load_manifest_with_profile

from test_demo import FakeFeed, _fake_decision  # noqa: E402


class AgentFeed(FakeFeed):
    def __init__(self, *, now: datetime, bars: list, h4: list) -> None:
        super().__init__(now=now, bars=bars, h4=h4)
        self.connect_calls = 0
        self._open_rows: list = []
        # FakeFeed stores open positions in the `open_positions` attribute, but
        # the agent calls `open_positions()` as a method. Point it at the rows.
        self.open_positions = lambda symbol=None: list(self._open_rows)

    def connect(self):
        self.connect_calls += 1
        return self.account_info()

    def positions(self):
        return list(self._open_rows)


def _manifest():
    return load_manifest_with_profile(
        "config/scope.gold.v1.yaml",
        "config/profiles/standard_1k.yaml",
    )


def _feed(now: datetime) -> AgentFeed:
    start = now - timedelta(minutes=15 * 600)
    m15 = make_synthetic_bars(start_utc=start, count=600)
    h4 = make_synthetic_bars(start_utc=start, count=500, minutes=240, timeframe="H4")
    return AgentFeed(now=now, bars=m15, h4=h4)


def _run(monkeypatch, tmp_path, *, auto_execute: bool):
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    feed = _feed(now)
    decision = _fake_decision(now)

    class FakeStrategy:
        def __init__(self, _manifest):
            pass

        def decide(self, **_kwargs):
            return decision

    monkeypatch.setattr("goldbot.agent.StrategyEngine", FakeStrategy)
    monkeypatch.setattr("goldbot.agent.load_macro_directory", lambda _path: object())
    monkeypatch.setattr("goldbot.agent.blackout_at", lambda _as_of: (False, None, None))

    ledger_path = tmp_path / "agent.sqlite"
    code = run_agent_loop(
        manifest=_manifest(),
        macro_dir="unused",
        ledger_path=ledger_path,
        expected_login=123,
        interval_seconds=0.0,
        max_iterations=1,
        feed=feed,
        auto_execute=auto_execute,
        auto_refresh=False,
    )
    return code, feed, ledger_path


def test_auto_execute_reuses_the_agent_feed_and_open_ledger(monkeypatch, tmp_path) -> None:
    captured: dict = {}

    def fake_run_demo_order(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            sent=True,
            send_result={"status": "FILLED", "retcode": 10009},
            preflight=SimpleNamespace(status="PASS", items=[]),
        )

    monkeypatch.setattr("goldbot.agent.run_demo_order", fake_run_demo_order)

    code, feed, ledger_path = _run(monkeypatch, tmp_path, auto_execute=True)

    assert code == 0
    assert captured["feed"] is feed, "must reuse the live MT5 feed"
    assert isinstance(captured["ledger"], Ledger)
    assert captured["ledger"].path.resolve() == ledger_path.resolve()
    assert feed.closed is False, "auto-execute must not shut down the agent feed"

    with Ledger(ledger_path) as ledger:
        events = [
            row["event_type"]
            for row in ledger.connection.execute(
                "SELECT event_type FROM logs ORDER BY id"
            )
        ]
    assert "auto_execute_order_sent" in events


def test_auto_execute_error_is_recorded_in_the_ledger(monkeypatch, tmp_path) -> None:
    def boom(**_kwargs):
        raise RuntimeError("simulated ledger lock failure")

    monkeypatch.setattr("goldbot.agent.run_demo_order", boom)

    code, feed, ledger_path = _run(monkeypatch, tmp_path, auto_execute=True)

    assert code == 0, "an auto-execute fault must not kill the loop"
    assert feed.closed is False

    with Ledger(ledger_path) as ledger:
        row = ledger.connection.execute(
            "SELECT level, message FROM logs WHERE event_type = 'auto_execute_error'"
        ).fetchone()
    assert row is not None
    assert row["level"] == "ERROR"
    assert "simulated ledger lock failure" in row["message"]


def test_auto_execute_off_never_calls_run_demo_order(monkeypatch, tmp_path) -> None:
    called = False

    def fake_run_demo_order(**_kwargs):
        nonlocal called
        called = True
        raise AssertionError("auto-execute should be off")

    monkeypatch.setattr("goldbot.agent.run_demo_order", fake_run_demo_order)

    code, _feed, _ledger_path = _run(monkeypatch, tmp_path, auto_execute=False)

    assert code == 0
    assert called is False
