"""Version registry reader (single source of truth: config/version.yaml).

This module is deliberately dependency-light: PyYAML plus stdlib only, and it
must never import trading/execution modules.
"""

from __future__ import annotations

import copy
import subprocess
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = REPO_ROOT / "config" / "version.yaml"

_CACHE: dict[str, Any] | None = None


class VersionRegistryError(RuntimeError):
    """Raised when config/version.yaml is missing or malformed."""


def load_registry(*, force: bool = False) -> dict[str, Any]:
    """Load the version registry, caching between calls."""
    global _CACHE
    if _CACHE is None or force:
        if not VERSION_FILE.exists():
            raise VersionRegistryError(f"version registry not found: {VERSION_FILE}")
        with VERSION_FILE.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        if not isinstance(data, dict) or not data.get("application"):
            raise VersionRegistryError("version registry must be a mapping with an 'application' field")
        _CACHE = data
    return copy.deepcopy(_CACHE)


def application_version() -> str:
    return str(load_registry()["application"])


def api_version() -> str:
    return str(load_registry().get("api") or "v1")


def git_commit() -> str | None:
    """Best-effort short commit sha; None when git is unavailable."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            timeout=2,
            check=False,
        )
    except Exception:  # noqa: BLE001 - git is optional metadata
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.decode("utf-8", errors="replace").strip()
    return value or None


def build_info() -> dict[str, Any]:
    """Build identity. Falls back to a labelled dev id when not stamped."""
    registry = load_registry()
    build = dict(registry.get("build") or {})
    commit = build.get("commit") or git_commit()
    stamped = bool(build.get("id"))
    build_id = build.get("id") or (f"dev-{commit}" if commit else None)
    return {
        "id": build_id,
        "timestamp_utc": build.get("timestamp_utc"),
        "commit": commit,
        "stamped": stamped,
    }


def version_payload() -> dict[str, Any]:
    """The registry as served by /api/v1/system/versions."""
    registry = load_registry()
    payload = dict(registry)
    payload["build"] = build_info()
    return payload


# Imported by goldbot/__init__.py as __version__.
APPLICATION_VERSION = application_version()
__version__ = APPLICATION_VERSION
