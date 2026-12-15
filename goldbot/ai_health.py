"""Harmless AI provider connectivity/structured-output check (advisory only).

Used by the Settings page "Test AI Connection" button and
``POST /api/v1/ai/test-connection``. It never touches execution, risk or scope.
The saved API key is injected server-side and never returned/logged.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import ai_settings

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HEALTH_REL = Path("data") / "dashboard" / "ai_health.json"
MAX_RESPONSE_BYTES = 128 * 1024


class _FakeResponseProtocol:
    status_code: int
    text: str

    def json(self) -> Any:  # pragma: no cover - protocol
        ...


def health_path() -> Path:
    override = os.environ.get("QUANTMENT_AI_HEALTH_PATH")
    if override:
        return Path(override)
    return REPO_ROOT / DEFAULT_HEALTH_REL


def last_test() -> dict[str, Any] | None:
    try:
        raw = json.loads(health_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def _save_test(result: dict[str, Any]) -> None:
    previous = last_test() or {}
    if result.get("ok"):
        result = {**result, "last_successful_connection": result["tested_at_utc"]}
    elif previous.get("last_successful_connection"):
        result = {**result, "last_successful_connection": previous["last_successful_connection"]}
    path = health_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, path)
    except OSError:
        pass


def settings_payload() -> dict[str, Any]:
    payload = ai_settings.settings_api_payload()
    payload["last_test"] = last_test()
    return payload


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _base_result(*, status: str, ok: bool, message: str, provider: str, model: str | None, base_url: str | None) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "status": status,
        "ok": ok,
        "message": message,
        "provider": provider,
        "model": model,
        "base_url": base_url,
        "tested_at_utc": _now_iso(),
        "latency_ms": None,
        "http_status": None,
        "structured_output_ok": False,
        "last_successful_connection": None,
        "advisory_only": True,
        "ai_can_execute": False,
    }


def _http_error_status(code: int, body_text: str) -> tuple[str, str]:
    lower = (body_text or "").lower()
    if code in {401, 403}:
        return "AUTHENTICATION_FAILED", f"HTTP {code}: credentials rejected or insufficient permission."
    if code == 402:
        hint = ""
        if "opencode.ai/inference/openai" in lower:
            hint = " For an OpenCode Go subscription use base URL https://opencode.ai/inference/go/openai/v1."
        return (
            "PROVIDER_UNAVAILABLE",
            "HTTP 402 Payment Required: provider account/credit entitlement rejected this request." + hint,
        )
    if code == 429:
        return "RATE_LIMITED", "HTTP 429: provider rate limit reached."
    if code == 400 and ("model" in lower and ("not found" in lower or "does not exist" in lower or "unknown" in lower)):
        return "MODEL_NOT_FOUND", "HTTP 400: provider reported the model is not available."
    if code == 404:
        return "PROVIDER_UNAVAILABLE", "HTTP 404: endpoint or model route not found."
    if code >= 500:
        return "PROVIDER_UNAVAILABLE", f"HTTP {code}: provider server error."
    return "PROVIDER_UNAVAILABLE", f"HTTP {code}: provider rejected the test request."


def test_connection(
    *,
    http_post: Callable[..., Any] | None = None,
    settings: dict[str, Any] | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """Run one harmless structured-output test request; never raises."""
    cfg = settings or ai_settings.effective_settings()
    provider = str(cfg.get("provider") or "none")
    base_url = cfg.get("base_url")
    model = cfg.get("model")
    if ai_settings.kill_switch_engaged():
        result = _base_result(
            status="DISABLED",
            ok=False,
            message="AI kill switch is engaged; no provider request was sent.",
            provider=provider,
            model=model,
            base_url=base_url,
        )
        if save:
            _save_test(result)
        return result
    if provider != "openai_compatible" or not (base_url and model):
        result = _base_result(
            status="NOT_CONFIGURED",
            ok=False,
            message="AI CONFIGURATION REQUIRED — choose a provider, base URL and model first.",
            provider=provider,
            model=model,
            base_url=base_url,
        )
        if save:
            _save_test(result)
        return result

    from .intelligence import providers as provider_headers

    headers = provider_headers.build_headers(base_url, cfg.get("api_key"))
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a connectivity check for an advisory trading intelligence desk. "
                    "Reply with a single JSON object only, no markdown, no prose."
                ),
            },
            {
                "role": "user",
                "content": 'Return exactly this JSON shape: {"ok": true, "kind": "connectivity"}',
            },
        ],
        "temperature": 0,
        "max_tokens": 64,
    }
    started = time.perf_counter()
    post = http_post
    if post is None:
        import httpx

        post = httpx.post
    try:
        timeout = min(30.0, max(1.0, float(cfg.get("timeout_seconds", 20.0))))
        response = post(
            f"{str(base_url).rstrip('/')}/chat/completions",
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001 - report failure honestly, never raise
        name = type(exc).__name__.lower()
        if "timeout" in name:
            status, message = "TIMEOUT", "Provider request timed out."
        elif "connect" in name or "network" in name or "dns" in name:
            status, message = "PROVIDER_UNAVAILABLE", f"Provider unreachable ({type(exc).__name__})."
        else:
            status, message = "PROVIDER_UNAVAILABLE", f"Provider request failed ({type(exc).__name__})."
        result = _base_result(
            status=status,
            ok=False,
            message=message,
            provider=provider,
            model=model,
            base_url=base_url,
        )
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        if save:
            _save_test(result)
        return result

    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    code = int(getattr(response, "status_code", 0) or 0)
    body_text = str(getattr(response, "text", "") or "")
    if code < 200 or code >= 300:
        status, message = _http_error_status(code, body_text)
        result = _base_result(
            status=status,
            ok=False,
            message=message,
            provider=provider,
            model=model,
            base_url=base_url,
        )
        result["latency_ms"] = latency_ms
        result["http_status"] = code
        if save:
            _save_test(result)
        return result

    result = _base_result(
        status="UNSUPPORTED_CAPABILITY",
        ok=False,
        message="Provider answered but did not return the expected JSON content.",
        provider=provider,
        model=model,
        base_url=base_url,
    )
    result["latency_ms"] = latency_ms
    result["http_status"] = code
    try:
        data = response.json()
    except Exception:  # noqa: BLE001
        result["message"] = "Provider answered with invalid JSON response body."
        if save:
            _save_test(result)
        return result
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        result["message"] = "Provider response did not include choices[0].message.content."
        if save:
            _save_test(result)
        return result
    if not isinstance(content, str) or not content.strip():
        result["message"] = "Provider returned empty or non-text content."
        if save:
            _save_test(result)
        return result
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    try:
        parsed = json.loads(cleaned[:MAX_RESPONSE_BYTES])
    except (ValueError, TypeError):
        result["message"] = "Model responded, but structured JSON output was not valid."
        if save:
            _save_test(result)
        return result
    if isinstance(parsed, dict) and parsed.get("ok") is True:
        result.update(
            {
                "status": "CONNECTION_SUCCESSFUL",
                "ok": True,
                "message": "CONNECTION SUCCESSFUL — credentials, reachability and structured JSON output verified.",
                "structured_output_ok": True,
            }
        )
    else:
        result.update(
            {
                "status": "UNSUPPORTED_CAPABILITY",
                "message": "Provider returned JSON that did not match the harmless connectivity contract.",
            }
        )
    if save:
        _save_test(result)
    return result
