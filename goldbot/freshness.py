"""One freshness definition for every fundamental input.

The engine ages a macro input from its ``knowledge_time_utc`` (observation
date plus release lag, or an ALFRED vintage date).  The dashboard must use the
same definition or the bell and the Decision Evidence table disagree at the
staleness boundary.  This module builds the report by running the *actual*
``FundamentalEngine`` over the same ``PointInTimeStore`` the agent uses, then
projects the result into a JSON-safe per-input view.

Nothing here writes files or changes a limit.  It is read-only.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .contracts import ensure_utc, utc_now
from .data import PointInTimeStore, load_macro_directory
from .fundamental import FundamentalEngine
from .manifest import as_list, source_index

# Local files that can satisfy each input.  The first existing file is
# reported as ``path``; all candidates are reported as ``paths`` so a manual
# fix can point at the exact file to replace.
INPUT_FILE_CANDIDATES: dict[str, tuple[str, ...]] = {
    "real_yield_10y": (
        "ALFRED_DFII10.csv",
        "DFII10.csv",
        "TREASURY_REAL_YIELD.csv",
    ),
    "broad_usd": ("ALFRED_DTWEXBGS.csv", "DTWEXBGS.csv"),
    "gold_etf_flows": ("GLD.xlsx",),
    "cot_managed_money": ("COT.zip", "COT.csv"),
    "breakeven_10y": ("ALFRED_T10YIE.csv", "T10YIE.csv"),
}

_STORE_CACHE: dict[tuple, PointInTimeStore] = {}
_CACHE_LOCK = threading.Lock()


def _dir_signature(macro_dir: Path) -> tuple:
    signature: list[tuple[str, int, int]] = []
    try:
        for path in sorted(macro_dir.iterdir()):
            if not path.is_file():
                continue
            if path.name == "refresh.lock" or path.name.endswith(".tmp"):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            signature.append((path.name, int(stat.st_mtime_ns), int(stat.st_size)))
    except OSError:
        return ()
    return tuple(signature)


def _source_for(
    manifest: dict[str, Any],
    item: dict[str, Any],
    preferred: str | None = None,
) -> dict[str, Any]:
    sources = source_index(manifest)
    if preferred and preferred in sources:
        return sources[preferred]
    for source_id in as_list(item.get("source_ids")):
        source = sources.get(str(source_id))
        if source:
            return source
    return {}


def _local_paths(macro_dir: Path, input_id: str) -> list[str]:
    names = INPUT_FILE_CANDIDATES.get(input_id, ())
    return [str(macro_dir / name) for name in names]


def _status_for(
    *,
    input_id: str,
    weight: float,
    component: Any,
    missing_inputs: list[str],
    stale_inputs: list[str],
) -> tuple[str, bool, bool]:
    missing = input_id in missing_inputs or component is None
    stale = input_id in stale_inputs or bool(getattr(component, "stale", False))
    if missing:
        return "missing", True, False
    if stale:
        return "stale", False, True
    return "ok", False, False


def report_from_store(
    manifest: dict[str, Any],
    store: PointInTimeStore,
    as_of_utc: datetime,
    *,
    macro_dir: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate one store with the real engine and return per-input freshness.

    ``as_of_utc`` is the decision timestamp (the engine's knowledge cutoff).
    ``now`` is only used for the report's ``checked_at_utc``.
    """
    as_of = ensure_utc(as_of_utc)
    root = Path(macro_dir) if macro_dir is not None else None
    engine = FundamentalEngine(manifest)
    view = engine.evaluate(store, as_of)

    series: list[dict[str, Any]] = []
    blocking_missing: list[str] = []
    blocking_stale: list[str] = []
    for item in as_list(manifest.get("fundamental_inputs")):
        if not isinstance(item, dict):
            continue
        input_id = str(item.get("id"))
        weight = float(item.get("weight", 0.0) or 0.0)
        component = view.components.get(input_id)
        status, missing, stale = _status_for(
            input_id=input_id,
            weight=weight,
            component=component,
            missing_inputs=view.missing_inputs,
            stale_inputs=view.stale_inputs,
        )
        source = _source_for(
            manifest,
            item,
            preferred=(component.source_id if component is not None else None),
        )
        manual = (
            str(item.get("validation_class") or "").upper() == "HUMAN_JUDGMENT"
            or str(source.get("type") or "").lower() == "manual_xlsx"
        )
        latest = None
        if component is not None:
            series_id = str(component.series_id)
            latest = store.latest(series_id, as_of)
        else:
            series_id = str(item.get("series_id") or item.get("field") or input_id)
            latest = store.latest(series_id, as_of)

        knowledge_time = (
            component.knowledge_time_utc
            if component is not None
            else (latest.knowledge_time_utc if latest is not None else None)
        )
        age_days = (
            (as_of - ensure_utc(knowledge_time)).total_seconds() / 86400.0
            if knowledge_time is not None
            else None
        )
        limit_days = int(engine.stale_after.get(input_id, 7))
        paths = _local_paths(root, input_id) if root is not None else []
        existing_paths = [path for path in paths if Path(path).exists()]
        source_url = source.get("url") or source.get("path")
        blocking = weight > 0 and not manual
        if blocking and missing:
            blocking_missing.append(input_id)
        if blocking and stale:
            blocking_stale.append(input_id)

        series.append(
            {
                "input_id": input_id,
                "label": item.get("name") or item.get("label") or input_id,
                "weight": weight,
                "role": item.get("role"),
                "series_id": series_id,
                "validation_class": item.get("validation_class"),
                "consumed_by_overseer": item.get("consumed_by_overseer", True),
                "manual": manual,
                "blocking": blocking,
                "status": status,
                "missing": missing,
                "stale": stale,
                "value": component.value if component is not None else None,
                "signal": component.signal if component is not None else None,
                "note": component.note if component is not None else "no observation",
                "observation_date": (
                    latest.observation_date.isoformat()
                    if latest is not None and latest.observation_date is not None
                    else None
                ),
                "knowledge_time_utc": (
                    ensure_utc(knowledge_time).isoformat()
                    if knowledge_time is not None
                    else None
                ),
                "age_days": age_days,
                "limit_days": limit_days,
                "source_id": (
                    component.source_id
                    if component is not None
                    else (latest.source_id if latest is not None else None)
                ),
                "source_version": view.source_versions.get(input_id),
                "source_url": source_url,
                "paths": paths,
                "path": existing_paths[0] if existing_paths else (paths[0] if paths else None),
            }
        )

    return {
        "ok": view.is_valid,
        "as_of_utc": as_of.isoformat(),
        "checked_at_utc": ensure_utc(now or utc_now()).isoformat(),
        "freshness_source": "PointInTimeStore + FundamentalEngine (knowledge_time_utc)",
        "missing_inputs": list(view.missing_inputs),
        "stale_inputs": list(view.stale_inputs),
        "blocking_missing_inputs": blocking_missing,
        "blocking_stale_inputs": blocking_stale,
        "series": series,
    }


def freshness_report(
    manifest: dict[str, Any],
    macro_dir: str | Path,
    *,
    as_of_utc: datetime | None = None,
    now: datetime | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Load the macro directory and report per-input freshness.

    The parsed store is cached by directory signature because the dashboard
    polls several times per second and re-parsing a COT ZIP and a GLD XLSX on
    every poll would be wasteful.  The engine evaluation itself is re-run on
    every call, so ``age_days`` and the staleness boundary stay current even
    when the files have not changed.
    """
    root = Path(macro_dir)
    as_of = ensure_utc(as_of_utc or now or utc_now())
    key = (
        str(root.resolve()) if root.exists() else str(root),
        _dir_signature(root),
    )
    store = None
    if use_cache:
        with _CACHE_LOCK:
            store = _STORE_CACHE.get(key)
    if store is None:
        store = load_macro_directory(root)
        if use_cache:
            with _CACHE_LOCK:
                _STORE_CACHE.clear()
                _STORE_CACHE[key] = store
    return report_from_store(
        manifest,
        store,
        as_of,
        macro_dir=root,
        now=now,
    )


def clear_cache() -> None:
    """Drop the cached store (tests and explicit refreshes)."""
    with _CACHE_LOCK:
        _STORE_CACHE.clear()
