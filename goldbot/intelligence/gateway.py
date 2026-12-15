"""Model gateway: the single choke point for any provider call.

Guarantees:
- No provider configured -> NOT_CONFIGURED, no network call.
- Kill switch file present -> DISABLED immediately, no network call.
- Per-call timeout, bounded retries, daily request budget, circuit breaker.
- Imports stdlib + httpx only. Never imports trading/execution modules.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .. import ai_settings
from . import providers as provider_headers

DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_MAX_RETRIES = 1
DEFAULT_DAILY_BUDGET = 50
DEFAULT_CIRCUIT_FAILURES = 3
DEFAULT_CIRCUIT_COOLDOWN_SECONDS = 60.0
_DEFAULT_KILL_SWITCH = Path(__file__).resolve().parents[2] / "runtime" / "intelligence.disabled"


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


@dataclass
class GatewayConfig:
    provider: str = "none"  # "none" | "openai_compatible"
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    daily_request_budget: int = DEFAULT_DAILY_BUDGET
    circuit_failure_threshold: int = DEFAULT_CIRCUIT_FAILURES
    circuit_cooldown_seconds: float = DEFAULT_CIRCUIT_COOLDOWN_SECONDS
    kill_switch_path: Path | None = None

    @classmethod
    def from_env(cls) -> "GatewayConfig":
        # Environment variables override values saved from the local Settings UI.
        effective = ai_settings.effective_settings()
        provider = str(effective.get("provider") or "none").strip().lower()
        if provider not in ai_settings.PROVIDERS:
            provider = "none"
        kill = os.environ.get("QUANTMENT_LLM_KILL_SWITCH")
        try:
            timeout_seconds = float(effective.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
        except (TypeError, ValueError):
            timeout_seconds = DEFAULT_TIMEOUT_SECONDS
        try:
            max_retries = int(effective.get("max_retries", DEFAULT_MAX_RETRIES))
        except (TypeError, ValueError):
            max_retries = DEFAULT_MAX_RETRIES
        try:
            daily_budget = int(effective.get("daily_request_budget", DEFAULT_DAILY_BUDGET))
        except (TypeError, ValueError):
            daily_budget = DEFAULT_DAILY_BUDGET
        return cls(
            provider=provider,
            base_url=effective.get("base_url") or None,
            api_key=effective.get("api_key") or None,
            model=effective.get("model") or None,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            daily_request_budget=daily_budget,
            kill_switch_path=Path(kill) if kill else None,
        )


class ModelGateway:
    """Bounded, observable model gateway. The provider callable is injectable for tests."""

    def __init__(
        self,
        config: GatewayConfig | None = None,
        *,
        provider: Callable[[str, str], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config or GatewayConfig.from_env()
        self._provider = provider
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._budget_date: str | None = None
        self._requests_used = 0
        self._consecutive_failures = 0
        self._circuit_open_until: datetime | None = None
        self._opencode_session_id = provider_headers.new_session_id()

    # -- state helpers -----------------------------------------------------
    def _kill_switch_path(self) -> Path:
        return self.config.kill_switch_path or _DEFAULT_KILL_SWITCH

    def is_disabled(self) -> bool:
        try:
            return self._kill_switch_path().exists()
        except OSError:
            return False

    def is_configured(self) -> bool:
        if self._provider is not None:
            return True
        if self.config.provider == "openai_compatible":
            return bool(self.config.base_url and self.config.model)
        return False

    def _refresh_budget(self, moment: datetime) -> None:
        day = moment.date().isoformat()
        if self._budget_date != day:
            self._budget_date = day
            self._requests_used = 0

    def _circuit_open(self, moment: datetime) -> bool:
        if self._circuit_open_until is None:
            return False
        if moment >= self._circuit_open_until:
            self._circuit_open_until = None
            self._consecutive_failures = 0
            return False
        return True

    def status(self) -> dict[str, Any]:
        moment = _utc_now(self._clock())
        self._refresh_budget(moment)
        return {
            "provider": "injected" if self._provider is not None else self.config.provider,
            "model": self.config.model,
            "configured": self.is_configured(),
            "kill_switch": self.is_disabled(),
            "budget_used": self._requests_used,
            "budget_limit": self.config.daily_request_budget,
            "circuit_open": self._circuit_open(moment),
            "consecutive_failures": self._consecutive_failures,
        }

    # -- provider calls ----------------------------------------------------
    def _call_provider(self, system: str, prompt: str) -> str:
        if self._provider is not None:
            return self._provider(system, prompt)
        if self.config.provider != "openai_compatible":
            raise RuntimeError(f"provider {self.config.provider!r} is not configured")
        if not (self.config.base_url and self.config.model):
            raise RuntimeError("provider base_url/model missing")
        import httpx  # local import keeps module import cheap

        headers = provider_headers.build_headers(
            self.config.base_url,
            self.config.api_key,
            session_id=self._opencode_session_id,
        )
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
        }
        response = httpx.post(
            f"{self.config.base_url.rstrip('/')}/chat/completions",
            headers=headers,
            json=payload,
            timeout=float(self.config.timeout_seconds),
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("provider response content is not a string")
        return content

    def complete(self, system: str, prompt: str) -> dict[str, Any]:
        """Call the provider or return an honest non-OK status. Never raises."""
        moment = _utc_now(self._clock())
        provider_label = "injected" if self._provider is not None else self.config.provider
        base = {"provider": provider_label, "model": self.config.model}
        if self.is_disabled():
            return {**base, "status": "DISABLED", "reason": "kill switch engaged"}
        if not self.is_configured():
            return {**base, "status": "NOT_CONFIGURED", "reason": "no model provider configured"}
        self._refresh_budget(moment)
        if self._requests_used >= int(self.config.daily_request_budget):
            return {**base, "status": "BUDGET_EXHAUSTED", "reason": "daily request budget exhausted"}
        if self._circuit_open(moment):
            return {**base, "status": "CIRCUIT_OPEN", "reason": "circuit breaker open after repeated failures"}

        attempts = 1 + max(0, int(self.config.max_retries))
        last_error = "unknown provider error"
        for _attempt in range(attempts):
            self._requests_used += 1
            try:
                text = self._call_provider(system, prompt)
                self._consecutive_failures = 0
                self._circuit_open_until = None
                return {**base, "status": "OK", "text": text}
            except Exception as exc:  # noqa: BLE001 - provider failures are data, not crashes
                last_error = f"{type(exc).__name__}: {exc}"
                self._consecutive_failures += 1
                if self._consecutive_failures >= int(self.config.circuit_failure_threshold):
                    self._circuit_open_until = moment + timedelta(
                        seconds=float(self.config.circuit_cooldown_seconds)
                    )
                    break
        return {**base, "status": "ERROR", "reason": last_error}
