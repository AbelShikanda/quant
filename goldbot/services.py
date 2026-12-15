"""Service health-file convention for optional Quantment services.

Each optional service (intelligence, research, ...) writes a small JSON file to
runtime/services/<name>.json. Absence of the file means NOT CONFIGURED; a stale
heartbeat means STALE. Nothing here ever guesses a service is healthy.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNTIME_DIR = REPO_ROOT / "runtime" / "services"

SERVICE_STALE_AFTER_SECONDS = 30.0
KNOWN_OPTIONAL_SERVICES = ("intelligence", "prediction", "research")
_NAME_RE = re.compile(r"^[a-z0-9_]+$")


class ServiceNameError(ValueError):
    """Raised for unsafe service names (path traversal attempts)."""


def default_runtime_dir() -> Path:
    return DEFAULT_RUNTIME_DIR


def service_file_path(name: str, runtime_dir: str | Path | None = None) -> Path:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ServiceNameError(f"invalid service name: {name!r}")
    base = Path(runtime_dir) if runtime_dir is not None else default_runtime_dir()
    return base / f"{name}.json"


def _iso(value: datetime | None = None) -> str:
    moment = value or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()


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


def write_service_health(
    name: str,
    *,
    status: str = "OK",
    version: str | None = None,
    detail: Any = None,
    pid: int | None = None,
    started_at_utc: str | datetime | None = None,
    runtime_dir: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically write a health heartbeat and return the payload."""
    path = service_file_path(name, runtime_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    moment = now or datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "name": name,
        "status": str(status),
        "pid": int(pid) if pid is not None else os.getpid(),
        "started_at_utc": (
            _iso(started_at_utc)
            if isinstance(started_at_utc, datetime)
            else (started_at_utc or _iso(moment))
        ),
        "heartbeat_at_utc": _iso(moment),
        "version": version,
        "detail": detail,
    }
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
    return payload


def read_service_health(
    name: str,
    *,
    runtime_dir: str | Path | None = None,
    now: datetime | None = None,
    stale_after_seconds: float = SERVICE_STALE_AFTER_SECONDS,
) -> dict[str, Any]:
    """Read a service heartbeat and classify its freshness honestly."""
    path = service_file_path(name, runtime_dir)
    if not path.exists():
        return {
            "name": name,
            "status": "NOT_CONFIGURED",
            "reason": "service health file not found",
            "heartbeat_at_utc": None,
            "heartbeat_age_seconds": None,
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("health file must be a JSON object")
    except Exception as exc:  # noqa: BLE001 - corrupt health file is reported, not fatal
        return {
            "name": name,
            "status": "ERROR",
            "reason": f"unreadable service health file: {type(exc).__name__}: {exc}",
            "heartbeat_at_utc": None,
            "heartbeat_age_seconds": None,
        }

    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    heartbeat = _parse_dt(payload.get("heartbeat_at_utc"))
    age = max(0.0, (moment - heartbeat).total_seconds()) if heartbeat is not None else None
    result = dict(payload)
    result["name"] = name
    result["heartbeat_age_seconds"] = age
    if age is None:
        result["reported_status"] = payload.get("status")
        result["status"] = "ERROR"
        result["reason"] = "heartbeat_at_utc missing or unparseable"
    elif age > float(stale_after_seconds):
        result["reported_status"] = payload.get("status")
        result["status"] = "STALE"
        result["reason"] = f"heartbeat {age:.0f}s old (limit {float(stale_after_seconds):.0f}s)"
    else:
        result.setdefault("status", "OK")
        result.setdefault("reason", None)
    return result


def read_all_services(
    *,
    names: tuple[str, ...] = KNOWN_OPTIONAL_SERVICES,
    runtime_dir: str | Path | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    timed = now or datetime.now(timezone.utc)
    return [
        read_service_health(name, runtime_dir=runtime_dir, now=timed)
        for name in names
    ]
