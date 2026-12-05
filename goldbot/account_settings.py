"""Local dashboard account/login settings.

The dashboard never logs in to MT5 and never stores an MT5 password.  It only
persists the expected demo account login and the human-confirmed broker UTC
offset that the agent uses for its guards.  The file is local runtime data and
is ignored by git.

No MT5 import, no ledger write, no scope mutation.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = ROOT / "data" / "dashboard" / "account.json"
DEFAULT_EXPECTED_LOGIN = 106806652
DEFAULT_BROKER_UTC_OFFSET_MINUTES = 120
SETTINGS_VERSION = 1

# MT5 logins are positive integers.  The upper bound is deliberately generous
# but rejects nonsense such as 10^30 from a typo.
_MAX_LOGIN = 99_999_999_999
_MIN_OFFSET = -12 * 60
_MAX_OFFSET = 14 * 60


class AccountSettingsError(ValueError):
    """Invalid account settings supplied by the operator."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_login(value: Any) -> int:
    if isinstance(value, bool):
        raise AccountSettingsError("expected_login must be a positive integer")
    text = str(value if value is not None else "").strip()
    if not text:
        raise AccountSettingsError("expected_login is required")
    try:
        login = int(text, 10)
    except (TypeError, ValueError) as exc:
        raise AccountSettingsError("expected_login must be a positive integer") from exc
    if login <= 0 or login > _MAX_LOGIN:
        raise AccountSettingsError(
            f"expected_login must be between 1 and {_MAX_LOGIN}"
        )
    return login


def _clean_offset(value: Any) -> int:
    if isinstance(value, bool):
        raise AccountSettingsError("broker_utc_offset_minutes must be an integer")
    text = str(value if value is not None else "").strip()
    if not text:
        raise AccountSettingsError("broker_utc_offset_minutes is required")
    try:
        offset = int(text, 10)
    except (TypeError, ValueError) as exc:
        raise AccountSettingsError(
            "broker_utc_offset_minutes must be an integer"
        ) from exc
    if offset < _MIN_OFFSET or offset > _MAX_OFFSET:
        raise AccountSettingsError(
            f"broker_utc_offset_minutes must be between {_MIN_OFFSET} and {_MAX_OFFSET}"
        )
    return offset


def _defaults(path: Path) -> dict[str, Any]:
    return {
        "version": SETTINGS_VERSION,
        "expected_login": DEFAULT_EXPECTED_LOGIN,
        "broker_utc_offset_minutes": DEFAULT_BROKER_UTC_OFFSET_MINUTES,
        "updated_at_utc": None,
        "source": "default",
        "path": str(path),
        "saved_at_utc": None,
        "error": None,
    }


def load_account_settings(path: str | Path | None = None) -> dict[str, Any]:
    """Load persisted settings, falling back to defaults on any bad file.

    A malformed or partially written file must not take the dashboard down.  The
    returned ``error`` explains why the fallback was used, and ``source`` says
    whether the values came from the saved file or the defaults.
    """
    settings_path = Path(path) if path else DEFAULT_SETTINGS_PATH
    result = _defaults(settings_path)
    if not settings_path.exists():
        return result
    try:
        raw = json.loads(settings_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise AccountSettingsError("settings file must contain a JSON object")
        result["expected_login"] = _clean_login(raw.get("expected_login"))
        result["broker_utc_offset_minutes"] = _clean_offset(
            raw.get("broker_utc_offset_minutes")
        )
        result["updated_at_utc"] = (
            str(raw.get("updated_at_utc")) if raw.get("updated_at_utc") else None
        )
        result["saved_at_utc"] = result["updated_at_utc"]
        result["source"] = "saved"
    except Exception as exc:  # noqa: BLE001 - a bad local file must not crash the UI
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def save_account_settings(
    payload: dict[str, Any],
    *,
    path: str | Path,
) -> dict[str, Any]:
    """Validate and atomically persist the account/login settings."""
    settings_path = Path(path)
    login = _clean_login(payload.get("expected_login"))
    offset = _clean_offset(payload.get("broker_utc_offset_minutes"))
    now = _utc_now()
    data = {
        "version": SETTINGS_VERSION,
        "expected_login": login,
        "broker_utc_offset_minutes": offset,
        "updated_at_utc": now,
    }
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = settings_path.with_name(settings_path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, settings_path)
    return {
        **data,
        "source": "saved",
        "path": str(settings_path),
        "saved_at_utc": now,
        "error": None,
    }


def resolve_account_settings(
    *,
    expected_login: int | None = None,
    broker_utc_offset_minutes: int | None = None,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Apply launcher flags over saved settings.

    Explicit CLI flags win for this run.  Anything not supplied on the command
    line comes from the saved file, then from the built-in defaults.
    """
    settings = load_account_settings(path)
    source = str(settings.get("source") or "default")
    if expected_login is not None:
        settings["expected_login"] = _clean_login(expected_login)
        source = "cli"
    if broker_utc_offset_minutes is not None:
        settings["broker_utc_offset_minutes"] = _clean_offset(
            broker_utc_offset_minutes
        )
        source = "cli"
    settings["source"] = source
    return settings
