"""Persistent policy registry with shadow evaluation and human-gated promotion.

Policies govern advisory-layer behaviour only (e.g. the minimum directional
confidence before a model prediction is presented as a directional view). They
can never change entries, exits, sizing, SL/TP, risk limits, kill switches or
auto-execution: parameters that look execution/risk-related are rejected.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..migrations import Migration, ensure_database
from ..version import REPO_ROOT, application_version

DEFAULT_STORE_REL = Path("data") / "policies" / "policies.sqlite"
POLICY_SCHEMA = 1
BASELINE_POLICY_ID = "baseline-1"
MIN_SHADOW_SAMPLES = 20

_FORBIDDEN_PARAM_KEYS = {
    "risk_per_trade",
    "risk_pct",
    "leverage",
    "bot_leverage",
    "auto_execute",
    "armed",
    "lot",
    "lots",
    "position_size",
    "volume",
    "stop_loss",
    "sl",
    "take_profit",
    "tp",
    "trailing_stop",
    "max_drawdown",
    "daily_loss",
    "kill_switch",
    "order_send",
    "entry",
    "exit",
    "strategy_weights",
}
_REQUIRED_PARAM_KEYS = ("min_directional_confidence", "prediction_horizons", "intelligence_weight")
_AI_ACTOR_PREFIXES = ("ai", "agent", "auto", "llm", "model", "bot", "gpt", "claude", "deepseek")

_POLICY_MIGRATIONS: list[Migration] = [
    Migration(
        "0001_policy_registry",
        """
CREATE TABLE IF NOT EXISTS policies (
    policy_id TEXT PRIMARY KEY,
    schema_version INTEGER NOT NULL,
    definition_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policy_states (
    policy_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    note TEXT,
    FOREIGN KEY(policy_id) REFERENCES policies(policy_id)
);
CREATE TABLE IF NOT EXISTS policy_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at_utc TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_evaluations (
    evaluation_id TEXT PRIMARY KEY,
    policy_id TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    sample_size INTEGER NOT NULL,
    metrics_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_policy_events_time ON policy_events(occurred_at_utc);
CREATE INDEX IF NOT EXISTS idx_shadow_eval_policy ON shadow_evaluations(policy_id, created_at_utc DESC);
""",
    )
]


class PolicyError(ValueError):
    """Raised for invalid policy definitions or state transitions."""


class PromotionError(PolicyError):
    """Raised when a policy fails a promotion gate (human approval, shadow samples, metrics)."""


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def default_store_path() -> Path:
    override = os.environ.get("QUANTMENT_POLICY_STORE")
    if override:
        return Path(override)
    return REPO_ROOT / DEFAULT_STORE_REL


def baseline_definition() -> dict[str, Any]:
    return {
        "policy_id": BASELINE_POLICY_ID,
        "schema_version": POLICY_SCHEMA,
        "description": "Deterministic baseline policy (advisory layer). Execution and risk are untouched.",
        "advisory_only": True,
        "parameters": {
            "min_directional_confidence": 0.0,
            "prediction_horizons": [1, 4],
            "intelligence_weight": 0.0,
        },
    }


def validate_definition(definition: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(definition, dict):
        raise PolicyError("policy definition must be an object")
    policy_id = definition.get("policy_id")
    if not isinstance(policy_id, str) or not policy_id.strip():
        raise PolicyError("policy_id is required")
    if definition.get("advisory_only") is not True:
        raise PolicyError("policies must declare advisory_only=true; they may not govern execution")
    params = definition.get("parameters")
    if not isinstance(params, dict):
        raise PolicyError("parameters object is required")
    for key in params:
        if str(key).lower() in _FORBIDDEN_PARAM_KEYS:
            raise PolicyError(f"policy parameter {key!r} touches execution/risk and is forbidden")
    for key in _REQUIRED_PARAM_KEYS:
        if key not in params:
            raise PolicyError(f"missing required advisory parameter {key!r}")
    threshold = params["min_directional_confidence"]
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0.0 <= float(threshold) <= 1.0:
        raise PolicyError("min_directional_confidence must be within 0..1")
    horizons = params["prediction_horizons"]
    if (
        not isinstance(horizons, list)
        or not horizons
        or any(isinstance(h, bool) or not isinstance(h, int) or h < 1 for h in horizons)
    ):
        raise PolicyError("prediction_horizons must be a non-empty list of positive integers")
    weight = params["intelligence_weight"]
    if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0.0 <= float(weight) <= 1.0:
        raise PolicyError("intelligence_weight must be within 0..1")
    return {
        "policy_id": policy_id.strip(),
        "schema_version": POLICY_SCHEMA,
        "description": str(definition.get("description") or ""),
        "advisory_only": True,
        "parameters": {
            "min_directional_confidence": float(threshold),
            "prediction_horizons": [int(h) for h in horizons],
            "intelligence_weight": float(weight),
        },
    }


def _connect(store: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(store), isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    return connection


def ensure_registry(store_path: str | Path | None = None) -> Path:
    store = Path(store_path) if store_path is not None else default_store_path()
    ensure_database(
        store,
        database_name="policies",
        migrations=_POLICY_MIGRATIONS,
        application_version=application_version(),
    )
    connection = _connect(store)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT 1 FROM policies WHERE policy_id = ?", (BASELINE_POLICY_ID,)
        ).fetchone()
        if existing is None:
            definition = baseline_definition()
            stamp = _utc_now().isoformat()
            connection.execute(
                "INSERT INTO policies (policy_id, schema_version, definition_json, created_at_utc, created_by) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    BASELINE_POLICY_ID,
                    POLICY_SCHEMA,
                    json.dumps(definition, sort_keys=True, separators=(",", ":")),
                    stamp,
                    "system:seed",
                ),
            )
            connection.execute(
                "INSERT INTO policy_states (policy_id, status, updated_at_utc, updated_by, note) "
                "VALUES (?, 'ACTIVE', ?, 'system:seed', 'deterministic baseline; advisory only')",
                (BASELINE_POLICY_ID, stamp),
            )
            connection.execute(
                "INSERT INTO policy_events (occurred_at_utc, policy_id, event_type, actor, detail_json) "
                "VALUES (?, ?, 'seeded', 'system:seed', ?)",
                (stamp, BASELINE_POLICY_ID, json.dumps({"schema_version": POLICY_SCHEMA})),
            )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return store


def _connect_read_only(path: Path) -> sqlite3.Connection:
    resolved = path.resolve()
    uri = f"file:{quote(resolved.as_posix(), safe='/:')}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=1.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _row_policy(row: sqlite3.Row) -> dict[str, Any]:
    definition = json.loads(row["definition_json"])
    return {
        "policy_id": row["policy_id"],
        "schema_version": row["schema_version"],
        "created_at_utc": row["created_at_utc"],
        "created_by": row["created_by"],
        "status": row["status"],
        "updated_at_utc": row["updated_at_utc"],
        "updated_by": row["updated_by"],
        "note": row["note"],
        "description": definition.get("description"),
        "advisory_only": definition.get("advisory_only"),
        "parameters": definition.get("parameters"),
    }


def list_policies(store_path: str | Path | None = None) -> list[dict[str, Any]]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return []
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return []
    try:
        rows = connection.execute(
            """
            SELECT p.policy_id, p.schema_version, p.definition_json, p.created_at_utc, p.created_by,
                   s.status, s.updated_at_utc, s.updated_by, s.note
            FROM policies p JOIN policy_states s ON s.policy_id = p.policy_id
            ORDER BY CASE s.status WHEN 'ACTIVE' THEN 0 WHEN 'SHADOW' THEN 1 WHEN 'CANDIDATE' THEN 2 ELSE 3 END,
                     p.created_at_utc ASC
            """
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [_row_policy(row) for row in rows]


def get_policy(policy_id: str, store_path: str | Path | None = None) -> dict[str, Any] | None:
    for policy in list_policies(store_path):
        if policy["policy_id"] == policy_id:
            return policy
    return None


def active_policy(store_path: str | Path | None = None) -> dict[str, Any] | None:
    for policy in list_policies(store_path):
        if policy["status"] == "ACTIVE":
            return policy
    return None


def list_events(store_path: str | Path | None = None, *, limit: int = 50) -> list[dict[str, Any]]:
    bounded = max(1, min(200, int(limit)))
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return []
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return []
    try:
        rows = connection.execute(
            "SELECT * FROM policy_events ORDER BY event_id DESC LIMIT ?", (bounded,)
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return [
        {
            "event_id": row["event_id"],
            "occurred_at_utc": row["occurred_at_utc"],
            "policy_id": row["policy_id"],
            "event_type": row["event_type"],
            "actor": row["actor"],
            "detail": json.loads(row["detail_json"]),
        }
        for row in rows
    ]


def register_policy(
    policy_id: str,
    parameters: dict[str, Any],
    *,
    description: str = "",
    created_by: str = "human-operator",
    store_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Register a new policy in SHADOW status. Never active on creation."""
    if not created_by or not created_by.strip():
        raise PolicyError("created_by is required")
    store = ensure_registry(store_path)
    definition = validate_definition(
        {
            "policy_id": policy_id,
            "description": description,
            "advisory_only": True,
            "parameters": parameters,
        }
    )
    moment = _utc_now(now)
    connection = _connect(store)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT 1 FROM policies WHERE policy_id = ?", (definition["policy_id"],)
        ).fetchone()
        if existing is not None:
            raise PolicyError(f"policy {definition['policy_id']!r} already exists (immutable)")
        connection.execute(
            "INSERT INTO policies (policy_id, schema_version, definition_json, created_at_utc, created_by) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                definition["policy_id"],
                POLICY_SCHEMA,
                json.dumps(definition, sort_keys=True, separators=(",", ":")),
                moment.isoformat(),
                created_by,
            ),
        )
        connection.execute(
            "INSERT INTO policy_states (policy_id, status, updated_at_utc, updated_by, note) "
            "VALUES (?, 'SHADOW', ?, ?, 'registered in shadow; not active')",
            (definition["policy_id"], moment.isoformat(), created_by),
        )
        connection.execute(
            "INSERT INTO policy_events (occurred_at_utc, policy_id, event_type, actor, detail_json) "
            "VALUES (?, ?, 'registered_shadow', ?, ?)",
            (moment.isoformat(), definition["policy_id"], created_by, json.dumps({"parameters": definition["parameters"]})),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return get_policy(definition["policy_id"], store_path) or {}


def _is_human_actor(actor: str) -> bool:
    if not isinstance(actor, str) or not actor.strip():
        return False
    lowered = actor.strip().lower()
    return not lowered.startswith(_AI_ACTOR_PREFIXES)


def run_shadow_evaluation(
    policy_id: str,
    *,
    store_path: str | Path | None = None,
    prediction_store: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate a SHADOW policy against resolved predictions (read-only on prediction store)."""
    store = ensure_registry(store_path)
    candidate = get_policy(policy_id, store)
    if candidate is None:
        raise PolicyError(f"unknown policy {policy_id!r}")
    if candidate["status"] != "SHADOW":
        raise PolicyError("only SHADOW policies can be shadow-evaluated")
    active = active_policy(store)
    if active is None:
        raise PolicyError("no ACTIVE policy to compare against")
    from ..prediction.store import fetch_all_resolved

    rows = [
        row
        for row in fetch_all_resolved(prediction_store)
        if row.get("status") == "OK"
        and row.get("outcome") in ("HIT", "MISS")
        and row.get("planned_direction") is not None
        and row.get("p_up") is not None
    ]
    active_threshold = float(active["parameters"]["min_directional_confidence"])
    candidate_threshold = float(candidate["parameters"]["min_directional_confidence"])
    active_bets = active_hits = shadow_bets = shadow_hits = 0
    for row in rows:
        confidence = max(float(row["p_up"]), float(row["p_flat"]), float(row["p_down"]))
        hit = row.get("outcome") == "HIT"
        if confidence >= active_threshold:
            active_bets += 1
            active_hits += 1 if hit else 0
        if confidence >= candidate_threshold:
            shadow_bets += 1
            shadow_hits += 1 if hit else 0
    metrics = {
        "samples": len(rows),
        "active_policy": active["policy_id"],
        "active_threshold": active_threshold,
        "candidate_threshold": candidate_threshold,
        "active_bets": active_bets,
        "active_hits": active_hits,
        "shadow_bets": shadow_bets,
        "shadow_hits": shadow_hits,
        "improvement_hits": shadow_hits - active_hits,
        "note": (
            "Shadow comparison is advisory evidence only. Promotion requires at least "
            f"{MIN_SHADOW_SAMPLES} resolved samples and shadow hits >= active hits, "
            "plus explicit human approval."
        ),
    }
    moment = _utc_now(now)
    evaluation_id = f"{policy_id}:{moment.isoformat()}:{uuid.uuid4().hex[:8]}"
    connection = _connect(store)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO shadow_evaluations (evaluation_id, policy_id, created_at_utc, sample_size, metrics_json) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                evaluation_id,
                policy_id,
                moment.isoformat(),
                len(rows),
                json.dumps(metrics, sort_keys=True, separators=(",", ":")),
            ),
        )
        connection.execute(
            "INSERT INTO policy_events (occurred_at_utc, policy_id, event_type, actor, detail_json) "
            "VALUES (?, ?, 'shadow_evaluated', 'system:shadow-job', ?)",
            (moment.isoformat(), policy_id, json.dumps({"evaluation_id": evaluation_id, **metrics})),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return {
        "evaluation_id": evaluation_id,
        "policy_id": policy_id,
        "created_at_utc": moment.isoformat(),
        **metrics,
    }


def latest_shadow_evaluation(
    policy_id: str, store_path: str | Path | None = None
) -> dict[str, Any] | None:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return None
    try:
        connection = _connect_read_only(store)
    except sqlite3.Error:
        return None
    try:
        row = connection.execute(
            "SELECT * FROM shadow_evaluations WHERE policy_id = ? "
            "ORDER BY created_at_utc DESC, rowid DESC LIMIT 1",
            (policy_id,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        connection.close()
    if row is None:
        return None
    metrics = json.loads(row["metrics_json"])
    return {
        "evaluation_id": row["evaluation_id"],
        "policy_id": row["policy_id"],
        "created_at_utc": row["created_at_utc"],
        "sample_size": row["sample_size"],
        **metrics,
    }


def promote_policy(
    policy_id: str,
    *,
    actor: str,
    note: str = "",
    store_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Human-gated promotion: requires explicit human actor + sufficient shadow evidence."""
    store = ensure_registry(store_path)
    candidate = get_policy(policy_id, store)
    if candidate is None:
        raise PolicyError(f"unknown policy {policy_id!r}")
    if candidate["status"] != "SHADOW":
        raise PromotionError(f"policy {policy_id!r} is not in SHADOW status")
    if not _is_human_actor(actor):
        raise PromotionError("promotion requires explicit human approval; AI/automation actors are refused")
    evaluation = latest_shadow_evaluation(policy_id, store)
    if evaluation is None:
        raise PromotionError("promotion refused: no shadow evaluation recorded")
    if int(evaluation.get("sample_size", 0)) < MIN_SHADOW_SAMPLES:
        raise PromotionError(
            "promotion refused: insufficient shadow samples "
            f"({evaluation.get('sample_size', 0)} < {MIN_SHADOW_SAMPLES})"
        )
    if int(evaluation.get("shadow_hits", 0)) < int(evaluation.get("active_hits", 0)):
        raise PromotionError("promotion refused: shadow hits are worse than the active policy")
    active = active_policy(store)
    moment = _utc_now(now)
    connection = _connect(store)
    try:
        connection.execute("BEGIN IMMEDIATE")
        if active is not None:
            connection.execute(
                "UPDATE policy_states SET status = 'RETIRED', updated_at_utc = ?, updated_by = ?, note = ? "
                "WHERE policy_id = ?",
                (moment.isoformat(), actor, f"retired by promotion of {policy_id}", active["policy_id"]),
            )
            connection.execute(
                "INSERT INTO policy_events (occurred_at_utc, policy_id, event_type, actor, detail_json) "
                "VALUES (?, ?, 'retired', ?, ?)",
                (
                    moment.isoformat(),
                    active["policy_id"],
                    actor,
                    json.dumps({"replaced_by": policy_id}),
                ),
            )
        connection.execute(
            "UPDATE policy_states SET status = 'ACTIVE', updated_at_utc = ?, updated_by = ?, note = ? "
            "WHERE policy_id = ?",
            (moment.isoformat(), actor, note or "human-approved promotion", policy_id),
        )
        connection.execute(
            "INSERT INTO policy_events (occurred_at_utc, policy_id, event_type, actor, detail_json) "
            "VALUES (?, ?, 'promoted', ?, ?)",
            (
                moment.isoformat(),
                policy_id,
                actor,
                json.dumps(
                    {
                        "note": note,
                        "evaluation_id": evaluation["evaluation_id"],
                        "sample_size": evaluation["sample_size"],
                    }
                ),
            ),
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    return get_policy(policy_id, store) or {}


def policies_api_payload(
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    store = Path(store_path) if store_path is not None else default_store_path()
    if not store.exists():
        return {
            "status": "unavailable",
            "reason": "NOT_CONFIGURED: policy registry not initialised",
            "active": None,
            "policies": [],
            "events": [],
        }
    policies = list_policies(store)
    active = next((p for p in policies if p["status"] == "ACTIVE"), None)
    events = list_events(store, limit=25)
    for policy in policies:
        if policy["status"] == "SHADOW":
            policy["latest_shadow"] = latest_shadow_evaluation(policy["policy_id"], store)
    return {
        "status": "ok",
        "generated_at_utc": _utc_now(now).isoformat(),
        "active": active,
        "policies": policies,
        "events": events,
    }


def active_api_payload(
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    full = policies_api_payload(store_path, now=now)
    if full["status"] != "ok":
        return full
    return {
        "status": "ok",
        "generated_at_utc": full["generated_at_utc"],
        "active": full["active"],
    }
