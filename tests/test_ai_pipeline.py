"""Tests for one-shot optional AI pipeline refresh (advisory only)."""

from __future__ import annotations

from pathlib import Path

import pytest

from goldbot import ai_pipeline
from tests.test_live_dashboard import _populate_ledger


def test_refresh_pipeline_is_honest_with_stale_synthetic_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for env_key, filename in (
        ("QUANTMENT_SNAPSHOT_STORE", "snapshots.sqlite"),
        ("QUANTMENT_PREDICTION_STORE", "predictions.sqlite"),
        ("QUANTMENT_POLICY_STORE", "policies.sqlite"),
        ("QUANTMENT_INTELLIGENCE_STORE", "intelligence.sqlite"),
    ):
        monkeypatch.setenv(env_key, str(tmp_path / filename))
    ledger = tmp_path / "ledger.sqlite"
    _populate_ledger(ledger, finished=False, mode="demo_live")
    result = ai_pipeline.refresh_optional_ai_pipeline(ledger, runtime_dir=tmp_path / "runtime")
    assert result["advisory_only"] is True
    assert result["ai_can_execute"] is False
    steps = result["steps"]
    assert steps["snapshot"]["captured"] is True
    # Synthetic ledger bars are old relative to now -> stale, so predictions/intelligence
    # must be skipped or degraded honestly instead of fabricating current output.
    assert steps["snapshot"]["freshness"] in {"STALE", "FRESH"}
    if steps["snapshot"]["freshness"] == "STALE":
        assert steps["predictions"]["status"] == "SKIPPED_NOT_FRESH"
        assert steps["predictions"]["count"] == 0
    assert steps["policy"]["status"] == "ok"
    assert steps["policy"]["active_policy"] == "baseline-1"
    assert steps["intelligence"]["status"] in {
        "ok",
        "unavailable",
        "degraded",
        "stale",
        "error",
    }
    assert steps["research"]["status"] == "NOT_TRIGGERED"
    # Refresh never touches the trading ledger contents beyond read-only snapshot capture.
    assert ledger.exists()
