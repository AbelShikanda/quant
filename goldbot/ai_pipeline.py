"""One-shot refresh of optional AI/research readiness after AI configuration.

Triggered explicitly from the Settings/AI pages ("Refresh AI Panels"). It never
touches execution, risk, scope or broker state; every step is the same optional
service code path used by the CLI/workers:

1. capture the newest point-in-time feature snapshot from the read ledger;
2. initialize the advisory policy registry (seeded baseline-1 if missing);
3. generate baseline predictions only if the snapshot is FRESH;
4. run one bounded intelligence worker iteration (skips stale snapshots honestly).

Research runs are not auto-generated here; use `/research`/CLI.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import snapshot as _snapshot
from .intelligence import service as _intelligence_service
from .policies import registry as _policy_registry
from .prediction import service as _prediction_service


def refresh_optional_ai_pipeline(
    ledger_path: str | Path,
    *,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "schema_version": 1,
        "advisory_only": True,
        "ai_can_execute": False,
        "refreshed_at_utc": datetime.now(timezone.utc).isoformat(),
        "steps": {},
    }
    steps: dict[str, Any] = result["steps"]

    try:
        captured = _snapshot.capture_snapshot(ledger_path)
        latest = _snapshot.read_latest_snapshot()
        steps["snapshot"] = {
            "captured": bool(captured),
            "status": latest.get("status"),
            "freshness": latest.get("freshness"),
            "reason": latest.get("reason"),
            "bar_time_utc": (latest.get("snapshot") or {}).get("bar_time_utc"),
        }
    except Exception as exc:  # noqa: BLE001 - report honestly, never crash
        latest = {"status": "unavailable", "freshness": "MISSING", "reason": f"{type(exc).__name__}: {exc}"}
        steps["snapshot"] = {"captured": False, "status": "unavailable", "freshness": "MISSING", "reason": str(exc)}

    try:
        _policy_registry.ensure_registry()
        active = _policy_registry.active_policy()
        steps["policy"] = {"status": "ok", "active_policy": (active or {}).get("policy_id")}
    except Exception as exc:  # noqa: BLE001
        steps["policy"] = {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}

    fresh = latest.get("status") == "ok" and latest.get("freshness") == "FRESH"
    if fresh:
        try:
            pred = _prediction_service.generate_predictions(latest)
            steps["predictions"] = {
                "status": pred.get("status"),
                "count": len(pred.get("predictions") or []),
                "reason": pred.get("reason"),
            }
        except Exception as exc:  # noqa: BLE001
            steps["predictions"] = {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}
    else:
        steps["predictions"] = {
            "status": "SKIPPED_NOT_FRESH",
            "count": 0,
            "reason": f"snapshot is {latest.get('freshness') or 'MISSING'}: {latest.get('reason') or 'no fresh snapshot'}",
        }

    try:
        worker_rc = _intelligence_service.run_worker(
            runtime_dir=runtime_dir,
            interval_seconds=1.0,
            max_iterations=1,
        )
        latest_intel = _intelligence_service.latest_api_payload()
        steps["intelligence"] = {
            "worker_exit": worker_rc,
            "status": latest_intel.get("status"),
            "freshness": latest_intel.get("freshness"),
            "reason": latest_intel.get("reason"),
        }
    except Exception as exc:  # noqa: BLE001
        steps["intelligence"] = {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}

    steps["research"] = {
        "status": "NOT_TRIGGERED",
        "reason": "Research runs stay explicit (CLI/worker); no automatic investigation was started.",
    }
    return result
