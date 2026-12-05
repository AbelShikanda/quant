"""Refresh the free macro inputs from their public endpoints.

The manifest is the source of truth for URLs, required columns, row counts and
staleness limits.  This module downloads, validates, and atomically replaces
the local files; it never edits the manifest, never widens a staleness limit,
and never invents data.  If a publisher has not released a newer print, the
file keeps its last observation and the result says exactly that.

Downloadable sources: FRED/ALFRED CSVs, SPDR GLD XLSX, CFTC COT ZIP, the
U.S. Treasury real-yield CSV, and CBOE GVZ.  The WGC/IMF XLSX stays manual
(the publisher blocks bots and AGENTS.md §5 requires a human download).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import queue
import socket
import sys
import threading
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

import httpx

from .contracts import ensure_utc, utc_now
from .data import (
    DataError,
    load_fred_csv,
    load_gvz_csv,
    load_treasury_real_yield_csv,
)
from .manifest import load_manifest

FRED_SERIES = {
    "DFII10": "fred_dfii10",
    "DTWEXBGS": "fred_dtwexbgs",
    "T10YIE": "fred_t10yie",
}

ALFRED_SERIES = {
    "DFII10": ("alfred_dfii10", "ALFRED_DFII10.csv"),
    "DTWEXBGS": ("alfred_dtwexbgs", "ALFRED_DTWEXBGS.csv"),
    "T10YIE": ("alfred_t10yie", "ALFRED_T10YIE.csv"),
}

# input_id -> downloadable sources.  WGC is deliberately absent: it is manual.
INPUT_SOURCES: dict[str, tuple[str, ...]] = {
    "real_yield_10y": ("fred_dfii10", "alfred_dfii10", "treasury_real_yield"),
    "broad_usd": ("fred_dtwexbgs", "alfred_dtwexbgs"),
    "gold_etf_flows": ("spdr_gld_archive",),
    "cot_managed_money": ("cftc_cot",),
    "breakeven_10y": ("fred_t10yie", "alfred_t10yie"),
}

ALL_INPUTS = tuple(INPUT_SOURCES)
EXTRA_SOURCES = ("cboe_gvz",)


class RefreshLockError(RuntimeError):
    """Raised when another refresh already owns the cross-process lock."""


@dataclass
class RefreshResult:
    generated_at_utc: datetime
    macro_dir: str
    series: list[dict[str, Any]] = field(default_factory=list)
    ok: bool = True
    inputs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "refresh_macro",
            "generated_at_utc": self.generated_at_utc.isoformat(),
            "macro_dir": self.macro_dir,
            "inputs": self.inputs,
            "series": self.series,
            "ok": self.ok,
        }


# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------
def _value_column(fields: list[str], series_id: str) -> str | None:
    for name in fields:
        if name == series_id:
            return name
    for name in fields:
        if name.startswith(series_id + "_"):
            return name
    return None


def _latest_observation(text: str, value_column: str) -> date | None:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    latest: date | None = None
    for row in reader:
        raw = str(row.get("observation_date") or "").strip()
        if not raw:
            continue
        try:
            observed = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            continue
        value = str(row.get(value_column) or "").strip()
        if value in {"", "."}:
            continue
        if latest is None or observed > latest:
            latest = observed
    return latest


def _validate_fred_csv(text: str, series_id: str, min_rows: int) -> tuple[list[str], str | None]:
    errors: list[str] = []
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    fieldnames = reader.fieldnames or []
    if "observation_date" not in fieldnames:
        errors.append("missing column: observation_date")
    value_column = _value_column(fieldnames, series_id)
    if value_column is None:
        errors.append(f"missing value column for series {series_id}")
    rows = list(reader)
    if len(rows) < min_rows:
        errors.append(f"only {len(rows)} rows; expected at least {min_rows}")
    if value_column is not None and _latest_observation(text, value_column) is None:
        errors.append("no parseable observation dates")
    return errors, value_column


def _checks(source: dict[str, Any]) -> dict[str, Any]:
    for check in source.get("checks", []) or []:
        if isinstance(check, dict):
            return check
    return {}


def _min_rows(source: dict[str, Any]) -> int:
    return int(_checks(source).get("min_rows", 0) or 0)


def _required_columns(source: dict[str, Any]) -> list[str]:
    return [str(item) for item in (_checks(source).get("required_columns") or [])]


def _date_formats(source: dict[str, Any]) -> list[str]:
    raw = _checks(source).get("date_formats") or []
    return [str(item) for item in raw] or ["%Y-%m-%d"]


def _parse_date(raw: str, formats: list[str]) -> date | None:
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _validate_columns(
    fieldnames: list[str],
    required: list[str],
) -> list[str]:
    return [f"missing column: {name}" for name in required if name not in fieldnames]


def _result(
    *,
    source_id: str,
    input_id: str | None,
    series_id: str,
    path: str | Path,
    status: str = "FAILED",
    **extra: Any,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "source_id": source_id,
        "input_id": input_id,
        "series_id": series_id,
        "path": str(path),
        "status": status,
        "rows": 0,
        "latest_date": None,
        "knowledge_time_utc": None,
        "age_days": None,
        "changed": False,
        "errors": [],
    }
    result.update(extra)
    return result


def _atomic_write_bytes(dest: Path, payload: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, dest)


def _atomic_write_text(dest: Path, text: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, dest)


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _age_days(now: datetime, knowledge_time: datetime | None) -> float | None:
    if knowledge_time is None:
        return None
    return round((ensure_utc(now) - ensure_utc(knowledge_time)).total_seconds() / 86400.0, 3)


def _client(timeout_seconds: float = 30.0) -> httpx.Client:
    return httpx.Client(
        timeout=timeout_seconds,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (compatible; goldbot/refresh-macro)"},
    )


# ---------------------------------------------------------------------------
# Cross-process refresh lock
# ---------------------------------------------------------------------------
def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        if sys.platform == "win32":
            from .ledger import _windows_pid_alive

            return _windows_pid_alive(pid)
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


@contextmanager
def refresh_lock(
    macro_dir: str | Path,
    *,
    timeout_seconds: float = 10.0,
) -> Iterator[Path]:
    """Cross-process lock shared by the dashboard and the scheduler.

    The lock file lives beside the macro files so every writer agrees on the
    same path.  A crashed owner is detected by PID and the stale lock is
    removed; a live owner is never stolen.
    """
    root = Path(macro_dir)
    root.mkdir(parents=True, exist_ok=True)
    lock_path = root / "refresh.lock"
    deadline = time.monotonic() + max(0.0, float(timeout_seconds))
    while True:
        try:
            descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            owner_pid = -1
            try:
                payload = json.loads(lock_path.read_text(encoding="utf-8"))
                owner_pid = int(payload.get("pid", -1))
            except (OSError, ValueError, TypeError):
                owner_pid = -1
            if owner_pid > 0 and not _pid_alive(owner_pid):
                lock_path.unlink(missing_ok=True)
                continue
            if time.monotonic() >= deadline:
                raise RefreshLockError(
                    f"another refresh owns {lock_path}"
                    + (f" (pid {owner_pid})" if owner_pid > 0 else "")
                )
            time.sleep(0.2)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "pid": os.getpid(),
                    "host": socket.gethostname(),
                    "created_at_utc": utc_now().isoformat(),
                },
                handle,
            )
        yield lock_path
    finally:
        lock_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------
def refresh_series(
    *,
    series_id: str,
    url: str,
    macro_dir: Path,
    min_rows: int = 1000,
    timeout_seconds: float = 30.0,
    http_client: httpx.Client | None = None,
    filename: str | None = None,
    series_label: str | None = None,
    source_id: str | None = None,
    input_id: str | None = None,
) -> dict[str, Any]:
    """Download and validate one FRED/ALFRED CSV series."""
    dest = macro_dir / (filename or f"{series_id}.csv")
    label = series_label or series_id
    result = _result(
        source_id=source_id or label,
        input_id=input_id,
        series_id=label,
        path=dest,
    )

    client = http_client or _client(timeout_seconds)
    try:
        response = client.get(url)
        if response.status_code != 200:
            result["errors"] = [f"HTTP {response.status_code}"]
            return result
        text = response.text
        errors, value_column = _validate_fred_csv(text, series_id, min_rows)
        if errors:
            result["errors"] = errors
            return result
        assert value_column is not None
        observations = load_fred_csv(
            text,
            series_id=series_id,
            source_id=label,
        )
        if not observations:
            result["errors"] = ["no parseable observations"]
            return result
        latest_obs = max(
            (item.observation_date for item in observations if item.observation_date),
            default=None,
        )
        knowledge_time = max(item.knowledge_time_utc for item in observations)
        payload = text.encode("utf-8")
        sha = _sha256(payload)
        changed = True
        if dest.exists():
            changed = _sha256(dest.read_bytes()) != sha
        _atomic_write_text(dest, text)
        now = utc_now()
        result.update(
            status="OK",
            rows=len(observations),
            latest_date=latest_obs.isoformat() if latest_obs else None,
            knowledge_time_utc=knowledge_time.isoformat(),
            age_days=_age_days(now, knowledge_time),
            changed=changed,
            errors=[],
            sha256=sha,
            bytes=len(payload),
            fetched_at_utc=now.isoformat(),
        )
        return result
    except httpx.HTTPError as exc:
        result["errors"] = [f"HTTP error: {exc}"]
        return result
    except (DataError, ValueError) as exc:
        result["errors"] = [f"{type(exc).__name__}: {exc}"]
        return result
    finally:
        if http_client is None:
            client.close()


def refresh_gld_xlsx(
    *,
    source: dict[str, Any],
    macro_dir: Path,
    timeout_seconds: float = 60.0,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Download the SPDR GLD historical archive XLSX."""
    source_id = str(source.get("id") or "spdr_gld_archive")
    dest = macro_dir / "GLD.xlsx"
    result = _result(
        source_id=source_id,
        input_id="gold_etf_flows",
        series_id="GLD_TONNES",
        path=dest,
    )
    url = source.get("url")
    if not url:
        result["errors"] = ["source has no URL in manifest"]
        return result
    client = http_client or _client(timeout_seconds)
    try:
        response = client.get(str(url))
        if response.status_code != 200:
            result["errors"] = [f"HTTP {response.status_code}"]
            return result
        payload = response.content
        if not payload:
            result["errors"] = ["empty response body"]
            return result
        from openpyxl import load_workbook

        check = _checks(source)
        sheet_name = str(check.get("sheet_name") or "US GLD Historical Archive")
        required = _required_columns(source)
        min_rows = _min_rows(source)
        date_column = str(check.get("date_column") or "Date")
        formats = _date_formats(source)
        workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
        try:
            if sheet_name not in workbook.sheetnames:
                result["errors"] = [f"missing sheet: {sheet_name}"]
                return result
            rows = workbook[sheet_name].iter_rows(values_only=True)
            header = [str(value) if value is not None else "" for value in next(rows)]
            errors = _validate_columns(header, required)
            if date_column not in header:
                errors.append(f"missing date column: {date_column}")
            if errors:
                result["errors"] = errors
                return result
            date_index = header.index(date_column)
            data_rows = 0
            latest: date | None = None
            for row in rows:
                if not row or row[date_index] is None:
                    continue
                data_rows += 1
                raw_date = row[date_index]
                if isinstance(raw_date, datetime):
                    observed = raw_date.date()
                else:
                    observed = _parse_date(str(raw_date), formats)
                if observed is not None and (latest is None or observed > latest):
                    latest = observed
            if data_rows < min_rows:
                result["errors"] = [
                    f"only {data_rows} rows; expected at least {min_rows}"
                ]
                return result
            if latest is None:
                result["errors"] = ["no parseable observation dates"]
                return result
        finally:
            workbook.close()

        sha = _sha256(payload)
        changed = True
        if dest.exists():
            changed = _sha256(dest.read_bytes()) != sha
        _atomic_write_bytes(dest, payload)
        # The GLD loader treats the publication date as observation + 1 day.
        knowledge_time = datetime.combine(
            latest + timedelta(days=1), dt_time(0, 0), tzinfo=timezone.utc
        )
        now = utc_now()
        result.update(
            status="OK",
            rows=data_rows,
            latest_date=latest.isoformat(),
            knowledge_time_utc=knowledge_time.isoformat(),
            age_days=_age_days(now, knowledge_time),
            changed=changed,
            errors=[],
            sha256=sha,
            bytes=len(payload),
            fetched_at_utc=now.isoformat(),
        )
        return result
    except httpx.HTTPError as exc:
        result["errors"] = [f"HTTP error: {exc}"]
        return result
    except Exception as exc:  # noqa: BLE001 - report a bad file, don't crash
        result["errors"] = [f"{type(exc).__name__}: {exc}"]
        return result
    finally:
        if http_client is None:
            client.close()


def _filter_cot_rows(
    text: str,
    *,
    filter_column: str,
    filter_value: str,
    date_column: str,
    formats: list[str],
) -> tuple[list[str], list[dict[str, str]], date | None]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    fieldnames = list(reader.fieldnames or [])
    rows: list[dict[str, str]] = []
    latest: date | None = None
    for row in reader:
        if str(row.get(filter_column) or "").strip() != filter_value:
            continue
        rows.append(dict(row))
        observed = _parse_date(str(row.get(date_column) or ""), formats)
        if observed is not None and (latest is None or observed > latest):
            latest = observed
    return fieldnames, rows, latest


def refresh_cot_zip(
    *,
    source: dict[str, Any],
    macro_dir: Path,
    timeout_seconds: float = 90.0,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Download the CFTC ZIP and write both COT.zip and a derived COT.csv.

    The CSV is written from the same official ``annual.txt`` rows (filtered to
    the gold contract, never synthesized) so the loader's legacy CSV-first
    check cannot keep an older file in force.
    """
    source_id = str(source.get("id") or "cftc_cot")
    zip_dest = macro_dir / "COT.zip"
    csv_dest = macro_dir / "COT.csv"
    result = _result(
        source_id=source_id,
        input_id="cot_managed_money",
        series_id="COT_GOLD_NET",
        path=zip_dest,
    )
    url = source.get("url")
    if not url:
        result["errors"] = ["source has no URL in manifest"]
        return result
    check = _checks(source)
    entry_name = str(check.get("entry_csv") or "annual.txt")
    required_entries = [str(item) for item in (check.get("required_entries") or [])]
    required_columns = _required_columns(source)
    min_rows = _min_rows(source)
    date_column = str(check.get("date_column") or "As of Date in Form YYYY-MM-DD")
    formats = _date_formats(source)
    filter_column = str(check.get("filter_column") or "CFTC Contract Market Code")
    filter_value = str(check.get("filter_value") or "088691")

    client = http_client or _client(timeout_seconds)
    try:
        response = client.get(str(url), timeout=timeout_seconds)
        if response.status_code != 200:
            result["errors"] = [f"HTTP {response.status_code}"]
            return result
        payload = response.content
        if not payload:
            result["errors"] = ["empty response body"]
            return result
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = archive.namelist()
            missing = [name for name in required_entries if name not in names]
            if missing:
                result["errors"] = [f"missing ZIP entry: {name}" for name in missing]
                return result
            with archive.open(entry_name) as handle:
                annual_bytes = handle.read()
        annual_text = annual_bytes.decode("utf-8", errors="replace")
        total_rows = sum(
            1 for _ in csv.DictReader(io.StringIO(annual_text.lstrip("\ufeff")))
        )
        fieldnames, rows, latest = _filter_cot_rows(
            annual_text,
            filter_column=filter_column,
            filter_value=filter_value,
            date_column=date_column,
            formats=formats,
        )
        errors = _validate_columns(fieldnames, required_columns)
        if errors:
            result["errors"] = errors
            return result
        # The manifest's min_rows describes the source file, not the number of
        # gold-contract rows inside it.  The filtered set only needs to be
        # non-empty; the engine reports insufficient history if it is short.
        if total_rows < min_rows:
            result["errors"] = [
                f"only {total_rows} rows in {entry_name}; expected at least {min_rows}"
            ]
            return result
        if not rows:
            result["errors"] = [f"no rows for contract {filter_value}"]
            return result
        if latest is None:
            result["errors"] = ["no parseable observation dates"]
            return result

        # Derive COT.csv from the official rows only.  No values are invented.
        # Preserve older official rows already on disk so the percentile
        # signal keeps its required 60+ week history; refreshed rows win on a
        # date collision.
        merged_by_date: dict[str, dict[str, str]] = {}
        if csv_dest.exists():
            try:
                existing_reader = csv.DictReader(
                    io.StringIO(csv_dest.read_text(encoding="utf-8").lstrip("\ufeff"))
                )
                for row in existing_reader:
                    raw_date = str(row.get(date_column) or "").strip()
                    if raw_date:
                        merged_by_date[raw_date] = dict(row)
            except (OSError, csv.Error):
                merged_by_date = {}
        for row in rows:
            raw_date = str(row.get(date_column) or "").strip()
            if raw_date:
                merged_by_date[raw_date] = row
        merged_rows = [
            merged_by_date[key]
            for key in sorted(merged_by_date, key=lambda value: _parse_date(value, formats) or date.min)
        ]
        csv_buffer = io.StringIO()
        writer = csv.DictWriter(csv_buffer, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(merged_rows)
        csv_text = csv_buffer.getvalue()

        zip_sha = _sha256(payload)
        csv_sha = _sha256(csv_text.encode("utf-8"))
        changed = True
        if zip_dest.exists() and csv_dest.exists():
            changed = (
                _sha256(zip_dest.read_bytes()) != zip_sha
                or _sha256(csv_dest.read_bytes()) != csv_sha
            )
        _atomic_write_bytes(zip_dest, payload)
        _atomic_write_text(csv_dest, csv_text)

        # COT knowledge time is the Friday release: observation + 3 days at
        # 20:30 UTC, matching the loader.
        knowledge_time = datetime.combine(
            latest + timedelta(days=3), dt_time(20, 30), tzinfo=timezone.utc
        )
        now = utc_now()
        result.update(
            status="OK",
            rows=len(merged_rows),
            new_rows=len(rows),
            latest_date=latest.isoformat(),
            knowledge_time_utc=knowledge_time.isoformat(),
            age_days=_age_days(now, knowledge_time),
            changed=changed,
            errors=[],
            sha256=zip_sha,
            csv_sha256=csv_sha,
            csv_path=str(csv_dest),
            bytes=len(payload),
            fetched_at_utc=now.isoformat(),
        )
        return result
    except httpx.HTTPError as exc:
        result["errors"] = [f"HTTP error: {exc}"]
        return result
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        result["errors"] = [f"{type(exc).__name__}: {exc}"]
        return result
    finally:
        if http_client is None:
            client.close()


def refresh_plain_csv(
    *,
    source: dict[str, Any],
    macro_dir: Path,
    filename: str,
    series_id: str,
    input_id: str | None,
    parser: Callable[[str], list[Any]],
    timeout_seconds: float = 30.0,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Download a plain CSV source (Treasury, GVZ) and validate its checks."""
    source_id = str(source.get("id") or filename)
    dest = macro_dir / filename
    result = _result(
        source_id=source_id,
        input_id=input_id,
        series_id=series_id,
        path=dest,
    )
    url = source.get("url")
    if not url:
        result["errors"] = ["source has no URL in manifest"]
        return result
    check = _checks(source)
    required = _required_columns(source)
    min_rows = _min_rows(source)
    date_column = str(check.get("date_column") or "Date")
    formats = _date_formats(source)
    client = http_client or _client(timeout_seconds)
    try:
        response = client.get(str(url))
        if response.status_code != 200:
            result["errors"] = [f"HTTP {response.status_code}"]
            return result
        text = response.text
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        fieldnames = list(reader.fieldnames or [])
        errors = _validate_columns(fieldnames, required)
        if date_column not in fieldnames:
            errors.append(f"missing date column: {date_column}")
        rows = list(reader)
        if len(rows) < min_rows:
            errors.append(f"only {len(rows)} rows; expected at least {min_rows}")
        latest: date | None = None
        for row in rows:
            observed = _parse_date(str(row.get(date_column) or ""), formats)
            if observed is not None and (latest is None or observed > latest):
                latest = observed
        if latest is None:
            errors.append("no parseable observation dates")
        if errors:
            result["errors"] = errors
            return result
        observations = parser(text)
        if not observations:
            result["errors"] = ["loader returned no observations"]
            return result
        knowledge_time = max(item.knowledge_time_utc for item in observations)
        payload = text.encode("utf-8")
        sha = _sha256(payload)
        changed = True
        if dest.exists():
            changed = _sha256(dest.read_bytes()) != sha
        _atomic_write_text(dest, text)
        now = utc_now()
        result.update(
            status="OK",
            rows=len(observations),
            latest_date=latest.isoformat(),
            knowledge_time_utc=knowledge_time.isoformat(),
            age_days=_age_days(now, knowledge_time),
            changed=changed,
            errors=[],
            sha256=sha,
            bytes=len(payload),
            fetched_at_utc=now.isoformat(),
        )
        return result
    except httpx.HTTPError as exc:
        result["errors"] = [f"HTTP error: {exc}"]
        return result
    except Exception as exc:  # noqa: BLE001 - report, don't crash
        result["errors"] = [f"{type(exc).__name__}: {exc}"]
        return result
    finally:
        if http_client is None:
            client.close()


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def _selected_inputs(input_ids: list[str] | None) -> set[str]:
    if input_ids is None:
        return set(ALL_INPUTS)
    requested: set[str] = set()
    unknown: list[str] = []
    for raw in input_ids:
        value = str(raw).strip()
        if not value:
            continue
        if value in INPUT_SOURCES:
            requested.add(value)
            continue
        # Accept a source id too, for convenience.
        matched = {
            input_id
            for input_id, source_ids in INPUT_SOURCES.items()
            if value in source_ids
        }
        if matched:
            requested.update(matched)
        else:
            unknown.append(value)
    if unknown:
        raise ValueError(
            "unknown fundamental input(s): "
            + ", ".join(sorted(unknown))
            + f"; choose from {', '.join(sorted(INPUT_SOURCES))}"
        )
    if not requested:
        raise ValueError(
            "--input was empty; omit it to refresh every downloadable input"
        )
    return requested


def refresh_macro(
    *,
    manifest_path: str | Path | None = None,
    manifest: dict[str, Any] | None = None,
    macro_dir: str | Path,
    http_client: httpx.Client | None = None,
    input_ids: list[str] | None = None,
    lock_timeout_seconds: float = 30.0,
) -> RefreshResult:
    """Refresh the downloadable macro sources, optionally filtered by input.

    A cross-process lock makes a manual click and the scheduled refresh
    mutually exclusive.  If the lock is busy the result is a non-fatal
    ``SKIPPED`` entry rather than two writers racing on the same files.
    """
    generated_at = utc_now()
    if manifest is None:
        if manifest_path is None:
            raise ValueError("manifest_path or manifest is required")
        manifest = load_manifest(manifest_path)
    sources = {
        str(source.get("id")): source
        for source in manifest.get("sources", [])
        if isinstance(source, dict)
    }
    root = Path(macro_dir)
    selected = _selected_inputs(input_ids)
    results: list[dict[str, Any]] = []
    ok = True

    try:
        with refresh_lock(root, timeout_seconds=lock_timeout_seconds):
            # FRED latest-revision files (always downloaded for selected inputs).
            for series_id, source_id in FRED_SERIES.items():
                input_id = {
                    "DFII10": "real_yield_10y",
                    "DTWEXBGS": "broad_usd",
                    "T10YIE": "breakeven_10y",
                }[series_id]
                if input_id not in selected:
                    continue
                source = sources.get(source_id)
                url = source.get("url") if source else None
                if not source or not url:
                    results.append(
                        _result(
                            source_id=source_id,
                            input_id=input_id,
                            series_id=series_id,
                            path=root / f"{series_id}.csv",
                            errors=[f"source {source_id} missing or has no URL in manifest"],
                        )
                    )
                    ok = False
                    continue
                series_result = refresh_series(
                    series_id=series_id,
                    url=str(url),
                    macro_dir=root,
                    min_rows=_min_rows(source) or 1,
                    http_client=http_client,
                    source_id=source_id,
                    input_id=input_id,
                )
                if series_result["status"] != "OK":
                    ok = False
                results.append(series_result)

            # ALFRED vintage files: refresh only files that already exist
            # locally so a refresh never silently changes the data basis.
            for series_id, (source_id, filename) in ALFRED_SERIES.items():
                input_id = {
                    "DFII10": "real_yield_10y",
                    "DTWEXBGS": "broad_usd",
                    "T10YIE": "breakeven_10y",
                }[series_id]
                if input_id not in selected:
                    continue
                dest = root / filename
                if not dest.exists():
                    results.append(
                        _result(
                            source_id=source_id,
                            input_id=input_id,
                            series_id=f"ALFRED_{series_id}",
                            path=dest,
                            status="SKIPPED",
                            errors=["no local ALFRED vintage file; leaving basis unchanged"],
                        )
                    )
                    continue
                source = sources.get(source_id)
                url = source.get("url") if source else None
                if not source or not url:
                    results.append(
                        _result(
                            source_id=source_id,
                            input_id=input_id,
                            series_id=f"ALFRED_{series_id}",
                            path=dest,
                            errors=[f"source {source_id} missing or has no URL in manifest"],
                        )
                    )
                    ok = False
                    continue
                series_result = refresh_series(
                    series_id=series_id,
                    url=str(url),
                    macro_dir=root,
                    min_rows=_min_rows(source) or 1,
                    http_client=http_client,
                    filename=filename,
                    series_label=f"ALFRED_{series_id}",
                    source_id=source_id,
                    input_id=input_id,
                )
                if series_result["status"] != "OK":
                    ok = False
                results.append(series_result)

            if "real_yield_10y" in selected:
                source = sources.get("treasury_real_yield")
                if source:
                    series_result = refresh_plain_csv(
                        source=source,
                        macro_dir=root,
                        filename="TREASURY_REAL_YIELD.csv",
                        series_id="DFII10",
                        input_id="real_yield_10y",
                        parser=load_treasury_real_yield_csv,
                        http_client=http_client,
                    )
                    if series_result["status"] != "OK":
                        ok = False
                    results.append(series_result)
                else:
                    results.append(
                        _result(
                            source_id="treasury_real_yield",
                            input_id="real_yield_10y",
                            series_id="DFII10",
                            path=root / "TREASURY_REAL_YIELD.csv",
                            errors=["source treasury_real_yield missing from manifest"],
                        )
                    )
                    ok = False

            if "gold_etf_flows" in selected:
                source = sources.get("spdr_gld_archive")
                if source:
                    series_result = refresh_gld_xlsx(
                        source=source,
                        macro_dir=root,
                        http_client=http_client,
                    )
                    if series_result["status"] != "OK":
                        ok = False
                    results.append(series_result)
                else:
                    results.append(
                        _result(
                            source_id="spdr_gld_archive",
                            input_id="gold_etf_flows",
                            series_id="GLD_TONNES",
                            path=root / "GLD.xlsx",
                            errors=["source spdr_gld_archive missing from manifest"],
                        )
                    )
                    ok = False

            if "cot_managed_money" in selected:
                source = sources.get("cftc_cot")
                if source:
                    series_result = refresh_cot_zip(
                        source=source,
                        macro_dir=root,
                        http_client=http_client,
                    )
                    if series_result["status"] != "OK":
                        ok = False
                    results.append(series_result)
                else:
                    results.append(
                        _result(
                            source_id="cftc_cot",
                            input_id="cot_managed_money",
                            series_id="COT_GOLD_NET",
                            path=root / "COT.zip",
                            errors=["source cftc_cot missing from manifest"],
                        )
                    )
                    ok = False

            if input_ids is None:
                source = sources.get("cboe_gvz")
                if source:
                    series_result = refresh_plain_csv(
                        source=source,
                        macro_dir=root,
                        filename="GVZ.csv",
                        series_id="GVZ_CLOSE",
                        input_id=None,
                        parser=load_gvz_csv,
                        http_client=http_client,
                    )
                    if series_result["status"] != "OK":
                        ok = False
                    results.append(series_result)
                else:
                    results.append(
                        _result(
                            source_id="cboe_gvz",
                            input_id=None,
                            series_id="GVZ_CLOSE",
                            path=root / "GVZ.csv",
                            errors=["source cboe_gvz missing from manifest"],
                        )
                    )
                    ok = False
    except RefreshLockError as exc:
        return RefreshResult(
            generated_at_utc=generated_at,
            macro_dir=str(root),
            series=[
                {
                    "source_id": "refresh_lock",
                    "input_id": None,
                    "series_id": "refresh_lock",
                    "status": "SKIPPED",
                    "errors": [str(exc)],
                }
            ],
            ok=False,
            inputs=sorted(selected),
        )

    return RefreshResult(
        generated_at_utc=generated_at,
        macro_dir=str(root),
        series=results,
        ok=ok,
        inputs=sorted(selected),
    )


def stale_limits(manifest: dict[str, Any]) -> dict[str, int]:
    fundamental = manifest.get("strategy", {}).get("fundamental", {}) if isinstance(manifest, dict) else {}
    raw = fundamental.get("stale_after_days") if isinstance(fundamental, dict) else None
    if not isinstance(raw, dict):
        return {}
    return {str(key): int(value) for key, value in raw.items()}


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------
REFRESH_SLOTS_UTC = (3, 15)


def next_refresh_time(
    now: datetime,
    slots: tuple[int, ...] = REFRESH_SLOTS_UTC,
) -> datetime:
    """Return the next UTC slot (03:00 / 15:00 by default)."""
    current = ensure_utc(now)
    ordered = tuple(sorted({int(hour) % 24 for hour in slots})) or REFRESH_SLOTS_UTC
    today = current.date()
    for hour in ordered:
        candidate = datetime.combine(today, dt_time(hour, 0), tzinfo=timezone.utc)
        if candidate > current:
            return candidate
    tomorrow = today + timedelta(days=1)
    return datetime.combine(tomorrow, dt_time(ordered[0], 0), tzinfo=timezone.utc)


class MacroRefreshScheduler:
    """Background refresh thread owned by the bot/data-ingestion side.

    It runs once at startup and then at 03:00 and 15:00 UTC.  Results are put
    on a queue; the agent loop drains them and writes ledger evidence from its
    own thread (SQLite connections are not shared across threads).
    """

    def __init__(
        self,
        *,
        manifest: dict[str, Any],
        macro_dir: str | Path,
        slots: tuple[int, ...] = REFRESH_SLOTS_UTC,
        refresh_func: Callable[..., RefreshResult] | None = None,
    ) -> None:
        self.manifest = manifest
        self.macro_dir = Path(macro_dir)
        self.slots = slots
        self._refresh_func = refresh_func or refresh_macro
        self._results: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run_forever,
            name="goldbot-macro-refresh",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)
        self._thread = None

    def drain_results(self) -> list[dict[str, Any]]:
        drained: list[dict[str, Any]] = []
        while True:
            try:
                drained.append(self._results.get_nowait())
            except queue.Empty:
                break
        return drained

    def run_once(self) -> dict[str, Any]:
        """Run one refresh now (also used by tests)."""
        try:
            result = self._refresh_func(
                manifest=self.manifest,
                macro_dir=self.macro_dir,
                lock_timeout_seconds=5.0,
            )
            payload = result.to_dict()
        except Exception as exc:  # noqa: BLE001 - scheduler must never kill the bot
            payload = {
                "mode": "refresh_macro",
                "generated_at_utc": utc_now().isoformat(),
                "macro_dir": str(self.macro_dir),
                "series": [],
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        self._results.put(payload)
        return payload

    def _run_forever(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            wake_at = next_refresh_time(utc_now(), self.slots)
            wait = max(0.0, (wake_at - utc_now()).total_seconds())
            if self._stop.wait(wait):
                break
