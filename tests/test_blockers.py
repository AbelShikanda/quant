"""Read-only blocker category diagnostics (tracking only, no gate changes)."""

from __future__ import annotations

from goldbot.blockers import blocker_summary, classify_snapshot, primary_blocker


def _manifest() -> dict:
    return {
        "strategy": {
            "fusion": {
                "entry_threshold": 0.2,
                "fundamental_min": 0.05,
                "technical_min": 0.05,
            }
        },
        "technical": {
            "entry_requires": ["h4_context", "m15_trigger"],
        },
    }


def _triggers(**overrides: bool) -> dict[str, bool]:
    values = {"h4_context": True, "m15_trigger": True}
    values.update(overrides)
    return values


def test_blocker_categories_are_non_exclusive_and_do_not_change_entry_logic() -> None:
    categories = classify_snapshot(
        {"score": -0.1, "stale_inputs": ["broad_usd"], "missing_inputs": []},
        {
            "score": -0.2,
            "is_valid": True,
            "entry_triggers": _triggers(m15_trigger=False),
        },
        {"combined_score": -0.14, "entry_candidate": False, "conflict": False},
        manifest=_manifest(),
    )
    assert "macro_stale" in categories
    assert "macro_score_below_min" in categories
    assert "technical_score_below_min" in categories
    assert "technical_triggers_missing" in categories
    assert "combined_score_below_threshold" in categories
    assert "macro_technical_conflict" not in categories  # both scores are negative


def test_primary_blocker_reports_conflict_as_the_decisive_reason() -> None:
    reason = primary_blocker(
        {"score": -0.249, "stale_inputs": [], "missing_inputs": []},
        {"score": 0.551, "is_valid": True, "entry_triggers": _triggers(m15_trigger=False)},
        {"combined_score": 0.071, "entry_candidate": False, "conflict": True},
        manifest=_manifest(),
    )
    assert reason is not None
    assert "layers disagree" in reason
    assert "conflict policy is no_trade" in reason
    assert "below the entry threshold" not in reason


def test_primary_blocker_uses_later_gate_when_layers_agree() -> None:
    reason = primary_blocker(
        {"score": 0.4, "stale_inputs": [], "missing_inputs": []},
        {"score": 0.4, "is_valid": True, "entry_triggers": _triggers(m15_trigger=False)},
        {"combined_score": 0.4, "entry_candidate": False, "conflict": False},
        manifest=_manifest(),
    )
    assert reason == "Technical entry triggers not satisfied: m15_trigger"


def test_entry_candidate_has_no_blocker_categories() -> None:
    assert classify_snapshot(
        {"score": 0.4, "stale_inputs": [], "missing_inputs": []},
        {"score": 0.6, "is_valid": True, "entry_triggers": _triggers()},
        {"combined_score": 0.48, "entry_candidate": True, "conflict": False},
        manifest=_manifest(),
    ) == []


def test_blocker_summary_counts_all_snapshots_and_marks_latest() -> None:
    rows = [
        {
            "fundamentals": {"score": -0.1, "missing_inputs": ["broad_usd"]},
            "technicals": {"score": 0.0, "is_valid": True, "entry_triggers": _triggers()},
            "fusion": {"combined_score": 0.1, "entry_candidate": False},
        },
        {
            "fundamentals": {"score": 0.4, "stale_inputs": [], "missing_inputs": []},
            "technicals": {"score": 0.4, "is_valid": True, "entry_triggers": _triggers()},
            "fusion": {"combined_score": 0.4, "entry_candidate": True},
        },
    ]
    summary = blocker_summary(rows, _manifest())
    assert summary["latest"] == [
        "macro_missing",
        "macro_score_below_min",
        "technical_score_below_min",
        "combined_score_below_threshold",
    ]
    assert summary["counts"]["macro_missing"] == 1
    assert summary["counts"]["macro_stale"] == 0
    assert summary["snapshots"] == 2
    assert "never affect execution" in summary["note"]
