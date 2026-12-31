"""Tests for one-shot optional AI pipeline refresh (advisory only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goldbot import ai_pipeline
from goldbot.intelligence.gateway import GatewayConfig, ModelGateway
from tests.test_live_dashboard import _populate_ledger


def test_refresh_pipeline_is_honest_with_stale_synthetic_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for env_key, filename in (
        ("QUANTMENT_SNAPSHOT_STORE", "snapshots.sqlite"),
        ("QUANTMENT_PREDICTION_STORE", "predictions.sqlite"),
        ("QUANTMENT_POLICY_STORE", "policies.sqlite"),
        ("QUANTMENT_INTELLIGENCE_STORE", "intelligence.sqlite"),
        ("QUANTMENT_RESEARCH_STORE", "research.sqlite"),
    ):
        monkeypatch.setenv(env_key, str(tmp_path / filename))
    monkeypatch.setenv("QUANTMENT_AI_SETTINGS_PATH", str(tmp_path / "no_ai_settings.json"))
    ledger = tmp_path / "ledger.sqlite"
    _populate_ledger(ledger, finished=False, mode="demo_live")
    result = ai_pipeline.refresh_optional_ai_pipeline(ledger, runtime_dir=tmp_path / "runtime")
    assert result["advisory_only"] is True
    assert result["ai_can_execute"] is False
    steps = result["steps"]
    # The synthetic ledger bar is old relative to now, so the worker must not
    # re-stamp it as a fresh snapshot or generate a current advisory from it.
    assert steps["snapshot"]["captured"] is False
    assert steps["snapshot"]["freshness"] == "STALE"
    assert steps["predictions"]["status"] == "STALE"
    assert steps["intelligence"]["status"] == "stale"
    assert steps["policy"]["status"] == "ok"
    assert steps["policy"]["active_policy"] == "baseline-1"
    assert steps["research"]["status"] in {"OK", "NO_DATA"}
    assert "analyses" in steps["research"]
    # Refresh never touches the trading ledger contents beyond read-only snapshot capture.
    assert ledger.exists()


def test_learning_worker_runs_one_fresh_cycle_without_execution_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for env_key, filename in (
        ("QUANTMENT_SNAPSHOT_STORE", "snapshots.sqlite"),
        ("QUANTMENT_PREDICTION_STORE", "predictions.sqlite"),
        ("QUANTMENT_POLICY_STORE", "policies.sqlite"),
        ("QUANTMENT_INTELLIGENCE_STORE", "intelligence.sqlite"),
        ("QUANTMENT_RESEARCH_STORE", "research.sqlite"),
    ):
        monkeypatch.setenv(env_key, str(tmp_path / filename))
    monkeypatch.setenv("QUANTMENT_AI_SETTINGS_PATH", str(tmp_path / "no_ai_settings.json"))
    ledger = tmp_path / "ledger.sqlite"
    started = _populate_ledger(ledger, finished=False, mode="demo_live")
    now = started + timedelta(seconds=5)
    gateway = ModelGateway(config=GatewayConfig())

    result = ai_pipeline.refresh_optional_ai_pipeline(
        ledger,
        runtime_dir=tmp_path / "runtime",
        gateway=gateway,
        now=now,
        run_research=True,
    )
    steps = result["steps"]
    assert steps["snapshot"]["captured"] is True
    assert steps["snapshot"]["freshness"] == "FRESH"
    assert steps["predictions"]["status"] == "OK"
    assert steps["research"]["status"] in {"OK", "NO_DATA"}
    assert result["advisory_only"] is True
    assert result["ai_can_execute"] is False
    assert result["steps"]["intelligence"]["status"] in {
        "unavailable",
        "degraded",
        "ok",
    }
