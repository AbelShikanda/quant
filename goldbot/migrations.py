"""Schema migration convention for NEW Quantment databases.

The existing trading ledger (config/storage.schema.sql) is intentionally NOT
migrated: historical rows stay exactly as written. Every new store written by
the intelligence/research/policy layers records its migrations here so the
schema version is provable.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


class MigrationError(RuntimeError):
    """Raised on checksum mismatch or failed migration."""


@dataclass(frozen=True)
class Migration:
    migration_id: str
    sql: str

    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


_MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    database_name TEXT NOT NULL,
    migration_id TEXT NOT NULL,
    applied_at_utc TEXT NOT NULL,
    application_version TEXT NOT NULL,
    checksum TEXT NOT NULL,
    PRIMARY KEY (database_name, migration_id)
)
"""


def _utc_now(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()


def _split_statements(script: str) -> list[str]:
    """Split a SQL script into complete statements (handles semicolons in text)."""
    statements: list[str] = []
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if buffer.strip() and sqlite3.complete_statement(buffer):
            statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        raise MigrationError("incomplete SQL statement in migration")
    return statements


def applied_migrations(connection: sqlite3.Connection, database_name: str) -> list[dict[str, str]]:
    """Return applied migrations (empty when the tracking table does not exist yet)."""
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if not exists:
        return []
    rows = connection.execute(
        "SELECT migration_id, applied_at_utc, application_version, checksum "
        "FROM schema_migrations WHERE database_name = ? ORDER BY migration_id",
        (database_name,),
    ).fetchall()
    return [
        {
            "migration_id": row[0],
            "applied_at_utc": row[1],
            "application_version": row[2],
            "checksum": row[3],
        }
        for row in rows
    ]


def ensure_migrations(
    connection: sqlite3.Connection,
    *,
    database_name: str,
    migrations: list[Migration],
    application_version: str,
    now: datetime | None = None,
) -> list[str]:
    """Apply pending migrations atomically and return the ids newly applied."""
    if not database_name:
        raise MigrationError("database_name is required")
    seen: set[str] = set()
    for migration in migrations:
        if migration.migration_id in seen:
            raise MigrationError(f"duplicate migration id: {migration.migration_id}")
        seen.add(migration.migration_id)

    connection.execute("BEGIN") if not connection.in_transaction else None
    connection.execute(_MIGRATIONS_TABLE)
    if connection.in_transaction:
        connection.commit()

    applied = {
        row["migration_id"]: row["checksum"]
        for row in applied_migrations(connection, database_name)
    }
    newly_applied: list[str] = []
    stamp = _utc_now(now)
    for migration in migrations:
        checksum = migration.checksum()
        if migration.migration_id in applied:
            if applied[migration.migration_id] != checksum:
                raise MigrationError(
                    f"checksum mismatch for {database_name}:{migration.migration_id}"
                )
            continue
        statements = _split_statements(migration.sql)
        connection.execute("BEGIN")
        try:
            for statement in statements:
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations "
                "(database_name, migration_id, applied_at_utc, application_version, checksum) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    database_name,
                    migration.migration_id,
                    stamp,
                    str(application_version),
                    checksum,
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        newly_applied.append(migration.migration_id)
    return newly_applied


def ensure_database(
    path: str | Path,
    *,
    database_name: str,
    migrations: list[Migration],
    application_version: str,
    now: datetime | None = None,
) -> list[str]:
    """Open (creating if needed) a SQLite database in WAL mode and migrate it."""
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        return ensure_migrations(
            connection,
            database_name=database_name,
            migrations=migrations,
            application_version=application_version,
            now=now,
        )
    finally:
        connection.close()
