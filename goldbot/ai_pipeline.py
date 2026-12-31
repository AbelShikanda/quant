"""Optional AI/research refresh and its periodic read-only learning worker.

Nothing in this module touches execution, risk, scope or broker state.  The
same pipeline can be run explicitly from Settings/AI ("Refresh AI Panels") or
continuously by the dashboard's background worker:

1. capture the newest point-in-time feature snapshot from the read ledger;
2. resolve expired predictions against realized ledger bars;
3. generate baseline predictions for a fresh snapshot;
4. run one bounded advisory assessment when the current one has expired;
5. run research analyses automatically on the configured cadence.

The worker is advisory-only.  It cannot originate, size, approve or reject an
order, and it never modifies the trading ledger.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from . import services as _services
from . import snapshot as _snapshot
from .intelligence import service as _intelligence_service
from .intelligence.gateway import ModelGateway
from .policies import registry as _policy_registry
from .prediction import service as _prediction_service
from .research import engine as _research_service
from .version import application_version

DEFAULT_LEARNING_INTERVAL_SECONDS = 15.0
DEFAULT_RESEARCH_INTERVAL_SECONDS = 3600.0
_PIPELINE_LOCK = threading.Lock()


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _latest_ledger_snapshot_time(ledger_path: str | Path) -> datetime | None:
    """Read the newest persisted strategy snapshot time (read-only)."""
    path = Path(ledger_path)
    if not path.exists():
        return None
    uri = f"file:{quote(path.resolve().as_posix(), safe='/:')}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=1.0)
        connection.execute("PRAGMA query_only = ON")
        try:
            row = connection.execute(
                "SELECT MAX(captured_at_utc) FROM snapshots"
            ).fetchone()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    if not row or not row[0]:
        return None
    try:
        parsed = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
    except ValueError:
        return None
    return _utc_now(parsed)


def _prediction_tick(
    ledger_path: str | Path,
    *,
    moment: datetime,
    runtime_dir: str | Path | None,
    started_at: datetime,
    allow_generation: bool = True,
) -> dict[str, Any]:
    """Capture predictions for a fresh snapshot and always resolve expired ones."""
    latest = _snapshot.read_latest_snapshot(now=moment)
    snapshot = latest.get("snapshot") if isinstance(latest, dict) else None
    status_label = "IDLE"
    detail: dict[str, Any] = {}
    if not allow_generation:
        status_label = "STALE"
        detail["reason"] = "latest trading-ledger snapshot is older than the allowed bar age"
    elif latest.get("status") == "ok" and latest.get("freshness") == "FRESH" and snapshot:
        snapshot_id = str(snapshot.get("snapshot_id"))
        if _prediction_service.has_predictions_for_snapshot(None, snapshot_id):
            status_label = "OK"
            detail["already_predicted"] = snapshot_id
        else:
            generated = _prediction_service.generate_predictions(latest, now=moment)
            status_label = "OK" if generated.get("status") == "ok" else "DEGRADED"
            detail["result"] = generated.get("status")
    elif latest.get("status") == "ok" and latest.get("freshness") == "STALE":
        status_label = "STALE"
        detail["reason"] = "feature snapshot is stale"

    scored = _prediction_service.score_predictions(
        price_lookup=_prediction_service.default_price_lookup(ledger_path),
        now=moment,
    )
    detail["scored"] = scored.get("scored")
    detail["unresolved_pending"] = scored.get("unresolved_pending")
    if status_label == "IDLE" and scored.get("scored"):
        status_label = "OK"
    _services.write_service_health(
        "prediction",
        status=status_label,
        version=application_version(),
        detail=detail,
        started_at_utc=started_at,
        runtime_dir=runtime_dir,
        now=moment,
    )
    return {
        "status": status_label,
        "freshness": latest.get("freshness"),
        "scored": scored.get("scored", 0),
        "unresolved_pending": scored.get("unresolved_pending", 0),
        "reason": detail.get("reason"),
    }


def _research_suite(
    *,
    moment: datetime,
    runtime_dir: str | Path | None,
    started_at: datetime,
) -> dict[str, Any]:
    """Run deterministic research analyses over whatever data honestly exists."""
    calibration = _prediction_service.calibration_report()
    sample_size = int(calibration.get("sample_size") or 0)
    analyses = ["feature_summary", "regime_analysis"]
    if sample_size > 0:
        analyses.extend(["feature_importance", "walk_forward"])
    results: dict[str, Any] = {}
    snapshot_store = _snapshot.default_store_path()
    prediction_store = _prediction_service.default_store_path()
    for analysis in analyses:
        try:
            run = _research_service.run_analysis(
                analysis,
                snapshot_store=snapshot_store,
                prediction_store=prediction_store,
                now=moment,
            )
            results[analysis] = {
                "status": run.get("status"),
                "run_id": run.get("run_id"),
                "reused": run.get("reused"),
            }
        except Exception as exc:  # noqa: BLE001 - never let research break the worker
            results[analysis] = {
                "status": "ERROR",
                "reason": f"{type(exc).__name__}: {exc}",
            }
    statuses = {str(item.get("status")) for item in results.values()}
    health_status = "OK" if statuses - {"UNAVAILABLE"} else "NO_DATA"
    payload = {
        "status": health_status,
        "analyses": results,
        "resolved_predictions": sample_size,
    }
    _services.write_service_health(
        "research",
        status=health_status,
        version=application_version(),
        detail=payload,
        started_at_utc=started_at,
        runtime_dir=runtime_dir,
        now=moment,
    )
    return payload


def refresh_optional_ai_pipeline(
    ledger_path: str | Path,
    *,
    runtime_dir: str | Path | None = None,
    gateway: ModelGateway | None = None,
    now: datetime | None = None,
    started_at: datetime | None = None,
    run_research: bool = True,
    max_bar_age_seconds: float = 1800.0,
) -> dict[str, Any]:
    """Run one advisory-only learning cycle, optionally triggered by the UI."""
    moment = _utc_now(now)
    started = _utc_now(started_at or moment)
    ledger_bar_time = _latest_ledger_snapshot_time(ledger_path)
    source_stale = (
        ledger_bar_time is None
        or (moment - ledger_bar_time).total_seconds() > float(max_bar_age_seconds)
    )
    result: dict[str, Any] = {
        "schema_version": 1,
        "advisory_only": True,
        "ai_can_execute": False,
        "refreshed_at_utc": moment.isoformat(),
        "steps": {},
    }
    steps = result["steps"]

    with _PIPELINE_LOCK:
        try:
            if source_stale:
                steps["snapshot"] = {
                    "captured": False,
                    "status": "stale_source",
                    "freshness": "STALE",
                    "reason": (
                        "latest trading-ledger snapshot is older than "
                        f"{float(max_bar_age_seconds):.0f}s; capture skipped"
                    ),
                    "bar_time_utc": (
                        ledger_bar_time.isoformat() if ledger_bar_time else None
                    ),
                }
            else:
                captured = _snapshot.capture_snapshot(ledger_path, now=moment)
                latest = _snapshot.read_latest_snapshot(now=moment)
                steps["snapshot"] = {
                    "captured": bool(captured),
                    "status": latest.get("status"),
                    "freshness": latest.get("freshness"),
                    "reason": latest.get("reason"),
                    "bar_time_utc": (latest.get("snapshot") or {}).get("bar_time_utc"),
                }
        except Exception as exc:  # noqa: BLE001 - report honestly, never crash
            latest = {
                "status": "unavailable",
                "freshness": "MISSING",
                "reason": f"{type(exc).__name__}: {exc}",
            }
            steps["snapshot"] = {
                "captured": False,
                "status": "unavailable",
                "freshness": "MISSING",
                "reason": str(exc),
            }

        try:
            steps["predictions"] = _prediction_tick(
                ledger_path,
                moment=moment,
                runtime_dir=runtime_dir,
                started_at=started,
                allow_generation=not source_stale,
            )
        except Exception as exc:  # noqa: BLE001
            steps["predictions"] = {
                "status": "error",
                "reason": f"{type(exc).__name__}: {exc}",
            }

        try:
            _policy_registry.ensure_registry()
            active = _policy_registry.active_policy()
            steps["policy"] = {
                "status": "ok",
                "active_policy": (active or {}).get("policy_id"),
            }
        except Exception as exc:  # noqa: BLE001
            steps["policy"] = {
                "status": "error",
                "reason": f"{type(exc).__name__}: {exc}",
            }

        if source_stale:
            reason = "latest trading-ledger snapshot is stale; advisory not refreshed"
            _services.write_service_health(
                "intelligence",
                status="STALE",
                version=application_version(),
                detail={"reason": reason},
                started_at_utc=started,
                runtime_dir=runtime_dir,
                now=moment,
            )
            steps["intelligence"] = {
                "status": "stale",
                "freshness": "STALE",
                "reason": reason,
            }
        else:
            try:
                worker_code = _intelligence_service.run_worker(
                    runtime_dir=runtime_dir,
                    gateway=gateway,
                    interval_seconds=1.0,
                    max_iterations=1,
                    now_fn=lambda: moment,
                )
                latest_intel = _intelligence_service.latest_api_payload(now=moment)
                steps["intelligence"] = {
                    "worker_exit": worker_code,
                    "status": latest_intel.get("status"),
                    "freshness": latest_intel.get("freshness"),
                    "reason": latest_intel.get("reason"),
                }
            except Exception as exc:  # noqa: BLE001
                steps["intelligence"] = {
                    "status": "error",
                    "reason": f"{type(exc).__name__}: {exc}",
                }

        if run_research:
            try:
                steps["research"] = _research_suite(
                    moment=moment,
                    runtime_dir=runtime_dir,
                    started_at=started,
                )
            except Exception as exc:  # noqa: BLE001
                steps["research"] = {
                    "status": "error",
                    "reason": f"{type(exc).__name__}: {exc}",
                }
        else:
            steps["research"] = {
                "status": "NOT_DUE",
                "reason": "research cadence has not elapsed yet",
            }
    return result


def run_learning_worker(
    ledger_path: str | Path,
    *,
    runtime_dir: str | Path | None = None,
    interval_seconds: float = DEFAULT_LEARNING_INTERVAL_SECONDS,
    research_interval_seconds: float = DEFAULT_RESEARCH_INTERVAL_SECONDS,
    gateway: ModelGateway | None = None,
    stop_event: threading.Event | None = None,
    now_fn: Callable[[], datetime] | None = None,
    max_cycles: int = 0,
) -> int:
    """Periodic advisory-only snapshot, prediction, scoring and research loop."""
    clock = now_fn or (lambda: datetime.now(timezone.utc))
    interval = max(1.0, float(interval_seconds))
    research_every = max(1.0, float(research_interval_seconds))
    stop = stop_event or threading.Event()
    gw = gateway or ModelGateway()
    started = _utc_now(clock())
    last_research: datetime | None = None
    cycles = 0
    while not stop.is_set():
        moment = _utc_now(clock())
        due = last_research is None or (moment - last_research).total_seconds() >= research_every
        try:
            result = refresh_optional_ai_pipeline(
                ledger_path,
                runtime_dir=runtime_dir,
                gateway=gw,
                now=moment,
                started_at=started,
                run_research=due,
            )
            if due:
                last_research = moment
            else:
                _services.write_service_health(
                    "research",
                    status="OK",
                    version=application_version(),
                    detail={
                        "scheduled": True,
                        "last_run_utc": last_research.isoformat() if last_research else None,
                        "next_due_utc": (
                            (last_research + timedelta(seconds=research_every)).isoformat()
                            if last_research
                            else None
                        ),
                        "last_cycle": result.get("steps", {}).get("research", {}).get("status"),
                    },
                    started_at_utc=started,
                    runtime_dir=runtime_dir,
                    now=moment,
                )
        except Exception:  # noqa: BLE001 - the worker must survive one bad cycle
            pass
        cycles += 1
        if max_cycles and cycles >= max_cycles:
            return 0
        stop.wait(interval)
    return 0
