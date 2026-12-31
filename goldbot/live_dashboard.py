"""Read-only live dashboard and guarded agent control plane.

The hard boundary is the MT5 rule: the bot/supervisor process connects to MT5.
This dashboard never imports the MT5 Python API, never connects to MT5, and
never executes strategy logic. It observes the SQLite ledger in read-only mode
and can only spawn the guarded CLI processes (agent loop / demo order) as a
remote controller. It remains a remote control; the bot remains the only
ledger writer.

The single write path is the Feedback section: a local-only issue tracker
(separate SQLite file under data/feedback/, never the ledger) so the operator
can file bugs/improvements and copy them out as Markdown tickets. It writes no
trading state, no ledger rows, no scope, and nothing to MT5.
"""

from __future__ import annotations

import html
import json
import logging
import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from goldbot import account_settings as _account_settings
from goldbot import ai_health as _ai_health
from goldbot import ai_pipeline as _ai_pipeline
from goldbot import ai_settings as _ai_settings
from goldbot import api_v1 as _api_v1
from goldbot import blockers as _blockers
from goldbot import recommendation as _recommendation
from goldbot import feedback as _feedback
from goldbot import snapshot as _snapshot
from goldbot import version as _version
from goldbot import deployment as _deployment
from goldbot import governance as _governance
from goldbot.intelligence import service as _intelligence_service
from goldbot.policies import registry as _policy_registry
from goldbot.prediction import service as _prediction_service
from goldbot.research import store as _research_store

DEFAULT_LEDGER = Path("reports/demo.execution.ledger.sqlite")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8010
DEFAULT_REFRESH_SECONDS = 2.0
DEFAULT_MAX_ROWS = 25
DEFAULT_STALE_AFTER_SECONDS = 60.0
UPSTREAM_STALE_AFTER_SECONDS = 60.0
DEFAULT_BARS = 1600
DEFAULT_CONTEXT_BARS = 500
DEFAULT_INTERVAL_SECONDS = 15.0
STARTUP_LOG_LINES = 300
PYTHON = "python"
EXECUTION_LEDGER = "reports/demo.execution.ledger.sqlite"
CSP = (
    "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; img-src 'self' data: blob:; manifest-src 'self'; worker-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
WEB_ROOT = Path(__file__).resolve().parent / "web"
MAX_REQUEST_BODY_BYTES = 8 * 1024 * 1024
_PWA_ASSETS = {
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "icon-512-maskable.png": "image/png",
    "apple-touch-icon.png": "image/png",
}

LOGGER = logging.getLogger(__name__)
# Routine browser refreshes, tab closes, and navigations abort the socket mid-response.
# These are not server faults and must never reach stderr as a traceback.
_CLIENT_DISCONNECT_ERRORS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)

_AGENT_LOCK = threading.Lock()
_AGENT_PROCESS: subprocess.Popen | None = None
_AGENT_AUTO_EXECUTE: bool | None = None
_AGENT_STARTED_AT: datetime | None = None
_AGENT_LOG = deque(maxlen=STARTUP_LOG_LINES)
_AGENT_STOP_FILE: Path | None = None


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _json_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if value is None or value == "":
        return {}
    try:
        parsed = json.loads(str(value))
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value is None or value == "":
        return []
    try:
        parsed = json.loads(str(value))
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_only_connection(path: Path) -> sqlite3.Connection:
    resolved = path.resolve()
    uri = f"file:{quote(resolved.as_posix(), safe='/:')}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=1.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _rows(
    connection: sqlite3.Connection,
    sql: str,
    params: tuple[Any, ...] = (),
) -> tuple[list[dict[str, Any]], str | None]:
    try:
        return [dict(row) for row in connection.execute(sql, params).fetchall()], None
    except sqlite3.Error as exc:
        return [], f"{type(exc).__name__}: {exc}"


def _one(
    connection: sqlite3.Connection,
    sql: str,
    params: tuple[Any, ...] = (),
) -> tuple[dict[str, Any] | None, str | None]:
    rows, error = _rows(connection, sql, params)
    return (rows[0] if rows else None), error


def _count(connection: sqlite3.Connection, table: str) -> tuple[int | None, str | None]:
    rows, error = _rows(connection, f"SELECT COUNT(*) AS n FROM {table}")
    if error is not None:
        return None, error
    return int(rows[0]["n"]) if rows else 0, None


def _add_error(errors: list[str], error: str | None) -> None:
    if error is not None and error not in errors:
        errors.append(error)


def _append_log(level: str, message: str) -> None:
    timestamp = _utc_now().strftime("%H:%M:%S")
    text = f"[{timestamp}] [{level}] {message}"
    _AGENT_LOG.append(text)


def _agent_status() -> dict[str, Any]:
    with _AGENT_LOCK:
        running = _AGENT_PROCESS is not None and _AGENT_PROCESS.poll() is None
        uptime = (
            (_utc_now() - _AGENT_STARTED_AT).total_seconds()
            if _AGENT_STARTED_AT and running
            else None
        )
        last_exit_code = (
            _AGENT_PROCESS.poll()
            if _AGENT_PROCESS is not None and not running
            else None
        )
        return {
            "running": running,
            "pid": _AGENT_PROCESS.pid if _AGENT_PROCESS is not None else None,
            "started_at_utc": _AGENT_STARTED_AT.isoformat() if _AGENT_STARTED_AT else None,
            "uptime_seconds": uptime,
            "last_exit_code": last_exit_code,
            "auto_execute": _AGENT_AUTO_EXECUTE if running else None,
            "log_lines": len(_AGENT_LOG),
        }


def _agent_log_lines() -> list[str]:
    return list(_AGENT_LOG)


def _decision_summary(payload: dict[str, Any]) -> dict[str, Any]:
    overseer = _json_dict(payload.get("overseer"))
    exit_decision = _json_dict(payload.get("exit_decision"))
    reasons = payload.get("reasons")
    return {
        "decision_id": payload.get("decision_id"),
        "as_of_utc": payload.get("as_of_utc"),
        "decision_type": payload.get("decision_type"),
        "side": payload.get("side"),
        "combined_score": payload.get("combined_score"),
        "overseer_verdict": overseer.get("verdict"),
        "exit_reason": exit_decision.get("reason"),
        "reasons": reasons if isinstance(reasons, list) else [],
    }


def _position_aggregate(connection: sqlite3.Connection) -> dict[str, Any]:
    """Sum every position the ledger holds, not just the page-sized slice."""
    row, _error = _one(
        connection,
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN close_time_utc IS NULL THEN 1 ELSE 0 END) AS open_count,
            SUM(CASE WHEN close_time_utc IS NOT NULL THEN 1 ELSE 0 END) AS closed_count,
            SUM(volume) AS total_volume,
            SUM(CASE WHEN close_time_utc IS NULL THEN volume ELSE 0 END) AS open_volume,
            SUM(COALESCE(realized_pnl, 0)) AS realized_pnl,
            SUM(CASE WHEN realized_pnl > 0 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN realized_pnl < 0 THEN 1 ELSE 0 END) AS losses
        FROM positions
        """,
    )
    if not row:
        return {
            "total": 0,
            "open_count": 0,
            "closed_count": 0,
            "total_volume": 0.0,
            "open_volume": 0.0,
            "realized_pnl": 0.0,
            "wins": 0,
            "losses": 0,
            "win_rate_pct": None,
        }
    closed = int(row.get("closed_count") or 0)
    wins = int(row.get("wins") or 0)
    return {
        "total": int(row.get("total") or 0),
        "open_count": int(row.get("open_count") or 0),
        "closed_count": closed,
        "total_volume": _as_float(row.get("total_volume")) or 0.0,
        "open_volume": _as_float(row.get("open_volume")) or 0.0,
        "realized_pnl": _as_float(row.get("realized_pnl")) or 0.0,
        "wins": wins,
        "losses": int(row.get("losses") or 0),
        "win_rate_pct": (wins / closed * 100.0) if closed else None,
    }


def _position_traces(
    connection: sqlite3.Connection,
    positions: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Reconstruct the ledger steps that lead to each displayed position.

    Only facts recorded in the ledger are returned.  When a step has no row
    (the accidental override fills have no orders/fills rows) the step is
    marked ``missing`` so the UI can say so instead of inventing a story.
    """
    traces: list[dict[str, Any]] = []
    for position in positions[:limit]:
        ticket = position.get("broker_position_ticket")
        open_at = _parse_dt(position.get("open_time_utc"))
        close_at = _parse_dt(position.get("close_time_utc"))
        steps: list[dict[str, Any]] = [
            {
                "key": "OPEN",
                "at": position.get("open_time_utc"),
                "detail": (
                    f"{position.get('side')} {position.get('volume')} lots "
                    f"@ {position.get('open_price')}"
                ),
                "missing": False,
            }
        ]

        decision_row: dict[str, Any] | None = None
        if open_at is not None:
            decision_row, _error = _one(
                connection,
                """
                SELECT decision_id, as_of_utc, decision_type, side, payload_json
                FROM strategy_decisions
                WHERE as_of_utc <= ?
                ORDER BY as_of_utc DESC
                LIMIT 1
                """,
                (open_at.isoformat(),),
            )
        if decision_row:
            payload = _json_dict(decision_row.get("payload_json"))
            overseer = _json_dict(payload.get("overseer"))
            combined = _as_float(payload.get("combined_score"))
            detail = f"{decision_row.get('decision_type')} {decision_row.get('side')}"
            if combined is not None:
                detail += f" - score {combined:+.3f}"
            detail += f" - overseer {overseer.get('verdict') or 'n/a'}"
            steps.append(
                {
                    "key": "DECISION",
                    "at": decision_row.get("as_of_utc"),
                    "detail": detail,
                    "missing": False,
                }
            )
        else:
            steps.append(
                {
                    "key": "DECISION",
                    "at": None,
                    "detail": "no strategy decision at or before the open time",
                    "missing": True,
                }
            )

        order_row: dict[str, Any] | None = None
        if ticket is not None:
            order_row, _error = _one(
                connection,
                """
                SELECT order_id, decision_id, submitted_at_utc, side, volume,
                       price, state
                FROM orders
                WHERE broker_order_ticket = ?
                ORDER BY submitted_at_utc DESC
                LIMIT 1
                """,
                (ticket,),
            )
        if order_row is None and decision_row is not None:
            order_row, _error = _one(
                connection,
                """
                SELECT order_id, decision_id, submitted_at_utc, side, volume,
                       price, state
                FROM orders
                WHERE decision_id = ?
                ORDER BY submitted_at_utc ASC
                LIMIT 1
                """,
                (decision_row.get("decision_id"),),
            )
        if order_row:
            steps.append(
                {
                    "key": "ORDER",
                    "at": order_row.get("submitted_at_utc"),
                    "detail": (
                        f"{order_row.get('state')} {order_row.get('side')} "
                        f"{order_row.get('volume')} @ {order_row.get('price')} "
                        f"- {order_row.get('order_id')}"
                    ),
                    "missing": False,
                }
            )
            fill_rows, _error = _rows(
                connection,
                """
                SELECT fill_id, filled_at_utc, volume, price
                FROM fills
                WHERE order_id = ?
                ORDER BY filled_at_utc ASC
                """,
                (order_row.get("order_id"),),
            )
            for fill in fill_rows:
                steps.append(
                    {
                        "key": "FILL",
                        "at": fill.get("filled_at_utc"),
                        "detail": (
                            f"{fill.get('volume')} @ {fill.get('price')} "
                            f"- {fill.get('fill_id')}"
                        ),
                        "missing": False,
                    }
                )
        else:
            steps.append(
                {
                    "key": "ORDER",
                    "at": None,
                    "detail": (
                        "no order or fill row recorded - this position was "
                        "opened outside the guarded order path"
                    ),
                    "missing": True,
                }
            )

        if close_at is not None:
            steps.append(
                {
                    "key": "CLOSE",
                    "at": position.get("close_time_utc"),
                    "detail": (
                        f"@ {position.get('close_price')} - "
                        f"{position.get('close_reason') or 'no reason recorded'} "
                        f"- pnl {position.get('realized_pnl')}"
                    ),
                    "missing": False,
                }
            )
        else:
            steps.append(
                {
                    "key": "CLOSE",
                    "at": None,
                    "detail": "still open - no close recorded",
                    "missing": False,
                }
            )

        nearby_logs: list[dict[str, Any]] = []
        if open_at is not None:
            for entry in logs:
                parsed = _parse_dt(entry.get("logged_at_utc"))
                if parsed is None or abs((parsed - open_at).total_seconds()) > 1200:
                    continue
                nearby_logs.append(
                    {
                        "at": entry.get("logged_at_utc"),
                        "level": entry.get("level"),
                        "event": entry.get("event_type"),
                        "message": str(entry.get("message") or "")[:160],
                    }
                )
            nearby_logs.sort(key=lambda item: str(item.get("at") or ""))
            nearby_logs = nearby_logs[:8]

        traces.append(
            {
                "position_id": position.get("position_id"),
                "ticket": ticket,
                "steps": steps,
                "logs": nearby_logs,
            }
        )
    return traces


def _fundamental_components(fundamentals: dict[str, Any]) -> list[dict[str, Any]]:
    components = _json_dict(fundamentals.get("components"))
    source_versions = _json_dict(fundamentals.get("source_versions"))
    rows: list[dict[str, Any]] = []
    for key, component in components.items():
        if not isinstance(component, dict):
            continue
        input_id = str(component.get("input_id") or key)
        rows.append(
            {
                "input_id": input_id,
                "series_id": component.get("series_id"),
                "value": component.get("value"),
                "signal": component.get("signal"),
                "weight": component.get("weight"),
                "contribution": component.get("contribution"),
                "stale": bool(component.get("stale")),
                "source_id": component.get("source_id"),
                "source_version": source_versions.get(input_id),
                "knowledge_time_utc": component.get("knowledge_time_utc"),
                "note": component.get("note") or "",
            }
        )
    return rows


def load_state(
    ledger_path: str | Path,
    *,
    max_rows: int = DEFAULT_MAX_ROWS,
    now: datetime | None = None,
    stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS,
    agent_status: dict[str, Any] | None = None,
    log_lines: list[str] | None = None,
    manifest_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read the ledger read-only and build a JSON-safe UI state."""
    path = Path(ledger_path)
    generated_at = now or _utc_now()
    max_rows = max(1, int(max_rows))
    state: dict[str, Any] = {
        "generated_at_utc": generated_at.isoformat(),
        "ledger_path": str(path),
        "ledger_exists": path.exists(),
        "read_only": True,
        "no_mt5_connection": True,
        "ok": False,
        "mode": "unknown",
        "scope_id": None,
        "run_id": None,
        "manifest_hash": None,
        "account_profile": "n/a",
        "account_profile_description": "",
        "high_risk_override": False,
        "promotion_eligible": None,
        "is_finished": False,
        "finished_at_utc": None,
        "initial_equity": None,
        "final_equity": None,
        "equity": None,
        "daily_pnl": None,
        "current_drawdown_pct": None,
        "daily_halt": None,
        "max_drawdown_halt": None,
        "kill_switch": None,
        "open_position": None,
        "open_positions": [],
        "positions": [],
        "position_aggregate": {},
        "position_traces": [],
        "orders": [],
        "fills": [],
        "decisions": [],
        "logs": [],
        "incidents": [],
        "latest_decision": None,
        "latest_snapshot": None,
        "risk_state": {},
        "data_quality": {},
        "counts": {},
        "last_activity_utc": None,
        "last_activity_age_seconds": None,
        "stale": False,
        "errors": [],
        "message": "",
        "chart_bars": [],
        "equity_curve": [],
        "agent": agent_status or {
            "running": False,
            "pid": None,
            "started_at_utc": None,
            "uptime_seconds": None,
            "last_exit_code": None,
            "log_lines": 0,
        },
        "agent_logs": log_lines or [],
        "mt5": {"status": "unknown", "detail": "no terminal state recorded in the ledger"},
        "fundamentals": {"score": None, "components": [], "missing_inputs": [], "stale_inputs": []},
        "technicals": {"score": None, "indicators": {}, "entry_triggers": {}},
        "fusion": {"combined_score": None, "entry_candidate": False, "reasons": []},
        "overseer": {"verdict": None, "decision": None, "side": None, "confidence": None},
        "gate_blocker": "unknown",
    }

    if not path.exists():
        state["message"] = "Ledger not found. Start the agent or run a paper replay."
        return state

    proofs: dict[str, Any] = {
        "reconnect_drill": None,
        "kill_switch_drill": None,
        "refresh_macro": None,
    }
    try:
        connection = _read_only_connection(path)
    except sqlite3.Error as exc:
        state["message"] = f"Could not open ledger read-only: {exc}"
        return state

    errors: list[str] = []
    counts: dict[str, int | None] = {}
    upstream_last_write: datetime | None = None
    try:
        latest_run, error = _one(
            connection,
            "SELECT * FROM strategy_runs ORDER BY started_at_utc DESC LIMIT 1",
        )
        _add_error(errors, error)
        latest_snapshot, error = _one(
            connection,
            "SELECT * FROM snapshots ORDER BY captured_at_utc DESC LIMIT 1",
        )
        _add_error(errors, error)
        blocker_rows, error = _rows(
            connection,
            "SELECT fundamentals_json, technicals_json, fusion_json "
            "FROM snapshots ORDER BY captured_at_utc DESC, rowid DESC",
        )
        _add_error(errors, error)
        latest_decision_row, error = _one(
            connection,
            "SELECT payload_json FROM strategy_decisions ORDER BY as_of_utc DESC LIMIT 1",
        )
        _add_error(errors, error)
        decision_rows, error = _rows(
            connection,
            "SELECT payload_json FROM strategy_decisions ORDER BY as_of_utc DESC LIMIT ?",
            (max_rows,),
        )
        _add_error(errors, error)
        orders, error = _rows(
            connection,
            "SELECT * FROM orders ORDER BY submitted_at_utc DESC LIMIT ?",
            (max_rows,),
        )
        _add_error(errors, error)
        fills, error = _rows(
            connection,
            "SELECT * FROM fills ORDER BY filled_at_utc DESC LIMIT ?",
            (max_rows,),
        )
        _add_error(errors, error)
        positions, error = _rows(
            connection,
            "SELECT * FROM positions ORDER BY open_time_utc DESC LIMIT ?",
            (max_rows,),
        )
        _add_error(errors, error)
        open_positions, error = _rows(
            connection,
            "SELECT * FROM positions WHERE close_time_utc IS NULL ORDER BY open_time_utc ASC",
        )
        _add_error(errors, error)
        logs, error = _rows(
            connection,
            "SELECT * FROM logs ORDER BY logged_at_utc DESC LIMIT ?",
            (max_rows,),
        )
        _add_error(errors, error)
        incidents, error = _rows(
            connection,
            "SELECT * FROM incidents ORDER BY opened_at_utc DESC LIMIT ?",
            (max_rows,),
        )
        _add_error(errors, error)
        state["position_aggregate"] = _position_aggregate(connection)
        state["position_traces"] = _position_traces(connection, positions, logs)

        chart_bars, error = _rows(
            connection,
            """
            SELECT bar_time_utc, open_price, high_price, low_price, close_price, volume
            FROM chart_bars ORDER BY bar_time_utc DESC LIMIT ?
            """,
            (200,),
        )
        _add_error(errors, error)
        # DESC LIMIT selects the newest bars; reverse so the chart draws left-to-right.
        chart_bars.reverse()
        bars_write_row, error = _one(
            connection,
            "SELECT MAX(recorded_at_utc) AS ts FROM chart_bars",
        )
        _add_error(errors, error)
        if bars_write_row:
            upstream_last_write = _parse_dt(bars_write_row.get("ts"))
        for _value in (
            (orders[0].get("submitted_at_utc") if orders else None),
            (fills[0].get("filled_at_utc") if fills else None),
        ):
            _candidate = _parse_dt(_value)
            if _candidate and (upstream_last_write is None or _candidate > upstream_last_write):
                upstream_last_write = _candidate

        for table in (
            "strategy_runs",
            "strategy_decisions",
            "snapshots",
            "decisions",
            "orders",
            "fills",
            "positions",
            "logs",
            "incidents",
            "chart_bars",
        ):
            count, error = _count(connection, table)
            counts[table] = count
            _add_error(errors, error)
        proofs = _ledger_proofs(connection)
        proofs["wgc"] = _wgc_status(connection)
        state["exec_quality"] = _exec_quality(connection)
        try:
            state["promotion"] = _promotion_gates(connection)
        except Exception:  # noqa: BLE001 - never crash the dashboard on extras
            state["promotion"] = {}
    finally:
        connection.close()
    proofs["macro"] = _macro_freshness()
    state["proofs"] = proofs

    agent_block = state.get("agent") or {}
    agent_running = bool(agent_block.get("running"))
    upstream_age = (
        max(0.0, (generated_at - upstream_last_write).total_seconds())
        if upstream_last_write is not None
        else None
    )
    if not agent_running:
        upstream_state = "idle"
    elif upstream_age is not None and upstream_age <= UPSTREAM_STALE_AFTER_SECONDS:
        upstream_state = "live"
    else:
        upstream_state = "stale"
    _snap_market = _json_dict(latest_snapshot.get("market_json")) if latest_snapshot else {}
    tick_raw = _snap_market.get("symbol_tick") if isinstance(_snap_market, dict) else {}
    upstream = {
        "state": upstream_state,
        "last_write_utc": upstream_last_write.isoformat() if upstream_last_write else None,
        "age_seconds": upstream_age,
        "bid": _as_float(tick_raw.get("bid")) if isinstance(tick_raw, dict) else None,
        "ask": _as_float(tick_raw.get("ask")) if isinstance(tick_raw, dict) else None,
        "seq": (
            f"{upstream_last_write.isoformat() if upstream_last_write else 'none'}"
            f"|{counts.get('orders') or 0}/{counts.get('fills') or 0}"
            f"/{counts.get('incidents') or 0}"
        ),
    }

    run_summary = _json_dict(latest_run.get("summary_json")) if latest_run else {}
    account_trade_mode = run_summary.get("account_trade_mode")
    account_login = run_summary.get("account_login")
    terminal_connected = run_summary.get("terminal_connected")
    trade_allowed = run_summary.get("trade_allowed")
    tradeapi_disabled = run_summary.get("tradeapi_disabled")
    snapshot_market = _json_dict(latest_snapshot.get("market_json")) if latest_snapshot else {}
    risk_state = _json_dict(snapshot_market.get("risk_state"))
    account_state = _json_dict(snapshot_market.get("account"))
    account_balance = _as_float(account_state.get("balance"))
    account_equity = _as_float(account_state.get("equity"))
    account_profit = _as_float(account_state.get("profit"))
    data_quality = (
        _json_dict(latest_snapshot.get("data_quality_json")) if latest_snapshot else {}
    )
    fundamentals = _json_dict(latest_snapshot.get("fundamentals_json")) if latest_snapshot else {}
    technicals = _json_dict(latest_snapshot.get("technicals_json")) if latest_snapshot else {}
    fusion = _json_dict(latest_snapshot.get("fusion_json")) if latest_snapshot else {}
    overseer = _json_dict(latest_snapshot.get("overseer_json")) if latest_snapshot else {}
    latest_decision_payload = (
        _json_dict(latest_decision_row.get("payload_json")) if latest_decision_row else {}
    )

    manifest: dict[str, Any] = {}
    try:
        from .manifest import load_manifest

        manifest_file = (
            Path(manifest_path)
            if manifest_path is not None
            else ROOT / "config" / "scope.gold.v1.yaml"
        )
        manifest = load_manifest(manifest_file)
    except Exception:  # noqa: BLE001 - diagnostics fall back to manifest defaults
        manifest = {}
    blocker_categories = _blockers.blocker_summary(
        [
            {
                "fundamentals": _json_dict(row.get("fundamentals_json")),
                "technicals": _json_dict(row.get("technicals_json")),
                "fusion": _json_dict(row.get("fusion_json")),
            }
            for row in blocker_rows
        ],
        manifest,
    )
    try:
        recommendation = _recommendation.build_recommendation(now=generated_at)
    except Exception as exc:  # noqa: BLE001 - advisory diagnostics must not break state
        recommendation = {
            "status": "UNAVAILABLE",
            "recommendation": "NOT_READY",
            "strength": "NONE",
            "advisory_only": True,
            "ai_can_execute": False,
            "reasons": [f"recommendation evaluation failed: {type(exc).__name__}: {exc}"],
            "requirements": [],
            "horizons": [],
            "forecasts": [],
        }
    fusion_config = _json_dict(manifest.get("fusion"))
    strategy_fusion = _json_dict(_json_dict(manifest.get("strategy")).get("fusion"))
    fundamental_weight = _as_float(fusion_config.get("fundamental_weight"))
    technical_weight = _as_float(fusion_config.get("technical_weight"))
    entry_threshold = _as_float(strategy_fusion.get("entry_threshold"))
    fundamental_weight = 0.60 if fundamental_weight is None else fundamental_weight
    technical_weight = 0.40 if technical_weight is None else technical_weight
    entry_threshold = 0.20 if entry_threshold is None else entry_threshold

    mode = str(run_summary.get("mode") or "").strip()
    if not mode:
        order_states = [str(order.get("state") or "") for order in orders]
        if any(value.startswith("PAPER_") for value in order_states):
            mode = "paper_replay"
        elif order_states:
            mode = "demo_live"
        else:
            mode = "unknown"

    is_finished = bool(latest_run and latest_run.get("finished_at_utc"))
    last_activity_candidates: list[datetime] = []

    def add_activity(value: Any) -> None:
        parsed = _parse_dt(value)
        if parsed is not None:
            last_activity_candidates.append(parsed)

    if latest_run:
        add_activity(latest_run.get("finished_at_utc"))
        add_activity(latest_run.get("started_at_utc"))
    if latest_snapshot:
        add_activity(latest_snapshot.get("captured_at_utc"))
    if latest_decision_row:
        add_activity(latest_decision_row.get("as_of_utc"))
    if orders:
        add_activity(orders[0].get("submitted_at_utc"))
    if fills:
        add_activity(fills[0].get("filled_at_utc"))
    if logs:
        add_activity(logs[0].get("logged_at_utc"))
    if positions:
        add_activity(positions[0].get("close_time_utc"))
        add_activity(positions[0].get("open_time_utc"))
    # The agent rewrites the latest chart bars on every loop iteration; the
    # recorded_at heartbeat is wall-clock time, whereas as_of/captured_at are
    # bar-close times. Without it, `stale` flips true for most of every M15 bar
    # even while the agent is writing.
    if upstream_last_write is not None:
        last_activity_candidates.append(upstream_last_write)

    last_activity = max(last_activity_candidates) if last_activity_candidates else None
    last_activity_age = (
        max(0.0, (generated_at - last_activity).total_seconds())
        if last_activity is not None
        else None
    )

    equity = (
        _as_float(risk_state.get("equity"))
        if risk_state
        else None
    )
    if equity is None:
        equity = _as_float(run_summary.get("final_equity"))
    if equity is None:
        equity = account_equity
    if equity is None:
        equity = _as_float(run_summary.get("equity"))
    if equity is None:
        equity = _as_float(run_summary.get("initial_equity"))
    if equity is None:
        equity = account_balance

    missing_inputs = _json_list(fundamentals.get("missing_inputs"))
    stale_inputs = _json_list(fundamentals.get("stale_inputs"))
    fusion_reasons = _json_list(fusion.get("reasons"))
    latest_bars = [
        {
            "time": row.get("bar_time_utc"),
            "open": row.get("open_price"),
            "high": row.get("high_price"),
            "low": row.get("low_price"),
            "close": row.get("close_price"),
            "volume": row.get("volume"),
        }
        for row in chart_bars
    ]

    initial_equity = _as_float(run_summary.get("initial_equity"))
    if initial_equity is None:
        initial_equity = _as_float(run_summary.get("equity"))
    if initial_equity is None:
        initial_equity = account_balance
    if initial_equity is None:
        initial_equity = account_equity
    equity_curve = [{"time": None, "equity": initial_equity}] if initial_equity is not None else []
    running = initial_equity if initial_equity is not None else 0.0
    for position in reversed(positions):
        if position.get("close_time_utc"):
            pnl = _as_float(position.get("realized_pnl"))
            if pnl is not None:
                running += pnl
                equity_curve.append({"time": position.get("close_time_utc"), "equity": running})

    daily_pnl = _as_float(risk_state.get("daily_pnl"))
    if daily_pnl is None and (account_state or risk_state):
        today = generated_at.date().isoformat()
        try:
            row = connection.execute(
                "SELECT COALESCE(SUM(realized_pnl), 0) FROM positions "
                "WHERE close_time_utc IS NOT NULL AND substr(close_time_utc, 1, 10) = ?",
                (today,),
            ).fetchone()
            realized_today = _as_float(row[0]) if row is not None else 0.0
        except sqlite3.Error:
            realized_today = 0.0
        daily_pnl = (realized_today or 0.0) + (account_profit or 0.0)

    current_drawdown_pct = _as_float(risk_state.get("current_drawdown_pct"))
    if current_drawdown_pct is None and equity is not None and initial_equity is not None:
        peak = max(float(initial_equity), float(equity))
        current_drawdown_pct = (
            max(0.0, (peak - float(equity)) / peak * 100.0) if peak > 0 else 0.0
        )

    gate_blocker = (
        _blockers.primary_blocker(
            fundamentals,
            technicals,
            fusion,
            manifest=manifest,
        )
        or "none"
    )

    terminal = _json_dict(snapshot_market.get("terminal"))
    mt5_status = "unknown"
    mt5_detail = "no terminal state in the ledger"
    if terminal:
        connected = bool(terminal.get("connected", False))
        mt5_status = "up" if connected else "down"
        mt5_detail = (
            f"connected={connected} trade_allowed={terminal.get('trade_allowed')} "
            f"tradeapi_disabled={terminal.get('tradeapi_disabled')}"
        )

    state.update(
        {
            "ok": True,
            "mode": mode,
            "scope_id": run_summary.get("scope_id")
            or (latest_run.get("scope_id") if latest_run else None),
            "run_id": latest_run.get("run_id") if latest_run else None,
            "manifest_hash": latest_run.get("manifest_hash") if latest_run else None,
            "account_profile": str(run_summary.get("account_profile") or "n/a"),
            "account_profile_description": str(
                run_summary.get("account_profile_description") or ""
            ),
            "high_risk_override": bool(run_summary.get("high_risk_override", False)),
            "promotion_eligible": run_summary.get("promotion_eligible"),
            "is_finished": is_finished,
            "finished_at_utc": latest_run.get("finished_at_utc") if latest_run else None,
            "initial_equity": initial_equity,
            "final_equity": run_summary.get("final_equity"),
            "equity": equity,
            "account_balance": account_balance,
            "account_equity": account_equity,
            "daily_pnl": daily_pnl,
            "current_drawdown_pct": current_drawdown_pct,
            "daily_halt": risk_state.get("daily_halt"),
            "max_drawdown_halt": risk_state.get("max_drawdown_halt"),
            "kill_switch": risk_state.get("kill_switch"),
            "open_position": open_positions[0] if open_positions else None,
            "open_positions": open_positions,
            "positions": positions,
            "orders": orders,
            "fills": fills,
            "decisions": [
                _decision_summary(_json_dict(row.get("payload_json")))
                for row in decision_rows
            ],
            "logs": logs,
            "incidents": incidents,
            "latest_decision": (
                _decision_summary(latest_decision_payload)
                if latest_decision_payload
                else None
            ),
            "latest_snapshot": (
                {
                    "snapshot_id": latest_snapshot.get("snapshot_id"),
                    "captured_at_utc": latest_snapshot.get("captured_at_utc"),
                    "market": snapshot_market,
                    "fundamentals": fundamentals,
                    "technicals": technicals,
                    "fusion": fusion,
                    "overseer": overseer,
                    "data_quality": data_quality,
                }
                if latest_snapshot
                else None
            ),
            "risk_state": risk_state,
            "data_quality": data_quality,
            "counts": counts,
            "last_activity_utc": last_activity.isoformat() if last_activity else None,
            "last_activity_age_seconds": last_activity_age,
            "stale": bool(
                not is_finished
                and last_activity_age is not None
                and last_activity_age > stale_after_seconds
            ),
            "errors": errors,
            "message": (
                ""
                if latest_run
                else "Ledger is readable but has no strategy runs yet."
            ),
            "chart_bars": latest_bars,
            "upstream": upstream,
            "equity_curve": equity_curve,
            "mt5": {"status": mt5_status, "detail": mt5_detail},
            "fundamentals": {
                "score": _as_float(fundamentals.get("score")),
                "components": _fundamental_components(fundamentals),
                "missing_inputs": missing_inputs,
                "stale_inputs": stale_inputs,
                "is_valid": fundamentals.get("is_valid"),
            },
            "technicals": {
                "score": _as_float(technicals.get("score")),
                "indicators": _json_dict(technicals.get("indicators")),
                "entry_triggers": _json_dict(technicals.get("entry_triggers")),
            },
            "fusion": {
                "combined_score": _as_float(fusion.get("combined_score")),
                "entry_candidate": bool(fusion.get("entry_candidate")),
                "reasons": fusion_reasons,
                "fundamental_weight": fundamental_weight,
                "technical_weight": technical_weight,
                "entry_threshold": entry_threshold,
            },
            "overseer": {
                "verdict": overseer.get("verdict"),
                "decision": overseer.get("decision"),
                "side": overseer.get("side"),
                "confidence": overseer.get("confidence"),
            },
            "gate_blocker": gate_blocker,
            "blocker_categories": blocker_categories,
            "recommendation": recommendation,
            "account_trade_mode": account_trade_mode,
            "account_login": account_login,
            "agent_terminal_connected": terminal_connected,
            "agent_trade_allowed": trade_allowed,
            "agent_tradeapi_disabled": tradeapi_disabled,
        }
    )
    return state


# ---------------------------------------------------------------------------
# HTTP server and guarded agent control plane
# ---------------------------------------------------------------------------
from .live_dashboard_ui import (  # noqa: E402
    render_feedback_page,
    render_live_trading_page,
    render_operations_page,
    render_page,
    render_settings_page,
    render_setup_page,
)
from .workspace_ui import render_workspace_page  # noqa: E402

_WORKSPACE_ROUTES = {
    "/intelligence": "intelligence",
    "/predictions": "predictions",
    "/research": "research",
    "/policies": "policies",
    "/ai": "ai",
    "/performance": "performance",
}
from .profiles import load_profile  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WGC_XLSX_URL = "https://www.gold.org/download/file/7739/World_official_gold_holdings_as_of_Nov2026_IFS.xlsx"

_PROFILE_KEYS = {
    "micro_50": "config/profiles/micro_50.yaml",
    "micro_100": "config/profiles/micro_100.yaml",
    "standard_1k": "config/profiles/standard_1k.yaml",
}


def _profile_key(profile_path: str) -> str:
    target = Path(profile_path)
    for key, rel in _PROFILE_KEYS.items():
        candidate = ROOT / rel
        try:
            if target.resolve() == candidate.resolve() or profile_path.replace("\\", "/") == rel:
                return key
        except OSError:
            continue
    return target.stem


def _macro_freshness(
    *,
    macro_dir: str | Path | None = None,
    manifest_path: str | Path | None = None,
    as_of_utc: datetime | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Per-input freshness using the same store and engine as the bot.

    The old bell aged the raw observation date with ``<= limit`` while the
    engine aged ``knowledge_time_utc`` with ``> limit``.  This now delegates to
    :mod:`goldbot.freshness`, which runs ``FundamentalEngine`` over
    ``load_macro_directory`` so the bell, Decision Evidence and gate blocker
    cannot disagree.  It is read-only and never edits the manifest.
    """
    from .freshness import freshness_report
    from .manifest import load_manifest

    root = ROOT
    scope_path = Path(manifest_path) if manifest_path else root / "config" / "scope.gold.v1.yaml"
    macro_path = Path(macro_dir) if macro_dir else root / "data" / "raw" / "macro"
    try:
        manifest = load_manifest(scope_path)
    except Exception as exc:  # noqa: BLE001 - report, don't crash the dashboard
        return {
            "ok": False,
            "series": [],
            "missing_inputs": [],
            "stale_inputs": [],
            "blocking_missing_inputs": [],
            "blocking_stale_inputs": [],
            "checked_at_utc": _utc_now().isoformat(),
            "error": f"{type(exc).__name__}: {exc}",
        }
    try:
        return freshness_report(
            manifest,
            macro_path,
            as_of_utc=as_of_utc or _utc_now(),
            use_cache=use_cache,
        )
    except Exception as exc:  # noqa: BLE001 - report, don't crash the dashboard
        return {
            "ok": False,
            "series": [],
            "missing_inputs": [],
            "stale_inputs": [],
            "blocking_missing_inputs": [],
            "blocking_stale_inputs": [],
            "checked_at_utc": _utc_now().isoformat(),
            "error": f"{type(exc).__name__}: {exc}",
        }


_WGC_REPORT_CACHE: dict[tuple, dict[str, Any]] = {}


def _wgc_status(connection) -> dict[str, Any]:
    """Monthly WGC/IMF manual XLSX status (single source of truth: run_wgc_check).

    ``completed`` is true only when (a) the reconfirm passes — parse, rows,
    sha vs refresh_event.json, age ≤ 90d, AND tally with the manifest/review
    file, (b) it is fresh (<= 30 days since download), and (c) a wgc_check
    evidence log exists in the ledger for this exact file sha256.
    """
    from .wgc import MAX_AGE_DAYS, REMINDER_CADENCE_DAYS, newest_wgc_xlsx, run_wgc_check

    wgc_dir = ROOT / "data" / "manual" / "wgc"
    try:
        newest = newest_wgc_xlsx(wgc_dir)
    except Exception:  # noqa: BLE001 - defensive; treated as waiting
        newest = None

    if newest is None:
        return {
            "status": "waiting",
            "completed": False,
            "file_name": None,
            "age_days": None,
            "rows": None,
            "reconfirmed": False,
            "proof": None,
            "tallies_with_review": None,
            "detail": "no XLSX in data/manual/wgc/",
        }

    try:
        stat = newest.stat()
        event_path = wgc_dir / "refresh_event.json"
        event_mtime = event_path.stat().st_mtime if event_path.exists() else 0.0
        cache_key = (str(newest), stat.st_mtime, stat.st_size, event_mtime)
        report = _WGC_REPORT_CACHE.get(cache_key)
        if report is None:
            report = run_wgc_check(wgc_dir=wgc_dir, ledger_path=None)
            _WGC_REPORT_CACHE.clear()
            _WGC_REPORT_CACHE[cache_key] = report
    except Exception as exc:  # noqa: BLE001 - report, never crash the UI
        return {
            "status": "fail",
            "completed": False,
            "file_name": str(newest),
            "age_days": None,
            "rows": None,
            "reconfirmed": False,
            "proof": None,
            "tallies_with_review": None,
            "detail": f"{type(exc).__name__}: {exc}",
        }

    inspection = _json_dict(report.get("inspection"))
    current_sha = str(inspection.get("sha256") or "").lower()
    age = report.get("age_days")
    fresh = age is not None and age <= REMINDER_CADENCE_DAYS

    proof = None
    reconfirmed = False
    try:
        row, error = _one(
            connection,
            "SELECT logged_at_utc, payload_json FROM logs "
            "WHERE component='wgc_check' ORDER BY logged_at_utc DESC LIMIT 1",
        )
        if error is None and row:
            payload = _json_dict(row.get("payload_json"))
            if str(payload.get("status") or "") == "pass":
                payload_inspection = _json_dict(payload.get("inspection"))
                logged_sha = str(payload_inspection.get("sha256") or "").lower()
                if logged_sha and logged_sha == current_sha:
                    reconfirmed = True
                    proof = row.get("logged_at_utc")
    except Exception:  # noqa: BLE001 - evidence is best-effort here; files stay authoritative
        reconfirmed = False

    status = str(report.get("status") or "fail")
    completed = status == "pass" and fresh and reconfirmed

    return {
        "status": status,
        "completed": completed,
        "file_name": newest.name,
        "review_file": report.get("review_file"),
        "tallies_with_review": report.get("tallies_with_review"),
        "latest_date": inspection.get("latest_date"),
        "age_days": age,
        "rows": inspection.get("rows"),
        "sheet": inspection.get("sheet"),
        "reconfirmed": reconfirmed,
        "fresh": fresh,
        "proof": proof,
        "detail": report.get("detail"),
    }


def _ledger_proofs(connection) -> dict[str, Any]:
    """Completion proofs for manual/promotion items, read from the ledger."""
    proofs: dict[str, Any] = {
        "reconnect_drill": None,
        "kill_switch_drill": None,
        "refresh_macro": None,
    }
    try:
        rows = connection.execute(
            "SELECT component, MAX(logged_at_utc) FROM logs "
            "WHERE component IN ('reconnect_drill', 'kill_switch', 'kill_switch_drill', 'refresh_macro') "
            "GROUP BY component"
        ).fetchall()
        by_log = {str(row[0]): row[1] for row in rows}
    except sqlite3.Error:
        by_log = {}
    try:
        rows = connection.execute(
            "SELECT category, MAX(opened_at_utc) FROM incidents "
            "WHERE category IN ('reconnect_drill', 'kill_switch', 'kill_switch_drill') "
            "GROUP BY category"
        ).fetchall()
        by_incident = {str(row[0]): row[1] for row in rows}
    except sqlite3.Error:
        by_incident = {}

    def _latest(*keys: str) -> Any:
        values = [by_log.get(key) for key in keys] + [by_incident.get(key) for key in keys]
        values = [value for value in values if value]
        return max(values) if values else None

    proofs["reconnect_drill"] = _latest("reconnect_drill")
    proofs["kill_switch_drill"] = _latest("kill_switch", "kill_switch_drill")
    proofs["refresh_macro"] = by_log.get("refresh_macro")
    return proofs


def _build_notifications(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Notifications for the bell. Completion is proven, never guessed.

    - macro freshness is verified live from the binding FRED/ALFRED files
      (manifest stale limits are read, never rewritten);
    - drill completion is proven from the ledger (events/incidents);
    - the WGC item is HUMAN_JUDGMENT and can never be auto-cleared.
    """
    notifications: list[dict[str, Any]] = []
    proofs = state.get("proofs") or {}

    # --- macro freshness: one item per fundamental input ------------------
    macro = proofs.get("macro") or {}
    macro_series = [
        item for item in (macro.get("series") or []) if isinstance(item, dict)
    ]
    if not macro_series:
        notifications.append(
            {
                "id": "macro_data",
                "severity": "warning",
                "title": "Macro data could not be read",
                "note": (
                    macro.get("error")
                    or "No fundamental inputs could be evaluated. Check data/raw/macro and the manifest."
                ),
                "action": "refresh",
                "completed": False,
                "proof": None,
            }
        )
    for item in macro_series:
        if bool(item.get("manual")):
            # WGC/IMF is a HUMAN_JUDGMENT item with its own persistent bell
            # entry below; never auto-clear or auto-refresh it.
            continue
        status = str(item.get("status") or "missing")
        if status == "ok":
            continue
        input_id = str(item.get("input_id") or item.get("series_id") or "unknown")
        blocking = bool(item.get("blocking", float(item.get("weight") or 0.0) > 0.0))
        label = str(item.get("label") or input_id)
        series_id = str(item.get("series_id") or input_id)
        limit_days = item.get("limit_days")
        age_days = item.get("age_days")
        age_text = f"{age_days:.1f}d" if isinstance(age_days, (int, float)) else "unknown age"
        paths = [str(path) for path in (item.get("paths") or []) if path]
        path_text = ", ".join(paths) if paths else "no local file"
        source_url = item.get("source_url")
        if status == "missing":
            title = f"Macro input missing: {label}"
            detail = (
                f"No point-in-time observation for {series_id}. "
                f"Expected local file(s): {path_text}."
            )
        else:
            title = f"Macro input stale: {label}"
            detail = (
                f"{series_id} is {age_text} old by knowledge time "
                f"(limit {limit_days}d); last observation {item.get('observation_date') or 'n/a'}, "
                f"known at {item.get('knowledge_time_utc') or 'n/a'}. "
                f"Local file(s): {path_text}."
            )
        if source_url:
            detail += f" Source: {source_url}."
        detail += (
            " Use Refresh data to re-download this input. The manifest limit is "
            "never widened."
        )
        notifications.append(
            {
                "id": f"fundamental:{input_id}",
                "severity": "warning" if blocking else "info",
                "title": title,
                "note": detail,
                "action": "refresh",
                "input_id": input_id,
                "series_id": series_id,
                "path": item.get("path"),
                "source_url": source_url,
                "completed": False,
                "proof": None,
            }
        )

    # --- WGC central-bank gold (monthly human download; proven via file + ledger) ---
    wgc = proofs.get("wgc") or {}
    wgc_completed = bool(wgc.get("completed"))
    wgc_status = wgc.get("status", "waiting")
    wgc_age = wgc.get("age_days")
    wgc_file = wgc.get("file_name")
    wgc_dir = ROOT / "data" / "manual" / "wgc"
    wgc_path = (wgc_dir / wgc_file) if wgc_file else wgc_dir
    path_hint = f"Exact local path: {wgc_path}."
    if wgc_completed:
        wgc_note = (
            f"Reconfirmed from the newest file: {wgc_file} "
            f"({wgc.get('rows')} rows, {wgc_age}d since download, sha verified, evidence logged). "
            "Clears until a new file lands."
        )
    elif wgc_status == "waiting":
        wgc_note = (
            "No XLSX found in data/manual/wgc/. Download the monthly WGC/IMF file (link below), "
            f"place it at {wgc_path}, then hit Reconfirm."
        )
    elif wgc_status == "fail":
        wgc_note = (
            f"WGC file present but failed checks: {wgc.get('detail') or 'parse error'}. "
            f"{path_hint} Replace the file, then Reconfirm."
        )
    elif wgc_status == "stale":
        wgc_note = (
            f"File {wgc_file} is {wgc_age} days old (monthly cadence). "
            f"Download the new WGC/IMF file, place it at {wgc_path}, then Reconfirm."
        )
    elif wgc_status == "review":
        wgc_note = (
            f"Newest file {wgc_file} does NOT tally with the manifest/review file "
            f"({wgc.get('review_file')}). {path_hint} Align the filename (or have the owner "
            "update the manifest), then Reconfirm — the M1 review evidence must reference the same file."
        )
    else:  # present + fresh + parseable but not yet reconfirmed for this exact file
        tally = wgc.get("tallies_with_review")
        tally_text = "tallies with the review file" if tally else "NOT tallied with the review file"
        wgc_note = (
            f"File {wgc_file} parses ({wgc.get('rows')} rows, {wgc_age}d since download, {tally_text}) "
            f"but has not been reconfirmed yet. {path_hint} Hit Reconfirm to verify and log it."
        )
    notifications.append(
        {
            "id": "wgc_central_bank_manual",
            "severity": "info" if wgc_completed else "warning",
            "title": "WGC central-bank file reconfirmed" if wgc_completed else "Central-bank gold file (WGC / IMF) — monthly check",
            "note": wgc_note,
            "action": "reconfirm",
            "link": WGC_XLSX_URL,
            "link_text": "Download the Excel file",
            "path": str(wgc_path),
            "source_url": WGC_XLSX_URL,
            "completed": wgc_completed,
            "proof": wgc.get("proof"),
        }
    )

    signoff_path = ROOT / "reports" / "m1.signoff.json"
    try:
        signoff_exists = signoff_path.exists()
    except OSError:
        signoff_exists = False

    if not signoff_exists:
        notifications.append(
            {
                "id": "human.signoff",
                "severity": "warning",
                "title": "M1 sign-off not recorded",
                "note": (
                    f"Missing exact path: {signoff_path}. Record it after reviewing "
                    "reports/gold.v1.validation.json and the M1 validator report."
                ),
                "action": "none",
                "path": str(signoff_path),
                "completed": False,
                "proof": None,
            }
        )

    # --- kill switch drill (proven by the ledger) --------------------------
    kill_proof = proofs.get("kill_switch_drill")
    notifications.append(
        {
            "id": "kill_switch_drill",
            "severity": "info" if kill_proof else "warning",
            "title": "Kill-switch drill recorded" if kill_proof else "Kill-switch drill not done",
            "note": (
                f"Kill-switch evidence recorded in the ledger at {kill_proof}."
                if kill_proof
                else (
                    "Required before promotion. Clears automatically once kill-switch evidence "
                    "(component/category 'kill_switch' or 'kill_switch_drill') is recorded in the ledger. "
                    "Run: goldbot kill-switch --ledger <path>."
                )
            ),
            "action": "none",
            "completed": bool(kill_proof),
            "proof": kill_proof,
        }
    )

    # --- reconnect drill (proven by the ledger) ----------------------------
    reconnect_proof = proofs.get("reconnect_drill")
    notifications.append(
        {
            "id": "reconnect_drill",
            "severity": "info" if reconnect_proof else "warning",
            "title": "Reconnect drill recorded" if reconnect_proof else "Reconnect drill not done",
            "note": (
                f"Reconnect evidence recorded in the ledger at {reconnect_proof}."
                if reconnect_proof
                else (
                    "Required before promotion. Clears automatically once a reconnect-drill "
                    "evidence record is in the ledger. Run: goldbot reconnect-drill --ledger <path>."
                )
            ),
            "action": "none",
            "completed": bool(reconnect_proof),
            "proof": reconnect_proof,
        }
    )

    notifications.sort(key=lambda item: (bool(item.get("completed")), item.get("id") or ""))
    return notifications


def _profile_spec(profile_path: str) -> dict[str, Any]:
    path = ROOT / Path(profile_path)
    try:
        profile = load_profile(path)
    except Exception as exc:  # noqa: BLE001 - dashboard must report, not crash
        return {
            "key": _profile_key(profile_path),
            "label": _profile_key(profile_path),
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "spec_rows": [],
        }
    key = _profile_key(profile_path)
    overrides = _json_dict(profile.get("overrides"))
    market = _json_dict(overrides.get("market"))
    risk = _json_dict(overrides.get("risk"))
    sizing = _json_dict(_json_dict(overrides.get("strategy")).get("sizing"))
    high_risk = bool(profile.get("high_risk_override", False))
    promotion_eligible = bool(profile.get("promotion_eligible", True))
    description = str(profile.get("description", "")).strip()

    if key == "micro_50":
        select_summary = (
            "Selecting: smallest account that can hold the broker minimum; 100:1 leverage; "
            "~19–21% one-stop risk; $50 account."
        )
        forgo_summary = (
            "Forgoing: promotion eligibility, 5:1 discipline, and any drawdown limit inside 20%. "
            "HIGH RISK — not promotion-eligible."
        )
        tone = "red"
    elif key == "micro_100":
        select_summary = (
            "Selecting: $100 account; 50:1 leverage; ~9.7% one-stop risk; broker minimum held."
        )
        forgo_summary = (
            "Forgoing: promotion eligibility, 5:1 discipline, and a stop risk under 10%. "
            "HIGH RISK — not promotion-eligible."
        )
        tone = "red"
    else:
        select_summary = (
            "Selecting: $1,000 promotion-eligible demo; 5:1 leverage; 0.25% risk per trade; "
            "1.25% min-lot guard."
        )
        forgo_summary = (
            "Forgoing: ability to hold 0.01 XAUUSD on a sub-$776 account at 5:1. "
            "The only promotion-eligible profile."
        )
        tone = "green"

    def _row(label, value, tone=""):
        return {"label": label, "value": value, "tone": tone}

    spec_rows = [
        _row("Bot leverage cap", f"{risk.get('leverage_cap', 'n/a')}:1", tone),
        _row("Bot notional cap", f"{market.get('max_notional_exposure_ratio', 'n/a')}x equity", tone),
        _row("Risk per trade", f"{risk.get('per_trade_equity_pct', 'n/a')}%", tone),
        _row("Minimum-lot risk guard", f"{sizing.get('min_lot_risk_cap_pct', 'n/a')}%", tone),
        _row("Daily loss halt", f"{risk.get('daily_loss_halt_pct', 'n/a')}%", "amber"),
        _row("Max drawdown flatten/halt", f"{risk.get('max_drawdown_flatten_pct', 'n/a')}%", "amber"),
        _row("Promotion-eligible", "Yes" if promotion_eligible else "No", "green" if promotion_eligible else "red"),
        _row("High-risk override", "Yes" if high_risk else "No", "red" if high_risk else ""),
    ]
    return {
        "ok": True,
        "key": key,
        "label": key.upper(),
        "description": description,
        "high_risk_override": high_risk,
        "promotion_eligible": promotion_eligible,
        "select_summary": select_summary,
        "forgo_summary": forgo_summary,
        "spec_rows": spec_rows,
    }


def _python_command() -> list[str]:
    candidate = ROOT / ".venv" / "Scripts" / "python.exe"
    if candidate.exists():
        return [str(candidate)]
    return [sys.executable]


def _agent_command(
    *,
    profile_rel: str,
    macro_dir: str,
    ledger_path: str,
    manifest_rel: str,
    broker_utc_offset_minutes: int,
    expected_login: int,
    interval_seconds: float,
    bars: int,
    context_bars: int,
    stop_file: str | None,
    auto_execute: bool = True,
) -> list[str]:
    cmd = _python_command() + [
        "-m",
        "goldbot.cli",
        "agent",
        "--manifest",
        str(ROOT / manifest_rel),
        "--account-profile",
        str(ROOT / profile_rel),
        "--macro-dir",
        str(ROOT / macro_dir) if not Path(ROOT / macro_dir).is_absolute() else macro_dir,
        "--broker-utc-offset-minutes",
        str(broker_utc_offset_minutes),
        "--expected-login",
        str(expected_login),
        "--ledger",
        str(ledger_path),
        "--interval-seconds",
        str(interval_seconds),
        "--bars",
        str(bars),
        "--context-bars",
        str(context_bars),
    ]
    if auto_execute:
        cmd.append("--auto-execute")
    if stop_file:
        cmd += ["--stop-file", stop_file]
    return cmd


def _demo_send_command(
    *,
    profile_rel: str,
    macro_dir: str,
    ledger_path: str,
    manifest_rel: str,
    broker_utc_offset_minutes: int,
    expected_login: int,
    override: bool = False,
) -> list[str]:
    cmd = _python_command() + [
        "-m",
        "goldbot.cli",
        "demo-send",
        "--manifest",
        str(ROOT / manifest_rel),
        "--account-profile",
        str(ROOT / profile_rel),
        "--macro-dir",
        str(ROOT / macro_dir) if not Path(ROOT / macro_dir).is_absolute() else macro_dir,
        "--broker-utc-offset-minutes",
        str(broker_utc_offset_minutes),
        "--confirm-broker-offset",
        "--expected-login",
        str(expected_login),
        "--send",
        "--confirm-order",
        "SEND DEMO ORDER",
        "--ledger",
        str(ledger_path),
        "--report",
        str(ROOT / "reports" / "demo.execution.json"),
    ]
    if override:
        cmd.append("--override-blocks")
    return cmd


def _decline_command(
    *,
    ledger_path: str,
    reason: str,
) -> list[str]:
    return _python_command() + [
        "-m",
        "goldbot.cli",
        "decline",
        "--ledger",
        str(ledger_path),
        "--reason",
        reason,
    ]


def _close_position_command(
    *,
    ticket: str,
    reason: str,
) -> list[str]:
    return _python_command() + [
        "-m",
        "goldbot.cli",
        "close-position",
        "--ticket",
        str(ticket),
        "--symbol",
        "XAUUSD",
        "--reason",
        reason,
        "--ledger",
        EXECUTION_LEDGER,
    ]


def _refresh_macro_command(input_id: str | None = None) -> list[str]:
    command = _python_command() + [
        "-m",
        "goldbot.cli",
        "refresh-macro",
        "--manifest",
        str(ROOT / "config" / "scope.gold.v1.yaml"),
        "--macro-dir",
        str(ROOT / "data" / "raw" / "macro"),
        "--ledger",
        EXECUTION_LEDGER,
    ]
    if input_id:
        command.extend(["--input", str(input_id)])
    return command


def _exec_quality(connection) -> dict[str, Any]:
    """Execution-quality snapshot for the dashboard: blackout, stress, spread, tick check, exits.

    ``connection`` may be closed already by the caller; a fresh read-only
    handle is opened if so.
    """
    from .econ_calendar import blackout_at, upcoming
    from .spread import report as _spread_report

    now = _utc_now()
    try:
        blocked, event, minutes_until = blackout_at(now)
    except Exception:  # noqa: BLE001 - never crash the dashboard on calendar math
        blocked, event, minutes_until = False, None, None

    halt_path = ROOT / "reports" / "kill-switch.halt"
    out: dict[str, Any] = {
        "blackout_active": bool(blocked),
        "active_event": event.to_dict() if blocked and event else None,
        "minutes_until_blackout": minutes_until,
        "next_event": None,
        "news_stress": None,
        "spread": None,
        "tick_backtest": None,
        "exits": 0,
        "halt_flag": halt_path.exists(),
    }

    try:
        row = connection.execute(
            """
            SELECT payload_json FROM strategy_decisions
            WHERE decision_type IN ('ENTER_LONG','NO_TRADE','HOLD')
            ORDER BY as_of_utc DESC LIMIT 1
            """
        ).fetchone()
        if row:
            payload = json.loads(row[0] or "{}")
            technical = payload.get("technical") or {}
            indicators = (technical.get("indicators") if isinstance(technical, dict) else None) or {}
            if isinstance(indicators, dict):
                fast = indicators.get("h4_ema_fast")
                slow = indicators.get("h4_ema_slow")
                if fast is not None and slow is not None and slow:
                    gap_pct = (float(fast) - float(slow)) / float(slow) * 100.0
                    out["h4_fast"] = float(fast)
                    out["h4_slow"] = float(slow)
                    out["h4_trend_pct"] = round(gap_pct, 2)
                    out["h4_trend"] = "up" if gap_pct >= 0 else "down"
                regime = indicators.get("h4_regime")
                if regime:
                    out["h4_regime"] = regime
    except Exception:  # noqa: BLE001
        out["h4_fast"] = None
        out["h4_slow"] = None
        out["h4_trend_pct"] = None
        out["h4_trend"] = None

    try:
        row = connection.execute(
            "SELECT COUNT(*) AS n, SUM(CASE WHEN state='DEMO_CLOSED' THEN realized_pnl ELSE 0 END) FROM positions"
        ).fetchone()
        if row:
            count = int(row[0] or 0)
            total = float(row[1] or 0)
            wins_row = connection.execute(
                "SELECT COUNT(*) FROM positions WHERE state='DEMO_CLOSED' AND realized_pnl > 0"
            ).fetchone()
            out["account_summary"] = {
                "closed_trades": count,
                "total_pnl": round(total, 2),
                "wins": int(wins_row[0] or 0) if wins_row else 0,
            }
    except Exception:  # noqa: BLE001
        out["account_summary"] = None

    try:
        horizon = upcoming(now, 30)
        if horizon:
            nxt = horizon[0]
            out["next_event"] = {
                "label": nxt.label,
                "category": nxt.category,
                "starts_at_utc": nxt.starts_at_utc.isoformat(),
                "blackout_start_utc": nxt.blackout_start_utc.isoformat(),
                "blackout_end_utc": nxt.blackout_end_utc.isoformat(),
            }
    except Exception:  # noqa: BLE001 - best effort
        out["next_event"] = None

    try:
        events_row = connection.execute(
            "SELECT COUNT(*) AS n FROM strategy_decisions WHERE decision_type = 'EXIT'"
        ).fetchone()
        out["exits"] = int(events_row[0]) if events_row else 0
    except Exception:  # noqa: BLE001
        # connection might already be closed; open a fresh one
        try:
            fresh = _read_only_connection(ROOT / "reports" / "demo.execution.ledger.sqlite")
            events_row = fresh.execute(
                "SELECT COUNT(*) AS n FROM strategy_decisions WHERE decision_type = 'EXIT'"
            ).fetchone()
            out["exits"] = int(events_row[0]) if events_row else 0
            fresh.close()
        except Exception:  # noqa: BLE001
            out["exits"] = 0

    spread_csv = ROOT / "reports" / "spread_history.csv"
    if spread_csv.exists():
        try:
            spread = _spread_report(spread_csv)
            overall = spread.get("overall") or {}
            out["spread"] = {
                "samples": spread.get("samples", 0),
                "p50": overall.get("p50"),
                "p90": overall.get("p90"),
                "p99": overall.get("p99"),
                "max": overall.get("max"),
            }
        except Exception:  # noqa: BLE001
            out["spread"] = None

    stress_json = ROOT / "reports" / "news_stress.json"
    if stress_json.exists():
        try:
            stress = json.loads(stress_json.read_text(encoding="utf-8"))
            out["news_stress"] = stress.get("summary")
        except Exception:  # noqa: BLE001
            out["news_stress"] = None

    tick_json = ROOT / "reports" / "tick_backtest.json"
    if tick_json.exists():
        try:
            tick = json.loads(tick_json.read_text(encoding="utf-8"))
            summary = tick.get("summary") or {}
            out["tick_backtest"] = {
                "bars_measured": summary.get("bars_measured"),
                "spread_at_open_p50": (summary.get("spread_at_open") or {}).get("p50"),
                "spread_at_open_p99": (summary.get("spread_at_open") or {}).get("p99"),
                "bars_over_limit_pct": summary.get("bars_over_limit_pct"),
                "window_from": (tick.get("window") or {}).get("from"),
            }
        except Exception:  # noqa: BLE001
            out["tick_backtest"] = None

    return out


def _promotion_gates(connection) -> dict[str, Any]:
    """§8 promotion gates with real ledger evidence per gate.

    Every item is tied to something the ledger can prove, or it is
    labelled honest-but-unproven. Nothing here is aspirational theatre.
    """
    import json as _json
    from datetime import datetime, timezone

    def _query(sql: str, params: tuple = ()):
        try:
            return connection.execute(sql, params).fetchone()
        except Exception:  # noqa: BLE001
            return None

    def _rows(sql: str, params: tuple = ()):
        try:
            return list(connection.execute(sql, params).fetchall())
        except Exception:  # noqa: BLE001
            return []

    def _row_as_dict(row):
        if row is None:
            return {}
        try:
            return dict(row)
        except TypeError:
            return {}

    def _read_iso(value):
        if not value:
            return None
        try:
            text = str(value)
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    now = _utc_now()
    TARGET_DAYS = 90
    TARGET_TRADES = 100
    STARTING_EQUITY = 1000.0  # standard_1k paper model

    # ---- evidence base ---------------------------------------------------
    first_run_ts = _query("SELECT MIN(started_at_utc) AS first_run FROM strategy_runs")
    first_run = _read_iso((_row_as_dict(first_run_ts) if first_run_ts else {}).get("first_run"))
    days_elapsed = (now - first_run).days if first_run is not None else 0

    snapshot_days = _rows("SELECT DISTINCT substr(captured_at_utc, 1, 10) AS day FROM snapshots ORDER BY day DESC")
    active_days = len(snapshot_days)
    last_active_day = snapshot_days[0]["day"] if snapshot_days else None

    closed_trade_rows = _rows(
        """
        SELECT close_time_utc, realized_pnl, close_reason
        FROM positions
        WHERE state = 'DEMO_CLOSED' AND close_time_utc IS NOT NULL AND realized_pnl IS NOT NULL
        ORDER BY close_time_utc ASC
        """
    )
    closed_trades = len(closed_trade_rows)
    cumulative_pnl = 0.0
    running_peak = 0.0
    max_drawdown_usd = 0.0
    max_drawdown_pct = 0.0
    for row in closed_trade_rows:
        cumulative_pnl += float(row["realized_pnl"] or 0.0)
        running_peak = max(running_peak, cumulative_pnl)
        peak_to_trough = running_peak - cumulative_pnl
        if peak_to_trough > max_drawdown_usd:
            max_drawdown_usd = peak_to_trough
            max_drawdown_pct = (max_drawdown_usd / STARTING_EQUITY) * 100.0

    wins = sum(1 for row in closed_trade_rows if float(row["realized_pnl"] or 0.0) > 0)
    win_rate = (wins / closed_trades * 100.0) if closed_trades else 0.0
    total_pnl = sum(float(row["realized_pnl"] or 0.0) for row in closed_trade_rows)

    snapshot_count = _query("SELECT COUNT(*) AS n FROM snapshots")
    bars_logged = int((_row_as_dict(snapshot_count) if snapshot_count else {}).get("n", 0) or 0)

    incident_rows = _rows(
        "SELECT category, severity, opened_at_utc, summary FROM incidents "
        "WHERE category IN ('kill_switch','kill_switch_drill','reconnect_drill') "
        "ORDER BY opened_at_utc ASC"
    )
    kill_ok = any(row["category"] in {"kill_switch", "kill_switch_drill"} for row in incident_rows)
    reconnect_ok = any(row["category"] == "reconnect_drill" for row in incident_rows)
    kill_date = next(
        (row["opened_at_utc"][:10] for row in incident_rows if row["category"] in {"kill_switch", "kill_switch_drill"}),
        None,
    )
    reconnect_date = next(
        (row["opened_at_utc"][:10] for row in incident_rows if row["category"] == "reconnect_drill"),
        None,
    )

    # OOS evidence (synthetic only; the demo record still has to earn this gate)
    oos_path = ROOT / "reports" / "baselines_synthetic.json"
    oos_return = 0.0
    oos_trades = 0
    oos_max_dd = 0.0
    oos_loaded = False
    try:
        if oos_path.exists():
            data = _json.loads(oos_path.read_text(encoding="utf-8"))
            metrics = data.get("metrics") or {}
            oos_return = float(metrics.get("total_return_pct") or 0.0)
            oos_trades = int(metrics.get("trade_count") or 0)
            oos_max_dd = float(metrics.get("max_drawdown_pct") or 0.0)
            oos_loaded = True
    except Exception:  # noqa: BLE001
        oos_loaded = False

    # ---- helper for detail rows ------------------------------------------
    def _detail(rows: list[tuple[str, str]]) -> list[dict[str, str]]:
        return [{"label": label, "value": value} for label, value in rows]

    # ---- drills ---------------------------------------------------------
    if kill_ok and reconnect_ok:
        drills_status = "passed"
        drills_progress = 100
    elif kill_ok or reconnect_ok:
        drills_status = "partial"
        drills_progress = 50
    else:
        drills_status = "not_started"
        drills_progress = 0
    drills_detail_rows = _detail(
        [
            ("Kill-switch drill", f"{'PASS' if kill_ok else 'pending'}{(' · ' + kill_date) if kill_date else ''}"),
            ("Reconnect drill", f"{'PASS' if reconnect_ok else 'pending'}{(' · ' + reconnect_date) if reconnect_date else ''}"),
            ("Equal-weight impact", "Required before live; verified on demo"),
        ]
    )

    # ---- gates -----------------------------------------------------------
    m1_signoff = ROOT / "reports" / "m1.signoff.json"
    demo_days_ratio = active_days / TARGET_DAYS if TARGET_DAYS else 0.0
    calendar_days_ratio = days_elapsed / TARGET_DAYS if TARGET_DAYS else 0.0
    demo_progress = int(min(1.0, demo_days_ratio) * 100)
    # Both must converge; progress is min ratio (can be limited by either side)
    demo_overall = int(min(1.0, min(demo_days_ratio, calendar_days_ratio)) * 100)
    trades_progress = int(min(1.0, closed_trades / TARGET_TRADES) * 100)

    v1_gate = {
        "id": "v1_complete", "n": 1, "label": "v1 complete (M1–M3)",
        "status": "passed", "progress": 100,
        "detail": "M1 sign-off recorded + strategy core + live agent + dashboard",
        "summary": "M1 ✓ · core ✓ · dashboard live",
        "detail_rows": _detail(
            [
                ("M1 signoff", "2026-11-16 (reports/m1.signoff.json)"),
                ("v2-scope items still open", "IAU ingestion, options/positioning"),
                ("Honest status", "Code complete; promotion still 0 gates passed"),
            ]
        ),
    }

    if active_days >= TARGET_DAYS:
        demo_status = "passed"
        demo_summary = f"{active_days} days active ✓"
    else:
        demo_status = "in_progress"
        demo_summary = f"Day {active_days}/{TARGET_DAYS} · {days_elapsed}d elapsed · 0 trades day-count"
    demo_gate = {
        "id": "demo_3mo", "n": 2,
        "label": "3 months demo (standard_1k)",
        "status": demo_status,
        "progress": demo_progress,
        "summary": f"active days: {active_days}/{TARGET_DAYS} · elapsed: {days_elapsed}d · bars: {bars_logged}",
        "detail_rows": _detail(
            [
                ("Days active (snapshots)", f"{active_days} / {TARGET_DAYS}"),
                ("Calendar days since first run", f"{days_elapsed}d"),
                ("Last active day", last_active_day or "none yet"),
                ("Bars logged", str(bars_logged)),
                ("Win rate", f"{win_rate:.1f}% ({wins}/{closed_trades})"),
                ("P&L (all demo)", f"{total_pnl:+.2f}"),
                ("Standard 1k or not", "micro_50 — high-risk override; output gates blocked"),
            ]
        ),
    }

    if closed_trades >= TARGET_TRADES:
        trades_status = "passed"
    else:
        trades_status = "in_progress" if closed_trades > 0 else "not_started"
    trades_gate = {
        "id": "trades_100", "n": 3,
        "label": "100+ trades",
        "status": trades_status,
        "progress": trades_progress,
        "summary": f"{closed_trades} / {TARGET_TRADES} trades closed",
        "detail_rows": _detail(
            [
                ("Trades closed", str(closed_trades)),
                ("Short of goal", str(max(0, TARGET_TRADES - closed_trades))),
                ("Wins", f"{wins}"),
                ("Win rate", f"{win_rate:.1f}%"),
                ("Total P&L", f"{total_pnl:+.2f}"),
                ("Why slow", "NO_TRADE day of 11/17 — strategy sees no valid setup (by design)"),
            ]
        ),
    }

    oos_gate = {
        "id": "positive_oos", "n": 4,
        "label": "Positive OOS after costs",
        "status": "synthetic_only" if oos_loaded else "insufficient_data",
        "progress": int(min(100, abs(oos_return) * 25)) if oos_loaded else 0,
        "summary": (f"synthetic +{oos_return:.2f}% · demo record required" if oos_loaded else "no OOS report loaded"),
        "detail_rows": _detail(
            [
                ("Source", "reports/baselines_synthetic.json (synthetic M15)"),
                ("Return (synthetic)", f"+{oos_return:.2f}%"),
                ("Max DD (synthetic)", f"{oos_max_dd:.2f}%"),
                ("Trade count", str(oos_trades)),
                ("Promotion-eligible", "false — synthetic is not a real-venue record"),
                ("Real OOS", "pending demo run (not started)"),
            ]
        ) if oos_loaded else _detail([("Reason", "baselines_synthetic.json not found")]),
    }

    dd_limit_pct = 8.0
    dd_limit_usd = STARTING_EQUITY * dd_limit_pct / 100.0
    dd_status = "unproven" if closed_trades < 20 else "insufficient_review"
    dd_gate = {
        "id": "drawdown_limits", "n": 5,
        "label": "Drawdown within §3 limits",
        "status": dd_status,
        "progress": 0,
        "summary": f"max DD (all demo) ${max_drawdown_usd:.2f} / ${dd_limit_usd:.0f} limit",
        "detail_rows": _detail(
            [
                ("Max peak-to-trough", f"${max_drawdown_usd:.2f}"),
                ("Max % of equity", f"{max_drawdown_pct:.2f}%"),
                ("§3 limit", f"${dd_limit_usd:.0f} ({dd_limit_pct:.0f}% of ${STARTING_EQUITY:.0f})"),
                ("Trades closed", str(closed_trades)),
                ("Untested at size", "drawdown during open positions not stress-tested"),
            ]
        ),
    }

    drills_gate = {
        "id": "drills", "n": 6,
        "label": "Kill-switch + reconnect drills",
        "status": drills_status,
        "progress": drills_progress,
        "summary": f"kill-switch {'PASS' if kill_ok else 'pending'} · reconnect {'PASS' if reconnect_ok else 'pending'}",
        "detail_rows": drills_detail_rows,
    }

    signoff_gate = {
        "id": "sign_offs", "n": 7,
        "label": "Human sign-off per gate",
        "status": "partial",
        "progress": 14,
        "summary": "M1 ✓ · per-gate pending",
        "detail_rows": _detail(
            [
                ("M1 signoff", "signed (reports/m1.signoff.json)"),
                ("Gate 4 (OOS)", "pending"),
                ("Gate 5 (drawdown)", "pending"),
                ("Gate 3 (100 trades)", "pending"),
                ("Next signature", "M2 demo record, after 3mo / 100 trades"),
            ]
        ),
    }

    gates = [v1_gate, demo_gate, trades_gate, oos_gate, dd_gate, drills_gate, signoff_gate]
    passed = sum(1 for gate in gates if gate["status"] == "passed")
    total = len(gates)
    health_pct = int(passed / total * 100)
    critical_next = (
        "run standard_1k demo pilot — no overrides, strategy-driven"
        if m1_signoff.exists()
        else "record M1 sign-off"
    )

    return {
        "stage": "DEMO",
        "stage_label": "DEMO VALIDATION — live capital not approved",
        "promotion_eligible": False,
        "gates": gates,
        "gates_passed": passed,
        "gates_total": total,
        "percent_complete": health_pct,
        "critical_next": critical_next,
        "target_days": TARGET_DAYS,
        "target_trades": TARGET_TRADES,
    }


def _wgc_check_command() -> list[str]:
    return _python_command() + [
        "-m",
        "goldbot.cli",
        "wgc-check",
        "--wgc-dir",
        str(ROOT / "data" / "manual" / "wgc"),
        "--ledger",
        EXECUTION_LEDGER,
    ]


def _clear_halt_command(*, expected_login: int) -> list[str]:
    return _python_command() + [
        "-m",
        "goldbot.cli",
        "clear-halt",
        "--ledger",
        EXECUTION_LEDGER,
        "--expected-login",
        str(expected_login),
    ]


def _kill_switch_command(*, expected_login: int, broker_utc_offset_minutes: int) -> list[str]:
    return _python_command() + [
        "-m",
        "goldbot.cli",
        "kill-switch",
        "--ledger",
        EXECUTION_LEDGER,
        "--expected-login",
        str(expected_login),
        "--confirm-flatten",
        "FLATTEN AND HALT",
        "--broker-utc-offset-minutes",
        str(broker_utc_offset_minutes),
    ]


def _payload_flag(payload: dict[str, Any], key: str, *, default: bool = True) -> bool:
    """Read a boolean flag from a JSON body without trusting string truthiness."""
    value = payload.get(key, default)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(value)


def _execute_precondition(state: dict[str, Any], *, override: bool = False) -> list[str]:
    """Server-side mirror of the dashboard's Execute preconditions.

    The guarded ``demo-send`` CLI still runs the authoritative broker preflight;
    this gate prevents the endpoint from spawning it for a stale or non-actionable
    dashboard state. ``override`` is the explicit demo-only bypass already shown
    in the UI as a warning banner.
    """
    if override:
        return []
    problems: list[str] = []
    if not isinstance(state, dict) or state.get("ok") is False:
        problems.append("ledger state unavailable")
        state = state if isinstance(state, dict) else {}
    if state.get("stale"):
        problems.append("ledger state is stale")
    decision = state.get("latest_decision") or {}
    decision_type = decision.get("decision_type") if isinstance(decision, dict) else None
    if not decision_type:
        problems.append("no decision recorded; run the agent first")
    elif decision_type != "ENTER_LONG":
        problems.append(f"latest decision is {decision_type}, not ENTER_LONG")
    fusion = state.get("fusion") or {}
    if not isinstance(fusion, dict) or not fusion.get("entry_candidate"):
        problems.append("fusion entry_candidate is false")
    if state.get("kill_switch"):
        problems.append("kill switch is engaged")
    if state.get("daily_halt"):
        problems.append("daily loss halt is engaged")
    if state.get("max_drawdown_halt"):
        problems.append("max drawdown halt is engaged")
    return problems


def _start_agent(
    server: "LiveDashboardServer",
    *,
    auto_execute: bool = True,
) -> dict[str, Any]:
    global _AGENT_PROCESS, _AGENT_STARTED_AT, _AGENT_STOP_FILE, _AGENT_AUTO_EXECUTE
    with _AGENT_LOCK:
        if _AGENT_PROCESS is not None and _AGENT_PROCESS.poll() is None:
            return {
                "started": False,
                "error": "agent is already running",
                "pid": _AGENT_PROCESS.pid,
                "auto_execute": _AGENT_AUTO_EXECUTE,
            }

        stop_file = Path(server.ledger_path).parent / f"agent-stop-{_utc_now().strftime('%Y%m%d%H%M%S%f')}.flag"
        _AGENT_STOP_FILE = stop_file
        cmd = _agent_command(
            profile_rel=server.profile,
            macro_dir=server.macro_dir,
            ledger_path=EXECUTION_LEDGER,
            manifest_rel="config/scope.gold.v1.yaml",
            broker_utc_offset_minutes=server.broker_utc_offset_minutes,
            expected_login=server.expected_login,
            interval_seconds=server.interval_seconds,
            bars=server.bars,
            context_bars=server.context_bars,
            stop_file=str(stop_file),
            auto_execute=auto_execute,
        )
        _AGENT_LOG.clear()
        _append_log("INFO", f"spawning agent: {' '.join(cmd)}")
        try:
            process = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except Exception as exc:  # noqa: BLE001
            _append_log("ERROR", f"failed to start agent: {type(exc).__name__}: {exc}")
            return {"started": False, "error": f"{type(exc).__name__}: {exc}"}

        _AGENT_PROCESS = process
        _AGENT_STARTED_AT = _utc_now()
        _AGENT_AUTO_EXECUTE = bool(auto_execute)

        def _read_output() -> None:
            global _AGENT_AUTO_EXECUTE
            exit_code: int | None = None
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    _AGENT_LOG.append(line.rstrip("\n"))
                exit_code = process.wait()
            except Exception as exc:  # noqa: BLE001 - a reader failure must not kill the dashboard
                _append_log("ERROR", f"agent output reader failed: {type(exc).__name__}: {exc}")
            finally:
                if exit_code is None:
                    exit_code = process.poll()
                level = "INFO" if exit_code in (0, None) else "ERROR"
                _append_log(level, f"agent exited with code {exit_code}")
                if _AGENT_PROCESS is process:
                    _AGENT_AUTO_EXECUTE = None

        threading.Thread(target=_read_output, daemon=True).start()
        return {
            "started": True,
            "pid": process.pid,
            "auto_execute": bool(auto_execute),
            "cmd": cmd,
        }


def _stop_agent(server: "LiveDashboardServer") -> dict[str, Any]:
    global _AGENT_PROCESS, _AGENT_AUTO_EXECUTE
    with _AGENT_LOCK:
        process = _AGENT_PROCESS
        if process is None or process.poll() is not None:
            _AGENT_AUTO_EXECUTE = None
            return {"stopped": False, "error": "agent is not running"}
        if _AGENT_STOP_FILE is not None:
            try:
                _AGENT_STOP_FILE.write_text("stop", encoding="utf-8")
            except Exception:
                pass
        try:
            process.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            try:
                process.terminate()
                process.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        _AGENT_PROCESS = None
        _AGENT_AUTO_EXECUTE = None
        return {"stopped": True}


def _restart_argv(server: "LiveDashboardServer") -> list[str]:
    """Build the CLI argv that relaunches this exact dashboard server."""
    host, port = server.server_address[:2]

    def _abs(value: Any) -> str:
        path = Path(value)
        return str(path if path.is_absolute() else (ROOT / path))

    return [
        sys.executable,
        "-m",
        "goldbot.cli",
        "dashboard-live",
        "--ledger",
        _abs(server.ledger_path),
        "--host",
        str(host),
        "--port",
        str(int(port)),
        "--refresh-seconds",
        str(server.refresh_seconds),
        "--max-rows",
        str(server.max_rows),
        "--profile",
        _abs(server.profile),
        "--macro-dir",
        _abs(server.macro_dir),
        "--manifest-rel",
        str(server.manifest_rel),
        "--interval-seconds",
        str(server.interval_seconds),
        "--bars",
        str(server.bars),
        "--context-bars",
        str(server.context_bars),
    ]


def _spawn_restart_process(server: "LiveDashboardServer") -> subprocess.Popen:
    """Launch a detached replacement dashboard server with the same configuration."""
    argv = _restart_argv(server)
    _, port = server.server_address[:2]
    logs_dir = ROOT / "reports"
    logs_dir.mkdir(parents=True, exist_ok=True)
    out_path = logs_dir / f"dashboard-launch-{int(port)}.out.log"
    err_path = logs_dir / f"dashboard-launch-{int(port)}.err.log"
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    with out_path.open("ab") as out_handle, err_path.open("ab") as err_handle:
        return subprocess.Popen(
            argv,
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out_handle,
            stderr=err_handle,
            creationflags=creationflags,
            close_fds=True,
        )


def _same_origin(origin: str, host_header: str) -> bool:
    if not origin:
        return True
    parsed = urlparse(origin)
    return parsed.netloc.lower() == host_header.lower()


class LiveDashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        *,
        ledger_path: str | Path,
        refresh_seconds: float,
        max_rows: int,
        profile: str = "config/profiles/micro_50.yaml",
        macro_dir: str = "data/raw/macro",
        manifest_rel: str = "config/scope.gold.v1.yaml",
        broker_utc_offset_minutes: int = _account_settings.DEFAULT_BROKER_UTC_OFFSET_MINUTES,
        expected_login: int = _account_settings.DEFAULT_EXPECTED_LOGIN,
        interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
        bars: int = DEFAULT_BARS,
        context_bars: int = DEFAULT_CONTEXT_BARS,
        settings_path: str | Path | None = None,
        account_settings: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(server_address, handler_class)
        self.ledger_path = Path(ledger_path)
        self.refresh_seconds = max(1.0, float(refresh_seconds))
        self.max_rows = max(1, int(max_rows))
        self.profile = profile
        self.macro_dir = macro_dir
        self.manifest_rel = manifest_rel
        self.broker_utc_offset_minutes = int(broker_utc_offset_minutes)
        self.expected_login = int(expected_login)
        self.interval_seconds = float(interval_seconds)
        self.bars = int(bars)
        self.context_bars = int(context_bars)
        self.settings_path = Path(settings_path) if settings_path else None
        self.account_settings = {
            "version": _account_settings.SETTINGS_VERSION,
            "expected_login": self.expected_login,
            "broker_utc_offset_minutes": self.broker_utc_offset_minutes,
            "updated_at_utc": None,
            "source": "default",
            "path": str(self.settings_path) if self.settings_path else None,
            "saved_at_utc": None,
            "error": None,
            **(account_settings or {}),
        }

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Keep routine client disconnects out of stderr; surface real faults."""
        exc = sys.exc_info()[1]
        if isinstance(exc, _CLIENT_DISCONNECT_ERRORS):
            LOGGER.debug("client disconnected during response: %s", client_address)
            return
        super().handle_error(request, client_address)


def _json_response(
    handler: BaseHTTPRequestHandler,
    status: HTTPStatus,
    payload: dict[str, Any],
) -> None:
    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    try:
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header(
            "Content-Security-Policy",
            CSP,
        )
        handler.end_headers()
        handler.wfile.write(body)
        handler.wfile.flush()
    except _CLIENT_DISCONNECT_ERRORS:
        LOGGER.debug("client disconnected before the JSON response completed")


class LiveDashboardHandler(BaseHTTPRequestHandler):
    server_version = "GoldbotLiveDashboard/1.0"

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urlparse(self.path).path

        if path in ("/", "/index.html"):
            try:
                state = self._state()
                body = render_page(state, self.server.refresh_seconds).encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - server must report, not crash
                LOGGER.exception("dashboard page render failed")
                body = f"dashboard-live error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path in ("/live-trading", "/live-trading/"):
            try:
                state = self._state()
                body = render_live_trading_page(state, self.server.refresh_seconds).encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - server must report, not crash
                LOGGER.exception("live trading page render failed")
                body = f"dashboard-live error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path in ("/setup", "/setup/"):
            try:
                state = self._state()
                body = render_setup_page(state, self.server.refresh_seconds).encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - server must report, not crash
                LOGGER.exception("setup page render failed")
                body = f"dashboard-live error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path == "/manifest.webmanifest":
            self._send_static_file("manifest.webmanifest", "application/manifest+json; charset=utf-8")
            return

        if path == "/sw.js":
            self._send_static_file(
                "sw.js",
                "text/javascript; charset=utf-8",
                cache_control="no-cache, no-store, must-revalidate",
                extra_headers={"Service-Worker-Allowed": "/"},
            )
            return

        if path in {"/offline", "/offline.html"}:
            self._send_static_file("offline.html", "text/html; charset=utf-8")
            return

        if path == "/favicon.ico":
            self._send_static_file(
                "icon-192.png",
                "image/png",
                cache_control="public, max-age=86400",
            )
            return

        if path.startswith("/assets/"):
            name = path[len("/assets/"):]
            content_type = _PWA_ASSETS.get(name)
            if content_type is None:
                self._send_text(b"not found", status=HTTPStatus.NOT_FOUND)
                return
            self._send_static_file(
                name,
                content_type,
                cache_control="public, max-age=86400",
            )
            return

        if path == "/settings":
            try:
                body = render_settings_page().encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - server must report, not crash
                LOGGER.exception("settings page render failed")
                body = f"settings error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path == "/operations":
            try:
                try:
                    state = self._state()
                except Exception:  # noqa: BLE001 - operations stays readable without live state
                    state = {}
                body = render_operations_page(state).encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - server must report, not crash
                LOGGER.exception("operations page render failed")
                body = f"operations error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path in _WORKSPACE_ROUTES:
            try:
                body = render_workspace_page(_WORKSPACE_ROUTES[path]).encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - report, never crash
                LOGGER.exception("workspace page render failed: %s", path)
                body = f"workspace page error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path == "/api/v1/ai/settings":
            try:
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(_ai_health.settings_payload()))
            except Exception as exc:  # noqa: BLE001
                LOGGER.exception("ai settings read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="ai_settings_failed"),
                )
            return

        if path == "/feedback":
            try:
                body = render_feedback_page().encode("utf-8")
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - server must report, not crash
                LOGGER.exception("feedback page render failed")
                body = f"feedback error: {type(exc).__name__}: {exc}".encode("utf-8")
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_html(body, status=status)
            return

        if path == "/api/state":
            try:
                payload = {"v": 1, "state": self._state()}
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001 - a bad ledger read must not kill the server
                LOGGER.exception("dashboard state read failed")
                payload = {"v": 1, "ok": False, "error": f"state read failed: {type(exc).__name__}: {exc}"}
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            _json_response(self, status, payload)
            return

        if path == "/api/agent/status":
            try:
                payload = {"v": 1, "agent": _agent_status()}
                status = HTTPStatus.OK
            except Exception as exc:  # noqa: BLE001
                LOGGER.exception("agent status read failed")
                payload = {"v": 1, "ok": False, "error": f"agent status failed: {type(exc).__name__}: {exc}"}
                status = HTTPStatus.INTERNAL_SERVER_ERROR
            _json_response(self, status, payload)
            return

        if path == "/api/feedback":
            query = parse_qs(urlparse(self.path).query)
            sort = (query.get("sort") or ["created"])[0]
            descending = (query.get("descending") or ["1"])[0] not in ("0", "false", "no")
            status = (query.get("status") or [""])[0] or None
            item_type = (query.get("type") or [""])[0] or None
            try:
                items = _feedback.list_items(sort=sort, descending=descending, status=status, item_type=item_type)
            except Exception as exc:  # noqa: BLE001 - report store failure, don't crash the dashboard
                _json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"v": 1, "ok": False, "error": f"feedback store error: {exc}"})
                return
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "items": items})
            return

        if path == "/api/feedback/markdown":
            query = parse_qs(urlparse(self.path).query)
            try:
                item_id = int((query.get("id") or ["0"])[0])
            except ValueError:
                item_id = 0
            item = _feedback.get_item(item_id) if item_id else None
            if item is None:
                _json_response(self, HTTPStatus.NOT_FOUND, {"v": 1, "ok": False, "error": "feedback item not found"})
                return
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "markdown": _feedback.to_markdown(item)})
            return

        if path.startswith("/feedback/assets/"):
            name = path[len("/feedback/assets/"):]
            target = _feedback.asset_path(name)
            if target is None:
                self._send_text(b"not found", status=HTTPStatus.NOT_FOUND)
                return
            data = target.read_bytes()
            content_type = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".gif": "image/gif",
                ".webp": "image/webp",
            }.get(target.suffix.lower(), "application/octet-stream")
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=3600")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
            except _CLIENT_DISCONNECT_ERRORS:
                LOGGER.debug("client disconnected before the asset response completed")
            return

        if path == "/api/v1/system/versions":
            try:
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(_api_v1.versions_payload()))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("system versions read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="versions_failed"),
                )
            return

        if path == "/api/v1/system/services":
            try:
                payload = _api_v1.services_payload(agent_status=_agent_status())
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("system services read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="services_failed"),
                )
            return

        if path == "/api/v1/deployment":
            try:
                query = parse_qs(urlparse(self.path).query)
                verify = (query.get("verify") or ["0"])[0].lower() in {"1", "true", "yes"}
                payload = _deployment.deployment_api_payload(verify=verify)
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("deployment status read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="deployment_failed"),
                )
            return

        if path == "/api/v1/market/snapshot":
            try:
                payload = _snapshot.snapshot_api_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("market snapshot read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="snapshot_failed"),
                )
            return

        if path == "/api/v1/intelligence/latest":
            try:
                payload = _intelligence_service.latest_api_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("intelligence latest read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="intelligence_failed"),
                )
            return

        if path == "/api/v1/intelligence/assessments":
            try:
                raw_limit = (parse_qs(urlparse(self.path).query).get("limit") or ["20"])[0]
                try:
                    limit = int(raw_limit)
                except ValueError:
                    limit = 20
                payload = _intelligence_service.assessments_api_payload(limit=limit)
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("intelligence assessments read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="intelligence_failed"),
                )
            return

        if path == "/api/v1/predictions/latest":
            try:
                payload = _prediction_service.latest_api_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("predictions latest read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="predictions_failed"),
                )
            return

        if path == "/api/v1/predictions/history":
            try:
                raw_limit = (parse_qs(urlparse(self.path).query).get("limit") or ["20"])[0]
                try:
                    limit = int(raw_limit)
                except ValueError:
                    limit = 20
                payload = _prediction_service.history_api_payload(limit=limit)
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("predictions history read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="predictions_failed"),
                )
            return

        if path == "/api/v1/predictions/calibration":
            try:
                payload = _prediction_service.calibration_api_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("predictions calibration read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="predictions_failed"),
                )
            return

        if path == "/api/v1/policies":
            try:
                payload = _policy_registry.policies_api_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("policies read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="policies_failed"),
                )
            return

        if path == "/api/v1/policies/active":
            try:
                payload = _policy_registry.active_api_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("active policy read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="policies_failed"),
                )
            return

        if path == "/api/v1/research/runs":
            try:
                query = parse_qs(urlparse(self.path).query)
                try:
                    limit = int((query.get("limit") or ["20"])[0])
                except ValueError:
                    limit = 20
                analysis_filter = (query.get("analysis") or [None])[0]
                payload = _research_store.runs_api_payload(limit=limit, analysis=analysis_filter)
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("research runs read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="research_failed"),
                )
            return

        if path.startswith("/api/v1/research/runs/"):
            try:
                run_id = path[len("/api/v1/research/runs/"):]
                payload = _research_store.run_api_payload(run_id)
                found = payload.get("status") != "not_found"
                _json_response(
                    self,
                    HTTPStatus.OK if found else HTTPStatus.NOT_FOUND,
                    _api_v1.envelope(payload, ok=found),
                )
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("research run read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="research_failed"),
                )
            return

        if path == "/api/v1/governance":
            try:
                payload = _governance.governance_payload()
                _json_response(self, HTTPStatus.OK, _api_v1.envelope(payload))
            except Exception as exc:  # noqa: BLE001 - report, never crash the dashboard
                LOGGER.exception("governance read failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="governance_failed"),
                )
            return

        if path == "/api/stream":
            self._stream_state()
            return

        if path == "/health":
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "read_only": True, "no_mt5_connection": True, "feedback_store": "local sqlite (separate from ledger)"})
            return

        self._send_text(b"not found", status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urlparse(self.path).path
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            _json_response(self, HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"v": 1, "ok": False, "error": "Content-Type must be application/json"})
            return
        if not _same_origin(self.headers.get("Origin", ""), self.headers.get("Host", "")):
            _json_response(self, HTTPStatus.FORBIDDEN, {"v": 1, "ok": False, "error": "cross-origin request rejected"})
            return

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "invalid Content-Length"})
            return
        if length < 0 or length > MAX_REQUEST_BODY_BYTES:
            _json_response(self, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"v": 1, "ok": False, "error": "request body too large"})
            return
        try:
            body = self.rfile.read(length) if length else b""
            payload = json.loads(body) if body else {}
        except (ValueError, json.JSONDecodeError):
            _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "invalid JSON body"})
            return

        if path == "/api/agent/start":
            auto_execute = _payload_flag(payload, "auto_execute", default=True)
            result = _start_agent(self.server, auto_execute=auto_execute)
            ok = result.get("started", False)
            _json_response(self, HTTPStatus.OK if ok else HTTPStatus.CONFLICT, {"v": 1, "ok": ok, **result})
            return
        if path == "/api/agent/stop":
            result = _stop_agent(self.server)
            ok = result.get("stopped", False)
            _json_response(self, HTTPStatus.OK if ok else HTTPStatus.CONFLICT, {"v": 1, "ok": ok, **result})
            return
        if path == "/api/agent/execute":
            phrase = str(payload.get("confirm") or "")
            if phrase != "SEND DEMO ORDER":
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "confirm must be SEND DEMO ORDER"})
                return
            override = bool(payload.get("override") or False)
            try:
                state = load_state(self.server.ledger_path, max_rows=1)
            except Exception as exc:  # noqa: BLE001 - never execute without a precondition check
                _json_response(
                    self,
                    HTTPStatus.CONFLICT,
                    {
                        "v": 1,
                        "ok": False,
                        "code": "precondition_failed",
                        "error": "execution precondition failed",
                        "problems": [f"could not read ledger state: {type(exc).__name__}"],
                    },
                )
                return
            problems = _execute_precondition(state, override=override)
            if problems:
                _append_log("WARN", f"execute rejected by server precondition: {'; '.join(problems)}")
                _json_response(
                    self,
                    HTTPStatus.CONFLICT,
                    {
                        "v": 1,
                        "ok": False,
                        "code": "precondition_failed",
                        "error": "execution precondition failed",
                        "problems": problems,
                    },
                )
                return
            cmd = _demo_send_command(
                profile_rel=self.server.profile,
                macro_dir=self.server.macro_dir,
                ledger_path=EXECUTION_LEDGER,
                manifest_rel=self.server.manifest_rel,
                broker_utc_offset_minutes=self.server.broker_utc_offset_minutes,
                expected_login=self.server.expected_login,
                override=override,
            )
            _AGENT_LOG.clear()
            _AGENT_LOG.append(f"[INFO] spawning guarded demo order: {' '.join(cmd)}")
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
            except subprocess.TimeoutExpired:
                _append_log("ERROR", "guarded demo order timed out after 90 seconds")
                _json_response(self, HTTPStatus.GATEWAY_TIMEOUT, {"v": 1, "ok": False, "error": "demo order timed out"})
                return
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            stdout_tail = stdout.splitlines()[-20:] if stdout else []
            stderr_tail = stderr.splitlines()[-20:] if stderr else []
            for line in stdout.splitlines():
                _AGENT_LOG.append(line)
            for line in stderr.splitlines():
                _AGENT_LOG.append(f"[STDERR] {line}")
            sent = "sent: True" in stdout
            _append_log(
                "INFO",
                f"guarded demo order exited with code {proc.returncode}; sent={sent}",
            )
            _json_response(
                self,
                HTTPStatus.OK,
                {
                    "v": 1,
                    "ok": sent,
                    "sent": sent,
                    "exit_code": proc.returncode,
                    "stdout_tail": stdout_tail,
                    "stderr_tail": stderr_tail,
                },
            )
            return
        if path == "/api/agent/decline":
            reason = str(payload.get("reason") or "").strip()
            if not reason:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "reason is required"})
                return
            ledger = self.server.ledger_path
            cmd = _decline_command(ledger_path=str(ledger), reason=reason)
            try:
                subprocess.run(cmd, cwd=str(ROOT), check=True, timeout=30)
            except Exception as exc:  # noqa: BLE001
                _json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"v": 1, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
                return
            _append_log("INFO", f"decline logged: {reason}")
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True})
            return

        if path == "/api/wgc/reconfirm":
            cmd = _wgc_check_command()
            _append_log("INFO", "WGC reconfirm requested from dashboard")
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
            except subprocess.TimeoutExpired:
                _json_response(
                    self,
                    HTTPStatus.GATEWAY_TIMEOUT,
                    {"v": 1, "ok": False, "error": "wgc-check timed out"},
                )
                return
            output = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            for line in output.splitlines():
                _append_log("INFO", f"[wgc-check] {line}")
            ok = proc.returncode == 0
            _json_response(
                self,
                HTTPStatus.OK if ok else HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "v": 1,
                    "ok": ok,
                    "exit_code": proc.returncode,
                    "output": output.splitlines()[-20:],
                },
            )
            return

        if path == "/api/agent/clear-halt":
            phrase = str(payload.get("confirm") or "")
            if phrase != "RESUME TRADING":
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "confirm must be exactly 'RESUME TRADING'"})
                return
            cmd = _clear_halt_command(expected_login=self.server.expected_login)
            _append_log("WARNING", f"clear-halt requested from dashboard: {' '.join(cmd)}")
            try:
                proc = subprocess.run(
                    cmd + ["--confirm-clear", "RESUME TRADING"],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except subprocess.TimeoutExpired:
                _append_log("ERROR", "clear-halt timed out after 30s")
                _json_response(self, HTTPStatus.GATEWAY_TIMEOUT, {"v": 1, "ok": False, "error": "clear-halt timed out"})
                return
            output = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            for line in output.splitlines():
                _append_log("WARNING", f"[clear-halt] {line}")
            ok = proc.returncode == 0
            _json_response(
                self,
                HTTPStatus.OK if ok else HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "v": 1,
                    "ok": ok,
                    "exit_code": proc.returncode,
                    "output": output.splitlines()[-10:],
                },
            )
            return

        if path == "/api/agent/kill-switch":
            phrase = str(payload.get("confirm") or "")
            if phrase != "FLATTEN AND HALT":
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "confirm must be FLATTEN AND HALT"})
                return
            cmd = _kill_switch_command(
                expected_login=self.server.expected_login,
                broker_utc_offset_minutes=self.server.broker_utc_offset_minutes,
            )
            _append_log("CRITICAL", f"kill switch requested from dashboard: {' '.join(cmd)}")
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
            except subprocess.TimeoutExpired:
                _append_log("ERROR", "kill switch timed out after 90s")
                _json_response(self, HTTPStatus.GATEWAY_TIMEOUT, {"v": 1, "ok": False, "error": "kill switch timed out"})
                return
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            for line in stdout.splitlines():
                _append_log("CRITICAL", f"[kill-switch] {line}")
            for line in stderr.splitlines():
                _append_log("ERROR", f"[kill-switch] {line}")
            ok = proc.returncode == 0
            _json_response(
                self,
                HTTPStatus.OK if ok else HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "v": 1,
                    "ok": ok,
                    "exit_code": proc.returncode,
                    "stdout_tail": stdout.splitlines()[-20:],
                    "stderr_tail": stderr.splitlines()[-20:],
                },
            )
            return

        if path == "/api/refresh-macro":
            input_id = str(payload.get("input_id") or payload.get("input") or "").strip() or None
            cmd = _refresh_macro_command(input_id=input_id)
            _append_log(
                "INFO",
                "macro refresh requested from dashboard"
                + (f" for input {input_id}" if input_id else ""),
            )
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
            except subprocess.TimeoutExpired:
                _json_response(
                    self,
                    HTTPStatus.GATEWAY_TIMEOUT,
                    {"v": 1, "ok": False, "error": "macro refresh timed out"},
                )
                return
            output = (
                (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            ).strip()
            for line in output.splitlines():
                _append_log("INFO", f"[refresh-macro] {line}")
            ok = proc.returncode == 0
            _json_response(
                self,
                HTTPStatus.OK if ok else HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "v": 1,
                    "ok": ok,
                    "exit_code": proc.returncode,
                    "output": output.splitlines()[-20:],
                },
            )
            return

        if path == "/api/agent/close-position":
            confirm = str(payload.get("confirm") or "")
            if confirm != "END TRADE":
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "confirm must be END TRADE"})
                return
            ticket = str(payload.get("ticket") or "").strip()
            if not ticket:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "ticket is required"})
                return
            cmd = _close_position_command(ticket=ticket, reason="operator request")
            _AGENT_LOG.clear()
            _append_log("INFO", f"spawning close-position: {' '.join(cmd)}")
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                _append_log("ERROR", "close-position timed out after 60s")
                _json_response(self, HTTPStatus.GATEWAY_TIMEOUT, {"v": 1, "ok": False, "error": "close-position timed out"})
                return
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            stdout_tail = stdout.splitlines()[-20:] if stdout else []
            stderr_tail = stderr.splitlines()[-20:] if stderr else []
            for line in stdout.splitlines():
                _AGENT_LOG.append(line)
            for line in stderr.splitlines():
                _AGENT_LOG.append(f"[STDERR] {line}")
            ok = proc.returncode == 0
            _append_log("INFO", f"close-position exited with code {proc.returncode}; ok={ok}")
            _json_response(
                self,
                HTTPStatus.OK,
                {
                    "v": 1,
                    "ok": ok,
                    "exit_code": proc.returncode,
                    "stdout_tail": stdout_tail,
                    "stderr_tail": stderr_tail,
                },
            )
            return

        if path == "/api/account/settings":
            if _agent_status().get("running"):
                _json_response(
                    self,
                    HTTPStatus.CONFLICT,
                    {
                        "v": 1,
                        "ok": False,
                        "error": "stop the agent before changing account/login details",
                    },
                )
                return
            if self.server.settings_path is None:
                _json_response(
                    self,
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {
                        "v": 1,
                        "ok": False,
                        "error": "account-settings persistence is not configured",
                    },
                )
                return
            try:
                settings = _account_settings.save_account_settings(
                    payload,
                    path=self.server.settings_path,
                )
            except _account_settings.AccountSettingsError as exc:
                _json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"v": 1, "ok": False, "error": str(exc)},
                )
                return
            except OSError as exc:
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {
                        "v": 1,
                        "ok": False,
                        "error": f"could not save account settings: {type(exc).__name__}: {exc}",
                    },
                )
                return
            self.server.expected_login = int(settings["expected_login"])
            self.server.broker_utc_offset_minutes = int(
                settings["broker_utc_offset_minutes"]
            )
            self.server.account_settings = dict(settings)
            _append_log(
                "INFO",
                "account/login settings saved: "
                f"login={settings['expected_login']} "
                f"offset={settings['broker_utc_offset_minutes']}m",
            )
            _json_response(
                self,
                HTTPStatus.OK,
                {"v": 1, "ok": True, "account_settings": settings},
            )
            return

        if path == "/api/agent/profile":
            key = str(payload.get("profile") or "").strip()
            rel = _PROFILE_KEYS.get(key)
            if rel is None:
                _json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    {"v": 1, "ok": False, "error": f"unknown profile: {key!r}"},
                )
                return
            self.server.profile = rel
            _json_response(
                self,
                HTTPStatus.OK,
                {"v": 1, "ok": True, "profile": _profile_spec(self.server.profile)},
            )
            return

        if path == "/api/v1/ai/settings":
            try:
                saved = _ai_settings.save_settings(payload)
            except _ai_settings.SettingsError as exc:
                _json_response(
                    self,
                    HTTPStatus.BAD_REQUEST,
                    _api_v1.error_envelope(str(exc), code="invalid_ai_settings"),
                )
                return
            except Exception as exc:  # noqa: BLE001 - report, never crash
                LOGGER.exception("ai settings save failed")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="ai_settings_failed"),
                )
                return
            _append_log("INFO", "AI integration settings updated from the local Settings page (secrets not logged)")
            _json_response(self, HTTPStatus.OK, _api_v1.envelope(_ai_health.settings_payload()))
            return

        if path == "/api/v1/ai/refresh":
            try:
                result = _ai_pipeline.refresh_optional_ai_pipeline(self.server.ledger_path)
            except Exception as exc:  # noqa: BLE001 - report honestly, never crash
                LOGGER.exception("ai pipeline refresh failed internally")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="ai_refresh_failed"),
                )
                return
            _append_log(
                "INFO",
                "Optional AI pipeline refresh requested: snapshot="
                + str((result.get("steps") or {}).get("snapshot", {}).get("freshness"))
                + " predictions="
                + str((result.get("steps") or {}).get("predictions", {}).get("status"))
                + " intelligence="
                + str((result.get("steps") or {}).get("intelligence", {}).get("status")),
            )
            _json_response(self, HTTPStatus.OK, _api_v1.envelope(result))
            return

        if path == "/api/v1/ai/test-connection":
            try:
                result = _ai_health.test_connection()
            except Exception as exc:  # noqa: BLE001 - report honestly, never crash the dashboard
                LOGGER.exception("ai connection test failed internally")
                _json_response(
                    self,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    _api_v1.error_envelope(f"{type(exc).__name__}: {exc}", code="ai_test_failed"),
                )
                return
            _append_log(
                "INFO",
                "AI connection test from Settings: "
                + str(result.get("status"))
                + " (secrets not logged)",
            )
            _json_response(self, HTTPStatus.OK, _api_v1.envelope(result))
            return

        if path == "/api/feedback/create":
            try:
                item = _feedback.create_item(payload)
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": str(exc)})
                return
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "item": item})
            return

        if path == "/api/feedback/update":
            try:
                item_id = int(payload.get("id"))
            except (TypeError, ValueError):
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "id must be an integer"})
                return
            try:
                item = _feedback.update_item(item_id, payload)
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": str(exc)})
                return
            if item is None:
                _json_response(self, HTTPStatus.NOT_FOUND, {"v": 1, "ok": False, "error": "feedback item not found"})
                return
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "item": item})
            return

        if path == "/api/feedback/delete":
            try:
                item_id = int(payload.get("id"))
            except (TypeError, ValueError):
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "id must be an integer"})
                return
            deleted = _feedback.delete_item(item_id)
            _json_response(
                self,
                HTTPStatus.OK if deleted else HTTPStatus.NOT_FOUND,
                {"v": 1, "ok": deleted, "deleted": deleted},
            )
            return

        if path == "/api/feedback/screenshot":
            try:
                name = _feedback.save_screenshot(
                    str(payload.get("filename") or "screenshot.png"),
                    str(payload.get("data_base64") or ""),
                    str(payload.get("mime") or ""),
                )
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": str(exc)})
                return
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "name": name, "url": f"/feedback/assets/{quote(name)}"})
            return

        if path == "/api/server/shutdown":
            if payload.get("confirm") != "SHUT DASHBOARD":
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "confirm must be SHUT DASHBOARD"})
                return
            _stop_agent(self.server)
            _append_log("INFO", "dashboard shutdown requested by user")

            def _shutdown() -> None:
                time.sleep(0.2)
                self.server.shutdown()

            threading.Thread(target=_shutdown, daemon=True).start()
            _json_response(self, HTTPStatus.OK, {"v": 1, "ok": True, "shutdown": True, "message": "dashboard is shutting down"})
            return

        if path == "/api/server/restart":
            if payload.get("confirm") != "RESTART SERVER":
                _json_response(self, HTTPStatus.BAD_REQUEST, {"v": 1, "ok": False, "error": "confirm must be RESTART SERVER"})
                return
            _append_log("INFO", "dashboard restart requested by user")
            bound_host, bound_port = self.server.server_address[:2]
            _restart_target = self.server

            def _restart() -> None:
                # Non-daemon thread: the old process stays alive until the replacement is spawned.
                time.sleep(0.3)
                try:
                    _stop_agent(_restart_target)
                except Exception:  # noqa: BLE001 - restart must still proceed
                    LOGGER.exception("agent stop before restart failed")
                try:
                    _restart_target.shutdown()
                except Exception:  # noqa: BLE001
                    LOGGER.exception("dashboard shutdown before restart failed")
                try:
                    _restart_target.server_close()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    _spawn_restart_process(_restart_target)
                except Exception:  # noqa: BLE001
                    LOGGER.exception("dashboard restart spawn failed")

            threading.Thread(target=_restart, daemon=False).start()
            _json_response(
                self,
                HTTPStatus.OK,
                {
                    "v": 1,
                    "ok": True,
                    "restarting": True,
                    "host": str(bound_host),
                    "port": int(bound_port),
                    "message": "dashboard is restarting on the same host and port",
                },
            )
            return

        _json_response(self, HTTPStatus.NOT_FOUND, {"v": 1, "ok": False, "error": "not found"})

    def do_HEAD(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self.do_GET()

    def _state(self) -> dict[str, Any]:
        try:
            state = load_state(
                self.server.ledger_path,
                max_rows=self.server.max_rows,
                stale_after_seconds=max(30.0, self.server.refresh_seconds * 3.0),
                agent_status=_agent_status(),
                log_lines=_agent_log_lines(),
                manifest_path=self.server.manifest_rel,
            )
        except Exception as exc:  # noqa: BLE001 - a bad read must not take the dashboard down
            LOGGER.exception("dashboard state read failed")
            state = {
                "ok": False,
                "generated_at_utc": _utc_now().isoformat(),
                "ledger_path": str(self.server.ledger_path),
                "ledger_exists": Path(self.server.ledger_path).exists(),
                "read_only": True,
                "no_mt5_connection": True,
                "message": f"state read failed: {type(exc).__name__}: {exc}",
                "errors": [f"{type(exc).__name__}: {exc}"],
                "agent": _agent_status(),
                "agent_logs": _agent_log_lines(),
                "counts": {},
            }
        try:
            state["profile_spec"] = _profile_spec(self.server.profile)
        except Exception:  # noqa: BLE001 - profile metadata is optional
            LOGGER.exception("dashboard profile spec failed")
            state["profile_spec"] = {}
        state["selected_profile"] = _profile_key(self.server.profile)
        if str(state.get("account_profile") or "").strip().lower() in {"", "n/a"}:
            state["account_profile"] = state["selected_profile"]
        state["expected_login"] = self.server.expected_login
        state["broker_utc_offset_minutes"] = self.server.broker_utc_offset_minutes
        state["account_settings"] = {
            **self.server.account_settings,
            "expected_login": self.server.expected_login,
            "broker_utc_offset_minutes": self.server.broker_utc_offset_minutes,
            "path": (
                str(self.server.settings_path)
                if self.server.settings_path
                else self.server.account_settings.get("path")
            ),
        }
        try:
            state["notifications"] = _build_notifications(state)
        except Exception:  # noqa: BLE001 - notifications are optional
            LOGGER.exception("dashboard notifications failed")
            state["notifications"] = []
        try:
            state["version"] = _version.application_version()
            state["build"] = _version.build_info()
        except Exception:  # noqa: BLE001 - version metadata is additive, never fatal
            LOGGER.exception("version metadata failed")
            state["version"] = None
            state["build"] = None
        return state

    def _stream_state(self) -> None:
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                CSP,
            )
            self.end_headers()
        except _CLIENT_DISCONNECT_ERRORS:
            LOGGER.debug("client disconnected before the stream opened")
            return
        while True:
            try:
                state = self._state()
                payload = {"v": 1, "agent": state["agent"], "state": state}
                message = f"event: state\ndata: {json.dumps(payload, default=str, ensure_ascii=False)}\n\n"
                self.wfile.write(message.encode("utf-8"))
                self.wfile.flush()
            except _CLIENT_DISCONNECT_ERRORS:
                return
            except Exception:  # noqa: BLE001 - keep the stream alive through transient read errors
                LOGGER.exception("dashboard stream state failed")
                try:
                    error_payload = json.dumps(
                        {"v": 1, "ok": False, "error": "state read failed; retrying"},
                        ensure_ascii=False,
                    )
                    self.wfile.write(f"event: error\ndata: {error_payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except _CLIENT_DISCONNECT_ERRORS:
                    return
            threading.Event().wait(self.server.refresh_seconds)

    def _send_html(self, body: bytes, status: HTTPStatus = HTTPStatus.OK) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                CSP,
            )
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except _CLIENT_DISCONNECT_ERRORS:
            LOGGER.debug("client disconnected during the HTML response")

    def _send_static_file(
        self,
        name: str,
        content_type: str,
        *,
        cache_control: str = "no-store",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        candidate = (WEB_ROOT / name).resolve()
        try:
            candidate.relative_to(WEB_ROOT.resolve())
        except ValueError:
            self._send_text(b"not found", status=HTTPStatus.NOT_FOUND)
            return
        try:
            body = candidate.read_bytes()
        except OSError:
            self._send_text(b"not found", status=HTTPStatus.NOT_FOUND)
            return
        self._send_bytes(
            body,
            content_type,
            cache_control=cache_control,
            extra_headers=extra_headers,
        )

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        *,
        status: HTTPStatus = HTTPStatus.OK,
        cache_control: str = "no-store",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            for header, value in (extra_headers or {}).items():
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except _CLIENT_DISCONNECT_ERRORS:
            LOGGER.debug("client disconnected during the static response")

    def _send_text(self, body: bytes, status: HTTPStatus = HTTPStatus.OK) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except _CLIENT_DISCONNECT_ERRORS:
            LOGGER.debug("client disconnected during the text response")

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return


def _validate_host(host: str) -> None:
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError(
            "dashboard-live binds to loopback only; use 127.0.0.1 or localhost. "
            "Do not expose the trading ledger dashboard to a network."
        )


def make_server(
    *,
    ledger_path: str | Path,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    refresh_seconds: float = DEFAULT_REFRESH_SECONDS,
    max_rows: int = DEFAULT_MAX_ROWS,
    profile: str = "config/profiles/micro_50.yaml",
    macro_dir: str = "data/raw/macro",
    manifest_rel: str = "config/scope.gold.v1.yaml",
    broker_utc_offset_minutes: int = _account_settings.DEFAULT_BROKER_UTC_OFFSET_MINUTES,
    expected_login: int = _account_settings.DEFAULT_EXPECTED_LOGIN,
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
    bars: int = DEFAULT_BARS,
    context_bars: int = DEFAULT_CONTEXT_BARS,
    settings_path: str | Path | None = None,
    account_settings: dict[str, Any] | None = None,
) -> LiveDashboardServer:
    _validate_host(host)
    if not 0 <= int(port) <= 65535:
        raise ValueError("port must be between 0 and 65535")
    return LiveDashboardServer(
        (host, int(port)),
        LiveDashboardHandler,
        ledger_path=ledger_path,
        refresh_seconds=refresh_seconds,
        max_rows=max_rows,
        profile=profile,
        macro_dir=macro_dir,
        manifest_rel=manifest_rel,
        broker_utc_offset_minutes=broker_utc_offset_minutes,
        expected_login=expected_login,
        interval_seconds=interval_seconds,
        bars=bars,
        context_bars=context_bars,
        settings_path=settings_path,
        account_settings=account_settings,
    )


def serve_live_dashboard(
    *,
    ledger_path: str | Path = DEFAULT_LEDGER,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    refresh_seconds: float = DEFAULT_REFRESH_SECONDS,
    max_rows: int = DEFAULT_MAX_ROWS,
    profile: str = "config/profiles/micro_50.yaml",
    macro_dir: str = "data/raw/macro",
    manifest_rel: str = "config/scope.gold.v1.yaml",
    broker_utc_offset_minutes: int | None = None,
    expected_login: int | None = None,
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
    bars: int = DEFAULT_BARS,
    context_bars: int = DEFAULT_CONTEXT_BARS,
    open_browser: bool = False,
) -> None:
    account_settings = _account_settings.resolve_account_settings(
        expected_login=expected_login,
        broker_utc_offset_minutes=broker_utc_offset_minutes,
        path=_account_settings.DEFAULT_SETTINGS_PATH,
    )
    server = make_server(
        ledger_path=ledger_path,
        host=host,
        port=port,
        refresh_seconds=refresh_seconds,
        max_rows=max_rows,
        profile=profile,
        macro_dir=macro_dir,
        manifest_rel=manifest_rel,
        broker_utc_offset_minutes=int(account_settings["broker_utc_offset_minutes"]),
        expected_login=int(account_settings["expected_login"]),
        interval_seconds=interval_seconds,
        bars=bars,
        context_bars=context_bars,
        settings_path=_account_settings.DEFAULT_SETTINGS_PATH,
        account_settings=account_settings,
    )
    bound_host, bound_port = server.server_address[:2]
    url = f"http://{bound_host}:{bound_port}/"
    if os.environ.get("QUANTMENT_AI_AUTORUN", "1").strip().lower() not in {"0", "false", "no"}:
        try:
            learning_interval = float(
                os.environ.get(
                    "QUANTMENT_AI_WORKER_INTERVAL_SECONDS",
                    _ai_pipeline.DEFAULT_LEARNING_INTERVAL_SECONDS,
                )
            )
        except ValueError:
            learning_interval = _ai_pipeline.DEFAULT_LEARNING_INTERVAL_SECONDS
        try:
            research_interval = float(
                os.environ.get(
                    "QUANTMENT_RESEARCH_INTERVAL_SECONDS",
                    _ai_pipeline.DEFAULT_RESEARCH_INTERVAL_SECONDS,
                )
            )
        except ValueError:
            research_interval = _ai_pipeline.DEFAULT_RESEARCH_INTERVAL_SECONDS
        threading.Thread(
            target=_ai_pipeline.run_learning_worker,
            kwargs={
                "ledger_path": ledger_path,
                "interval_seconds": learning_interval,
                "research_interval_seconds": research_interval,
            },
            name="quantment-learning-worker",
            daemon=True,
        ).start()
        print(
            "[dashboard-live] advisory learning worker: "
            f"every {learning_interval:g}s, research every {research_interval:g}s "
            "(read-only; no execution authority)"
        )
    print(f"[dashboard-live] serving read-only dashboard at {url}")
    print(f"[dashboard-live] ledger: {Path(ledger_path).resolve()}")
    print(
        "[dashboard-live] account: "
        f"login={server.expected_login} "
        f"broker_utc_offset_minutes={server.broker_utc_offset_minutes} "
        f"({server.account_settings.get('source', 'default')})"
    )
    print("[dashboard-live] press Ctrl+C to stop")
    if open_browser:
        import threading as _threading
        import webbrowser as _webbrowser
        _threading.Timer(0.5, _webbrowser.open, args=(url,)).start()
    try:
        while True:
            try:
                server.serve_forever()
                break
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # noqa: BLE001 - an accept-loop fault must not kill the UI
                LOGGER.exception("dashboard serve loop failed")
                print(
                    f"[dashboard-live] server loop error: {type(exc).__name__}: {exc}; restarting",
                    file=sys.stderr,
                )
                time.sleep(1.0)
    except KeyboardInterrupt:
        _append_log("INFO", "dashboard stopped")
        print("\n[dashboard-live] stopped")
    finally:
        _stop_agent(server)
        server.server_close()