"""Intelligence service logic: prompt building, strict validation, expiry, worker loop.

The service is advisory only. Model text is parsed into a fixed assessment schema
(summary/factors/disagreements). There is no execution field, and nothing here is
imported by trading/execution modules.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .. import services as _services
from ..snapshot import read_latest_snapshot
from ..version import application_version
from .gateway import ModelGateway
from .store import (
    INTELLIGENCE_SCHEMA,
    default_store_path,
    fetch_for_snapshot,
    fetch_latest,
    list_assessments,
    record_assessment,
)

PROMPT_VERSION = "macro.v1"
EXECUTION_MINUTES = 15
# Two execution bars fit the default 50-request/day budget (48 assessments)
# while leaving the advisory continuously current when the worker refreshes it.
ASSESSMENT_TTL_BARS = 2
_ALLOWED_DIRECTIONS = {"bullish", "bearish", "neutral", "uncertain"}

SYSTEM_PROMPT = (
    "You are an advisory macro analyst for XAUUSD spot gold. You interpret the "
    "provided point-in-time feature snapshot. Respond with a single JSON object: "
    '{"summary": string, "factors": [{"name": string, "evidence": string, '
    '"direction": "bullish"|"bearish"|"neutral"|"uncertain", "confidence": number 0..1, '
    '"source_refs": [string]}], "disagreements": [string]}. '
    "Rules: rely only on the supplied data; mark unavailable inputs explicitly; never "
    "invent values; you are advisory and must not output orders, sizes or execution "
    "instructions. If the data is insufficient, say so in summary."
)


def _utc_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def compute_expiry(
    created_at: datetime,
    *,
    execution_minutes: int = EXECUTION_MINUTES,
    ttl_bars: int = ASSESSMENT_TTL_BARS,
) -> datetime:
    """Expiry at the first execution-bar boundary after the TTL elapses."""
    moment = _utc_now(created_at)
    minutes = max(1, int(execution_minutes))
    bars = max(1, int(ttl_bars))
    truncated = moment.replace(second=0, microsecond=0)
    step = (truncated.hour * 60 + truncated.minute) // minutes
    next_boundary = truncated.replace(hour=0, minute=0) + timedelta(
        minutes=(step + bars) * minutes
    )
    return next_boundary


def build_prompt(snapshot_payload: dict[str, Any]) -> str:
    snapshot = snapshot_payload.get("snapshot") if isinstance(snapshot_payload, dict) else None
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot payload has no snapshot object")
    features = snapshot.get("features") or {}
    return (
        "Feature snapshot (point-in-time, schema "
        f"{snapshot.get('feature_schema')}):\n"
        + json.dumps(features, sort_keys=True, separators=(",", ":"))
    )


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped


def parse_model_output(text: str) -> dict[str, Any]:
    """Strictly validate model output. Raises ValueError on any schema violation."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty model output")
    try:
        parsed = json.loads(_strip_code_fence(text))
    except ValueError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("output must be a JSON object")
    summary = parsed.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("summary must be a non-empty string")
    raw_factors = parsed.get("factors", [])
    if not isinstance(raw_factors, list):
        raise ValueError("factors must be a list")
    factors: list[dict[str, Any]] = []
    for index, item in enumerate(raw_factors):
        if not isinstance(item, dict):
            raise ValueError(f"factor {index} must be an object")
        name = item.get("name")
        evidence = item.get("evidence")
        direction = item.get("direction")
        confidence = item.get("confidence")
        source_refs = item.get("source_refs", [])
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"factor {index} name must be a non-empty string")
        if not isinstance(evidence, str):
            raise ValueError(f"factor {index} evidence must be a string")
        if direction not in _ALLOWED_DIRECTIONS:
            raise ValueError(f"factor {index} direction is invalid")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise ValueError(f"factor {index} confidence must be a number")
        confidence_value = float(confidence)
        if not 0.0 <= confidence_value <= 1.0:
            raise ValueError(f"factor {index} confidence must be within 0..1")
        if not isinstance(source_refs, list) or not all(isinstance(ref, str) for ref in source_refs):
            raise ValueError(f"factor {index} source_refs must be a list of strings")
        # Only the known advisory keys are kept; anything resembling an order/action is dropped.
        factors.append(
            {
                "name": name.strip(),
                "evidence": evidence,
                "direction": direction,
                "confidence": confidence_value,
                "source_refs": list(source_refs),
            }
        )
    raw_disagreements = parsed.get("disagreements", [])
    if not isinstance(raw_disagreements, list) or not all(
        isinstance(item, str) for item in raw_disagreements
    ):
        raise ValueError("disagreements must be a list of strings")
    return {
        "summary": summary.strip(),
        "factors": factors,
        "disagreements": list(raw_disagreements),
    }


def generate_assessment(
    snapshot_payload: dict[str, Any],
    *,
    store_path: str | Path | None = None,
    gateway: ModelGateway | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Call the gateway for a snapshot and append one immutable assessment row."""
    gw = gateway or ModelGateway()
    moment = _utc_now(now)
    snapshot = (snapshot_payload or {}).get("snapshot") if isinstance(snapshot_payload, dict) else None
    if not isinstance(snapshot, dict):
        return {
            "status": "UNAVAILABLE",
            "reason": "no feature snapshot available",
            "factors": [],
        }
    snapshot_id = str(snapshot.get("snapshot_id") or "unknown")
    expires = compute_expiry(moment)

    status = "OK"
    summary: str | None = None
    factors: list[dict[str, Any]] = []
    disagreements: list[Any] = []
    reason: str | None = None
    provider_name = "injected" if gw._provider is not None else gw.config.provider
    model_id = gw.config.model
    started = time.perf_counter()

    if snapshot_payload.get("freshness") == "STALE":
        status = "SKIPPED_STALE"
        reason = "snapshot is stale; refusing to generate a current assessment from it"
    else:
        try:
            prompt = build_prompt(snapshot_payload)
        except ValueError as exc:
            status = "REFUSED"
            reason = str(exc)
        else:
            result = gw.complete(SYSTEM_PROMPT, prompt)
            provider_name = result.get("provider") or provider_name
            model_id = result.get("model") or model_id
            if result.get("status") != "OK":
                mapping = {
                    "DISABLED": "DISABLED",
                    "NOT_CONFIGURED": "NOT_CONFIGURED",
                    "BUDGET_EXHAUSTED": "BUDGET_EXHAUSTED",
                    "CIRCUIT_OPEN": "CIRCUIT_OPEN",
                    "ERROR": "DEGRADED",
                }
                status = mapping.get(str(result.get("status")), "DEGRADED")
                reason = str(result.get("reason") or result.get("status"))
            else:
                try:
                    parsed = parse_model_output(result.get("text", ""))
                except ValueError as exc:
                    status = "REFUSED"
                    reason = f"invalid model output: {exc}"
                else:
                    summary = parsed["summary"]
                    factors = parsed["factors"]
                    disagreements = parsed["disagreements"]

    latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
    try:
        assessment = record_assessment(
            store_path,
            assessment_id=f"{snapshot_id}:{moment.isoformat()}:{uuid.uuid4().hex[:8]}",
            snapshot_id=snapshot_id,
            created_at_utc=moment.isoformat(),
            expires_at_utc=expires.isoformat(),
            provider=provider_name,
            model_id=model_id,
            prompt_version=PROMPT_VERSION,
            status=status,
            summary=summary,
            factors=factors,
            disagreements=disagreements,
            reason=reason,
            latency_ms=latency_ms,
        )
    except Exception as exc:  # noqa: BLE001 - a store failure must not look like success
        return {
            "status": "UNAVAILABLE",
            "reason": f"assessment store failed: {type(exc).__name__}: {exc}",
            "factors": [],
        }
    return assessment


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def latest_api_payload(
    store_path: str | Path | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Payload for GET /api/v1/intelligence/latest. Expired assessments are never current."""
    moment = _utc_now(now)
    path = Path(store_path) if store_path is not None else default_store_path()
    service_health = _services.read_service_health("intelligence", now=moment)
    if not path.exists():
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": "NOT_CONFIGURED: intelligence store not found; service has not run",
            "assessment": None,
            "service": service_health,
        }
    assessment = fetch_latest(path)
    if assessment is None:
        return {
            "status": "unavailable",
            "freshness": "MISSING",
            "reason": "no assessments recorded yet",
            "assessment": None,
            "service": service_health,
        }
    if assessment.get("intelligence_schema") != INTELLIGENCE_SCHEMA:
        return {
            "status": "incompatible",
            "freshness": "STALE",
            "reason": (
                "INCOMPATIBLE_ASSESSMENT: schema "
                f"{assessment.get('intelligence_schema')} != {INTELLIGENCE_SCHEMA}"
            ),
            "assessment": None,
            "service": service_health,
        }
    expiry = _parse_dt(assessment.get("expires_at_utc"))
    if expiry is None or moment > expiry:
        return {
            "status": "stale",
            "freshness": "STALE",
            "reason": f"assessment expired at {assessment.get('expires_at_utc')}",
            "assessment": assessment,
            "service": service_health,
        }
    if assessment.get("status") != "OK":
        return {
            "status": "degraded",
            "freshness": "FRESH",
            "reason": assessment.get("reason") or f"assessment status {assessment.get('status')}",
            "assessment": assessment,
            "service": service_health,
        }
    return {
        "status": "ok",
        "freshness": "FRESH",
        "reason": None,
        "assessment": assessment,
        "service": service_health,
    }


def assessments_api_payload(
    store_path: str | Path | None = None,
    *,
    limit: int = 20,
    now: datetime | None = None,
) -> dict[str, Any]:
    path = Path(store_path) if store_path is not None else default_store_path()
    if not path.exists():
        return {
            "status": "unavailable",
            "reason": "NOT_CONFIGURED: intelligence store not found",
            "assessments": [],
        }
    rows = list_assessments(path, limit=limit)
    return {"status": "ok", "assessments": rows}


def run_worker(
    *,
    snapshot_store: str | Path | None = None,
    intelligence_store: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    gateway: ModelGateway | None = None,
    interval_seconds: float = 15.0,
    max_iterations: int = 0,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    """Optional worker loop: heartbeat + one assessment per fresh snapshot bar."""
    gw = gateway or ModelGateway()
    clock = now_fn or (lambda: datetime.now(timezone.utc))
    interval = max(1.0, float(interval_seconds))
    started = clock()
    iterations = 0
    while True:
        moment = clock()
        try:
            latest = read_latest_snapshot(snapshot_store, now=moment)
            snapshot = latest.get("snapshot") if isinstance(latest, dict) else None
            status_label = "IDLE"
            detail: dict[str, Any] = {"last_cycle": latest.get("status") if isinstance(latest, dict) else None}
            if gw.is_disabled():
                status_label = "DISABLED"
                detail["reason"] = "kill switch engaged"
            elif not gw.is_configured():
                status_label = "NOT_CONFIGURED"
                detail["reason"] = "no model provider configured"
            elif latest.get("status") == "ok" and latest.get("freshness") == "FRESH" and snapshot:
                current = latest_api_payload(intelligence_store, now=moment)
                if current.get("freshness") == "FRESH":
                    status_label = "OK" if current.get("status") == "ok" else "DEGRADED"
                    detail["active_assessment"] = (
                        (current.get("assessment") or {}).get("assessment_id")
                    )
                    if current.get("reason"):
                        detail["reason"] = current.get("reason")
                else:
                    assessment = generate_assessment(
                        latest,
                        store_path=intelligence_store,
                        gateway=gw,
                        now=moment,
                    )
                    detail["assessment_status"] = assessment.get("status")
                    status_label = "OK" if assessment.get("status") == "OK" else "DEGRADED"
                    if assessment.get("reason"):
                        detail["reason"] = assessment.get("reason")
            elif latest.get("status") == "ok" and latest.get("freshness") == "STALE":
                status_label = "STALE"
                detail["reason"] = "feature snapshot is stale"
            _services.write_service_health(
                "intelligence",
                status=status_label,
                version=application_version(),
                detail=detail,
                started_at_utc=started,
                runtime_dir=runtime_dir,
                now=moment,
            )
        except Exception as exc:  # noqa: BLE001 - report, never die silently
            try:
                _services.write_service_health(
                    "intelligence",
                    status="ERROR",
                    version=application_version(),
                    detail={"error": f"{type(exc).__name__}: {exc}"},
                    started_at_utc=started,
                    runtime_dir=runtime_dir,
                    now=moment,
                )
            except Exception:  # noqa: BLE001
                pass
        iterations += 1
        if max_iterations and iterations >= max_iterations:
            return 0
        time.sleep(interval)
