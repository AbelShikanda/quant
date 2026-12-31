from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, timedelta, timezone

import pytest
from openpyxl import Workbook

from goldbot.contracts import MacroObservation
from goldbot.data import PointInTimeStore, load_fred_csv, load_macro_directory
from goldbot.fundamental import FundamentalEngine
from goldbot.freshness import clear_cache, freshness_report, report_from_store
from goldbot.live_dashboard import _build_notifications, _refresh_macro_command
from goldbot.refresh import (
    RefreshLockError,
    _selected_inputs,
    next_refresh_time,
    refresh_cot_zip,
    refresh_gld_xlsx,
    refresh_lock,
    refresh_plain_csv,
)


class _FakeResponse:
    def __init__(self, *, content: bytes = b"", text: str | None = None, status_code: int = 200):
        self.content = content
        self.text = text if text is not None else content.decode("utf-8", errors="replace")
        self.status_code = status_code


class _FakeClient:
    def __init__(self, response: _FakeResponse):
        self.response = response
        self.urls: list[str] = []

    def get(self, url, **kwargs):  # noqa: ANN001 - test double
        self.urls.append(url)
        return self.response


def _gld_workbook_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "US GLD Historical Archive"
    sheet.append(["Date", "Closing Price", "Total Ounces of Gold in the Trust", "Tonnes of Gold"])
    sheet.append([datetime(2026, 12, 1), 250.0, 27_000_000, 850.0])
    sheet.append([datetime(2026, 12, 2), 251.0, 27_100_000, 851.0])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def _cot_zip_bytes(rows: list[list[str]]) -> bytes:
    header = (
        "Market and Exchange Names,As of Date in Form YYYY-MM-DD,"
        "CFTC Contract Market Code,Noncommercial Positions-Long (All),"
        "Noncommercial Positions-Short (All)\n"
    )
    body = "".join(",".join(row) + "\n" for row in rows)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("annual.txt", header + body)
    return buffer.getvalue()


def _minimal_manifest() -> dict:
    return {
        "strategy": {
            "fundamental": {
                "stale_after_days": {"real_yield_10y": 5},
                "transforms": {
                    "real_yield_10y": {"kind": "change", "days": 5},
                },
                "min_observations": 2,
                "zscore_lookback_days": 30,
                "zscore_clip": 1.0,
            }
        },
        "fundamental_inputs": [
            {
                "id": "real_yield_10y",
                "name": "10-year real yield",
                "weight": 1.0,
                "series_id": "DFII10",
                "transform": "level_change_20d",
                "sign": "negative",
            }
        ],
    }


def _store_with_latest_knowledge(as_of: datetime, age_days: float) -> PointInTimeStore:
    store = PointInTimeStore()
    latest_knowledge = as_of - timedelta(days=age_days)
    start = latest_knowledge - timedelta(days=40)
    for index in range(41):
        knowledge = start + timedelta(days=index)
        store.add(
            MacroObservation(
                series_id="DFII10",
                knowledge_time_utc=knowledge,
                observation_date=(knowledge - timedelta(days=1)).date(),
                value=2.0 + index * 0.01,
                source_id="fred_dfii10",
            )
        )
    return store


def test_freshness_report_agrees_with_engine_at_the_boundary() -> None:
    manifest = _minimal_manifest()
    as_of = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)

    fresh_store = _store_with_latest_knowledge(as_of, age_days=5.0)
    fresh_report = report_from_store(manifest, fresh_store, as_of)
    fresh_view = FundamentalEngine(manifest).evaluate(fresh_store, as_of)
    assert fresh_report["ok"] is True
    assert fresh_view.is_valid is True
    assert fresh_report["series"][0]["status"] == "ok"

    stale_store = _store_with_latest_knowledge(as_of, age_days=5.0 + 1 / 86400)
    stale_report = report_from_store(manifest, stale_store, as_of)
    stale_view = FundamentalEngine(manifest).evaluate(stale_store, as_of)
    assert stale_report["ok"] is False
    assert stale_view.is_valid is False
    assert stale_report["stale_inputs"] == stale_view.stale_inputs
    assert stale_report["series"][0]["status"] == "stale"


def test_freshness_cache_re_evaluates_the_boundary_on_the_same_day(tmp_path) -> None:
    rows = ["observation_date,DFII10_20261201"]
    for day in range(1, 21):
        rows.append(f"2026-11-{day:02d},{2.0 + day * 0.01:.2f}")
    (tmp_path / "ALFRED_DFII10.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    manifest = _minimal_manifest()

    # Exactly at the 5-day limit: the engine's ``age > limit`` test says ok.
    at_limit = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
    fresh = freshness_report(manifest, tmp_path, as_of_utc=at_limit, use_cache=True)
    assert fresh["ok"] is True

    # One hour later on the same date: the cached store must not freeze the
    # earlier verdict.
    later = datetime(2026, 12, 6, 1, 0, tzinfo=timezone.utc)
    stale = freshness_report(manifest, tmp_path, as_of_utc=later, use_cache=True)
    assert stale["ok"] is False
    assert stale["series"][0]["status"] == "stale"
    clear_cache()


def test_alfred_suffix_is_the_knowledge_time_and_blocks_lookahead() -> None:
    observations = load_fred_csv(
        "observation_date,DTWEXBGS_20261204\n2026-11-20,121.5\n",
        series_id="DTWEXBGS",
        source_id="alfred_dtwexbgs",
    )
    assert observations[0].knowledge_time_utc == datetime(
        2026, 12, 4, tzinfo=timezone.utc
    )
    assert observations[0].vintage == "2026-12-04"
    store = PointInTimeStore(observations)
    assert store.latest("DTWEXBGS", datetime(2026, 12, 3, tzinfo=timezone.utc)) is None
    assert store.latest("DTWEXBGS", datetime(2026, 12, 4, tzinfo=timezone.utc)) is not None


def test_bare_alfred_snapshot_stamps_only_newest_fred_release(tmp_path) -> None:
    fred_rows = [
        "observation_date,DTWEXBGS",
        "2026-12-18,125.8799",
        "2026-12-21,125.6953",
        "2026-12-22,125.6654",
        "2026-12-23,125.7082",
        "2026-12-24,125.3748",
    ]
    snapshot_rows = [
        "observation_date,DTWEXBGS_20261228",
        "2026-12-18,125.8799",
        "2026-12-21,125.6953",
        "2026-12-22,125.6654",
        "2026-12-23,125.7082",
        "2026-12-24,125.3748",
    ]
    (tmp_path / "DTWEXBGS.csv").write_text("\n".join(fred_rows) + "\n", encoding="utf-8")
    (tmp_path / "ALFRED_DTWEXBGS.csv").write_text(
        "\n".join(snapshot_rows) + "\n", encoding="utf-8"
    )

    store = load_macro_directory(tmp_path)
    series = store.series("DTWEXBGS")
    assert len(series) == 5
    assert series[0].knowledge_time_utc == datetime(2026, 12, 19, tzinfo=timezone.utc)
    assert series[-2].knowledge_time_utc == datetime(2026, 12, 24, tzinfo=timezone.utc)
    latest = series[-1]
    assert latest.observation_date == date(2026, 12, 24)
    # The vintage date is date-only; hold knowledge until the next UTC midnight
    # so a same-day replay cannot see a value before its actual publication.
    assert latest.knowledge_time_utc == datetime(2026, 12, 29, tzinfo=timezone.utc)
    assert latest.vintage == "2026-12-28"
    before_release = store.latest(
        "DTWEXBGS", datetime(2026, 12, 28, 23, 0, tzinfo=timezone.utc)
    )
    assert before_release is not None
    assert before_release.observation_date == date(2026, 12, 23)
    after_release = store.latest(
        "DTWEXBGS", datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)
    )
    assert after_release is not None
    assert after_release.observation_date == date(2026, 12, 24)


def test_cot_precedence_uses_newest_then_longest_history(tmp_path) -> None:
    header = (
        "Market and Exchange Names,As of Date in Form YYYY-MM-DD,"
        "CFTC Contract Market Code,Noncommercial Positions-Long (All),"
        "Noncommercial Positions-Short (All)\n"
    )
    old_rows = "".join(
        f"GOLD - COMMODITY EXCHANGE INC.,2026-01-{day:02d},088691,200000,150000\n"
        for day in range(1, 11)
    )
    (tmp_path / "COT.csv").write_text(header + old_rows, encoding="utf-8")
    zip_rows = "".join(
        f"GOLD - COMMODITY EXCHANGE INC.,2026-02-{day:02d},088691,210000,150000\n"
        for day in range(1, 4)
    )
    with zipfile.ZipFile(tmp_path / "COT.zip", "w") as archive:
        archive.writestr("annual.txt", header + zip_rows)

    store = load_macro_directory(tmp_path)
    series = store.series("COT_GOLD_NET")
    # The ZIP is newer than the legacy CSV, so the CSV must not win by name.
    assert series[-1].observation_date == date(2026, 2, 3)
    assert len(series) == 3


def test_cot_precedence_tie_keeps_longer_history(tmp_path) -> None:
    header = (
        "Market and Exchange Names,As of Date in Form YYYY-MM-DD,"
        "CFTC Contract Market Code,Noncommercial Positions-Long (All),"
        "Noncommercial Positions-Short (All)\n"
    )
    old_rows = "".join(
        f"GOLD - COMMODITY EXCHANGE INC.,2026-01-{day:02d},088691,200000,150000\n"
        for day in range(1, 11)
    )
    (tmp_path / "COT.csv").write_text(header + old_rows, encoding="utf-8")
    zip_rows = "".join(
        f"GOLD - COMMODITY EXCHANGE INC.,2026-01-{day:02d},088691,210000,150000\n"
        for day in range(8, 11)
    )
    with zipfile.ZipFile(tmp_path / "COT.zip", "w") as archive:
        archive.writestr("annual.txt", header + zip_rows)

    series = load_macro_directory(tmp_path).series("COT_GOLD_NET")
    assert series[-1].observation_date == date(2026, 1, 10)
    # Same latest date: keep the 10-row CSV rather than the 3-row ZIP.
    assert len(series) == 10


def test_refresh_gld_adapter_writes_validated_xlsx(tmp_path) -> None:
    source = {
        "id": "spdr_gld_archive",
        "url": "https://example.invalid/gld.xlsx",
        "checks": [
            {
                "sheet_name": "US GLD Historical Archive",
                "required_columns": [
                    "Date",
                    "Closing Price",
                    "Total Ounces of Gold in the Trust",
                    "Tonnes of Gold",
                ],
                "min_rows": 2,
                "date_column": "Date",
                "date_formats": ["%d-%b-%Y"],
            }
        ],
    }
    client = _FakeClient(_FakeResponse(content=_gld_workbook_bytes()))
    result = refresh_gld_xlsx(source=source, macro_dir=tmp_path, http_client=client)
    assert result["status"] == "OK"
    assert result["latest_date"] == "2026-12-02"
    assert (tmp_path / "GLD.xlsx").exists()


def test_refresh_cot_adapter_writes_zip_and_merged_csv(tmp_path) -> None:
    header = (
        "Market and Exchange Names,As of Date in Form YYYY-MM-DD,"
        "CFTC Contract Market Code,Noncommercial Positions-Long (All),"
        "Noncommercial Positions-Short (All)\n"
    )
    (tmp_path / "COT.csv").write_text(
        header + "GOLD - COMMODITY EXCHANGE INC.,2026-01-06,088691,200000,150000\n",
        encoding="utf-8",
    )
    payload = _cot_zip_bytes(
        [
            [
                "GOLD - COMMODITY EXCHANGE INC.",
                "2026-11-17",
                "088691",
                "210000",
                "150000",
            ],
            [
                "GOLD - COMMODITY EXCHANGE INC.",
                "2026-11-24",
                "088691",
                "220000",
                "150000",
            ],
        ]
    )
    source = {
        "id": "cftc_cot",
        "url": "https://example.invalid/cot.zip",
        "checks": [
            {
                "required_entries": ["annual.txt"],
                "entry_csv": "annual.txt",
                "required_columns": [
                    "Market and Exchange Names",
                    "As of Date in Form YYYY-MM-DD",
                    "CFTC Contract Market Code",
                    "Noncommercial Positions-Long (All)",
                    "Noncommercial Positions-Short (All)",
                ],
                "min_rows": 1,
                "date_column": "As of Date in Form YYYY-MM-DD",
                "date_formats": ["%Y-%m-%d"],
                "filter_column": "CFTC Contract Market Code",
                "filter_value": "088691",
            }
        ],
    }
    result = refresh_cot_zip(
        source=source,
        macro_dir=tmp_path,
        http_client=_FakeClient(_FakeResponse(content=payload)),
    )
    assert result["status"] == "OK"
    assert result["latest_date"] == "2026-11-24"
    assert result["new_rows"] == 2
    assert result["rows"] == 3  # merged with the older official row
    assert (tmp_path / "COT.zip").exists()
    assert (tmp_path / "COT.csv").exists()
    csv_text = (tmp_path / "COT.csv").read_text(encoding="utf-8")
    assert "2026-01-06" in csv_text and "2026-11-24" in csv_text

    # The derived CSV is enough on its own; the ZIP is not required.
    (tmp_path / "COT.zip").unlink()
    store = load_macro_directory(tmp_path)
    assert len(store.series("COT_GOLD_NET")) == 3


def test_refresh_plain_csv_adapter(tmp_path) -> None:
    from goldbot.data import load_gvz_csv

    source = {
        "id": "cboe_gvz",
        "url": "https://example.invalid/gvz.csv",
        "checks": [
            {
                "required_columns": ["DATE", "GVZ"],
                "min_rows": 2,
                "date_column": "DATE",
                "date_formats": ["%m/%d/%Y"],
            }
        ],
    }
    text = "DATE,OPEN,HIGH,LOW,CLOSE,GVZ\n12/01/2026,20,21,19,20.5,20.5\n12/02/2026,21,22,20,21.5,21.5\n"
    result = refresh_plain_csv(
        source=source,
        macro_dir=tmp_path,
        filename="GVZ.csv",
        series_id="GVZ_CLOSE",
        input_id=None,
        parser=load_gvz_csv,
        http_client=_FakeClient(_FakeResponse(text=text)),
    )
    assert result["status"] == "OK"
    assert result["latest_date"] == "2026-12-02"
    assert (tmp_path / "GVZ.csv").exists()


def test_refresh_lock_is_cross_process_exclusive(tmp_path) -> None:
    with refresh_lock(tmp_path, timeout_seconds=0):
        with pytest.raises(RefreshLockError):
            with refresh_lock(tmp_path, timeout_seconds=0):
                pass


def test_scheduler_slots_are_03_and_15_utc() -> None:
    early = datetime(2026, 12, 4, 2, 0, tzinfo=timezone.utc)
    assert next_refresh_time(early) == datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)
    mid = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
    assert next_refresh_time(mid) == datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    late = datetime(2026, 12, 4, 16, 0, tzinfo=timezone.utc)
    assert next_refresh_time(late) == datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc)


def test_selected_inputs_accepts_ids_and_source_ids_but_rejects_typos() -> None:
    assert _selected_inputs(None) == {
        "real_yield_10y",
        "broad_usd",
        "gold_etf_flows",
        "cot_managed_money",
        "breakeven_10y",
    }
    assert _selected_inputs(["gold_etf_flows"]) == {"gold_etf_flows"}
    assert _selected_inputs(["spdr_gld_archive"]) == {"gold_etf_flows"}
    with pytest.raises(ValueError, match="unknown fundamental input"):
        _selected_inputs(["gold_etf_flow"])
    with pytest.raises(ValueError, match="empty"):
        _selected_inputs(["  "])


def test_dashboard_refresh_command_carries_the_input_id() -> None:
    command = _refresh_macro_command(input_id="gold_etf_flows")
    assert command[-2:] == ["--input", "gold_etf_flows"]
    assert "--input" not in _refresh_macro_command()


def test_notifications_are_per_input_and_manual_paths_are_exact(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr("goldbot.live_dashboard.ROOT", tmp_path)
    state = {
        "proofs": {
            "macro": {
                "ok": False,
                "series": [
                    {
                        "input_id": "gold_etf_flows",
                        "label": "Gold ETF holdings and flows",
                        "series_id": "GLD_TONNES",
                        "weight": 0.15,
                        "blocking": True,
                        "status": "stale",
                        "age_days": 6.0,
                        "limit_days": 5,
                        "observation_date": "2026-11-20",
                        "knowledge_time_utc": "2026-11-21T00:00:00+00:00",
                        "paths": ["data/raw/macro/GLD.xlsx"],
                        "path": "data/raw/macro/GLD.xlsx",
                        "source_url": "https://example.invalid/gld",
                    },
                    {
                        "input_id": "breakeven_10y",
                        "label": "10-year breakeven inflation",
                        "series_id": "T10YIE",
                        "weight": 0.0,
                        "blocking": False,
                        "status": "ok",
                    },
                    {
                        "input_id": "central_bank_gold",
                        "label": "Central-bank gold holdings",
                        "series_id": "WGC_CB_TONNES",
                        "weight": 0.0,
                        "manual": True,
                        "status": "stale",
                    },
                ],
            },
            "wgc": {
                "completed": False,
                "status": "review",
                "file_name": "world_official_gold_holdings.xlsx",
                "review_file": "review.xlsx",
                "detail": "does not tally",
            },
            "kill_switch_drill": None,
            "reconnect_drill": None,
        }
    }
    notifications = _build_notifications(state)
    by_id = {item["id"]: item for item in notifications}
    assert "macro_data" not in by_id
    assert by_id["fundamental:gold_etf_flows"]["action"] == "refresh"
    assert by_id["fundamental:gold_etf_flows"]["input_id"] == "gold_etf_flows"
    assert "GLD.xlsx" in by_id["fundamental:gold_etf_flows"]["note"]
    assert "fundamental:breakeven_10y" not in by_id
    assert "fundamental:central_bank_gold" not in by_id
    wgc = by_id["wgc_central_bank_manual"]
    assert "world_official_gold_holdings.xlsx" in wgc["note"]
    assert wgc["link"]
    assert wgc["completed"] is False
    assert "human.signoff" in by_id
    assert "m1.signoff.json" in by_id["human.signoff"]["note"]
