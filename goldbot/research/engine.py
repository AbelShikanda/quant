"""Deterministic research analyses over point-in-time snapshots and resolved predictions.

All readers open their source stores read-only. Every run filters inputs by an
explicit `as_of_utc` cutoff, fingerprints the exact input rows used, and stores
an immutable artefact keyed by a deterministic run id (spec + fingerprint), so a
run is reproducible and cannot silently change when new data arrives.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from .. import services as _services
from ..prediction.store import fetch_all_resolved
from ..version import application_version

DEFAULT_MIN_SAMPLES = 20
ANALYSES = ("feature_summary", "regime_analysis", "feature_importance", "walk_forward")
_NUMERIC_SKIP_KEYS = {"feature_schema", "scope_version"}
_MAX_FEATURE_CANDIDATES = 200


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


def _iso_now(now: datetime | None = None) -> str:
    return _utc_now(now).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _connect_read_only(path: Path) -> sqlite3.Connection:
    resolved = path.resolve()
    uri = f"file:{quote(resolved.as_posix(), safe='/:')}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=1.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _load_snapshots(snapshot_store: str | Path | None, as_of_iso: str) -> list[dict[str, Any]]:
    if snapshot_store is None:
        return []
    path = Path(snapshot_store)
    if not path.exists():
        return []
    try:
        connection = _connect_read_only(path)
    except sqlite3.Error:
        return []
    try:
        rows = connection.execute(
            """
            SELECT snapshot_id, bar_time_utc, created_at_utc, feature_schema, features_json
            FROM feature_snapshots
            WHERE created_at_utc <= ?
            ORDER BY bar_time_utc ASC, created_at_utc ASC
            """,
            (as_of_iso,),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    snapshots: list[dict[str, Any]] = []
    for row in rows:
        try:
            features = json.loads(row["features_json"])
        except (TypeError, ValueError):
            features = {}
        snapshots.append(
            {
                "snapshot_id": row["snapshot_id"],
                "bar_time_utc": row["bar_time_utc"],
                "created_at_utc": row["created_at_utc"],
                "feature_schema": row["feature_schema"],
                "features": features if isinstance(features, dict) else {},
            }
        )
    return snapshots


def _load_resolved_predictions(
    prediction_store: str | Path | None, as_of_iso: str
) -> list[dict[str, Any]]:
    rows = fetch_all_resolved(prediction_store)
    filtered: list[dict[str, Any]] = []
    for row in rows:
        if row.get("status") != "OK":
            continue
        if row.get("p_up") is None:
            continue
        scored = row.get("scored_at_utc")
        if not scored or str(scored) > as_of_iso:
            continue
        expiry = row.get("expires_at_utc")
        if expiry and str(expiry) > as_of_iso:
            continue
        filtered.append(row)
    filtered.sort(key=lambda r: (str(r.get("created_at_utc")), str(r.get("prediction_id"))))
    return filtered


def _fingerprint(
    snapshots: list[dict[str, Any]], predictions: list[dict[str, Any]]
) -> str:
    payload = {
        "snapshots": [
            [item["snapshot_id"], item["created_at_utc"], item["bar_time_utc"], item["feature_schema"]]
            for item in snapshots
        ],
        "predictions": [
            [
                item.get("prediction_id"),
                item.get("created_at_utc"),
                item.get("scored_at_utc"),
                item.get("outcome"),
                item.get("outcome_actual"),
                item.get("p_up"),
                item.get("p_flat"),
                item.get("p_down"),
            ]
            for item in predictions
        ],
    }
    return _hash(payload)


def _mean_std(values: list[float]) -> tuple[float | None, float | None]:
    if not values:
        return None, None
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return round(mean, 6), round(math.sqrt(variance), 6)


def _flatten_numeric_features(features: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}

    def walk(prefix: str, node: Any, depth: int) -> None:
        if len(out) >= _MAX_FEATURE_CANDIDATES or depth > 4:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key) in _NUMERIC_SKIP_KEYS:
                    continue
                walk(f"{prefix}.{key}" if prefix else str(key), value, depth + 1)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            if math.isfinite(float(node)):
                out[prefix] = float(node)

    for section in ("fundamentals", "technicals", "fusion"):
        walk(section, features.get(section), 0)
    return out


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0 or var_y <= 0:
        return None
    return cov / math.sqrt(var_x * var_y)


# -- analyses ---------------------------------------------------------------


def _feature_summary(snapshots: list[dict[str, Any]], _predictions: list[dict[str, Any]], _params: dict[str, Any]) -> dict[str, Any]:
    if not snapshots:
        return {
            "status": "UNAVAILABLE",
            "summary": "No feature snapshots exist at or before the as-of cutoff.",
            "artifact": {
                "tables": {"snapshots": []},
                "notes": ["Run the snapshot provider / worker first; no values are invented."],
            },
        }
    scores = []
    timeframe_status: dict[str, dict[str, int]] = {}
    for item in snapshots:
        features = item["features"]
        fusion = features.get("fusion") if isinstance(features.get("fusion"), dict) else {}
        score = fusion.get("combined_score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            scores.append(float(score))
        for name, tf in (features.get("timeframes") or {}).items():
            if isinstance(tf, dict):
                status = str(tf.get("status") or "UNKNOWN")
                timeframe_status.setdefault(name, {}).setdefault(status, 0)
                timeframe_status[name][status] += 1
    mean, std = _mean_std(scores)
    rows = [
        {"metric": "snapshot_count", "value": len(snapshots)},
        {"metric": "first_bar_time_utc", "value": snapshots[0]["bar_time_utc"]},
        {"metric": "last_bar_time_utc", "value": snapshots[-1]["bar_time_utc"]},
        {"metric": "combined_score_count", "value": len(scores)},
        {"metric": "combined_score_mean", "value": mean},
        {"metric": "combined_score_std", "value": std},
    ]
    notes = [
        "Descriptive coverage report only; no predictive claims are made.",
        "Only databases/rows persisted at or before the as-of cutoff are counted.",
    ]
    return {
        "status": "ok",
        "summary": f"{len(snapshots)} feature snapshot(s) summarised up to {snapshots[-1]['bar_time_utc']}.",
        "artifact": {
            "tables": {"snapshots": rows, "timeframe_status": timeframe_status},
            "notes": notes,
        },
    }


def _join_resolved_with_snapshots(
    snapshots: list[dict[str, Any]], predictions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_snapshot = {item["snapshot_id"]: item for item in snapshots}
    joined: list[dict[str, Any]] = []
    for prediction in predictions:
        snapshot = by_snapshot.get(prediction.get("snapshot_id"))
        if snapshot is None:
            continue
        joined.append({"prediction": prediction, "snapshot": snapshot})
    return joined


def _regime_analysis(snapshots: list[dict[str, Any]], predictions: list[dict[str, Any]], params: dict[str, Any]) -> dict[str, Any]:
    min_samples = int(params.get("min_samples", DEFAULT_MIN_SAMPLES))
    band = float(params.get("score_band", 0.1))
    joined = _join_resolved_with_snapshots(snapshots, predictions)
    buckets: dict[str, dict[str, Any]] = {}
    for item in joined:
        features = item["snapshot"]["features"]
        fusion = features.get("fusion") if isinstance(features.get("fusion"), dict) else {}
        score = fusion.get("combined_score")
        if not isinstance(score, (int, float)) or isinstance(score, bool):
            regime = "unknown"
        elif float(score) > band:
            regime = "risk_on"
        elif float(score) < -band:
            regime = "risk_off"
        else:
            regime = "neutral"
        bucket = buckets.setdefault(regime, {"regime": regime, "count": 0, "hits": 0, "misses": 0})
        bucket["count"] += 1
        if item["prediction"].get("outcome") == "HIT":
            bucket["hits"] += 1
        else:
            bucket["misses"] += 1
    rows = []
    for regime in sorted(buckets):
        bucket = buckets[regime]
        rows.append(
            {
                **bucket,
                "hit_rate": round(bucket["hits"] / bucket["count"], 4) if bucket["count"] else None,
            }
        )
    total = len(joined)
    status = "ok" if total >= min_samples else "INSUFFICIENT_DATA"
    note = (
        "Regime proxy is the persisted fusion combined_score band (risk_on > band, risk_off < -band, "
        "neutral otherwise). Hit rates are descriptive; small samples are not evidence."
    )
    if total < min_samples:
        note += f" Only {total} resolved joined prediction(s); need {min_samples}."
    return {
        "status": status,
        "summary": f"{total} resolved prediction(s) joined to point-in-time snapshots across {len(rows)} regime bucket(s).",
        "artifact": {
            "tables": {"regimes": rows, "unmatched_predictions": len(predictions) - total},
            "parameters": {"min_samples": min_samples, "score_band": band},
            "notes": [note],
        },
    }


def _feature_importance(snapshots: list[dict[str, Any]], predictions: list[dict[str, Any]], params: dict[str, Any]) -> dict[str, Any]:
    min_samples = int(params.get("min_samples", DEFAULT_MIN_SAMPLES))
    min_obs = int(params.get("min_obs", 10))
    joined = _join_resolved_with_snapshots(snapshots, predictions)
    feature_values: dict[str, list[float]] = {}
    targets: list[float] = []
    for item in joined:
        targets.append(1.0 if item["prediction"].get("outcome") == "HIT" else 0.0)
        flat = _flatten_numeric_features(item["snapshot"]["features"])
        for key, value in flat.items():
            feature_values.setdefault(key, []).append(value)
    rows = []
    for key, values in feature_values.items():
        if len(values) != len(targets) or len(values) < min_obs:
            continue
        corr = _pearson(values, targets)
        if corr is None:
            continue
        rows.append({"feature": key, "n": len(values), "point_biserial_corr": round(corr, 4)})
    rows.sort(key=lambda row: abs(row["point_biserial_corr"]), reverse=True)
    rows = rows[:10]
    status = "ok" if len(joined) >= min_samples else "INSUFFICIENT_DATA"
    note = (
        "Point-biserial correlations between persisted numeric features and resolved HIT/MISS outcomes; "
        "descriptive association, not causation, and computed only on rows resolved before the as-of cutoff."
    )
    if len(joined) < min_samples:
        note += f" Only {len(joined)} resolved joined prediction(s); need {min_samples}."
    return {
        "status": status,
        "summary": f"{len(joined)} resolved prediction(s) joined; {len(rows)} feature correlation(s) above {min_obs} observations.",
        "artifact": {
            "tables": {"features": rows},
            "parameters": {"min_samples": min_samples, "min_obs": min_obs},
            "notes": [note],
        },
    }


def _walk_forward(snapshots: list[dict[str, Any]], predictions: list[dict[str, Any]], params: dict[str, Any]) -> dict[str, Any]:
    folds = max(2, min(10, int(params.get("folds", 3))))
    threshold = float(params.get("threshold", 0.0))
    min_test = max(1, int(params.get("min_test_rows", 5)))
    joined = _join_resolved_with_snapshots(snapshots, predictions)
    usable: list[dict[str, Any]] = []
    for item in joined:
        actual = item["prediction"].get("outcome_actual")
        if actual not in {"up", "down"}:
            continue
        features = item["snapshot"]["features"]
        fusion = features.get("fusion") if isinstance(features.get("fusion"), dict) else {}
        score = fusion.get("combined_score")
        if not isinstance(score, (int, float)) or isinstance(score, bool):
            continue
        rule = "up" if float(score) >= threshold else "down"
        usable.append(
            {
                "created_at_utc": item["prediction"].get("created_at_utc"),
                "prediction_id": item["prediction"].get("prediction_id"),
                "rule": rule,
                "actual": actual,
                "correct": rule == actual,
            }
        )
    usable.sort(key=lambda row: (str(row["created_at_utc"]), str(row["prediction_id"])))
    total = len(usable)
    fold_rows = []
    if total >= folds * min_test:
        block = total // folds
        for index in range(folds):
            test_start = index * block if index < folds - 1 else (folds - 1) * block
            test_end = (index + 1) * block if index < folds - 1 else total
            train_rows = usable[:test_start]
            test_rows = usable[test_start:test_end]
            if len(test_rows) < min_test:
                continue
            train_acc = (
                round(sum(1 for row in train_rows if row["correct"]) / len(train_rows), 4)
                if train_rows
                else None
            )
            test_correct = sum(1 for row in test_rows if row["correct"])
            fold_rows.append(
                {
                    "fold": index + 1,
                    "train_count": len(train_rows),
                    "test_count": len(test_rows),
                    "train_rule_accuracy": train_acc,
                    "test_hits": test_correct,
                    "test_rule_accuracy": round(test_correct / len(test_rows), 4),
                    "test_window_start_utc": test_rows[0]["created_at_utc"],
                    "test_window_end_utc": test_rows[-1]["created_at_utc"],
                }
            )
    status = "ok" if fold_rows else "INSUFFICIENT_DATA"
    note = (
        "Expanding-window walk-forward evaluation of a fixed deterministic rule "
        "(combined_score >= threshold => up, else down) against realized up/down outcomes. "
        "Test folds are strictly after their training windows; no test-fold outcome enters training."
    )
    if not fold_rows:
        note += f" Only {total} usable row(s); need at least {folds * min_test} across {folds} folds."
    return {
        "status": status,
        "summary": (
            f"Walk-forward rule evaluated over {total} usable resolved row(s) with {len(fold_rows)} test fold(s)."
            if fold_rows
            else f"Insufficient data for walk-forward: {total} usable resolved row(s)."
        ),
        "artifact": {
            "tables": {"folds": fold_rows},
            "parameters": {
                "folds": folds,
                "threshold": threshold,
                "min_test_rows": min_test,
                "usable_rows": total,
            },
            "notes": [note],
        },
    }


_ANALYSIS_FUNCS: dict[str, Callable[[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]], dict[str, Any]]] = {
    "feature_summary": _feature_summary,
    "regime_analysis": _regime_analysis,
    "feature_importance": _feature_importance,
    "walk_forward": _walk_forward,
}


def run_analysis(
    analysis: str,
    *,
    params: dict[str, Any] | None = None,
    as_of: datetime | str | None = None,
    snapshot_store: str | Path | None = None,
    prediction_store: str | Path | None = None,
    store_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run (or reuse) a deterministic, point-in-time research analysis."""
    if analysis not in _ANALYSIS_FUNCS:
        raise ValueError(f"unknown analysis {analysis!r}; expected one of {ANALYSES}")
    clean_params = dict(params or {})
    if as_of is None:
        as_of_iso = _iso_now(now)
    elif isinstance(as_of, datetime):
        as_of_iso = _utc_now(as_of).isoformat()
    else:
        parsed = _parse_dt(as_of)
        if parsed is None:
            raise ValueError(f"as_of is not a valid timestamp: {as_of!r}")
        as_of_iso = parsed.isoformat()
    snapshots = _load_snapshots(snapshot_store, as_of_iso)
    predictions = _load_resolved_predictions(prediction_store, as_of_iso)
    fingerprint = _fingerprint(snapshots, predictions)
    spec = {
        "analysis": analysis,
        "params": clean_params,
        "as_of_utc": as_of_iso,
        "feature_schema": 1,
        "prediction_schema": 1,
        "research_schema": 1,
    }
    spec_hash = _hash(spec)
    run_id = "res-" + _hash({"spec": spec_hash, "data": fingerprint})[:16]
    result = _ANALYSIS_FUNCS[analysis](snapshots, predictions, clean_params)
    from .store import record_run

    run, created = record_run(
        store_path,
        run_id=run_id,
        created_at_utc=_iso_now(now),
        analysis=analysis,
        spec=spec,
        spec_hash=spec_hash,
        data_fingerprint=fingerprint,
        as_of_utc=as_of_iso,
        status=str(result["status"]),
        summary=str(result["summary"]),
        artifact={
            **result["artifact"],
            "inputs": {
                "snapshot_rows": len(snapshots),
                "resolved_prediction_rows": len(predictions),
                "as_of_utc": as_of_iso,
            },
        },
    )
    return {**run, "reused": not created}


def run_worker(
    *,
    analysis: str = "feature_summary",
    params: dict[str, Any] | None = None,
    snapshot_store: str | Path | None = None,
    prediction_store: str | Path | None = None,
    research_store: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    interval_seconds: float = 60.0,
    max_iterations: int = 0,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    clock = now_fn or (lambda: datetime.now(timezone.utc))
    interval = max(1.0, float(interval_seconds))
    started = clock()
    from .store import ensure_store

    ensure_store(research_store)
    iterations = 0
    while True:
        moment = clock()
        try:
            result = run_analysis(
                analysis,
                params=params,
                as_of=moment,
                snapshot_store=snapshot_store,
                prediction_store=prediction_store,
                store_path=research_store,
                now=moment,
            )
            detail = {
                "run_id": result.get("run_id"),
                "analysis": analysis,
                "status": result.get("status"),
                "reused": result.get("reused"),
            }
            _services.write_service_health(
                "research",
                status="OK",
                version=application_version(),
                detail=detail,
                started_at_utc=started,
                runtime_dir=runtime_dir,
                now=moment,
            )
        except Exception as exc:  # noqa: BLE001 - report, never crash the worker
            try:
                _services.write_service_health(
                    "research",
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
