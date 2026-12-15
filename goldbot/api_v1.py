"""Versioned read-only API helpers (/api/v1/*).

Rules:
- Every response uses the envelope {"api": "v1", "ok": bool, "generated_at_utc": ..., "data": ...}.
- Missing data yields an honest status object, never an empty success.
- Nothing in this module writes state or imports execution/trading modules.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import services as _services
from . import version as _version

API_VERSION = "v1"


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def envelope(data: Any, *, ok: bool = True, now: datetime | None = None) -> dict[str, Any]:
    return {
        "api": API_VERSION,
        "ok": bool(ok),
        "generated_at_utc": _utc_now(now).isoformat(),
        "data": data,
    }


def error_envelope(
    message: str,
    *,
    code: str = "error",
    now: datetime | None = None,
) -> dict[str, Any]:
    return {
        "api": API_VERSION,
        "ok": False,
        "generated_at_utc": _utc_now(now).isoformat(),
        "error": {"code": code, "message": message},
    }


def versions_payload() -> dict[str, Any]:
    return _version.version_payload()


def services_payload(
    *,
    agent_status: dict[str, Any] | None = None,
    runtime_dir: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Dashboard + trading derived from live status; optional services from health files."""
    moment = _utc_now(now)
    agent = agent_status or {}
    running = bool(agent.get("running"))

    dashboard = {
        "name": "dashboard",
        "status": "OK",
        "kind": "required",
        "version": _version.application_version(),
        "heartbeat_age_seconds": 0.0,
        "reason": "this server",
    }
    trading = {
        "name": "trading",
        "status": "RUNNING" if running else "STOPPED",
        "kind": "required",
        "pid": agent.get("pid"),
        "started_at_utc": agent.get("started_at_utc"),
        "heartbeat_age_seconds": None,
        "reason": "derived from dashboard agent status",
    }
    optional = _services.read_all_services(runtime_dir=runtime_dir, now=moment)
    for item in optional:
        item.setdefault("kind", "optional")
    return {
        "services": [dashboard, trading, *optional],
        "required_order": ["dashboard", "trading"],
    }
