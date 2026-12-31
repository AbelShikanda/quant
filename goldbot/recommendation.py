"""Advisory prediction recommendation with an explicit requirement checklist.

This module is read-only over the prediction/research stores.  It never places
or blocks an order.  A directional recommendation is allowed only when every
mandatory evidence requirement is PASS.  Otherwise the result is NOT_READY or
NO_PULL with the concrete failed requirement as the reason.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from .prediction import service as _prediction_service
from .prediction.store import fetch_all_resolved
from .research import store as _research_store

EXECUTION_MINUTES = 15
MIN_INDEPENDENT_SAMPLES = 200
MIN_CALIBRATION_SAMPLES = 30
MIN_HIT_RATE_CI_LOW = 0.50
HORIZON_LABELS = {1: "15m", 4: "1h", 16: "4h"}
HORIZON_ORDER = (1, 4, 16)


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def horizon_minutes(horizon_bars: int) -> int:
    return max(1, int(horizon_bars)) * EXECUTION_MINUTES


def horizon_label(horizon_bars: int) -> str:
    bars = max(1, int(horizon_bars))
    if bars in HORIZON_LABELS:
        return HORIZON_LABELS[bars]
    minutes = horizon_minutes(bars)
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def wilson_interval(hits: int, n: int, *, z: float = 1.96) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    p = hits / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denom
    margin = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _independent_samples(rows: list[dict[str, Any]], horizon_bars: int) -> int:
    """Greedy non-overlapping resolved snapshots at this horizon."""
    step = timedelta(minutes=horizon_minutes(horizon_bars))
    selected: list[datetime] = []
    for row in sorted(rows, key=lambda item: str(item.get("created_at_utc") or "")):
        created = _parse_dt(row.get("created_at_utc"))
        if created is None:
            continue
        if not selected or created - selected[-1] >= step:
            selected.append(created)
    return len(selected)


def _latest_research_run(analysis: str) -> dict[str, Any] | None:
    runs = _research_store.list_runs(limit=1, analysis=analysis)
    return runs[0] if runs else None


def _walk_forward_requirement() -> tuple[str, str]:
    run = _latest_research_run("walk_forward")
    if run is None:
        return "INSUFFICIENT_DATA", "no walk-forward validation run yet"
    if str(run.get("status") or "") != "ok":
        return "INSUFFICIENT_DATA", str(run.get("summary") or "walk-forward has no usable folds")
    artifact = run.get("artifact") if isinstance(run.get("artifact"), dict) else {}
    tables = artifact.get("tables") if isinstance(artifact.get("tables"), dict) else {}
    folds = [item for item in (tables.get("folds") or []) if isinstance(item, dict)]
    accuracies = [
        _as_float(item.get("test_rule_accuracy"))
        for item in folds
    ]
    accuracies = [value for value in accuracies if value is not None]
    if len(accuracies) < 3:
        return "INSUFFICIENT_DATA", f"only {len(accuracies)} usable walk-forward fold(s)"
    passed = all(value > MIN_HIT_RATE_CI_LOW for value in accuracies)
    detail = ", ".join(f"fold {index + 1} {value:.1%}" for index, value in enumerate(accuracies))
    if passed:
        return "PASS", "walk-forward test accuracy above 50% in every fold: " + detail
    return "FAIL", "out-of-sample walk-forward accuracy does not clear 50%: " + detail


def _regime_stability_requirement() -> tuple[str, str]:
    run = _latest_research_run("regime_analysis")
    if run is None:
        return "INSUFFICIENT_DATA", "no regime analysis run yet"
    if str(run.get("status") or "") != "ok":
        return "INSUFFICIENT_DATA", str(run.get("summary") or "regime analysis is unavailable")
    artifact = run.get("artifact") if isinstance(run.get("artifact"), dict) else {}
    tables = artifact.get("tables") if isinstance(artifact.get("tables"), dict) else {}
    regimes = [item for item in (tables.get("regimes") or []) if isinstance(item, dict)]
    usable = [item for item in regimes if int(item.get("count") or 0) >= 5]
    if not usable:
        return "INSUFFICIENT_DATA", "no regime bucket has at least 5 resolved observations"
    failing = [
        f"{item.get('regime')} {_as_float(item.get('hit_rate'), 0.0):.1%} (n={item.get('count')})"
        for item in usable
        if _as_float(item.get("hit_rate"), 0.0) <= MIN_HIT_RATE_CI_LOW
    ]
    if failing:
        return "FAIL", "hit rate at or below 50% in: " + "; ".join(failing)
    return "PASS", "every regime with at least 5 observations has hit rate above 50%"


def _as_float(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _requirement(
    requirement_id: str,
    label: str,
    status: str,
    reason: str,
    *,
    required: Any = None,
    actual: Any = None,
) -> dict[str, Any]:
    return {
        "id": requirement_id,
        "label": label,
        "status": status,
        "required": required,
        "actual": actual,
        "reason": reason,
    }


def _horizon_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        try:
            bars = int(row.get("horizon_bars"))
        except (TypeError, ValueError):
            continue
        grouped.setdefault(bars, []).append(row)
    horizons: list[dict[str, Any]] = []
    for bars in sorted(grouped, key=lambda value: (HORIZON_ORDER.index(value) if value in HORIZON_ORDER else 99, value)):
        resolved = [row for row in grouped[bars] if row.get("outcome") in {"HIT", "MISS"}]
        hits = sum(1 for row in resolved if row.get("outcome") == "HIT")
        n = len(resolved)
        ci_low, ci_high = wilson_interval(hits, n)
        horizons.append(
            {
                "horizon_bars": bars,
                "horizon_minutes": horizon_minutes(bars),
                "horizon_label": horizon_label(bars),
                "resolved": n,
                "independent_samples": _independent_samples(resolved, bars),
                "hits": hits,
                "misses": n - hits,
                "directional_accuracy": round(hits / n, 4) if n else None,
                "hit_rate_ci_low": round(ci_low, 4) if ci_low is not None else None,
                "hit_rate_ci_high": round(ci_high, 4) if ci_high is not None else None,
            }
        )
    return horizons


def _latest_horizon_forecasts(
    now: datetime,
    prediction_store: str | None = None,
) -> list[dict[str, Any]]:
    payload = _prediction_service.latest_api_payload(prediction_store, now=now)
    forecasts: list[dict[str, Any]] = []
    for row in sorted(
        payload.get("predictions") or [],
        key=lambda item: int(item.get("horizon_bars") or 0),
    ):
        bars = int(row.get("horizon_bars") or 0)
        if bars <= 0:
            continue
        planned = str(row.get("planned_direction") or "").lower()
        direction = "neutral" if planned in {"flat", "neutral"} else planned or "neutral"
        forecasts.append(
            {
                "prediction_id": row.get("prediction_id"),
                "horizon_bars": bars,
                "horizon_minutes": horizon_minutes(bars),
                "horizon_label": horizon_label(bars),
                "direction": direction,
                "probability_up": row.get("p_up"),
                "probability_neutral": row.get("p_flat"),
                "probability_down": row.get("p_down"),
                "status": row.get("status"),
                "outcome": row.get("outcome"),
                "created_at_utc": row.get("created_at_utc"),
                "expires_at_utc": row.get("expires_at_utc"),
                "freshness": row.get("freshness"),
                "is_current": row.get("is_current"),
                "model_id": row.get("model_id"),
                "calibration_id": row.get("calibration_id"),
            }
        )
    return forecasts


def build_recommendation(
    *,
    now: datetime | None = None,
    prediction_store: str | None = None,
) -> dict[str, Any]:
    """Build the advisory recommendation and the visible pass/fail checklist."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)

    payload = _prediction_service.latest_api_payload(prediction_store, now=moment)
    calibration = _prediction_service.calibration_report(prediction_store)
    forecasts = _latest_horizon_forecasts(moment, prediction_store)
    forecast_by_horizon = {item["horizon_bars"]: item for item in forecasts}
    resolved = fetch_all_resolved(prediction_store)
    horizon_stats = _horizon_rows(resolved)
    seen_horizons = {item["horizon_bars"] for item in horizon_stats}
    for forecast in forecasts:
        bars = int(forecast.get("horizon_bars") or 0)
        if bars and bars not in seen_horizons:
            horizon_stats.append(
                {
                    "horizon_bars": bars,
                    "horizon_minutes": horizon_minutes(bars),
                    "horizon_label": horizon_label(bars),
                    "resolved": 0,
                    "independent_samples": 0,
                    "hits": 0,
                    "misses": 0,
                    "directional_accuracy": None,
                    "hit_rate_ci_low": None,
                    "hit_rate_ci_high": None,
                }
            )
            seen_horizons.add(bars)
    horizon_stats.sort(key=lambda item: (HORIZON_ORDER.index(item["horizon_bars"]) if item["horizon_bars"] in HORIZON_ORDER else 99, item["horizon_bars"]))
    stats_by_horizon = {item["horizon_bars"]: item for item in horizon_stats}

    primary_bars = 4 if 4 in forecast_by_horizon else (max(forecast_by_horizon) if forecast_by_horizon else 4)
    primary_stats = stats_by_horizon.get(primary_bars, {})
    primary_forecast = forecast_by_horizon.get(primary_bars, {})
    primary_label = horizon_label(primary_bars)

    independent_n = int(primary_stats.get("independent_samples") or 0)
    resolved_n = int(primary_stats.get("resolved") or 0)
    hit_rate = primary_stats.get("directional_accuracy")
    ci_low = primary_stats.get("hit_rate_ci_low")
    ci_high = primary_stats.get("hit_rate_ci_high")
    fresh = (
        payload.get("status") == "ok"
        and payload.get("freshness") == "FRESH"
        and bool(primary_forecast.get("is_current"))
    )
    calibration_state = str(calibration.get("calibration_state") or "INSUFFICIENT_DATA")
    walk_status, walk_reason = _walk_forward_requirement()
    regime_status, regime_reason = _regime_stability_requirement()

    requirements: list[dict[str, Any]] = []
    requirements.append(
        _requirement(
            "data_freshness",
            "Prediction is current",
            "PASS" if fresh else "STALE",
            "prediction is active and the snapshot is fresh"
            if fresh
            else str(payload.get("reason") or "latest prediction is expired or no fresh snapshot"),
            required="fresh active prediction",
            actual=str(payload.get("freshness") or "MISSING"),
        )
    )
    requirements.append(
        _requirement(
            "independent_samples",
            "Independent resolved samples",
            "PASS" if independent_n >= MIN_INDEPENDENT_SAMPLES else "INSUFFICIENT_DATA",
            (
                f"{independent_n} independent {primary_label} outcomes available"
                if independent_n >= MIN_INDEPENDENT_SAMPLES
                else f"{independent_n} of {MIN_INDEPENDENT_SAMPLES} independent {primary_label} outcomes"
            ),
            required=MIN_INDEPENDENT_SAMPLES,
            actual=independent_n,
        )
    )
    accuracy_pass = ci_low is not None and ci_low > MIN_HIT_RATE_CI_LOW
    accuracy_status = (
        "PASS"
        if accuracy_pass and independent_n >= MIN_CALIBRATION_SAMPLES
        else ("INSUFFICIENT_DATA" if resolved_n < MIN_CALIBRATION_SAMPLES else "FAIL")
    )
    requirements.append(
        _requirement(
            "directional_accuracy",
            "Directional accuracy confidence",
            accuracy_status,
            (
                f"{primary_label} hit rate {hit_rate:.1%} with 95% CI "
                f"{ci_low:.1%}–{ci_high:.1%}; lower bound must exceed 50%"
                if hit_rate is not None and ci_low is not None and ci_high is not None
                else "no resolved outcomes at this horizon"
            ),
            required="95% CI lower bound > 50%",
            actual=(
                f"{hit_rate:.1%} ({ci_low:.1%}–{ci_high:.1%})"
                if hit_rate is not None and ci_low is not None and ci_high is not None
                else "n/a"
            ),
        )
    )
    calibration_pass = calibration_state in {"CALIBRATED", "VALIDATED"}
    requirements.append(
        _requirement(
            "probability_calibration",
            "Probability calibration fitted",
            "PASS" if calibration_pass else "FAIL",
            (
                f"calibration state is {calibration_state}"
                + (
                    f" ({calibration.get('sample_size')} resolved, "
                    f"{calibration.get('min_samples')} minimum)"
                )
            ),
            required="CALIBRATED or VALIDATED",
            actual=calibration_state,
        )
    )
    requirements.append(
        _requirement(
            "cost_adjusted_edge",
            "Positive edge after spread and costs",
            "BLOCKED",
            "cost-aware barrier labels and per-prediction spread are not recorded yet; net edge cannot be verified",
            required="expected edge > 0 after costs",
            actual="not measurable",
        )
    )
    requirements.append(
        _requirement(
            "label_quality",
            "Cost-aware outcome labels",
            "BLOCKED",
            "current outcomes compare close-to-close direction, not an ATR/spread barrier",
            required="barrier/cost-aware labels",
            actual="close-to-close direction",
        )
    )
    requirements.append(
        _requirement(
            "walk_forward_validation",
            "Out-of-sample walk-forward validation",
            walk_status,
            walk_reason,
            required="every fold test accuracy > 50%",
            actual=walk_status,
        )
    )
    requirements.append(
        _requirement(
            "regime_stability",
            "Regime stability",
            regime_status,
            regime_reason,
            required="hit rate > 50% in every regime (n≥5)",
            actual=regime_status,
        )
    )
    requirements.append(
        _requirement(
            "reproducibility",
            "Model and label versions recorded",
            "PASS" if primary_forecast.get("model_id") and primary_forecast.get("calibration_id") else "FAIL",
            "prediction rows carry model and calibration identifiers",
            required="model + calibration IDs",
            actual=f"{primary_forecast.get('model_id') or 'missing'} / {primary_forecast.get('calibration_id') or 'missing'}",
        )
    )
    requirements.append(
        _requirement(
            "advisory_boundary",
            "Advisory only / no execution authority",
            "PASS",
            "recommendation is read-only and cannot originate, size, block or submit an order",
            required="advisory_only=true",
            actual="advisory_only",
        )
    )

    mandatory = [item for item in requirements if item["id"] != "advisory_boundary"]
    all_pass = all(item["status"] == "PASS" for item in mandatory)
    any_fail = any(item["status"] == "FAIL" for item in mandatory)
    any_blocked = any(item["status"] in {"BLOCKED", "INSUFFICIENT_DATA", "STALE"} for item in mandatory)

    if not fresh:
        recommendation = "NOT_READY"
        status = "STALE"
    elif all_pass:
        direction = str(primary_forecast.get("direction") or "neutral")
        if direction == "up":
            recommendation = "LONG_BIAS"
        elif direction == "down":
            recommendation = "SHORT_BIAS"
        else:
            recommendation = "NO_PULL"
        status = "PASS"
    else:
        recommendation = "NOT_READY" if (any_blocked or any_fail) else "NO_PULL"
        status = "NOT_READY"

    failed_requirements = [
        item for item in mandatory if item["status"] != "PASS"
    ]
    reasons = [
        f"{item['label']}: {item['reason']}"
        for item in failed_requirements[:5]
    ]
    if not reasons:
        reasons = ["all mandatory requirements passed"]

    return {
        "status": status,
        "recommendation": recommendation,
        "strength": "NONE" if recommendation in {"NOT_READY", "NO_PULL"} else "VALIDATED",
        "advisory_only": True,
        "ai_can_execute": False,
        "evaluated_at_utc": moment.isoformat(),
        "primary_horizon": primary_label,
        "primary_horizon_bars": primary_bars,
        "primary_horizon_minutes": horizon_minutes(primary_bars),
        "direction": primary_forecast.get("direction"),
        "probability_up": primary_forecast.get("probability_up"),
        "probability_neutral": primary_forecast.get("probability_neutral"),
        "probability_down": primary_forecast.get("probability_down"),
        "calibration_state": calibration_state,
        "resolved_predictions": resolved_n,
        "independent_samples": independent_n,
        "directional_accuracy": hit_rate,
        "hit_rate_ci_low": ci_low,
        "hit_rate_ci_high": primary_stats.get("hit_rate_ci_high"),
        "brier_score": calibration.get("brier_score"),
        "requirements": requirements,
        "reasons": reasons,
        "failed_requirements": [item["id"] for item in failed_requirements],
        "horizons": [
            {**item, **forecast_by_horizon.get(item["horizon_bars"], {})}
            for item in horizon_stats
        ],
        "forecasts": forecasts,
        "note": (
            "A recommendation is emitted only when every mandatory requirement is PASS. "
            "This result is advisory and never changes execution."
        ),
    }
