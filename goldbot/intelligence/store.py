"""Intelligence assessment store (separate SQLite DB, append-only, read-only readers)."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..migrations import Migration, ensure_database
from ..version import REPO_ROOT, application_version

DEFAULT_STORE_REL = Path("data") / "intelligence" / "intelligence.sqlite"

INTELLIGENCE_SCHEMA = 1

INTELLIGENCE_MIGRATIONS: list[Migration] = [
    Migration(
        "0001_assessments",
        """
CREATE TABLE IF NOT EXISTS assessments (
    assessment_id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL,
    provider TEXT,
    model_id TEXT,
    prompt_version TEXT NOT NULL,
    intelligence_schema INTEGER NOT NULL,
    status TEXT NOT NULL,
    summary TEXT,
    factors_json TEXT NOT NULL,
    disagreements_json TEXT NOT NULL,
    reason TEXT,
    latency_ms REAL
);
CREATE INDEX IF NOT EXISTS idx_assessments_snapshot
    ON assessments(snapshot_id, created_at_utc DESC);
CREATE INDEX IF NOT EXISTS idx_assessments_created
    ON assessments(created_at_utc DESC);
""",
    )
]


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def default_store_path() -> Path:
    override = os.environ.get("QUANTMENT_INTELLIGENCE_STORE")
    if override:
        return Path(override)
    return REPO_ROOT / DEFAULT_STORE_REL


def _json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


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
        database_name="intelligence",
        migrations=INTELLIGENCE_MIGRATIONS,
        application_version=application_version(),
    )
    return store


def record_assessment(
    store_path: str | Path | None,
    *,
    assessment_id: str,
    snapshot_id: str,
    created_at_utc: str,
    expires_at_utc: str,
    provider: str | None,
    model_id: str | None,
    prompt_version: str,
    status: str,
    summary: str | None,
    factors: list[dict[str, Any]],
    disagreements: list[Any],
    reason: str | None = None,
    latency_ms: float | None = None,
) -> dict[str, Any]:
    """Append one assessment row. Assessments are immutable once written."""
    store = ensure_store(store_path)
    connection = sqlite3.connect(str(store), isolation_level=None)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN")
        connection.execute(
            """
            INSERT INTO assessments
                (assessment_id, snapshot_id, created_at_utc, expires_at_utc,
                 provider, model_id, prompt_version, intelligence_schema, status,
                 summary, factors_json, disagreements_json, reason, latency_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assessment_id,
                snapshot_id,
                created_at_utc,
                expires_at_utc,
                provider,
                model_id,
                prompt_version,
                INTELLIGENCE_SCHEMA,
                status,
                summary,
                json.dumps(factors, sort_keys=True, separators=(",", ":")),
                json.dumps(disagreements, sort_keys=True, separators=(",", ":")),
                reason,
                latency_ms,
            ),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return {
        "assessment_id": assessment_id,
        "snapshot_id": snapshot_id,
        "created_at_utc": created_at_utc,
        "expires_at_utc": expires_at_utc,
        "provider": provider,
        "model_id": model_id,
        "prompt_version": prompt_version,
        "intelligence_schema": INTELLIGENCE_SCHEMA,
        "status": status,
        "summary": summary,
        "factors": factors,
        "disagreements": disagreements,
        "reason": reason,
        "latency_ms": latency_ms,
    }


def _row_to_assessment(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "assessment_id": row["assessment_id"],
        "snapshot_id": row["snapshot_id"],
        "created_at_utc": row["created_at_utc"],
        "expires_at_utc": row["expires_at_utc"],
        "provider": row["provider"],
        "model_id": row["model_id"],
        "prompt_version": row["prompt_version"],
        "intelligence_schema": row["intelligence_schema"],
        "status": row["status"],
        "summary": row["summary"],
        "factors": _json_list(row["factors_json"]),
        "disagreements": _json_list(row["disagreements_json"]),
        "reason": row["reason"],
        "latency_ms": row["latency_ms"],
    }


def fetch_latest(store_path: str | Path | None = None) -> dict[str, Any] | None:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return None
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return None
    try:
        row = connection.execute(
            "SELECT * FROM assessments ORDER BY created_at_utc DESC, rowid DESC LIMIT 1"
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    return _row_to_assessment(row) if row is not None else None


def fetch_for_snapshot(
    store_path: str | Path | None,
    snapshot_id: str,
    *,
    status: str = "OK",
) -> dict[str, Any] | None:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return None
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return None
    try:
        row = connection.execute(
            "SELECT * FROM assessments WHERE snapshot_id = ? AND status = ? "
            "ORDER BY created_at_utc DESC, rowid DESC LIMIT 1",
            (snapshot_id, status),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    return _row_to_assessment(row) if row is not None else None


def list_assessments(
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
            "SELECT * FROM assessments ORDER BY created_at_utc DESC, rowid DESC LIMIT ?",
            (bounded,),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [_row_to_assessment(row) for row in rows]
