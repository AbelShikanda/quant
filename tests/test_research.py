"""Phase 6 tests: reproducible research engine, point-in-time cutoffs, honest sample sizes."""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goldbot import snapshot, version
from goldbot.live_dashboard import make_server as make_dashboard_server
from goldbot.migrations import ensure_database
from goldbot.prediction.store import insert_prediction, mark_scored
from goldbot.research import engine as research
from goldbot.research.store import ensure_store, list_runs, runs_api_payload


def _write_snapshots(store: Path, rows: list[dict]) -> None:
    ensure_database(
        store,
        database_name="snapshots",
        migrations=snapshot.SNAPSHOT_MIGRATIONS,
        application_version=version.application_version(),
    )
    connection = sqlite3.connect(store, isolation_level=None)
    try:
        for row in rows:
            features = {
                "feature_schema": 1,
                "point_in_time": {"captured_at_utc": row["created_at_utc"], "as_of_utc": row["created_at_utc"]},
                "market": {"spread": 0.2},
                "timeframes": {
                    "M15": {"role": "execution", "status": "AVAILABLE", "reason": None},
                    "H1": {"role": "context", "status": "UNAVAILABLE", "reason": "not collected"},
                },
                "fundamentals": {"real_yield_10y": row.get("real_yield", 1.5)},
                "technicals": {"rsi_m15": row.get("rsi", 50.0)},
                "fusion": {"combined_score": row["score"]},
            }
            connection.execute(
                """
                INSERT OR REPLACE INTO feature_snapshots
                    (snapshot_id, bar_time_utc, created_at_utc, scope_id, scope_version,
                     manifest_hash, feature_schema, features_json)
                VALUES (?, ?, ?, 'gold.v1', 1, 'manifest-abc', 1, ?)
                """,
                (
                    row["snapshot_id"],
                    row["created_at_utc"],
                    row["created_at_utc"],
                    json.dumps(features, sort_keys=True),
                ),
            )
    finally:
        connection.close()


def _write_predictions(store: Path, rows: list[dict]) -> None:
    for index, row in enumerate(rows):
        created = row["created_at"]
        prediction_id = f"{row['snapshot_id']}:h1:uncalibrated:baseline-logistic-v0"
        insert_prediction(
            store,
            {
                "prediction_id": prediction_id,
                "snapshot_id": row["snapshot_id"],
                "horizon_bars": 1,
                "created_at_utc": created.isoformat(),
                "expires_at_utc": (created + timedelta(minutes=15)).isoformat(),
                "reference_price": 4100.0,
                "p_up": 0.6,
                "p_flat": 0.25,
                "p_down": 0.15,
                "calibration_id": "uncalibrated",
                "model_id": "baseline-logistic-v0",
                "status": "OK",
                "planned_direction": "up",
                "reason": None,
            },
        )
        mark_scored(
            store,
            prediction_id=prediction_id,
            outcome="HIT" if row["hit"] else "MISS",
            scored_at_utc=row["scored_at"].isoformat(),
            realized_price=4110.0 if row["hit"] else 4090.0,
            outcome_actual=row.get("actual", "up"),
        )


def _base_time() -> datetime:
    return datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)


def _synthetic_regime_data(tmp_path: Path) -> tuple[Path, Path]:
    start = _base_time()
    scores = [0.4, 0.5, -0.4, 0.0]  # risk_on, risk_on, risk_off, neutral
    hits = [True, False, True, False]
    snap_store = tmp_path / "snapshots.sqlite"
    pred_store = tmp_path / "predictions.sqlite"
    snap_rows = []
    pred_rows = []
    for index, (score, hit) in enumerate(zip(scores, hits)):
        created = start + timedelta(minutes=15 * index)
        snap_rows.append(
            {
                "snapshot_id": f"snap-{index}",
                "created_at_utc": created.isoformat(),
                "score": score,
                "real_yield": 1.0 + (0.5 if hit else 0.0) * index,
            }
        )
        pred_rows.append(
            {
                "snapshot_id": f"snap-{index}",
                "created_at": created,
                "scored_at": created + timedelta(minutes=20),
                "hit": hit,
                "actual": "up" if hit else "down",
            }
        )
    _write_snapshots(snap_store, snap_rows)
    _write_predictions(pred_store, pred_rows)
    return snap_store, pred_store


def test_feature_summary_is_reproducible_and_immutable(tmp_path: Path) -> None:
    snap_store, pred_store = _synthetic_regime_data(tmp_path)
    store = tmp_path / "research.sqlite"
    now = _base_time() + timedelta(days=1)

    first = research.run_analysis(
        "feature_summary",
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert first["status"] == "ok"
    assert first["reused"] is False
    assert first["spec"]["analysis"] == "feature_summary"
    assert first["artifact"]["inputs"]["snapshot_rows"] == 4
    snapshot_table = {row["metric"]: row["value"] for row in first["artifact"]["tables"]["snapshots"]}
    assert snapshot_table["snapshot_count"] == 4
    assert snapshot_table["combined_score_count"] == 4
    assert first["artifact"]["tables"]["timeframe_status"]["H1"]["UNAVAILABLE"] == 4

    again = research.run_analysis(
        "feature_summary",
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now + timedelta(minutes=5),
    )
    assert again["run_id"] == first["run_id"]
    assert again["reused"] is True
    assert again["created_at_utc"] == first["created_at_utc"]
    assert len(list_runs(store, limit=50)) == 1

    # Changing the spec changes the run id and appends a new immutable row.
    different = research.run_analysis(
        "regime_analysis",
        params={"min_samples": 2, "score_band": 0.1},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert different["run_id"] != first["run_id"]
    assert len(list_runs(store, limit=50)) == 2


def test_feature_summary_without_data_is_unavailable_not_fabricated(tmp_path: Path) -> None:
    store = tmp_path / "research.sqlite"
    result = research.run_analysis(
        "feature_summary",
        snapshot_store=tmp_path / "missing-snap.sqlite",
        prediction_store=tmp_path / "missing-pred.sqlite",
        store_path=store,
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["artifact"]["tables"]["snapshots"] == []
    assert any("invent" in note.lower() or "provider" in note.lower() for note in result["artifact"]["notes"])


def test_regime_analysis_buckets_and_insufficient_sample_honesty(tmp_path: Path) -> None:
    snap_store, pred_store = _synthetic_regime_data(tmp_path)
    store = tmp_path / "research.sqlite"
    now = _base_time() + timedelta(days=1)
    enough = research.run_analysis(
        "regime_analysis",
        params={"min_samples": 3, "score_band": 0.1},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert enough["status"] == "ok"
    regimes = {row["regime"]: row for row in enough["artifact"]["tables"]["regimes"]}
    assert regimes["risk_on"] == {"regime": "risk_on", "count": 2, "hits": 1, "misses": 1, "hit_rate": 0.5}
    assert regimes["risk_off"]["count"] == 1 and regimes["risk_off"]["hit_rate"] == 1.0
    assert regimes["neutral"]["count"] == 1 and regimes["neutral"]["hit_rate"] == 0.0
    assert enough["artifact"]["tables"]["unmatched_predictions"] == 0

    insufficient = research.run_analysis(
        "regime_analysis",
        params={"min_samples": 50, "score_band": 0.1},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert insufficient["status"] == "INSUFFICIENT_DATA"
    assert any("need 50" in note for note in insufficient["artifact"]["notes"])


def test_as_of_cutoff_excludes_future_rows_and_changes_fingerprint(tmp_path: Path) -> None:
    snap_store, pred_store = _synthetic_regime_data(tmp_path)
    store = tmp_path / "research.sqlite"
    # Snapshots 0 (00:00) and 1 (00:15) exist at the cutoff, but only prediction 0
    # has been scored (00:20); rows 2-3 and predictions 1-3 are future data and excluded.
    cutoff = _base_time() + timedelta(minutes=20)
    early = research.run_analysis(
        "regime_analysis",
        params={"min_samples": 1, "score_band": 0.1},
        as_of=cutoff,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=_base_time() + timedelta(days=1),
    )
    assert early["artifact"]["inputs"]["snapshot_rows"] == 2
    assert early["artifact"]["inputs"]["resolved_prediction_rows"] == 1
    regimes = early["artifact"]["tables"]["regimes"]
    assert len(regimes) == 1 and regimes[0]["regime"] == "risk_on" and regimes[0]["count"] == 1

    later = research.run_analysis(
        "regime_analysis",
        params={"min_samples": 1, "score_band": 0.1},
        as_of=_base_time() + timedelta(days=2),
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=_base_time() + timedelta(days=2),
    )
    assert later["run_id"] != early["run_id"]
    assert later["data_fingerprint"] != early["data_fingerprint"]
    assert later["artifact"]["inputs"]["snapshot_rows"] == 4


def test_feature_importance_correlations_and_sample_gate(tmp_path: Path) -> None:
    start = _base_time()
    snap_store = tmp_path / "snapshots.sqlite"
    pred_store = tmp_path / "predictions.sqlite"
    snap_rows = []
    pred_rows = []
    for index in range(8):
        created = start + timedelta(minutes=15 * index)
        hit = index >= 2  # perfectly separates real_yield value 0.0/0.5 from 1.0/1.5 ... construct clean signal
        snap_rows.append(
            {
                "snapshot_id": f"s-{index}",
                "created_at_utc": created.isoformat(),
                "score": 0.0,
                "real_yield": 1.0 if index < 4 else 2.0,
                "rsi": 50.0,
            }
        )
        pred_rows.append(
            {
                "snapshot_id": f"s-{index}",
                "created_at": created,
                "scored_at": created + timedelta(minutes=20),
                "hit": index >= 4,
                "actual": "up" if index >= 4 else "down",
            }
        )
    _write_snapshots(snap_store, snap_rows)
    _write_predictions(pred_store, pred_rows)
    store = tmp_path / "research.sqlite"
    now = start + timedelta(days=1)
    result = research.run_analysis(
        "feature_importance",
        params={"min_samples": 8, "min_obs": 8},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert result["status"] == "ok"
    features = {row["feature"]: row for row in result["artifact"]["tables"]["features"]}
    assert features["fundamentals.real_yield_10y"]["n"] == 8
    assert features["fundamentals.real_yield_10y"]["point_biserial_corr"] == pytest.approx(1.0, abs=1e-6)
    assert "technicals.rsi_m15" not in features  # constant feature has no correlation, dropped
    assert any("not causation" in note for note in result["artifact"]["notes"])

    gated = research.run_analysis(
        "feature_importance",
        params={"min_samples": 50, "min_obs": 8},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert gated["status"] == "INSUFFICIENT_DATA"


def test_walk_forward_folds_are_chronological_and_strictly_out_of_sample(tmp_path: Path) -> None:
    start = _base_time()
    snap_store = tmp_path / "snapshots.sqlite"
    pred_store = tmp_path / "predictions.sqlite"
    snap_rows = []
    pred_rows = []
    for index in range(15):
        created = start + timedelta(minutes=15 * index)
        score = 0.5 if index % 2 == 0 else -0.5
        actual = "up" if score > 0 else "down"  # rule is perfect on this synthetic data
        snap_rows.append({"snapshot_id": f"wf-{index}", "created_at_utc": created.isoformat(), "score": score})
        pred_rows.append(
            {
                "snapshot_id": f"wf-{index}",
                "created_at": created,
                "scored_at": created + timedelta(minutes=20),
                "hit": True,
                "actual": actual,
            }
        )
    _write_snapshots(snap_store, snap_rows)
    _write_predictions(pred_store, pred_rows)
    store = tmp_path / "research.sqlite"
    now = start + timedelta(days=1)
    result = research.run_analysis(
        "walk_forward",
        params={"folds": 3, "threshold": 0.0, "min_test_rows": 5},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert result["status"] == "ok"
    assert result["artifact"]["parameters"]["usable_rows"] == 15
    folds = result["artifact"]["tables"]["folds"]
    assert len(folds) == 3
    assert [fold["fold"] for fold in folds] == [1, 2, 3]
    assert [fold["train_count"] for fold in folds] == [0, 5, 10]
    assert [fold["test_count"] for fold in folds] == [5, 5, 5]
    assert all(fold["test_rule_accuracy"] == 1.0 for fold in folds)
    # Test windows are disjoint and strictly increasing.
    for earlier, later in zip(folds, folds[1:]):
        assert earlier["test_window_end_utc"] < later["test_window_start_utc"]

    insufficient = research.run_analysis(
        "walk_forward",
        params={"folds": 5, "threshold": 0.0, "min_test_rows": 10},
        as_of=now,
        snapshot_store=snap_store,
        prediction_store=pred_store,
        store_path=store,
        now=now,
    )
    assert insufficient["status"] == "INSUFFICIENT_DATA"
    assert insufficient["artifact"]["tables"]["folds"] == []


def test_research_worker_writes_health_and_reuses_same_run(tmp_path: Path) -> None:
    snap_store, pred_store = _synthetic_regime_data(tmp_path)
    store = tmp_path / "research.sqlite"
    runtime = tmp_path / "runtime" / "services"
    fixed_now = _base_time() + timedelta(days=1)
    code = research.run_worker(
        snapshot_store=snap_store,
        prediction_store=pred_store,
        research_store=store,
        runtime_dir=runtime,
        interval_seconds=1.0,
        max_iterations=2,
        now_fn=lambda: fixed_now,
    )
    assert code == 0
    health = json.loads((runtime / "research.json").read_text(encoding="utf-8"))
    assert health["name"] == "research"
    assert health["status"] == "OK"
    assert health["detail"]["analysis"] == "feature_summary"
    assert health["detail"]["run_id"]
    assert len(list_runs(store, limit=20)) == 1


def test_research_http_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    snap_store, pred_store = _synthetic_regime_data(tmp_path)
    store = tmp_path / "research.sqlite"
    monkeypatch.setenv("QUANTMENT_RESEARCH_STORE", str(store))
    ledger = tmp_path / "research_ledger.sqlite"
    from tests.test_live_dashboard import _populate_ledger

    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_dashboard_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/research/runs", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["api"] == "v1"
            assert data["data"]["status"] == "unavailable"
            assert "NOT_CONFIGURED" in data["data"]["reason"]

        run = research.run_analysis(
            "feature_summary",
            as_of=_base_time() + timedelta(days=1),
            snapshot_store=snap_store,
            prediction_store=pred_store,
            store_path=store,
            now=_base_time() + timedelta(days=1),
        )
        with urllib.request.urlopen(base + "/api/v1/research/runs?limit=5", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert data["data"]["runs"][0]["run_id"] == run["run_id"]
        with urllib.request.urlopen(base + f"/api/v1/research/runs/{run['run_id']}", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["ok"] is True
            assert data["data"]["run"]["run_id"] == run["run_id"]
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(base + "/api/v1/research/runs/does-not-exist", timeout=5)
        assert excinfo.value.code == 404
        body = json.loads(excinfo.value.read().decode("utf-8"))
        assert body["ok"] is False
        assert body["data"]["status"] == "not_found"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
