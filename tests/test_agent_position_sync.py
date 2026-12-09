from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from goldbot.agent import _sync_open_positions, _ticket_from_position_id
from goldbot.ledger import Ledger


def _dt() -> datetime:
    return datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)


class _FakeFeed:
    def __init__(self, positions, bid: float = 2000.0) -> None:
        self._positions = positions
        self._bid = bid

    def open_positions(self, symbol: str | None = None):
        return list(self._positions)

    def symbol_tick(self):
        return {"bid": self._bid, "ask": self._bid + 0.3}


def _ledger(tmp_path: Path) -> Ledger:
    return Ledger(tmp_path / "ledger.sqlite")


def _open_rows(ledger: Ledger):
    return ledger.connection.execute(
        "SELECT position_id, state FROM positions WHERE state = 'DEMO_OPEN'"
    ).fetchall()


def test_ticket_from_position_id_handles_both_conventions() -> None:
    assert _ticket_from_position_id("broker-2204589763") == "2204589763"
    assert _ticket_from_position_id("broker-position-2204589763") == "2204589763"
    assert _ticket_from_position_id(None) == ""


def test_sync_does_not_duplicate_a_legacy_position_id(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    try:
        ledger.record_position(
            position_id="broker-position-111",
            symbol="XAUUSD",
            side="LONG",
            volume=0.01,
            open_price=2000.0,
            open_time_utc=_dt(),
            broker_position_ticket=111,
            state="DEMO_OPEN",
        )
        feed = _FakeFeed(
            [
                {
                    "ticket": 111,
                    "type": 0,
                    "price_open": 2000.0,
                    "volume": 0.01,
                    "sl": 1990,
                    "tp": 2010,
                    "time": 0,
                }
            ]
        )
        _sync_open_positions(feed, ledger, "gold.v1", 15, 120)

        rows = ledger.connection.execute("SELECT position_id, state FROM positions").fetchall()
        assert len(rows) == 1  # no second broker-111 row
        assert rows[0]["position_id"] == "broker-position-111"
        assert rows[0]["state"] == "DEMO_OPEN"
    finally:
        ledger.close()


def test_sync_closes_a_legacy_row_missing_from_the_broker(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    try:
        ledger.record_position(
            position_id="broker-position-222",
            symbol="XAUUSD",
            side="LONG",
            volume=0.01,
            open_price=2000.0,
            open_time_utc=_dt(),
            broker_position_ticket=222,
            state="DEMO_OPEN",
        )
        _sync_open_positions(_FakeFeed([], bid=2005.0), ledger, "gold.v1", 15, 120)

        row = ledger.connection.execute(
            "SELECT state, close_reason FROM positions WHERE position_id = 'broker-position-222'"
        ).fetchone()
        assert row["state"] == "DEMO_CLOSED"
        assert row["close_reason"] == "closed_by_broker"
    finally:
        ledger.close()
