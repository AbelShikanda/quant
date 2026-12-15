"""Phase 5 tests: policy registry, shadow evaluation, human-gated promotion, guardrails."""

from __future__ import annotations

import json
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goldbot.live_dashboard import make_server as make_dashboard_server
from goldbot.policies import registry as policies
from goldbot.prediction.store import insert_prediction, mark_scored


def _insert_resolved_rows(
    store: Path,
    *,
    count: int,
    confidence: float,
    hit: bool,
    start: datetime,
    prefix: str = "snap",
) -> None:
    for index in range(count):
        if confidence >= 0.5:
            probs = {
                "p_up": confidence,
                "p_flat": round((1.0 - confidence) / 2, 6),
                "p_down": round((1.0 - confidence) / 2, 6),
            }
        else:
            # max probability == confidence (synthetic low-confidence row)
            probs = {
                "p_up": confidence,
                "p_flat": confidence,
                "p_down": round(1.0 - 2.0 * confidence, 6),
            }
        created = start + timedelta(minutes=15 * index)
        insert_prediction(
            store,
            {
                "prediction_id": f"{prefix}-{index}:h1:uncalibrated:baseline-logistic-v0",
                "snapshot_id": f"{prefix}-{index}",
                "horizon_bars": 1,
                "created_at_utc": created.isoformat(),
                "expires_at_utc": (created + timedelta(minutes=15)).isoformat(),
                "reference_price": 4100.0,
                "p_up": probs["p_up"],
                "p_flat": probs["p_flat"],
                "p_down": probs["p_down"],
                "calibration_id": "uncalibrated",
                "model_id": "baseline-logistic-v0",
                "status": "OK",
                "planned_direction": "up",
                "reason": None,
            },
        )
        mark_scored(
            store,
            prediction_id=f"{prefix}-{index}:h1:uncalibrated:baseline-logistic-v0",
            outcome="HIT" if hit else "MISS",
            scored_at_utc=(created + timedelta(minutes=20)).isoformat(),
            realized_price=4110.0 if hit else 4090.0,
            outcome_actual="up" if hit else "down",
        )


def test_registry_seeds_baseline_active_and_refuses_forbidden_parameters(tmp_path: Path) -> None:
    store = tmp_path / "policies.sqlite"
    path = policies.ensure_registry(store)
    assert path == store
    active = policies.active_policy(store)
    assert active is not None
    assert active["policy_id"] == "baseline-1"
    assert active["status"] == "ACTIVE"
    assert active["advisory_only"] is True
    assert active["parameters"]["min_directional_confidence"] == 0.0
    events = policies.list_events(store)
    assert events[0]["event_type"] == "seeded"

    with pytest.raises(policies.PolicyError, match="forbidden"):
        policies.register_policy(
            "sneaky-1",
            {
                "min_directional_confidence": 0.2,
                "prediction_horizons": [1],
                "intelligence_weight": 0.0,
                "risk_per_trade": 0.05,
            },
            store_path=store,
        )
    with pytest.raises(policies.PolicyError, match="forbidden"):
        policies.register_policy(
            "sneaky-2",
            {
                "min_directional_confidence": 0.2,
                "prediction_horizons": [1],
                "intelligence_weight": 0.0,
                "auto_execute": True,
            },
            store_path=store,
        )
    with pytest.raises(policies.PolicyError, match="advisory_only"):
        policies.validate_definition(
            {
                "policy_id": "sneaky-3",
                "advisory_only": False,
                "parameters": {
                    "min_directional_confidence": 0.2,
                    "prediction_horizons": [1],
                    "intelligence_weight": 0.0,
                },
            }
        )
    # sanity: valid registration succeeds in SHADOW, never ACTIVE
    candidate = policies.register_policy(
        "selective-1",
        {"min_directional_confidence": 0.5, "prediction_horizons": [1], "intelligence_weight": 0.1},
        description="only present high-confidence directional views",
        store_path=store,
    )
    assert candidate["status"] == "SHADOW"
    assert policies.active_policy(store)["policy_id"] == "baseline-1"
    with pytest.raises(policies.PolicyError, match="already exists"):
        policies.register_policy(
            "selective-1",
            {"min_directional_confidence": 0.4, "prediction_horizons": [1], "intelligence_weight": 0.1},
            store_path=store,
        )
    assert policies.get_policy("missing", store) is None


def test_promotion_requires_human_actor_shadow_samples_and_nonworse_hits(tmp_path: Path) -> None:
    store = tmp_path / "policies.sqlite"
    pred_store = tmp_path / "predictions.sqlite"
    policies.ensure_registry(store)
    policies.register_policy(
        "selective-1",
        {"min_directional_confidence": 0.5, "prediction_horizons": [1], "intelligence_weight": 0.1},
        store_path=store,
    )

    with pytest.raises(policies.PromotionError, match="no shadow evaluation"):
        policies.promote_policy("selective-1", actor="owner", store_path=store)

    # Shadow evaluation with no prediction store yet is honest: zero samples.
    empty_eval = policies.run_shadow_evaluation("selective-1", store_path=store, prediction_store=pred_store)
    assert empty_eval["samples"] == 0
    with pytest.raises(policies.PromotionError, match="insufficient shadow samples"):
        policies.promote_policy("selective-1", actor="owner", store_path=store)

    # 20 high-confidence resolved rows: active(0.0) bets 20 hits 20; shadow(0.5) bets 20 hits 20.
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    _insert_resolved_rows(pred_store, count=20, confidence=0.7, hit=True, start=start)
    evaluation = policies.run_shadow_evaluation("selective-1", store_path=store, prediction_store=pred_store)
    assert evaluation["samples"] == 20
    assert evaluation["active_hits"] == 20
    assert evaluation["shadow_hits"] == 20
    assert evaluation["shadow_bets"] == 20

    # AI / automation actors are refused even with sufficient evidence.
    for actor in ("", "ai", "AI-overseer", "agent:worker", "auto-promote", "llm-model", "bot"):
        with pytest.raises(policies.PromotionError, match="human approval"):
            policies.promote_policy("selective-1", actor=actor, store_path=store)
    assert policies.active_policy(store)["policy_id"] == "baseline-1"

    promoted = policies.promote_policy(
        "selective-1", actor="owner@desk", note="reviewed shadow report", store_path=store
    )
    assert promoted["policy_id"] == "selective-1"
    assert promoted["status"] == "ACTIVE"
    assert promoted["updated_by"] == "owner@desk"
    assert policies.get_policy("baseline-1", store)["status"] == "RETIRED"
    event_types = [event["event_type"] for event in policies.list_events(store)]
    assert "promoted" in event_types
    assert "retired" in event_types
    promoted_event = next(event for event in policies.list_events(store) if event["event_type"] == "promoted")
    assert promoted_event["actor"] == "owner@desk"
    assert promoted_event["detail"]["sample_size"] == 20
    assert promoted_event["detail"]["evaluation_id"] == evaluation["evaluation_id"]


def test_shadow_worse_than_active_is_refused_for_promotion(tmp_path: Path) -> None:
    store = tmp_path / "policies.sqlite"
    pred_store = tmp_path / "predictions.sqlite"
    policies.ensure_registry(store)
    policies.register_policy(
        "selective-loss",
        {"min_directional_confidence": 0.5, "prediction_horizons": [1], "intelligence_weight": 0.0},
        store_path=store,
    )
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    # 10 low-confidence hits are skipped by the candidate, so shadow hits < active hits.
    _insert_resolved_rows(pred_store, count=10, confidence=0.4, hit=True, start=start, prefix="low")
    _insert_resolved_rows(
        pred_store, count=10, confidence=0.7, hit=True, start=start + timedelta(hours=4), prefix="high"
    )
    evaluation = policies.run_shadow_evaluation("selective-loss", store_path=store, prediction_store=pred_store)
    assert evaluation["samples"] == 20
    assert evaluation["active_hits"] == 20
    assert evaluation["shadow_hits"] == 10
    with pytest.raises(policies.PromotionError, match="worse than the active policy"):
        policies.promote_policy("selective-loss", actor="owner", store_path=store)
    assert policies.active_policy(store)["policy_id"] == "baseline-1"


def test_policy_http_endpoints_and_uninitialised_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = tmp_path / "policies.sqlite"
    monkeypatch.setenv("QUANTMENT_POLICY_STORE", str(store))
    ledger = tmp_path / "policy_ledger.sqlite"
    from tests.test_live_dashboard import _populate_ledger

    _populate_ledger(ledger, finished=False, mode="demo_live")
    server = make_dashboard_server(ledger_path=ledger, host="127.0.0.1", port=0, max_rows=5)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(base + "/api/v1/policies", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["api"] == "v1"
            assert data["data"]["status"] == "unavailable"
            assert "NOT_CONFIGURED" in data["data"]["reason"]

        policies.ensure_registry(store)
        with urllib.request.urlopen(base + "/api/v1/policies", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert data["data"]["active"]["policy_id"] == "baseline-1"
            assert any(item["policy_id"] == "baseline-1" for item in data["data"]["policies"])
            assert data["data"]["events"][0]["event_type"] == "seeded"
        with urllib.request.urlopen(base + "/api/v1/policies/active", timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            assert data["data"]["status"] == "ok"
            assert data["data"]["active"]["policy_id"] == "baseline-1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
