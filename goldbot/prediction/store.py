"""Prediction store (separate SQLite DB, append-only predictions, offline outcome scoring)."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..migrations import Migration, ensure_database
from ..version import REPO_ROOT, application_version

PREDICTION_SCHEMA = 1
DEFAULT_STORE_REL = Path("data") / "intelligence" / "predictions.sqlite"

PREDICTION_MIGRATIONS: list[Migration] = [
    Migration(
        "0001_predictions",
        """
CREATE TABLE IF NOT EXISTS predictions (
    prediction_id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL,
    horizon_bars INTEGER NOT NULL,
    created_at_utc TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL,
    reference_price REAL,
    p_up REAL,
    p_flat REAL,
    p_down REAL,
    calibration_id TEXT NOT NULL,
    prediction_schema INTEGER NOT NULL,
    model_id TEXT NOT NULL,
    status TEXT NOT NULL,
    planned_direction TEXT,
    reason TEXT,
    outcome TEXT NOT NULL DEFAULT 'PENDING',
    scored_at_utc TEXT,
    realized_price REAL,
    outcome_actual TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_predictions_unique
    ON predictions(snapshot_id, horizon_bars, calibration_id, model_id);
CREATE INDEX IF NOT EXISTS idx_predictions_created
    ON predictions(created_at_utc DESC);
CREATE INDEX IF NOT EXISTS idx_predictions_outcome
    ON predictions(outcome, expires_at_utc);
""",
    )
]


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def default_store_path() -> Path:
    override = os.environ.get("QUANTMENT_PREDICTION_STORE")
    if override:
        return Path(override)
    return REPO_ROOT / DEFAULT_STORE_REL


def _connect_read_only(path: Path) -> sqlite3.Connection:
    resolved = path.resolve()
    uri = f"file:{quote(resolved.as_posix(), safe='/:')}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=1.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def ensure_store(store_path: str | Path | None = None) -> Path:
    store = Path(store_path) if store_path is not None else default_store_path()
    ensure_database(
        store,
        database_name="predictions",
        migrations=PREDICTION_MIGRATIONS,
        application_version=application_version(),
    )
    return store


def insert_prediction(
    store_path: str | Path | None,
    prediction: dict[str, Any],
) -> dict[str, Any]:
    """Insert a new prediction; duplicates for the same snapshot/horizon/model are ignored."""
    store = ensure_store(store_path)
    connection = sqlite3.connect(str(store), isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN")
        connection.execute(
            """
            INSERT OR IGNORE INTO predictions
                (prediction_id, snapshot_id, horizon_bars, created_at_utc, expires_at_utc,
                 reference_price, p_up, p_flat, p_down, calibration_id, prediction_schema,
                 model_id, status, planned_direction, reason, outcome)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')
            """,
            (
                prediction["prediction_id"],
                prediction["snapshot_id"],
                int(prediction["horizon_bars"]),
                prediction["created_at_utc"],
                prediction["expires_at_utc"],
                prediction.get("reference_price"),
                prediction.get("p_up"),
                prediction.get("p_flat"),
                prediction.get("p_down"),
                prediction["calibration_id"],
                PREDICTION_SCHEMA,
                prediction["model_id"],
                prediction["status"],
                prediction.get("planned_direction"),
                prediction.get("reason"),
            ),
        )
        connection.execute("COMMIT")
        row = connection.execute(
            "SELECT * FROM predictions WHERE prediction_id = ?",
            (prediction["prediction_id"],),
        ).fetchone()
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return _row_to_prediction(row)


def _row_to_prediction(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "prediction_id": row["prediction_id"],
        "snapshot_id": row["snapshot_id"],
        "horizon_bars": row["horizon_bars"],
        "created_at_utc": row["created_at_utc"],
        "expires_at_utc": row["expires_at_utc"],
        "reference_price": row["reference_price"],
        "p_up": row["p_up"],
        "p_flat": row["p_flat"],
        "p_down": row["p_down"],
        "calibration_id": row["calibration_id"],
        "prediction_schema": row["prediction_schema"],
        "model_id": row["model_id"],
        "status": row["status"],
        "planned_direction": row["planned_direction"],
        "reason": row["reason"],
        "outcome": row["outcome"],
        "scored_at_utc": row["scored_at_utc"],
        "realized_price": row["realized_price"],
        "outcome_actual": row["outcome_actual"],
    }


def has_predictions_for_snapshot(store_path: str | Path | None, snapshot_id: str) -> bool:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return False
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return False
    try:
        row = connection.execute(
            "SELECT 1 FROM predictions WHERE snapshot_id = ? LIMIT 1", (snapshot_id,)
        ).fetchone()
    except sqlite3.Error:
        return False
    finally:
        connection.close()
    return row is not None


def fetch_latest_rows(store_path: str | Path | None = None) -> list[dict[str, Any]]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return []
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return []
    try:
        latest = connection.execute(
            "SELECT MAX(created_at_utc) AS ts FROM predictions"
        ).fetchone()
        if latest is None or latest["ts"] is None:
            return []
        rows = connection.execute(
            "SELECT * FROM predictions WHERE created_at_utc = ? "
            "ORDER BY horizon_bars ASC, rowid ASC",
            (latest["ts"],),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [_row_to_prediction(row) for row in rows]


def fetch_history(
    store_path: str | Path | None = None,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    bounded = max(1, min(100, int(limit)))
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return []
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return []
    try:
        rows = connection.execute(
            "SELECT * FROM predictions ORDER BY created_at_utc DESC, rowid DESC LIMIT ?",
            (bounded,),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [_row_to_prediction(row) for row in rows]


def fetch_all_resolved(store_path: str | Path | None = None) -> list[dict[str, Any]]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return []
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return []
    try:
        rows = connection.execute(
            "SELECT * FROM predictions WHERE outcome IN ('HIT', 'MISS') "
            "ORDER BY created_at_utc ASC"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [_row_to_prediction(row) for row in rows]


def fetch_pending_expired(
    store_path: str | Path | None,
    *,
    cutoff_iso: str,
) -> list[dict[str, Any]]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return []
    connection = _connect_read_only(store)
    try:
        rows = connection.execute(
            "SELECT * FROM predictions WHERE outcome = 'PENDING' AND expires_at_utc <= ? "
            "ORDER BY expires_at_utc ASC",
            (cutoff_iso,),
        ).fetchall()
    finally:
        connection.close()
    return [_row_to_prediction(row) for row in rows]


def mark_scored(
    store_path: str | Path | None,
    *,
    prediction_id: str,
    outcome: str,
    scored_at_utc: str,
    realized_price: float | None,
    outcome_actual: str | None,
) -> None:
    store = ensure_store(store_path)
    connection = sqlite3.connect(str(store), isolation_level=None)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN")
        connection.execute(
            """
            UPDATE predictions
            SET outcome = ?, scored_at_utc = ?, realized_price = ?, outcome_actual = ?
            WHERE prediction_id = ? AND outcome = 'PENDING'
            """,
            (outcome, scored_at_utc, realized_price, outcome_actual, prediction_id),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
