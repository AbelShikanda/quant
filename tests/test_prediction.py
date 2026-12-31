"""Phase 4 tests: prediction engine, no-lookahead guard, scoring, calibration honesty."""

from __future__ import annotations

import json
import sqlite3
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goldbot import snapshot
from goldbot.live_dashboard import make_server as make_dashboard_server
from goldbot.prediction import service as pred_service
from goldbot.prediction.store import fetch_history, insert_prediction
from goldbot.prediction.service import LookaheadError


def _fresh_snapshot(tmp_path: Path) -> tuple[Path, dict, datetime]:
    from tests.test_live_dashboard import _populate_ledger

    ledger = tmp_path / "ledger.sqlite"
    _populate_ledger(ledger, finished=False, mode="demo_live")
    snap_store = tmp_path / "snapshots.sqlite"
    captured = datetime(2026, 1, 19, 15, 15, 0, tzinfo=timezone.utc)
    now = captured + timedelta(seconds=5)
    snapshot.capture_snapshot(ledger, snap_store, now=now)
    payload = snapshot.read_latest_snapshot(snap_store, now=now)
    assert payload["status"] == "ok"
    assert payload["freshness"] == "FRESH"
    return snap_store, payload, now


def test_probabilities_are_valid_and_bounded() -> None:
    for score in (-1.0, -0.45, 0.0, 0.45, 1.0, 99.0, -99.0):
        probs = pred_service.compute_probabilities(score)
        total = probs["p_up"] + probs["p_flat"] + probs["p_down"]
        assert total == pytest.approx(1.0, abs=1e-6)
        assert all(0.0 <= value <= 1.0 for value in probs.values())
    flat = pred_service.compute_probabilities(0.0)
    assert flat["p_up"] == pytest.approx(flat["p_down"], abs=1e-6)
    up = pred_service.compute_probabilities(0.6)
    assert up["p_up"] > up["p_flat"] > up["p_down"]


def test_generate_predictions_records_immutable_horizon_rows(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    store = tmp_path / "predictions.sqlite"

    result = pred_service.generate_predictions(payload, store_path=store, now=now)
    assert result["status"] == "ok"
    assert len(result["predictions"]) == 2
    first = result["predictions"][0]
    assert first["horizon_bars"] == 1
    assert first["status"] == "OK"
    assert first["calibration_id"] == "uncalibrated"
    assert first["model_id"] == "baseline-logistic-v0"
    assert first["prediction_schema"] == 1
    assert first["outcome"] == "PENDING"
    assert first["p_up"] + first["p_flat"] + first["p_down"] == pytest.approx(1.0, abs=1e-6)
    assert first["expires_at_utc"] == (now + timedelta(minutes=15)).isoformat()
    assert first["planned_direction"] == "up"  # fixture combined_score = +0.45
    assert first["reference_price"] == pytest.approx(4114.2)
    second = result["predictions"][1]
    assert second["horizon_bars"] == 4
    assert second["expires_at_utc"] == (now + timedelta(minutes=60)).isoformat()

    # History is immutable: re-running for the same snapshot does not duplicate or overwrite.
    again = pred_service.generate_predictions(payload, store_path=store, now=now + timedelta(minutes=1))
    assert again["status"] == "ok"
    assert again["predictions"][0]["created_at_utc"] == first["created_at_utc"]
    assert len(fetch_history(store, limit=50)) == 2

    latest = pred_service.latest_api_payload(store, now=now + timedelta(minutes=1))
    assert latest["status"] == "ok"
    assert latest["freshness"] == "FRESH"
    for row in latest["predictions"]:
        assert row["is_current"] is True
        assert row["freshness"] == "ACTIVE"
        assert row["calibration_state"] == "INSUFFICIENT_DATA"
        assert row["sample_size"] == 0
        assert row["expires_at_utc"]
        assert row["horizon_bars"] in {1, 4}

    # After expiry nothing is served as current.
    expired = pred_service.latest_api_payload(store, now=now + timedelta(hours=3))
    assert expired["status"] == "ok"
    assert expired["freshness"] == "STALE"
    assert all(row["is_current"] is False for row in expired["predictions"])
    assert all(row["freshness"] == "EXPIRED" for row in expired["predictions"])


def test_no_lookahead_guard_rejects_snapshot_captured_after_prediction_time(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    captured = datetime.fromisoformat(
        payload["snapshot"]["features"]["point_in_time"]["captured_at_utc"]
    )
    features = payload["snapshot"]["features"]
    with pytest.raises(LookaheadError):
        pred_service.make_prediction(
            features,
            snapshot_id="gold.v1:test",
            created_at=captured - timedelta(seconds=1),
            horizon_bars=1,
        )
    # Missing point_in_time is also refused rather than silently assumed.
    with pytest.raises(LookaheadError):
        pred_service.make_prediction(
            {"fusion": {"combined_score": 0.2}},
            snapshot_id="gold.v1:test",
            created_at=now,
            horizon_bars=1,
        )
    # A point-in-time snapshot captured at prediction time is accepted.
    ok = pred_service.make_prediction(
        features,
        snapshot_id="gold.v1:test",
        created_at=captured,
        horizon_bars=1,
    )
    assert ok["status"] == "OK"


def test_revised_future_snapshot_cannot_influence_earlier_prediction(tmp_path: Path) -> None:
    """Only the snapshot as-of the prediction time is consumed; a later capture is rejected."""
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    features = json.loads(json.dumps(payload["snapshot"]["features"]))
    # Simulate a revised macro series arriving in a later snapshot capture.
    features["fundamentals"]["revised_value"] = 999.0
    features["point_in_time"]["captured_at_utc"] = (now + timedelta(minutes=20)).isoformat()
    store = tmp_path / "predictions.sqlite"
    with pytest.raises(LookaheadError):
        pred_service.make_prediction(
            features,
            snapshot_id="gold.v1:revised",
            created_at=now,
            horizon_bars=1,
        )
    with pytest.raises(LookaheadError):
        pred_service.generate_predictions(
            {
                "status": "ok",
                "freshness": "FRESH",
                "snapshot": {"snapshot_id": "gold.v1:revised", "features": features},
            },
            store_path=store,
            now=now,
        )
    assert not store.exists()


def test_missing_fusion_score_abstains_instead_of_inventing_confidence(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    features = json.loads(json.dumps(payload["snapshot"]["features"]))
    features["fusion"] = {}
    store = tmp_path / "predictions.sqlite"
    result = pred_service.generate_predictions(
        {"status": "ok", "freshness": "FRESH", "snapshot": {"snapshot_id": "gold.v1:abstain", "features": features}},
        store_path=store,
        now=now,
    )
    assert result["status"] == "ok"
    row = result["predictions"][0]
    assert row["status"] == "ABSTAIN"
    assert row["p_up"] is None and row["p_flat"] is None and row["p_down"] is None
    assert row["planned_direction"] is None
    assert "refusing to invent" in row["reason"]


def test_stale_snapshot_is_never_used_for_current_predictions(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    payload["freshness"] = "STALE"
    store = tmp_path / "predictions.sqlite"
    result = pred_service.generate_predictions(payload, store_path=store, now=now)
    assert result["status"] == "SKIPPED_STALE"
    assert result["predictions"] == []
    assert not store.exists()


def test_scoring_updates_outcomes_and_calibration_stays_honest(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    store = tmp_path / "predictions.sqlite"
    pred_service.generate_predictions(payload, store_path=store, now=now)

    # Horizon 1 (15m) resolves higher -> HIT (planned direction up); horizon 4 resolves lower -> MISS.
    def lookup(moment: datetime) -> float | None:
        if moment <= now + timedelta(minutes=15):
            return 4115.2
        return 4113.2

    scored = pred_service.score_predictions(store, price_lookup=lookup, now=now + timedelta(minutes=61))
    assert scored["scored"] == 2
    assert scored["pending_expired"] == 2
    assert scored["unresolved_pending"] == 0
    rows = fetch_history(store, limit=10)
    by_horizon = {row["horizon_bars"]: row for row in rows}
    assert by_horizon[1]["outcome"] == "HIT"
    assert by_horizon[1]["outcome_actual"] == "up"
    assert by_horizon[1]["realized_price"] == pytest.approx(4115.2)
    assert by_horizon[4]["outcome"] == "MISS"
    assert by_horizon[4]["outcome_actual"] == "down"

    # Scoring again does not re-score already resolved rows.
    rescored = pred_service.score_predictions(store, price_lookup=lookup, now=now + timedelta(minutes=62))
    assert rescored["scored"] == 0
    assert rescored["pending_expired"] == 0

    report = pred_service.calibration_report(store)
    assert report["calibration_state"] == "INSUFFICIENT_DATA"
    assert report["sample_size"] == 2
    assert report["min_samples"] == 30
    assert report["hit_rate"] == pytest.approx(0.5)
    assert report["brier_score"] is not None and report["brier_score"] > 0
    assert len(report["reliability_bins"]) == 5
    calibration_api = pred_service.calibration_api_payload(store)
    assert calibration_api["sample_size"] == 2


def test_abstain_rows_are_closed_as_void_when_expired(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    features = json.loads(json.dumps(payload["snapshot"]["features"]))
    features["fusion"] = {}
    store = tmp_path / "predictions.sqlite"
    pred_service.generate_predictions(
        {"status": "ok", "freshness": "FRESH", "snapshot": {"snapshot_id": "gold.v1:abstain", "features": features}},
        store_path=store,
        horizons=(1,),
        now=now,
    )
    result = pred_service.score_predictions(
        store, price_lookup=lambda moment: 4120.0, now=now + timedelta(minutes=20)
    )
    assert result["scored"] == 1
    row = fetch_history(store, limit=1)[0]
    assert row["outcome"] == "VOID"


def test_missing_price_leaves_prediction_pending_not_fabricated(tmp_path: Path) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    store = tmp_path / "predictions.sqlite"
    pred_service.generate_predictions(payload, store_path=store, now=now)
    result = pred_service.score_predictions(
        store, price_lookup=lambda moment: None, now=now + timedelta(minutes=61)
    )
    assert result["scored"] == 0
    assert result["skipped_no_price"] == 2
    assert result["unresolved_pending"] == 2
    assert all(row["outcome"] == "PENDING" for row in fetch_history(store, limit=10))


def test_missing_store_is_reported_honestly(tmp_path: Path) -> None:
    missing = tmp_path / "nope.sqlite"
    payload = pred_service.latest_api_payload(missing)
    assert payload["status"] == "unavailable"
    assert payload["freshness"] == "MISSING"
    assert "NOT_CONFIGURED" in payload["reason"]
    assert payload["predictions"] == []
    history = pred_service.history_api_payload(missing)
    assert history["status"] == "unavailable"
    calibration = pred_service.calibration_api_payload(missing)
    assert calibration["calibration_state"] == "INSUFFICIENT_DATA"
    assert calibration["sample_size"] == 0


def test_prediction_worker_heartbeats_and_generates_once(tmp_path: Path) -> None:
    snap_store, payload, now = _fresh_snapshot(tmp_path)
    store = tmp_path / "predictions.sqlite"
    runtime = tmp_path / "runtime" / "services"
    code = pred_service.run_worker(
        snapshot_store=snap_store,
        prediction_store=store,
        runtime_dir=runtime,
        interval_seconds=1.0,
        max_iterations=2,
        now_fn=lambda: now + timedelta(seconds=5),
    )
    assert code == 0
    health = json.loads((runtime / "prediction.json").read_text(encoding="utf-8"))
    assert health["name"] == "prediction"
    assert health["status"] == "OK"
    rows = fetch_history(store, limit=50)
    assert len(rows) == 2  # two horizons for one snapshot, generated once


def test_prediction_worker_resolves_expired_outcomes_automatically(tmp_path: Path) -> None:
    snap_store, payload, now = _fresh_snapshot(tmp_path)
    pred_store = tmp_path / "predictions.sqlite"
    generated = pred_service.generate_predictions(payload, store_path=pred_store, now=now)
    assert generated["status"] == "ok"
    expiry = datetime.fromisoformat(generated["predictions"][0]["expires_at_utc"])
    reference = float(generated["predictions"][0]["reference_price"])

    prices = tmp_path / "prices.sqlite"
    connection = sqlite3.connect(prices)
    connection.execute(
        "CREATE TABLE chart_bars (timeframe TEXT, bar_time_utc TEXT, close_price REAL)"
    )
    connection.execute(
        "INSERT INTO chart_bars VALUES ('M15', ?, ?)",
        (expiry.isoformat(), reference + 5.0),
    )
    connection.commit()
    connection.close()

    code = pred_service.run_worker(
        snapshot_store=snap_store,
        prediction_store=pred_store,
        ledger_path=prices,
        interval_seconds=1.0,
        max_iterations=1,
        now_fn=lambda: expiry + timedelta(seconds=5),
    )
    assert code == 0
    rows = fetch_history(pred_store, limit=10)
    resolved = [row for row in rows if row["outcome"] in {"HIT", "MISS"}]
    assert len(resolved) == 1
    assert resolved[0]["scored_at_utc"] is not None
    assert resolved[0]["realized_price"] == pytest.approx(reference + 5.0)


def test_prediction_http_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _snap_store, payload, now = _fresh_snapshot(tmp_path)
    store = tmp_path / "predictions.sqlite"
    monkeypatch.setenv("QUANTMENT_PREDICTION_STORE", str(store))

    ledger = tmp_path / "dash_ledger.sqlite"
    from tests.test_live_dashboard import _populate_ledger

    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_dashboard_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/predictions/latest", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["api"] == "v1"
            assert data["data"]["status"] == "unavailable"
            assert data["data"]["freshness"] == "MISSING"

        pred_service.generate_predictions(payload, store_path=store, now=datetime.now(timezone.utc))
        with urllib.request.urlopen(base + "/api/v1/predictions/latest", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert data["data"]["freshness"] == "FRESH"
            assert len(data["data"]["predictions"]) == 2
            row = data["data"]["predictions"][0]
            assert row["calibration_state"] == "INSUFFICIENT_DATA"
            assert row["sample_size"] == 0
        with urllib.request.urlopen(base + "/api/v1/predictions/history?limit=5", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert len(data["data"]["predictions"]) == 2
        with urllib.request.urlopen(base + "/api/v1/predictions/calibration", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["calibration_state"] == "INSUFFICIENT_DATA"
            assert data["data"]["sample_size"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
