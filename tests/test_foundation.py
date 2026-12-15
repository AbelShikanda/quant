"""Phase 1 foundation tests: version registry, /api/v1 system endpoints, services, migrations."""

from __future__ import annotations

import json
import sqlite3
import threading
import tomllib
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import goldbot
from goldbot import api_v1, services, version
from goldbot.live_dashboard import make_server
from goldbot.migrations import Migration, MigrationError, applied_migrations, ensure_database, ensure_migrations

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "config" / "storage.schema.sql"


def _populate_ledger(path: Path) -> None:
    from tests.test_live_dashboard import _populate_ledger as populate

    populate(path, finished=False, mode="demo_live")


def test_application_version_is_sourced_from_registry() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    registry = version.load_registry()
    assert registry["application"] == "0.2.0"
    assert goldbot.__version__ == registry["application"]
    assert pyproject["project"]["version"] == registry["application"]


def test_registry_has_required_keys_and_honest_nulls() -> None:
    registry = version.load_registry()
    for key in (
        "application",
        "api",
        "manifest",
        "scope",
        "feature_schema",
        "intelligence_schema",
        "prediction_schema",
        "research_schema",
        "policy",
        "policy_schema",
        "database_schema",
        "prompt",
        "models",
        "build",
        "pages",
    ):
        assert key in registry, key
    assert registry["api"] == "v1"
    assert registry["scope"] == "gold.v1"
    # Nothing claims to be built/configured when it has not been stamped or verified.
    assert registry["pages"]["url"] is None
    build = version.build_info()
    assert build["id"]
    assert build["stamped"] is False  # dev checkout, not a packaged build


def test_registry_malformed_file_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = tmp_path / "version.yaml"
    bad.write_text("api: v1\n", encoding="utf-8")
    monkeypatch.setattr(version, "VERSION_FILE", bad)
    monkeypatch.setattr(version, "_CACHE", None)
    with pytest.raises(version.VersionRegistryError):
        version.load_registry(force=True)
    monkeypatch.setattr(version, "_CACHE", None)


def test_api_v1_error_envelope_shape() -> None:
    payload = api_v1.error_envelope("boom", code="test_error")
    assert payload["api"] == "v1"
    assert payload["ok"] is False
    assert payload["error"] == {"code": "test_error", "message": "boom"}
    ok_payload = api_v1.envelope({"x": 1})
    assert ok_payload["api"] == "v1"
    assert ok_payload["ok"] is True
    assert ok_payload["data"] == {"x": 1}


def test_live_server_serves_v1_system_versions_and_services(tmp_path: Path) -> None:
    path = tmp_path / "server.sqlite"
    _populate_ledger(path)
    server = make_server(ledger_path=path, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/system/versions", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert payload["api"] == "v1"
            assert payload["ok"] is True
            assert payload["data"]["application"] == goldbot.__version__
            assert payload["data"]["api"] == "v1"
            assert payload["data"]["build"]["id"]

        with urllib.request.urlopen(base + "/api/v1/system/services", timeout=5) as response:
            services_payload = json.loads(response.read().decode("utf-8"))
            assert services_payload["ok"] is True
            by_name = {item["name"]: item for item in services_payload["data"]["services"]}
            assert by_name["dashboard"]["status"] == "OK"
            assert by_name["trading"]["status"] in {"RUNNING", "STOPPED"}
            # Optional services have no health file in the repo runtime dir yet: honest state.
            assert by_name["intelligence"]["status"] in {"NOT_CONFIGURED", "STALE", "OK"}

        with urllib.request.urlopen(base + "/api/state", timeout=5) as response:
            state = json.loads(response.read().decode("utf-8"))["state"]
            assert state["version"] == goldbot.__version__
            assert state["build"]["id"]
            assert state["version"] and state["build"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_service_health_lifecycle_and_errors(tmp_path: Path) -> None:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    runtime = tmp_path / "services"

    missing = services.read_service_health("intelligence", runtime_dir=runtime, now=now)
    assert missing["status"] == "NOT_CONFIGURED"
    assert missing["reason"]

    services.write_service_health(
        "intelligence",
        status="OK",
        version="0.2.0",
        detail={"model": None},
        runtime_dir=runtime,
        now=now,
    )
    fresh = services.read_service_health(
        "intelligence", runtime_dir=runtime, now=now + timedelta(seconds=5)
    )
    assert fresh["status"] == "OK"
    assert fresh["heartbeat_age_seconds"] == 5
    assert fresh["reported_status"] if "reported_status" in fresh else fresh["status"] == "OK"

    stale = services.read_service_health(
        "intelligence", runtime_dir=runtime, now=now + timedelta(seconds=120)
    )
    assert stale["status"] == "STALE"
    assert stale["reported_status"] == "OK"
    assert "heartbeat" in stale["reason"]

    services.write_service_health("research", runtime_dir=runtime, now=now)
    (runtime / "research.json").write_text("{not json", encoding="utf-8")
    broken = services.read_service_health("research", runtime_dir=runtime, now=now)
    assert broken["status"] == "ERROR"

    with pytest.raises(services.ServiceNameError):
        services.service_file_path("../escape", runtime_dir=runtime)


MIGRATIONS = [
    Migration("0001_init", "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);"),
    Migration(
        "0002_notes",
        "ALTER TABLE items ADD COLUMN note TEXT;\nCREATE INDEX idx_items_name ON items(name);\n",
    ),
]


def test_migrations_apply_once_and_are_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "new.sqlite"
    applied = ensure_database(
        db,
        database_name="intelligence",
        migrations=MIGRATIONS,
        application_version="0.2.0",
        now=datetime(2026, 12, 15, tzinfo=timezone.utc),
    )
    assert applied == ["0001_init", "0002_notes"]

    second = ensure_database(
        db,
        database_name="intelligence",
        migrations=MIGRATIONS,
        application_version="0.2.0",
    )
    assert second == []

    connection = sqlite3.connect(db)
    try:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        rows = applied_migrations(connection, "intelligence")
        assert [row["migration_id"] for row in rows] == ["0001_init", "0002_notes"]
        assert all(row["application_version"] == "0.2.0" for row in rows)
        connection.execute("INSERT INTO items (name, note) VALUES ('gold', 'ok')")
        assert connection.execute("SELECT name FROM items").fetchone()[0] == "gold"
    finally:
        connection.close()


def test_migration_checksum_mismatch_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "mismatch.sqlite"
    ensure_database(
        db,
        database_name="research",
        migrations=MIGRATIONS,
        application_version="0.2.0",
    )
    tampered = [Migration("0001_init", "CREATE TABLE items (id INTEGER PRIMARY KEY);")]
    with pytest.raises(MigrationError, match="checksum mismatch"):
        ensure_database(
            db,
            database_name="research",
            migrations=tampered,
            application_version="0.2.0",
        )


def test_ensure_migrations_requires_unique_ids() -> None:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    try:
        with pytest.raises(MigrationError, match="duplicate migration id"):
            ensure_migrations(
                connection,
                database_name="dup",
                migrations=[Migration("0001", "CREATE TABLE a (x INT);"), Migration("0001", "CREATE TABLE b (x INT);")],
                application_version="0.2.0",
            )
    finally:
        connection.close()
