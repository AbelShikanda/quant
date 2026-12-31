"""Prediction engine: transparent baseline model, no-lookahead guard, scoring, calibration."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from .. import services as _services
from ..snapshot import read_latest_snapshot
from ..version import REPO_ROOT, application_version
from .store import (
    PREDICTION_SCHEMA,
    default_store_path,
    fetch_all_resolved,
    fetch_history,
    fetch_latest_rows,
    fetch_pending_expired,
    has_predictions_for_snapshot,
    insert_prediction,
    mark_scored,
)

MODEL_ID = "baseline-logistic-v0"
CALIBRATION_ID = "uncalibrated"
MIN_CALIBRATION_SAMPLES = 30
DEFAULT_HORIZONS = (1, 4)
EXECUTION_MINUTES = 15
SCORE_SCALE = 1.5


class LookaheadError(ValueError):
    """Raised when a snapshot captured after the prediction time would leak the future."""


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def compute_probabilities(score: float, *, scale: float = SCORE_SCALE) -> dict[str, float]:
    """Three-class softmax over [up, flat, down] from a bounded directional score."""
    clamped = max(-1.0, min(1.0, float(score)))
    z = float(scale) * clamped
    # Numerically stable softmax: up=exp(z), flat=exp(0), down=exp(-z).
    m = max(z, 0.0, -z)
    up_raw = math.exp(z - m)
    flat_raw = math.exp(0.0 - m)
    down_raw = math.exp(-z - m)
    total = up_raw + flat_raw + down_raw
    p_up = round(up_raw / total, 6)
    p_down = round(down_raw / total, 6)
    p_flat = round(1.0 - p_up - p_down, 6)
    return {"p_up": p_up, "p_flat": p_flat, "p_down": p_down}


def _extract_score(features: dict[str, Any]) -> float | None:
    fusion = features.get("fusion")
    if not isinstance(fusion, dict):
        return None
    return _as_float(fusion.get("combined_score"))


def _reference_price(features: dict[str, Any]) -> float | None:
    market = features.get("market")
    if not isinstance(market, dict):
        return None
    tick = market.get("symbol_tick")
    if not isinstance(tick, dict):
        return None
    bid = _as_float(tick.get("bid"))
    ask = _as_float(tick.get("ask"))
    if bid is not None and ask is not None:
        return round((bid + ask) / 2.0, 6)
    return bid if bid is not None else ask


def make_prediction(
    features: dict[str, Any],
    *,
    snapshot_id: str,
    created_at: datetime,
    horizon_bars: int,
    model_id: str = MODEL_ID,
    calibration_id: str = CALIBRATION_ID,
    execution_minutes: int = EXECUTION_MINUTES,
) -> dict[str, Any]:
    """Build one prediction dict with a strict no-lookahead guard."""
    moment = _utc_now(created_at)
    pit = features.get("point_in_time") if isinstance(features, dict) else None
    if not isinstance(pit, dict):
        raise LookaheadError("snapshot features have no point_in_time block")
    captured = _parse_dt(pit.get("captured_at_utc"))
    if captured is None:
        raise LookaheadError("snapshot point_in_time.captured_at_utc is missing")
    if captured > moment:
        raise LookaheadError(
            "snapshot captured_at_utc is after the prediction time (future data)"
        )
    horizon = max(1, int(horizon_bars))
    expires = moment + timedelta(minutes=horizon * max(1, int(execution_minutes)))
    score = _extract_score(features)
    reference = _reference_price(features)
    prediction_id = f"{snapshot_id}:h{horizon}:{calibration_id}:{model_id}"

    if score is None:
        return {
            "prediction_id": prediction_id,
            "snapshot_id": snapshot_id,
            "horizon_bars": horizon,
            "created_at_utc": moment.isoformat(),
            "expires_at_utc": expires.isoformat(),
            "reference_price": reference,
            "p_up": None,
            "p_flat": None,
            "p_down": None,
            "calibration_id": calibration_id,
            "model_id": model_id,
            "status": "ABSTAIN",
            "planned_direction": None,
            "reason": "fusion combined_score missing; refusing to invent a prediction",
        }
    probs = compute_probabilities(score)
    directional = {"up": probs["p_up"], "flat": probs["p_flat"], "down": probs["p_down"]}
    planned = max(directional, key=lambda key: directional[key])
    return {
        "prediction_id": prediction_id,
        "snapshot_id": snapshot_id,
        "horizon_bars": horizon,
        "created_at_utc": moment.isoformat(),
        "expires_at_utc": expires.isoformat(),
        "reference_price": reference,
        **probs,
        "calibration_id": calibration_id,
        "model_id": model_id,
        "status": "OK",
        "planned_direction": planned,
        "reason": None,
    }


def generate_predictions(
    snapshot_payload: dict[str, Any],
    *,
    store_path: str | Path | None = None,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    now: datetime | None = None,
    model_id: str = MODEL_ID,
    calibration_id: str = CALIBRATION_ID,
) -> dict[str, Any]:
    moment = _utc_now(now)
    latest_snapshot = (snapshot_payload or {}).get("snapshot") if isinstance(snapshot_payload, dict) else None
    if not isinstance(latest_snapshot, dict):
        return {
            "status": "UNAVAILABLE",
            "reason": "no feature snapshot available",
            "predictions": [],
        }
    if snapshot_payload.get("freshness") == "STALE":
        return {
            "status": "SKIPPED_STALE",
            "reason": "snapshot is stale; refusing to publish current predictions",
            "predictions": [],
        }
    snapshot_id = str(latest_snapshot.get("snapshot_id") or "unknown")
    features = latest_snapshot.get("features") or {}
    created = []
    for horizon in horizons:
        prediction = make_prediction(
            features,
            snapshot_id=snapshot_id,
            created_at=moment,
            horizon_bars=horizon,
            model_id=model_id,
            calibration_id=calibration_id,
        )
        created.append(insert_prediction(store_path, prediction))
    return {"status": "ok", "reason": None, "predictions": created}


def default_price_lookup(ledger_path: str | Path | None = None) -> Callable[[datetime], float | None]:
    """Read-only price lookup from the ledger chart_bars (never writes)."""
    path = Path(ledger_path) if ledger_path is not None else REPO_ROOT / "reports" / "demo.execution.ledger.sqlite"

    def lookup(moment: datetime) -> float | None:
        if not path.exists():
            return None
        resolved = path.resolve()
        uri = f"file:{quote(resolved.as_posix(), safe='/:')}?mode=ro"
        try:
            connection = sqlite3.connect(uri, uri=True, timeout=1.0)
            connection.execute("PRAGMA query_only = ON")
        except sqlite3.Error:
            return None
        try:
            row = connection.execute(
                "SELECT close_price FROM chart_bars WHERE timeframe = 'M15' "
                "AND bar_time_utc >= ? ORDER BY bar_time_utc ASC LIMIT 1",
                (_utc_now(moment).isoformat(),),
            ).fetchone()
        except sqlite3.Error:
            return None
        finally:
            connection.close()
        return _as_float(row[0]) if row is not None else None

    return lookup


def score_predictions(
    store_path: str | Path | None = None,
    *,
    price_lookup: Callable[[datetime], float | None] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Offline scoring job: resolve expired PENDING predictions. Never raises on missing data."""
    moment = _utc_now(now)
    lookup = price_lookup or default_price_lookup()
    pending = fetch_pending_expired(store_path, cutoff_iso=moment.isoformat())
    resolved = 0
    skipped = 0
    for prediction in pending:
        expiry = _parse_dt(prediction.get("expires_at_utc"))
        if expiry is None:
            skipped += 1
            continue
        realized = lookup(expiry)
        reference = _as_float(prediction.get("reference_price"))
        if realized is None or reference is None:
            skipped += 1
            continue
        if prediction.get("status") != "OK":
            # ABSTAIN rows are closed as MISS? No: they made no claim -> VOID.
            mark_scored(
                store_path,
                prediction_id=prediction["prediction_id"],
                outcome="VOID",
                scored_at_utc=moment.isoformat(),
                realized_price=float(realized),
                outcome_actual=None,
            )
            resolved += 1
            continue
        diff = float(realized) - float(reference)
        actual = "up" if diff > 0 else ("down" if diff < 0 else "flat")
        outcome = "HIT" if actual == prediction.get("planned_direction") else "MISS"
        mark_scored(
            store_path,
            prediction_id=prediction["prediction_id"],
            outcome=outcome,
            scored_at_utc=moment.isoformat(),
            realized_price=float(realized),
            outcome_actual=actual,
        )
        resolved += 1
    return {
        "status": "ok",
        "scored": resolved,
        "skipped_no_price": skipped,
        "pending_expired": len(pending),
        "unresolved_pending": len(fetch_pending_expired(store_path, cutoff_iso=moment.isoformat())),
    }


def calibration_report(store_path: str | Path | None = None) -> dict[str, Any]:
    """Compute reliability/Brier from resolved predictions only. Honest about sample size."""
    rows = [
        row
        for row in fetch_all_resolved(store_path)
        if row.get("status") == "OK"
        and row.get("outcome") in ("HIT", "MISS")
        and row.get("p_up") is not None
    ]
    n = len(rows)
    bins = [
        {"lower": lower / 5.0, "upper": (lower + 1) / 5.0, "count": 0, "hits": 0, "hit_rate": None}
        for lower in range(5)
    ]
    brier_sum = 0.0
    hit_count = 0
    for row in rows:
        p_up = float(row["p_up"])
        p_flat = float(row["p_flat"])
        p_down = float(row["p_down"])
        actual = row.get("outcome_actual")
        target = {
            "up": (1.0, 0.0, 0.0),
            "flat": (0.0, 1.0, 0.0),
            "down": (0.0, 0.0, 1.0),
        }.get(str(actual), (0.0, 0.0, 0.0))
        brier_sum += (
            (p_up - target[0]) ** 2
            + (p_flat - target[1]) ** 2
            + (p_down - target[2]) ** 2
        )
        is_hit = row.get("outcome") == "HIT"
        if is_hit:
            hit_count += 1
        confidence = max(p_up, p_flat, p_down)
        index = min(4, max(0, int(confidence * 5)))
        if confidence >= 1.0:
            index = 4
        bins[index]["count"] += 1
        if is_hit:
            bins[index]["hits"] += 1
    for bucket in bins:
        if bucket["count"]:
            bucket["hit_rate"] = round(bucket["hits"] / bucket["count"], 4)
    sufficient = n >= MIN_CALIBRATION_SAMPLES
    state = "RAW_UNCALIBRATED" if (sufficient and CALIBRATION_ID == "uncalibrated") else (
        "CALIBRATED" if sufficient else "INSUFFICIENT_DATA"
    )
    return {
        "status": "ok",
        "calibration_id": CALIBRATION_ID,
        "calibration_state": state,
        "sample_size": n,
        "min_samples": MIN_CALIBRATION_SAMPLES,
        "hit_rate": round(hit_count / n, 4) if n else None,
        "brier_score": round(brier_sum / n, 6) if n else None,
        "reliability_bins": bins,
        "note": (
            "Raw baseline probabilities. Calibration state stays INSUFFICIENT_DATA until "
            f"{MIN_CALIBRATION_SAMPLES} resolved predictions exist; no confidence is displayed "
            "as calibrated before then."
        ),
    }


def _decorate(row: dict[str, Any], *, now: datetime, report: dict[str, Any]) -> dict[str, Any]:
    expiry = _parse_dt(row.get("expires_at_utc"))
    active = expiry is not None and now <= expiry and row.get("outcome") == "PENDING"
    return {
        **row,
        "freshness": "ACTIVE" if active else "EXPIRED",
        "is_current": bool(active),
        "calibration_state": report["calibration_state"],
        "sample_size": report["sample_size"],
    }


def latest_api_payload(
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    moment = _utc_now(now)
    store = Path(store_path) if store_path is not None else default_store_path()
    report = calibration_report(store)
    if not store.exists():
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": "NOT_CONFIGURED: prediction store not found; prediction worker has not run",
            "predictions": [],
            "calibration": report,
        }
    rows = fetch_latest_rows(store)
    if not rows:
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": "no predictions recorded yet",
            "predictions": [],
            "calibration": report,
        }
    decorated = [_decorate(row, now=moment, report=report) for row in rows]
    any_active = any(item["is_current"] for item in decorated)
    return {
        "status": "ok",
        "freshness": "FRESH" if any_active else "STALE",
        "reason": None if any_active else "latest predictions have expired",
        "predictions": decorated,
        "calibration": report,
    }


def history_api_payload(
    store_path: str | Path | None = None,
    *,
    limit: int = 20,
    now: datetime | None = None,
) -> dict[str, Any]:
    moment = _utc_now(now)
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return {
            "status": "unavailable",
            "reason": "NOT_CONFIGURED: prediction store not found",
            "predictions": [],
        }
    report = calibration_report(store)
    rows = fetch_history(store, limit=limit)
    return {
        "status": "ok",
        "predictions": [_decorate(row, now=moment, report=report) for row in rows],
        "calibration": report,
    }


def calibration_api_payload(store_path: str | Path | None = None) -> dict[str, Any]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        report = calibration_report(store)
        return {
            "status": "unavailable",
            "reason": "NOT_CONFIGURED: prediction store not found",
            **report,
            "calibration_state": "INSUFFICIENT_DATA",
        }
    return calibration_report(store)


def run_worker(
    *,
    snapshot_store: str | Path | None = None,
    prediction_store: str | Path | None = None,
    ledger_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    interval_seconds: float = 15.0,
    max_iterations: int = 0,
    now_fn: Callable[[], datetime] | None = None,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
) -> int:
    clock = now_fn or (lambda: datetime.now(timezone.utc))
    interval = max(1.0, float(interval_seconds))
    started = clock()
    iterations = 0
    price_lookup = default_price_lookup(ledger_path)
    while True:
        moment = clock()
        try:
            latest = read_latest_snapshot(snapshot_store, now=moment)
            snapshot = latest.get("snapshot") if isinstance(latest, dict) else None
            status_label = "IDLE"
            detail: dict[str, Any] = {}
            if latest.get("status") == "ok" and latest.get("freshness") == "FRESH" and snapshot:
                snapshot_id = str(snapshot.get("snapshot_id"))
                if has_predictions_for_snapshot(prediction_store, snapshot_id):
                    status_label = "OK"
                    detail["already_predicted"] = snapshot_id
                else:
                    result = generate_predictions(
                        latest,
                        store_path=prediction_store,
                        horizons=horizons,
                        now=moment,
                    )
                    status_label = "OK" if result.get("status") == "ok" else "DEGRADED"
                    detail["result"] = result.get("status")
            elif latest.get("status") == "ok" and latest.get("freshness") == "STALE":
                status_label = "STALE"
                detail["reason"] = "feature snapshot is stale"
            # Resolve outcomes on every tick, independent of whether a new
            # snapshot arrived. Expired forecasts must eventually leave PENDING.
            scored = score_predictions(
                prediction_store,
                price_lookup=price_lookup,
                now=moment,
            )
            detail["scored"] = scored.get("scored")
            detail["unresolved_pending"] = scored.get("unresolved_pending")
            if status_label == "IDLE" and scored.get("scored"):
                status_label = "OK"
            _services.write_service_health(
                "prediction",
                status=status_label,
                version=application_version(),
                detail=detail,
                started_at_utc=started,
                runtime_dir=runtime_dir,
                now=moment,
            )
        except Exception as exc:  # noqa: BLE001 - report, never crash the worker
            try:
                _services.write_service_health(
                    "prediction",
                    status="ERROR",
                    version=application_version(),
                    detail={"error": f"{type(exc).__name__}: {exc}"},
                    started_at_utc=started,
                    runtime_dir=runtime_dir,
                    now=moment,
                )
            except Exception:  # noqa: BLE001
                pass
        iterations += 1
        if max_iterations and iterations >= max_iterations:
            return 0
        time.sleep(interval)
