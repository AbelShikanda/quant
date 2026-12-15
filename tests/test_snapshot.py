"""Phase 2 tests: read-only feature snapshot provider + /api/v1/market/snapshot."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goldbot import snapshot
from goldbot.live_dashboard import make_server


def _populate(path: Path) -> datetime:
    from tests.test_live_dashboard import _populate_ledger

    return _populate_ledger(path, finished=False, mode="demo_live")


def test_capture_is_one_row_per_bar_and_never_touches_ledger(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.sqlite"
    started = _populate(ledger)
    store = tmp_path / "snapshots.sqlite"
    before = hashlib.sha256(ledger.read_bytes()).hexdigest()

    first = snapshot.capture_snapshot(
        ledger,
        store,
        now=started + timedelta(seconds=5),
    )
    assert first is not None
    assert first["feature_schema"] == snapshot.FEATURE_SCHEMA
    assert first["scope_id"] == "gold.v1"
    assert first["manifest_hash"] == "manifest-abc"
    assert first["snapshot_id"] == "gold.v1:2026-01-19T15:15:00+00:00"

    second = snapshot.capture_snapshot(
        ledger,
        store,
        now=started + timedelta(seconds=20),
    )
    assert second is not None
    assert second["snapshot_id"] == first["snapshot_id"]

    connection = sqlite3.connect(store)
    try:
        count = connection.execute("SELECT COUNT(*) FROM feature_snapshots").fetchone()[0]
        row = connection.execute(
            "SELECT created_at_utc, feature_schema FROM feature_snapshots"
        ).fetchone()
    finally:
        connection.close()
    assert count == 1  # repeated capture of the same bar does not duplicate rows
    assert row[0] == (started + timedelta(seconds=20)).isoformat()
    assert row[1] == snapshot.FEATURE_SCHEMA

    after = hashlib.sha256(ledger.read_bytes()).hexdigest()
    assert after == before, "snapshot capture must never modify the trading ledger"


def test_features_are_copied_honestly_and_h1_d1_are_unavailable(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.sqlite"
    started = _populate(ledger)
    store = tmp_path / "snapshots.sqlite"
    record = snapshot.capture_snapshot(ledger, store, now=started + timedelta(seconds=5))
    assert record is not None

    features = record["features"]
    assert features["timeframes"]["M15"]["status"] == "AVAILABLE"
    assert features["timeframes"]["M15"]["role"] == "execution"
    assert features["timeframes"]["H4"]["status"] == "AVAILABLE"
    assert features["timeframes"]["H1"] == {
        "role": "context",
        "status": "UNAVAILABLE",
        "reason": "not collected by the data layer (M15 and H4 only)",
    }
    assert features["timeframes"]["D1"]["status"] == "UNAVAILABLE"
    assert features["decision"]["decision_type"] == "ENTER_LONG"
    assert features["decision"]["decision_id"] == "gold.v1:2026-01-19T15:15:00+00:00"
    assert features["fusion"]["combined_score"] == pytest.approx(0.45)
    assert features["market"]["spread"] == pytest.approx(0.2)
    assert features["market"]["symbol_tick"]["bid"] == pytest.approx(4114.1)
    # Account/risk/equity state must not be copied into the intelligence store.
    blob = json.dumps(features)
    assert "equity" not in blob
    assert "risk_state" not in blob

    latest = snapshot.read_latest_snapshot(
        store,
        now=started + timedelta(seconds=10),
    )
    assert latest["status"] == "ok"
    assert latest["freshness"] == "FRESH"
    assert latest["age_seconds"] == 5
    assert latest["snapshot"]["features"]["feature_schema"] == snapshot.FEATURE_SCHEMA
    assert latest["snapshot"]["bar_time_utc"] == "2026-01-19T15:15:00+00:00"
    assert latest["snapshot"]["manifest_hash"] == "manifest-abc"

    stale = snapshot.read_latest_snapshot(
        store,
        now=started + timedelta(seconds=5 + 600),
    )
    assert stale["freshness"] == "STALE"


def test_missing_store_and_empty_store_are_honest(tmp_path: Path) -> None:
    missing = snapshot.read_latest_snapshot(tmp_path / "nope.sqlite")
    assert missing["status"] == "unavailable"
    assert missing["freshness"] == "MISSING"
    assert missing["reason"]
    assert missing["snapshot"] is None

    empty_store = tmp_path / "empty.sqlite"
    empty_ledger = tmp_path / "no_ledger.sqlite"
    assert snapshot.capture_snapshot(empty_ledger, empty_store) is None
    assert not empty_store.exists()


def test_incompatible_feature_schema_is_refused_not_misread(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.sqlite"
    started = _populate(ledger)
    store = tmp_path / "snapshots.sqlite"
    snapshot.capture_snapshot(ledger, store, now=started + timedelta(seconds=5))
    connection = sqlite3.connect(store)
    try:
        connection.execute("UPDATE feature_snapshots SET feature_schema = 999")
        connection.commit()
    finally:
        connection.close()
    latest = snapshot.read_latest_snapshot(store, now=started + timedelta(seconds=10))
    assert latest["status"] == "incompatible"
    assert "INCOMPATIBLE_SNAPSHOT" in latest["reason"]
    assert latest["snapshot"] is None


def test_http_market_snapshot_is_unavailable_then_fresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = tmp_path / "ledger.sqlite"
    started = _populate(ledger)
    store = tmp_path / "store" / "snapshots.sqlite"
    monkeypatch.setenv("QUANTMENT_SNAPSHOT_STORE", str(store))

    server = make_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/market/snapshot", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert payload["api"] == "v1"
            assert payload["data"]["status"] == "unavailable"
            assert payload["data"]["freshness"] == "MISSING"

        snapshot.capture_snapshot(ledger, store, now=datetime.now(timezone.utc))
        with urllib.request.urlopen(base + "/api/v1/market/snapshot", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert payload["data"]["status"] == "ok"
            assert payload["data"]["freshness"] == "FRESH"
            assert payload["data"]["snapshot"]["features"]["timeframes"]["H1"]["status"] == "UNAVAILABLE"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
