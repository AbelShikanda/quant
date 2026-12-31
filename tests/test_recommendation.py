"""Advisory recommendation requirement checklist tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from goldbot.recommendation import (
    build_recommendation,
    horizon_label,
    horizon_minutes,
    wilson_interval,
)


def test_horizon_labels_are_explicit_not_ambiguous_h1_h4() -> None:
    assert horizon_label(1) == "15m"
    assert horizon_label(4) == "1h"
    assert horizon_label(16) == "4h"
    assert horizon_minutes(4) == 60
    assert horizon_minutes(16) == 240


def test_wilson_interval_is_bounded_and_tracks_sample_size() -> None:
    low, high = wilson_interval(6, 23)
    assert low is not None and high is not None
    assert 0.0 <= low < high <= 1.0
    narrow_low, narrow_high = wilson_interval(60, 100)
    assert narrow_low is not None and narrow_high is not None
    assert (narrow_high - narrow_low) < (high - low)


def test_missing_prediction_evidence_is_not_ready_with_visible_reasons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QUANTMENT_PREDICTION_STORE", str(tmp_path / "missing.sqlite"))
    monkeypatch.setenv("QUANTMENT_RESEARCH_STORE", str(tmp_path / "research.sqlite"))
    result = build_recommendation()
    assert result["recommendation"] == "NOT_READY"
    assert result["status"] in {"NOT_READY", "STALE"}
    assert result["strength"] == "NONE"
    assert result["advisory_only"] is True
    assert result["ai_can_execute"] is False
    requirements = {item["id"]: item for item in result["requirements"]}
    assert requirements["independent_samples"]["status"] != "PASS"
    assert requirements["probability_calibration"]["status"] != "PASS"
    assert requirements["cost_adjusted_edge"]["status"] == "BLOCKED"
    assert result["reasons"]
