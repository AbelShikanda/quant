"""Read-only blocker classification for tracking why an entry did not happen.

This module does not decide anything and is never called by strategy, fusion,
the overseer or execution. It labels persisted snapshots so the dashboard can
count which deterministic gate conditions blocked. Categories are non-
exclusive: one snapshot can be blocked by several conditions at once.
"""

from __future__ import annotations

from typing import Any

from .manifest import as_dict, as_list

BLOCKER_LABELS: dict[str, str] = {
    "macro_missing": "Required macro input missing",
    "macro_stale": "Required macro input stale",
    "macro_score_below_min": "Fundamental score below minimum",
    "macro_technical_conflict": "Fundamental and technical layers disagree",
    "technical_invalid": "Technical view invalid",
    "technical_score_below_min": "Technical score below minimum",
    "technical_triggers_missing": "Technical entry triggers not satisfied",
    "combined_score_below_threshold": "Combined score below entry threshold",
    "other_gate": "Other gate (entry candidate not produced)",
}


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def classify_snapshot(
    fundamentals: dict[str, Any] | None,
    technicals: dict[str, Any] | None,
    fusion: dict[str, Any] | None,
    *,
    manifest: dict[str, Any] | None = None,
) -> list[str]:
    """Return every deterministic gate category that failed in one snapshot."""
    fundamental = as_dict(fundamentals)
    technical = as_dict(technicals)
    fused = as_dict(fusion)
    config = as_dict(manifest)
    strategy_fusion = as_dict(as_dict(config.get("strategy")).get("fusion"))
    fundamental_min = _as_float(strategy_fusion.get("fundamental_min"), 0.05)
    technical_min = _as_float(strategy_fusion.get("technical_min"), 0.05)
    entry_threshold = _as_float(strategy_fusion.get("entry_threshold"), 0.20)
    required_triggers = [
        str(item)
        for item in as_list(as_dict(config.get("technical")).get("entry_requires"))
    ]

    categories: list[str] = []
    if as_list(fundamental.get("missing_inputs")):
        categories.append("macro_missing")
    if as_list(fundamental.get("stale_inputs")):
        categories.append("macro_stale")

    fundamental_score = _as_float(fundamental.get("score"), float("-inf"))
    technical_score = _as_float(technical.get("score"), float("-inf"))
    if fundamental_score < fundamental_min:
        categories.append("macro_score_below_min")
    if technical.get("is_valid") is False:
        categories.append("technical_invalid")
    if technical_score < technical_min:
        categories.append("technical_score_below_min")

    conflict = bool(fused.get("conflict"))
    if not conflict:
        conflict = (
            (fundamental_score > 0.0 and technical_score < 0.0)
            or (fundamental_score < 0.0 and technical_score > 0.0)
        )
    if conflict:
        categories.append("macro_technical_conflict")

    triggers = as_dict(technical.get("entry_triggers"))
    if required_triggers and not all(bool(triggers.get(key)) for key in required_triggers):
        categories.append("technical_triggers_missing")

    combined = _as_float(fused.get("combined_score"), float("-inf"))
    if combined < entry_threshold:
        categories.append("combined_score_below_threshold")

    if not fused.get("entry_candidate") and not categories:
        categories.append("other_gate")
    return categories


def primary_blocker(
    fundamentals: dict[str, Any] | None,
    technicals: dict[str, Any] | None,
    fusion: dict[str, Any] | None,
    *,
    manifest: dict[str, Any] | None = None,
) -> str | None:
    """Return the single decisive gate failure, in precedence order.

    The full set of failed checks is still recorded by ``classify_snapshot`` for
    tracking.  This function only selects what the UI should show as the
    immediate reason.
    """
    fundamental = as_dict(fundamentals)
    technical = as_dict(technicals)
    fused = as_dict(fusion)
    config = as_dict(manifest)
    strategy_fusion = as_dict(as_dict(config.get("strategy")).get("fusion"))
    fundamental_min = _as_float(strategy_fusion.get("fundamental_min"), 0.05)
    technical_min = _as_float(strategy_fusion.get("technical_min"), 0.05)
    entry_threshold = _as_float(strategy_fusion.get("entry_threshold"), 0.20)
    required_triggers = [
        str(item)
        for item in as_list(as_dict(config.get("technical")).get("entry_requires"))
    ]

    missing = [str(item) for item in as_list(fundamental.get("missing_inputs"))]
    if missing:
        return "Missing required macro input: " + ", ".join(missing)
    stale = [str(item) for item in as_list(fundamental.get("stale_inputs"))]
    if stale:
        return "Stale required macro input: " + ", ".join(stale)

    fundamental_score = _as_float(fundamental.get("score"), float("-inf"))
    technical_score = _as_float(technical.get("score"), float("-inf"))
    conflict = bool(fused.get("conflict")) or (
        (fundamental_score > 0.0 and technical_score < 0.0)
        or (fundamental_score < 0.0 and technical_score > 0.0)
    )
    if conflict:
        macro_bias = "bearish" if fundamental_score < 0 else "bullish"
        tech_bias = "bearish" if technical_score < 0 else "bullish"
        return (
            f"Fundamental and technical layers disagree: macro {macro_bias} "
            f"({fundamental_score:+.3f}) vs technical {tech_bias} "
            f"({technical_score:+.3f}); conflict policy is no_trade"
        )
    if fundamental_score < fundamental_min:
        return (
            f"Fundamental score {fundamental_score:+.3f} is below the "
            f"entry minimum {fundamental_min:+.3f}"
        )
    if technical.get("is_valid") is False:
        return "Technical view is invalid for entry"
    if technical_score < technical_min:
        return (
            f"Technical score {technical_score:+.3f} is below the "
            f"entry minimum {technical_min:+.3f}"
        )
    combined = _as_float(fused.get("combined_score"), float("-inf"))
    if combined < entry_threshold:
        return (
            f"Combined score {combined:+.3f} is below the entry threshold "
            f"{entry_threshold:+.3f}"
        )
    triggers = as_dict(technical.get("entry_triggers"))
    failed_triggers = [
        key for key in required_triggers if not bool(triggers.get(key))
    ]
    if failed_triggers:
        return "Technical entry triggers not satisfied: " + ", ".join(failed_triggers)
    if not fused.get("entry_candidate"):
        return "Entry candidate was not produced"
    return None


def blocker_summary(
    rows: list[dict[str, Any]],
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify persisted snapshot rows and return latest labels plus counts."""
    counts: dict[str, int] = {key: 0 for key in BLOCKER_LABELS}
    latest: list[str] = []
    for index, row in enumerate(rows):
        categories = classify_snapshot(
            as_dict(row.get("fundamentals")),
            as_dict(row.get("technicals")),
            as_dict(row.get("fusion")),
            manifest=manifest,
        )
        for category in categories:
            counts[category] = counts.get(category, 0) + 1
        if index == 0:
            latest = categories
    return {
        "latest": latest,
        "counts": counts,
        "labels": dict(BLOCKER_LABELS),
        "snapshots": len(rows),
        "note": "Read-only diagnostic counts; categories are non-exclusive and never affect execution.",
    }
