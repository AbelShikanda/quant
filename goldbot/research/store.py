"""Research run store: immutable, deterministic run ids, reproducible artefacts."""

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

RESEARCH_SCHEMA = 1
DEFAULT_STORE_REL = Path("data") / "research" / "research.sqlite"

RESEARCH_MIGRATIONS: list[Migration] = [
    Migration(
        "0001_research_runs",
        """
CREATE TABLE IF NOT EXISTS research_runs (
    run_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    analysis TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    spec_hash TEXT NOT NULL,
    data_fingerprint TEXT NOT NULL,
    as_of_utc TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    artifact_json TEXT NOT NULL,
    application_version TEXT NOT NULL,
    research_schema INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_research_runs_created
    ON research_runs(created_at_utc DESC);
CREATE INDEX IF NOT EXISTS idx_research_runs_analysis
    ON research_runs(analysis, created_at_utc DESC);
""",
    )
]


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def default_store_path() -> Path:
    override = os.environ.get("QUANTMENT_RESEARCH_STORE")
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
        database_name="research",
        migrations=RESEARCH_MIGRATIONS,
        application_version=application_version(),
    )
    return store


def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "run_id": row["run_id"],
        "created_at_utc": row["created_at_utc"],
        "analysis": row["analysis"],
        "spec": json.loads(row["spec_json"]),
        "spec_hash": row["spec_hash"],
        "data_fingerprint": row["data_fingerprint"],
        "as_of_utc": row["as_of_utc"],
        "status": row["status"],
        "summary": row["summary"],
        "artifact": json.loads(row["artifact_json"]),
        "application_version": row["application_version"],
        "research_schema": row["research_schema"],
    }


def get_run(run_id: str, store_path: str | Path | None = None) -> dict[str, Any] | None:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return None
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return None
    try:
        row = connection.execute(
            "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    return _row_to_run(row) if row is not None else None


def list_runs(
    store_path: str | Path | None = None,
    *,
    limit: int = 20,
    analysis: str | None = None,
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
        if analysis:
            rows = connection.execute(
                "SELECT * FROM research_runs WHERE analysis = ? "
                "ORDER BY created_at_utc DESC, rowid DESC LIMIT ?",
                (analysis, bounded),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM research_runs ORDER BY created_at_utc DESC, rowid DESC LIMIT ?",
                (bounded,),
            ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [_row_to_run(row) for row in rows]


def record_run(
    store_path: str | Path | None,
    *,
    run_id: str,
    created_at_utc: str,
    analysis: str,
    spec: dict[str, Any],
    spec_hash: str,
    data_fingerprint: str,
    as_of_utc: str,
    status: str,
    summary: str,
    artifact: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Insert an immutable run; identical run_id returns the existing row (reproducible)."""
    store = ensure_store(store_path)
    connection = sqlite3.connect(str(store), isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if existing is not None:
            connection.execute("COMMIT")
            return _row_to_run(existing), False
        connection.execute(
            """
            INSERT INTO research_runs
                (run_id, created_at_utc, analysis, spec_json, spec_hash, data_fingerprint,
                 as_of_utc, status, summary, artifact_json, application_version, research_schema)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                created_at_utc,
                analysis,
                json.dumps(spec, sort_keys=True, separators=(",", ":")),
                spec_hash,
                data_fingerprint,
                as_of_utc,
                status,
                summary,
                json.dumps(artifact, sort_keys=True, separators=(",", ":"), default=str),
                application_version(),
                RESEARCH_SCHEMA,
            ),
        )
        connection.execute("COMMIT")
        row = connection.execute(
            "SELECT * FROM research_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return _row_to_run(row), True


def runs_api_payload(
    store_path: str | Path | None = None,
    *,
    limit: int = 20,
    analysis: str | None = None,
) -> dict[str, Any]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return {
            "status": "unavailable",
            "reason": "NOT_CONFIGURED: research store not found; research worker has not run",
            "runs": [],
        }
    rows = list_runs(store, limit=limit, analysis=analysis)
    return {"status": "ok", "runs": rows}


def run_api_payload(run_id: str, store_path: str | Path | None = None) -> dict[str, Any]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return {
            "status": "unavailable",
            "reason": "NOT_CONFIGURED: research store not found",
            "run": None,
        }
    run = get_run(run_id, store)
    if run is None:
        return {"status": "not_found", "reason": f"research run {run_id!r} not found", "run": None}
    return {"status": "ok", "reason": None, "run": run}
