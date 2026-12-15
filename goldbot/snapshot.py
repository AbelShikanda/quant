"""Point-in-time feature snapshot provider (non-trading, read-only on the ledger).

The snapshot copies the values the strategy already recorded (snapshot row +
latest strategy decision) into a small, bounded, versioned artefact that
optional intelligence/research services and the UI can read without touching
the trading ledger or re-computing indicators.

Rules:
- The trading ledger is opened read-only (mode=ro, query_only). It is never written.
- Values are never recomputed or inferred here: they are copied from persisted rows.
- Timeframes the data layer does not collect (H1/D1) are reported UNAVAILABLE.
- The snapshot store is a separate SQLite file with schema migrations.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .migrations import Migration, ensure_database
from .version import REPO_ROOT, application_version

FEATURE_SCHEMA = 1
DEFAULT_FRESH_AFTER_SECONDS = 90.0
DEFAULT_LEDGER = REPO_ROOT / "reports" / "demo.execution.ledger.sqlite"
DEFAULT_STORE_REL = Path("data") / "intelligence" / "snapshots.sqlite"

SNAPSHOT_MIGRATIONS: list[Migration] = [
    Migration(
        "0001_feature_snapshots",
        """
CREATE TABLE IF NOT EXISTS feature_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    bar_time_utc TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    scope_version INTEGER,
    manifest_hash TEXT,
    feature_schema INTEGER NOT NULL,
    features_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feature_snapshots_bar
    ON feature_snapshots(bar_time_utc DESC);
CREATE INDEX IF NOT EXISTS idx_feature_snapshots_created
    ON feature_snapshots(created_at_utc DESC);
""",
    )
]

# Timeframes the existing data layer collects (data.py::_TIMEFRAMES = M15, H4).
_COLLECTED_TIMEFRAMES = {"M15", "H4"}
_UNAVAILABLE_REASON = "not collected by the data layer (M15 and H4 only)"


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


def _json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def default_store_path() -> Path:
    override = os.environ.get("QUANTMENT_SNAPSHOT_STORE")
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


def _timeframe_status(name: str, configured: str | None) -> dict[str, Any]:
    collected = name.upper() in _COLLECTED_TIMEFRAMES
    if name.upper() == str(configured or "").upper():
        role = "execution" if name.upper() == "M15" else "context"
    else:
        role = "context" if name.upper() in {"H4", "H1", "D1"} else "auxiliary"
    if not collected:
        return {"role": role, "status": "UNAVAILABLE", "reason": _UNAVAILABLE_REASON}
    if name.upper() == str(configured or "").upper():
        return {"role": role, "status": "AVAILABLE", "reason": None}
    return {"role": role, "status": "NOT_CONFIGURED", "reason": "not configured for this scope"}


def _build_features(
    snapshot_row: sqlite3.Row,
    decision_row: sqlite3.Row | None,
) -> dict[str, Any]:
    market_raw = _json_dict(snapshot_row["market_json"])
    # Whitelist only market-observation fields; never copy account/risk/terminal state.
    market = {
        key: market_raw[key]
        for key in ("spread", "symbol_tick", "session")
        if key in market_raw
    }
    execution_bar = str(snapshot_row["execution_bar"] or "")
    context_bar = str(snapshot_row["context_bar"] or "")
    decision = None
    if decision_row is not None:
        decision = {
            "decision_id": decision_row["decision_id"],
            "as_of_utc": decision_row["as_of_utc"],
            "decision_type": decision_row["decision_type"],
            "side": decision_row["side"],
        }
    return {
        "feature_schema": FEATURE_SCHEMA,
        "symbol": snapshot_row["symbol"],
        "execution_bar": execution_bar,
        "context_bar": context_bar,
        "point_in_time": {
            "captured_at_utc": snapshot_row["captured_at_utc"],
            "as_of_utc": (decision or {}).get("as_of_utc"),
        },
        "market": market,
        "timeframes": {
            "M15": _timeframe_status("M15", execution_bar),
            "H4": _timeframe_status("H4", context_bar),
            "H1": _timeframe_status("H1", None),
            "D1": _timeframe_status("D1", None),
        },
        "fundamentals": _json_dict(snapshot_row["fundamentals_json"]),
        "technicals": _json_dict(snapshot_row["technicals_json"]),
        "fusion": _json_dict(snapshot_row["fusion_json"]),
        "overseer": _json_dict(snapshot_row["overseer_json"]),
        "source_versions": _json_dict(snapshot_row["source_versions_json"]),
        "data_quality": _json_dict(snapshot_row["data_quality_json"]),
        "decision": decision,
    }


def capture_snapshot(
    ledger_path: str | Path = DEFAULT_LEDGER,
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Copy the newest ledger snapshot into the feature store. Returns None if no source row."""
    ledger = Path(ledger_path)
    if not ledger.exists():
        return None
    connection = _connect_read_only(ledger)
    try:
        snapshot_row = connection.execute(
            """
            SELECT snapshot_id, scope_id, scope_version, captured_at_utc, symbol,
                   execution_bar, context_bar, market_json, fundamentals_json,
                   technicals_json, fusion_json, overseer_json,
                   source_versions_json, data_quality_json
            FROM snapshots
            ORDER BY captured_at_utc DESC, rowid DESC
            LIMIT 1
            """
        ).fetchone()
        if snapshot_row is None:
            return None
        decision_row = connection.execute(
            """
            SELECT decision_id, as_of_utc, decision_type, side
            FROM strategy_decisions
            ORDER BY as_of_utc DESC, rowid DESC
            LIMIT 1
            """
        ).fetchone()
        manifest_row = connection.execute(
            """
            SELECT manifest_hash
            FROM strategy_runs
            WHERE scope_id = ?
            ORDER BY started_at_utc DESC, rowid DESC
            LIMIT 1
            """,
            (snapshot_row["scope_id"],),
        ).fetchone()
    finally:
        connection.close()
    manifest_hash = manifest_row["manifest_hash"] if manifest_row is not None else None

    moment = _utc_now(now)
    features = _build_features(snapshot_row, decision_row)
    snapshot_id = f"{snapshot_row['scope_id']}:{snapshot_row['captured_at_utc']}"
    store = Path(store_path) if store_path is not None else default_store_path()
    ensure_database(
        store,
        database_name="snapshots",
        migrations=SNAPSHOT_MIGRATIONS,
        application_version=application_version(),
    )
    connection = sqlite3.connect(str(store), isolation_level=None)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN")
        connection.execute(
            """
            INSERT INTO feature_snapshots
                (snapshot_id, bar_time_utc, created_at_utc, scope_id, scope_version,
                 manifest_hash, feature_schema, features_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                created_at_utc = excluded.created_at_utc,
                feature_schema = excluded.feature_schema,
                features_json = excluded.features_json
            """,
            (
                snapshot_id,
                str(snapshot_row["captured_at_utc"]),
                moment.isoformat(),
                str(snapshot_row["scope_id"]),
                snapshot_row["scope_version"],
                manifest_hash,
                FEATURE_SCHEMA,
                json.dumps(features, sort_keys=True, separators=(",", ":")),
            ),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return {
        "snapshot_id": snapshot_id,
        "bar_time_utc": str(snapshot_row["captured_at_utc"]),
        "created_at_utc": moment.isoformat(),
        "scope_id": str(snapshot_row["scope_id"]),
        "scope_version": snapshot_row["scope_version"],
        "manifest_hash": manifest_hash,
        "feature_schema": FEATURE_SCHEMA,
        "features": features,
    }


def read_latest_snapshot(
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
    fresh_after_seconds: float = DEFAULT_FRESH_AFTER_SECONDS,
) -> dict[str, Any]:
    """Read the newest feature snapshot with honest freshness states."""
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": "snapshot store not found; snapshot provider has not run",
            "age_seconds": None,
            "fresh_after_seconds": float(fresh_after_seconds),
            "snapshot": None,
        }
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error as exc:
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": f"snapshot store unreadable: {type(exc).__name__}: {exc}",
            "age_seconds": None,
            "fresh_after_seconds": float(fresh_after_seconds),
            "snapshot": None,
        }
    try:
        row = connection.execute(
            """
            SELECT snapshot_id, bar_time_utc, created_at_utc, scope_id, scope_version,
                   manifest_hash, feature_schema, features_json
            FROM feature_snapshots
            ORDER BY created_at_utc DESC, bar_time_utc DESC
            LIMIT 1
            """
        ).fetchone()
    except sqlite3.Error as exc:
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": f"snapshot store unreadable: {type(exc).__name__}: {exc}",
            "age_seconds": None,
            "fresh_after_seconds": float(fresh_after_seconds),
            "snapshot": None,
        }
    finally:
        connection.close()
    if row is None:
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": "no snapshots captured yet",
            "age_seconds": None,
            "fresh_after_seconds": float(fresh_after_seconds),
            "snapshot": None,
        }
    moment = _utc_now(now)
    created = _parse_dt(row["created_at_utc"])
    age = max(0.0, (moment - created).total_seconds()) if created is not None else None
    freshness = "STALE"
    if age is not None and age <= float(fresh_after_seconds):
        freshness = "FRESH"
    if row["feature_schema"] != FEATURE_SCHEMA:
        return {
            "status": "incompatible",
            "freshness": freshness,
            "reason": f"INCOMPATIBLE_SNAPSHOT: feature_schema {row['feature_schema']} != {FEATURE_SCHEMA}",
            "age_seconds": age,
            "fresh_after_seconds": float(fresh_after_seconds),
            "snapshot": None,
        }
    return {
        "status": "ok",
        "freshness": freshness,
        "reason": None,
        "age_seconds": age,
        "fresh_after_seconds": float(fresh_after_seconds),
        "snapshot": {
            "snapshot_id": row["snapshot_id"],
            "bar_time_utc": row["bar_time_utc"],
            "created_at_utc": row["created_at_utc"],
            "scope_id": row["scope_id"],
            "scope_version": row["scope_version"],
            "manifest_hash": row["manifest_hash"],
            "feature_schema": row["feature_schema"],
            "features": _json_dict(row["features_json"]),
        },
    }


def snapshot_api_payload(
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Payload for GET /api/v1/market/snapshot."""
    return read_latest_snapshot(store_path, now=now)


def _cmd_capture(args: argparse.Namespace) -> int:
    result = capture_snapshot(args.ledger, args.store)
    if result is None:
        print("no snapshot row to capture (ledger missing or empty)")
        return 1
    print(json.dumps({
        "snapshot_id": result["snapshot_id"],
        "bar_time_utc": result["bar_time_utc"],
        "feature_schema": result["feature_schema"],
    }))
    return 0


def _cmd_latest(args: argparse.Namespace) -> int:
    payload = read_latest_snapshot(args.store)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _cmd_watch(args: argparse.Namespace) -> int:
    interval = max(1.0, float(args.interval_seconds))
    iterations = 0
    while True:
        try:
            capture_snapshot(args.ledger, args.store)
        except Exception as exc:  # noqa: BLE001 - a watcher must report, not die
            print(f"[snapshot-watch] capture failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        iterations += 1
        if args.max_iterations and iterations >= args.max_iterations:
            return 0
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m goldbot.snapshot")
    sub = parser.add_subparsers(dest="command", required=True)
    capture = sub.add_parser("capture", help="copy newest ledger snapshot into the feature store")
    capture.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    capture.add_argument("--store", default=None)
    capture.set_defaults(func=_cmd_capture)
    latest = sub.add_parser("latest", help="print the newest feature snapshot")
    latest.add_argument("--store", default=None)
    latest.set_defaults(func=_cmd_latest)
    watch = sub.add_parser("watch", help="continuously capture the newest snapshot")
    watch.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    watch.add_argument("--store", default=None)
    watch.add_argument("--interval-seconds", type=float, default=15.0)
    watch.add_argument("--max-iterations", type=int, default=0)
    watch.set_defaults(func=_cmd_watch)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
