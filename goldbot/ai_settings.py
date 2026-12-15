"""Local AI-integration settings store (advisory configuration only).

The dashboard Settings page writes here through a loopback-only JSON route. The
model gateway reads the saved values as a fallback when the corresponding
environment variable is not set; explicit environment variables always win, so
deployment/process configuration remains authoritative and tests stay isolated.

Security rules:
- the API key is stored only in the local JSON file under ``data/dashboard/``
  (gitignored) and is never returned by any API/UI/health/governance payload;
- updates are atomic (temp file + replace), file permissions are restricted where
  supported;
- no execution/risk/scope field is accepted here.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SETTINGS_REL = Path("data") / "dashboard" / "ai_settings.json"
PROVIDERS = ("none", "openai_compatible")
MAX_API_KEY_LENGTH = 4096
_FIELDS = {
    "provider",
    "base_url",
    "model",
    "api_key",
    "clear_api_key",
    "timeout_seconds",
    "max_retries",
    "daily_request_budget",
}
_ENV_MAP = {
    "provider": "QUANTMENT_LLM_PROVIDER",
    "base_url": "QUANTMENT_LLM_BASE_URL",
    "api_key": "QUANTMENT_LLM_API_KEY",
    "model": "QUANTMENT_LLM_MODEL",
    "timeout_seconds": "QUANTMENT_LLM_TIMEOUT_SECONDS",
    "max_retries": "QUANTMENT_LLM_MAX_RETRIES",
    "daily_request_budget": "QUANTMENT_LLM_DAILY_BUDGET",
}
DEFAULTS: dict[str, Any] = {
    "provider": "none",
    "base_url": None,
    "model": None,
    "api_key": None,
    "timeout_seconds": 20.0,
    "max_retries": 1,
    "daily_request_budget": 50,
}
_KILL_SWITCH = REPO_ROOT / "runtime" / "intelligence.disabled"


class SettingsError(ValueError):
    """Invalid AI settings payload."""


def settings_path() -> Path:
    override = os.environ.get("QUANTMENT_AI_SETTINGS_PATH")
    if override:
        return Path(override)
    return REPO_ROOT / DEFAULT_SETTINGS_REL


def _clean_text(value: Any, *, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise SettingsError(f"{field} must be a string")
    text = value.strip()
    if not text:
        return None
    if len(text) > max_length:
        raise SettingsError(f"{field} is too long")
    return text


def _valid_url(value: str | None) -> bool:
    if not value:
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def load_saved() -> dict[str, Any]:
    """Load the saved file; return only known keys, ignoring corrupt files."""
    path = settings_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    saved: dict[str, Any] = {}
    for key in ("provider", "base_url", "model", "api_key"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            saved[key] = value.strip()
    if "provider" in saved and saved["provider"] not in PROVIDERS:
        saved.pop("provider", None)
    for key in ("timeout_seconds", "max_retries", "daily_request_budget"):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            saved[key] = value
    return saved


def _env_value(key: str) -> str | None:
    value = os.environ.get(_ENV_MAP[key])
    if value is None:
        return None
    value = value.strip()
    return value or None


def effective_settings() -> dict[str, Any]:
    """Merge environment (higher priority) over saved file over defaults."""
    saved = load_saved()
    result = dict(DEFAULTS)
    for key in ("provider", "base_url", "model", "api_key"):
        env_value = _env_value(key)
        if env_value is not None:
            result[key] = env_value
        elif key in saved:
            result[key] = saved[key]
    if isinstance(result.get("provider"), str):
        result["provider"] = result["provider"].strip().lower()
    if result.get("provider") not in PROVIDERS:
        result["provider"] = "none"
    for key, cast in (
        ("timeout_seconds", float),
        ("max_retries", int),
        ("daily_request_budget", int),
    ):
        env_value = _env_value(key)
        raw_value = env_value if env_value is not None else saved.get(key, DEFAULTS[key])
        try:
            result[key] = cast(raw_value)
        except (TypeError, ValueError):
            result[key] = DEFAULTS[key]
    return result


def settings_source() -> str:
    if _env_value("provider") is not None:
        return "environment"
    if load_saved():
        return "saved"
    return "default"


def kill_switch_engaged() -> bool:
    env_path = os.environ.get("QUANTMENT_LLM_KILL_SWITCH")
    path = Path(env_path) if env_path else _KILL_SWITCH
    try:
        return path.exists()
    except OSError:
        return False


def sanitized_payload() -> dict[str, Any]:
    """Safe for public read-only APIs; never contains the API key."""
    effective = effective_settings()
    provider = effective["provider"]
    configured = bool(
        provider == "openai_compatible"
        and effective.get("base_url")
        and effective.get("model")
    )
    return {
        "schema_version": 1,
        "advisory_only": True,
        "ai_can_execute": False,
        "provider": provider,
        "providers": list(PROVIDERS),
        "base_url": effective.get("base_url"),
        "model": effective.get("model"),
        "api_key_configured": bool(effective.get("api_key")),
        "timeout_seconds": effective["timeout_seconds"],
        "max_retries": effective["max_retries"],
        "daily_request_budget": effective["daily_request_budget"],
        "configured": configured,
        "status": "CONFIGURED" if configured else "NOT_CONFIGURED",
        "source": settings_source(),
        "saved": bool(load_saved()),
        "kill_switch_engaged": kill_switch_engaged(),
        "note": (
            "Advisory model output only. The deterministic engine never calls the model; "
            "entries, exits, sizing, SL/TP and risk limits are unaffected."
        ),
    }


def settings_api_payload() -> dict[str, Any]:
    payload = sanitized_payload()
    payload["read_only"] = False
    return payload


def _as_float(value: Any, *, field: str) -> float:
    if isinstance(value, bool):
        raise SettingsError(f"{field} must be a number")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise SettingsError(f"{field} must be a number") from exc
    if not math.isfinite(parsed):
        raise SettingsError(f"{field} must be finite")
    return parsed


def _as_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise SettingsError(f"{field} must be an integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise SettingsError(f"{field} must be an integer") from exc
    if isinstance(value, float) and not value.is_integer():
        raise SettingsError(f"{field} must be an integer")
    return parsed


def save_settings(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and atomically save settings; returns sanitized payload."""
    if not isinstance(payload, dict):
        raise SettingsError("settings payload must be an object")
    unknown = sorted(set(payload) - _FIELDS)
    if unknown:
        raise SettingsError(f"unsupported settings field(s): {', '.join(unknown)}")
    saved = load_saved()

    provider_raw = payload.get("provider", saved.get("provider", "none"))
    if not isinstance(provider_raw, str):
        raise SettingsError("provider must be a string")
    provider = provider_raw.strip().lower() or "none"
    if provider not in PROVIDERS:
        raise SettingsError(f"provider must be one of: {', '.join(PROVIDERS)}")

    base_url = _clean_text(
        payload.get("base_url", saved.get("base_url")), field="base_url", max_length=500
    )
    model = _clean_text(
        payload.get("model", saved.get("model")), field="model", max_length=200
    )
    if base_url is not None and not _valid_url(base_url):
        raise SettingsError("base_url must be an http:// or https:// URL")

    clear_key = bool(payload.get("clear_api_key"))
    if clear_key:
        api_key: str | None = None
    elif "api_key" in payload:
        api_key = _clean_text(
            payload.get("api_key"), field="api_key", max_length=MAX_API_KEY_LENGTH
        )
        if api_key is None:
            api_key = saved.get("api_key")
    else:
        api_key = saved.get("api_key")

    timeout_seconds = _as_float(
        payload.get("timeout_seconds", saved.get("timeout_seconds", DEFAULTS["timeout_seconds"])),
        field="timeout_seconds",
    )
    if not 1.0 <= timeout_seconds <= 120.0:
        raise SettingsError("timeout_seconds must be between 1 and 120")
    max_retries = _as_int(
        payload.get("max_retries", saved.get("max_retries", DEFAULTS["max_retries"])),
        field="max_retries",
    )
    if not 0 <= max_retries <= 5:
        raise SettingsError("max_retries must be between 0 and 5")
    daily_budget = _as_int(
        payload.get(
            "daily_request_budget",
            saved.get("daily_request_budget", DEFAULTS["daily_request_budget"]),
        ),
        field="daily_request_budget",
    )
    if not 1 <= daily_budget <= 1000:
        raise SettingsError("daily_request_budget must be between 1 and 1000")

    if provider == "openai_compatible" and not (base_url and model):
        raise SettingsError("base_url and model are required when provider is openai_compatible")

    stored = {
        "schema_version": 1,
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "timeout_seconds": timeout_seconds,
        "max_retries": max_retries,
        "daily_request_budget": daily_budget,
    }
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(stored, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    os.replace(temp, path)
    return settings_api_payload()
