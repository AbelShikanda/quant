"""Read-only governance report: who may act, what models exist, and what is configured.

This module never makes provider calls, never imports execution modules, and
never returns secret values (API keys are reported only as present/absent).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import services as _services
from . import version as _version
from .intelligence.gateway import GatewayConfig
from .policies import registry as _policy_registry

DEFAULT_KILL_SWITCH = _version.REPO_ROOT / "runtime" / "intelligence.disabled"

# Mechanical count of the frozen execution/risk surface enforced by tests/test_boundaries.py.
FROZEN_EXECUTION_SURFACE = (
    "goldbot/agent.py",
    "goldbot/demo.py",
    "goldbot/exits.py",
    "goldbot/killswitch.py",
    "goldbot/strategy.py",
    "goldbot/fusion.py",
    "goldbot/overseer.py",
    "goldbot/risk_corr.py",
    "goldbot/ledger.py",
    "goldbot/data.py",
    "goldbot/contracts.py",
    "goldbot/reconcile.py",
    "goldbot/manifest.py",
    "config/scope.gold.v1.yaml",
    "config/profiles/standard_1k.yaml",
    "config/profiles/micro_50.yaml",
    "config/profiles/micro_100.yaml",
)


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def governance_payload(
    *,
    now: datetime | None = None,
    runtime_dir: str | Path | None = None,
    policy_store: str | Path | None = None,
) -> dict[str, Any]:
    moment = _utc_now(now)
    config = GatewayConfig.from_env()
    kill_path = Path(config.kill_switch_path) if config.kill_switch_path else DEFAULT_KILL_SWITCH
    try:
        kill_switch = kill_path.exists()
    except OSError:
        kill_switch = False
    provider = (config.provider or "none").strip().lower()
    configured = provider not in {"", "none"} and bool(config.base_url and config.model)
    active = _policy_registry.active_policy(policy_store)
    registry = _version.version_payload()
    services = _services.read_all_services(runtime_dir=runtime_dir, now=moment)
    return {
        "status": "ok",
        "generated_at_utc": moment.isoformat(),
        "execution_authority": {
            "owner": "deterministic_engine",
            "ai_can_execute": False,
            "ai_can_modify_scope": False,
            "ai_can_modify_risk": False,
            "human_confirmation_step": False,
            "execution_surface_frozen_files": len(FROZEN_EXECUTION_SURFACE),
            "statement": (
                "The deterministic engine is the sole execution path. AI/intelligence, prediction, "
                "research and policy components are advisory, out-of-process, and have no execution authority."
            ),
        },
        "model_gateway": {
            "provider": provider,
            "model": config.model,
            "configured": configured,
            "api_key_present": bool(config.api_key),
            "base_url_configured": bool(config.base_url),
            "kill_switch_engaged": kill_switch,
            "timeout_seconds": config.timeout_seconds,
            "max_retries": config.max_retries,
            "daily_request_budget": config.daily_request_budget,
            "note": "Secret values are never returned; api_key_present is a boolean only.",
        },
        "registry": {
            "application": registry.get("application"),
            "api": registry.get("api"),
            "scope": registry.get("scope"),
            "prompt": registry.get("prompt"),
            "calibration": registry.get("calibration"),
            "models": registry.get("models"),
            "intelligence_schema": registry.get("intelligence_schema"),
            "prediction_schema": registry.get("prediction_schema"),
            "research_schema": registry.get("research_schema"),
            "policy_schema": registry.get("policy_schema"),
        },
        "active_policy": active,
        "services": services,
        "fallback_behaviour": (
            "With no provider, a provider outage, exhausted budget, open circuit, kill switch, "
            "or invalid/late model output, the intelligence/prediction/research workers degrade "
            "to 'NOT_CONFIGURED'/'DEGRADED'/'DISABLED'/'REFUSED' states and the deterministic "
            "trading engine continues unchanged."
        ),
    }
