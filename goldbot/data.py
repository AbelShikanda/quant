"""Minimal end-to-end data pipeline for the M2 strategy core.

This module provides:

* an immutable-ish OHLCV series with an as-of window,
* a point-in-time macro store (in-memory and SQLite),
* a DuckDB OHLCV store,
* an MT5 puller that does not depend on any chart being open,
* deterministic synthetic feeds for tests and demos,
* small CSV/XLSX loaders for the free-source files used in v1.

The M2 goal is a correct interface and a runnable path, not a full production
ingester.  Every loader records a knowledge time; no loader silently fills a
missing macro print.
"""

from __future__ import annotations

import csv
import io
import json
import math
import sqlite3
import zipfile
from collections import defaultdict
from dataclasses import replace
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from .contracts import Bar, MacroObservation, ensure_utc


class DataError(RuntimeError):
    """Raised when a data source cannot be read."""


def _mt5_to_plain(value: Any) -> Any:
    """Convert MT5 named tuples (and nested containers) to plain Python values."""
    if value is None:
        return None
    if hasattr(value, "_asdict"):
        return {
            key: _mt5_to_plain(item)
            for key, item in value._asdict().items()
        }
    if isinstance(value, dict):
        return {key: _mt5_to_plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mt5_to_plain(item) for item in value]
    return value


def _mt5_record_to_dict(value: Any) -> dict[str, Any]:
    converted = _mt5_to_plain(value)
    return converted if isinstance(converted, dict) else {}


class BarSeries:
    """A sorted OHLCV series with point-in-time windows."""

    def __init__(self, bars: Iterable[Bar], timeframe: str = "M15") -> None:
        self.timeframe = timeframe
        self.bars = sorted(bars, key=lambda item: item.time_utc)

    def __len__(self) -> int:
        return len(self.bars)

    def window(self, end_time_utc: datetime, count: int | None = None) -> list[Bar]:
        end = ensure_utc(end_time_utc)
        eligible = [bar for bar in self.bars if bar.time_utc <= end]
        if count is not None:
            eligible = eligible[-count:]
        return eligible

    def latest(self, end_time_utc: datetime) -> Bar | None:
        window = self.window(end_time_utc, 1)
        return window[-1] if window else None

    def closed_window(
        self,
        decision_time_utc: datetime,
        bar_minutes: int,
        count: int | None = None,
    ) -> list[Bar]:
        """Bars fully closed at or before ``decision_time_utc``.

        A bar's ``time_utc`` is its open time.  Using only bars whose close is
        at or before the decision time prevents a forming higher-timeframe bar
        from leaking its eventual close into the decision.
        """
        decision = ensure_utc(decision_time_utc)
        duration = timedelta(minutes=bar_minutes)
        eligible = [bar for bar in self.bars if bar.time_utc + duration <= decision]
        if count is not None:
            eligible = eligible[-count:]
        return eligible

    def closes(self, end_time_utc: datetime, count: int | None = None) -> list[float]:
        return [bar.close for bar in self.window(end_time_utc, count)]


class PointInTimeStore:
    """In-memory macro observations keyed by knowledge time.

    ``series`` and ``latest`` only expose observations whose knowledge time is
    at or before the requested as-of timestamp.  This is the guard against
    using a future revision in a backtest.
    """

    def __init__(self, observations: Iterable[MacroObservation] | None = None) -> None:
        self._observations: dict[str, list[MacroObservation]] = defaultdict(list)
        if observations:
            self.add_many(observations)

    def add(self, observation: MacroObservation) -> None:
        self._observations[observation.series_id].append(observation)

    def add_many(self, observations: Iterable[MacroObservation]) -> None:
        for observation in observations:
            self.add(observation)

    def series(self, series_id: str, as_of_utc: datetime | None = None) -> list[MacroObservation]:
        items = list(self._observations.get(series_id, []))
        if as_of_utc is not None:
            cutoff = ensure_utc(as_of_utc)
            items = [item for item in items if item.knowledge_time_utc <= cutoff]
        # Stable sort preserves insertion order for duplicate knowledge times.
        return sorted(items, key=lambda item: item.knowledge_time_utc)

    def latest(self, series_id: str, as_of_utc: datetime) -> MacroObservation | None:
        items = self.series(series_id, as_of_utc)
        return items[-1] if items else None

    def snapshot(self, as_of_utc: datetime) -> dict[str, MacroObservation]:
        result: dict[str, MacroObservation] = {}
        for series_id in self._observations:
            latest = self.latest(series_id, as_of_utc)
            if latest is not None:
                result[series_id] = latest
        return result

    def series_ids(self) -> list[str]:
        return sorted(self._observations)


class SQLiteStore:
    """Single-writer SQLite store for macro observations and decisions.

    The connection is opened in WAL mode.  The process that constructs this
    object owns the write connection; no other component should write to the
    same database file.
    """

    def __init__(self, path: str | Path, schema_path: str | Path | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = NORMAL")
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA busy_timeout = 5000")
        if schema_path is not None and Path(schema_path).exists():
            self.connection.executescript(Path(schema_path).read_text(encoding="utf-8"))
        self._create_strategy_tables()

    def _create_strategy_tables(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS macro_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                series_id TEXT NOT NULL,
                knowledge_time_utc TEXT NOT NULL,
                observation_date TEXT,
                value REAL NOT NULL,
                source_id TEXT NOT NULL,
                vintage TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_macro_series_time
                ON macro_observations(series_id, knowledge_time_utc);
            CREATE TABLE IF NOT EXISTS strategy_runs (
                run_id TEXT PRIMARY KEY,
                scope_id TEXT NOT NULL,
                manifest_hash TEXT NOT NULL,
                started_at_utc TEXT NOT NULL,
                finished_at_utc TEXT,
                summary_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS strategy_decisions (
                decision_id TEXT PRIMARY KEY,
                as_of_utc TEXT NOT NULL,
                decision_type TEXT NOT NULL,
                side TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    def write_macro(self, observation: MacroObservation) -> None:
        self.connection.execute(
            """
            INSERT INTO macro_observations
                (series_id, knowledge_time_utc, observation_date, value, source_id, vintage)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                observation.series_id,
                observation.knowledge_time_utc.isoformat(),
                observation.observation_date.isoformat() if observation.observation_date else None,
                observation.value,
                observation.source_id,
                observation.vintage,
            ),
        )

    def write_macro_many(self, observations: Iterable[MacroObservation]) -> None:
        for observation in observations:
            self.write_macro(observation)
        self.connection.commit()

    def read_macro_series(
        self, series_id: str, as_of_utc: datetime | None = None
    ) -> list[MacroObservation]:
        if as_of_utc is None:
            rows = self.connection.execute(
                """
                SELECT series_id, knowledge_time_utc, observation_date, value, source_id, vintage
                FROM macro_observations
                WHERE series_id = ?
                ORDER BY knowledge_time_utc ASC, id ASC
                """,
                (series_id,),
            ).fetchall()
        else:
            rows = self.connection.execute(
                """
                SELECT series_id, knowledge_time_utc, observation_date, value, source_id, vintage
                FROM macro_observations
                WHERE series_id = ? AND knowledge_time_utc <= ?
                ORDER BY knowledge_time_utc ASC, id ASC
                """,
                (series_id, ensure_utc(as_of_utc).isoformat()),
            ).fetchall()
        return [self._row_to_observation(row) for row in rows]

    def latest_macro(self, series_id: str, as_of_utc: datetime) -> MacroObservation | None:
        row = self.connection.execute(
            """
            SELECT series_id, knowledge_time_utc, observation_date, value, source_id, vintage
            FROM macro_observations
            WHERE series_id = ? AND knowledge_time_utc <= ?
            ORDER BY knowledge_time_utc DESC, id DESC
            LIMIT 1
            """,
            (series_id, ensure_utc(as_of_utc).isoformat()),
        ).fetchone()
        return self._row_to_observation(row) if row else None

    def as_point_in_time_store(self, as_of_utc: datetime | None = None) -> PointInTimeStore:
        store = PointInTimeStore()
        for series_id in self.series_ids():
            store.add_many(self.read_macro_series(series_id, as_of_utc))
        return store

    def series_ids(self) -> list[str]:
        rows = self.connection.execute(
            "SELECT DISTINCT series_id FROM macro_observations ORDER BY series_id"
        ).fetchall()
        return [str(row["series_id"]) for row in rows]

    def write_run(
        self,
        *,
        run_id: str,
        scope_id: str,
        manifest_hash: str,
        started_at_utc: datetime,
        finished_at_utc: datetime | None,
        summary: dict[str, Any],
    ) -> None:
        self.connection.execute(
            """
            INSERT OR REPLACE INTO strategy_runs
                (run_id, scope_id, manifest_hash, started_at_utc, finished_at_utc, summary_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                scope_id,
                manifest_hash,
                ensure_utc(started_at_utc).isoformat(),
                ensure_utc(finished_at_utc).isoformat() if finished_at_utc else None,
                json.dumps(summary, ensure_ascii=False, default=str),
            ),
        )
        self.connection.commit()

    def write_decision(self, decision: Any) -> None:
        payload = decision.to_dict() if hasattr(decision, "to_dict") else decision
        self.connection.execute(
            """
            INSERT OR REPLACE INTO strategy_decisions
                (decision_id, as_of_utc, decision_type, side, payload_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload["decision_id"],
                payload["as_of_utc"],
                payload["decision_type"],
                payload["side"],
                json.dumps(payload, ensure_ascii=False, default=str),
            ),
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    @staticmethod
    def _row_to_observation(row: sqlite3.Row) -> MacroObservation:
        observation_date = row["observation_date"]
        return MacroObservation(
            series_id=str(row["series_id"]),
            knowledge_time_utc=datetime.fromisoformat(str(row["knowledge_time_utc"])),
            observation_date=date.fromisoformat(observation_date) if observation_date else None,
            value=float(row["value"]),
            source_id=str(row["source_id"]),
            vintage=row["vintage"],
        )


class DuckDBBarStore:
    """DuckDB analytical store for OHLCV bars.  Single writer."""

    def __init__(self, path: str | Path) -> None:
        import duckdb

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = duckdb.connect(str(self.path))
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS bars (
                symbol VARCHAR NOT NULL,
                timeframe VARCHAR NOT NULL,
                time_utc TIMESTAMP NOT NULL,
                open DOUBLE NOT NULL,
                high DOUBLE NOT NULL,
                low DOUBLE NOT NULL,
                close DOUBLE NOT NULL,
                tick_volume BIGINT,
                spread_points DOUBLE
            )
            """
        )
        self.connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_bars_unique ON bars(symbol, timeframe, time_utc)"
        )

    def write_bars(self, symbol: str, timeframe: str, bars: Sequence[Bar]) -> None:
        if not bars:
            return
        rows = [
            (
                symbol,
                timeframe,
                ensure_utc(bar.time_utc).replace(tzinfo=None),
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                int(bar.tick_volume),
                float(bar.spread_points),
            )
            for bar in bars
        ]
        self.connection.executemany(
            """
            INSERT OR REPLACE INTO bars
                (symbol, timeframe, time_utc, open, high, low, close, tick_volume, spread_points)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    def read_bars(
        self,
        symbol: str,
        timeframe: str,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
    ) -> list[Bar]:
        clauses = ["symbol = ?", "timeframe = ?"]
        params: list[Any] = [symbol, timeframe]
        if start_utc is not None:
            clauses.append("time_utc >= ?")
            params.append(ensure_utc(start_utc).replace(tzinfo=None))
        if end_utc is not None:
            clauses.append("time_utc <= ?")
            params.append(ensure_utc(end_utc).replace(tzinfo=None))
        query = (
            "SELECT time_utc, open, high, low, close, tick_volume, spread_points "
            "FROM bars WHERE " + " AND ".join(clauses) + " ORDER BY time_utc"
        )
        rows = self.connection.execute(query, params).fetchall()
        return [
            Bar(
                time_utc=row[0].replace(tzinfo=timezone.utc),
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                tick_volume=int(row[5] or 0),
                spread_points=float(row[6] or 0.0),
                timeframe=timeframe,
            )
            for row in rows
        ]

    def export_parquet(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        escaped = str(target).replace("'", "''")
        self.connection.execute(f"COPY bars TO '{escaped}' (FORMAT PARQUET)")

    def close(self) -> None:
        self.connection.close()


def detect_broker_utc_offset_minutes(
    *,
    server_now_utc: datetime,
    true_now_utc: datetime,
    round_minutes: int = 15,
    max_abs_minutes: int = 14 * 60,
) -> int | None:
    """Infer the broker's UTC offset from its own clock versus true UTC.

    MT5 reports bar/tick times as *broker wall time* expressed as an epoch.
    Comparing a fresh broker timestamp with true UTC yields the offset.  Because
    the server clock itself shifts at DST transitions, this follows the broker's
    DST rules automatically instead of a hand-encoded value that drifts by an
    hour twice a year.

    Returns ``None`` when the implied offset is implausible (a stale tick from a
    closed market, a clock error), so a caller keeps its last known offset
    rather than snapping to a bogus one.
    """
    delta_minutes = (
        ensure_utc(server_now_utc) - ensure_utc(true_now_utc)
    ).total_seconds() / 60.0
    if delta_minutes < -13 * 60 or delta_minutes > 14 * 60:
        return None
    step = max(1, int(round_minutes))
    rounded = int(round(delta_minutes / step)) * step
    return max(-max_abs_minutes, min(max_abs_minutes, rounded))


class MT5DataFeed:
    """Headless MT5 OHLCV puller.

    ``broker_utc_offset_minutes`` is the broker's offset from UTC.  For example,
    a server on UTC+2 uses ``120``; the raw MT5 timestamp is treated as server
    wall time and the offset is subtracted to get UTC.  Pass an explicit int to
    pin the offset, or ``None`` to auto-detect it from the live server clock
    (recommended: it tracks DST without manual edits).  Auto mode re-checks at
    connect and periodically while fetching, so a long-running agent stays
    aligned across a DST change.
    """

    _TIMEFRAMES = {"M15": "TIMEFRAME_M15", "H4": "TIMEFRAME_H4"}
    _AUTO_RECHECK = timedelta(minutes=30)

    def __init__(
        self,
        symbol: str = "XAUUSD",
        broker_utc_offset_minutes: int | None = None,
    ) -> None:
        self.symbol = symbol
        self.broker_offset_auto = broker_utc_offset_minutes is None
        self.broker_utc_offset_minutes = (
            0 if broker_utc_offset_minutes is None else int(broker_utc_offset_minutes)
        )
        self.broker_offset_source = "auto" if self.broker_offset_auto else "manual"
        self._last_offset_check_utc: datetime | None = None
        self._mt5: Any = None

    def connect(self) -> dict[str, Any]:
        import MetaTrader5 as mt5

        self._mt5 = mt5
        if not mt5.initialize():
            code, message = mt5.last_error()
            raise DataError(f"MT5 initialize failed: ({code}, {message!r})")
        if not mt5.symbol_select(self.symbol, True):
            raise DataError(f"MT5 symbol_select failed for {self.symbol}")
        self._refresh_auto_offset(force=True)
        account = mt5.account_info()
        return account._asdict() if account else {}

    def _refresh_auto_offset(self, *, force: bool = False) -> None:
        """Re-detect the broker offset from the live server clock (auto mode).

        Detection is skipped for manually pinned offsets, throttled to once per
        ``_AUTO_RECHECK``, and ignored when the implied offset is implausible
        (e.g. a stale weekend tick), so a bad sample never corrupts the mapping.
        """
        if not self.broker_offset_auto or self._mt5 is None:
            return
        now = datetime.now(timezone.utc)
        if (
            not force
            and self._last_offset_check_utc is not None
            and (now - self._last_offset_check_utc) < self._AUTO_RECHECK
        ):
            return
        try:
            tick = self._mt5.symbol_info_tick(self.symbol)
            server_epoch = int(getattr(tick, "time", 0) or 0)
        except Exception:  # noqa: BLE001 - detection must never stop a fetch
            return
        if server_epoch <= 0:
            return
        server_now = datetime.fromtimestamp(server_epoch, tz=timezone.utc)
        detected = detect_broker_utc_offset_minutes(
            server_now_utc=server_now, true_now_utc=now
        )
        self._last_offset_check_utc = now
        if detected is not None:
            self.broker_utc_offset_minutes = detected

    def fetch_bars(self, timeframe: str, count: int = 500) -> list[Bar]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        self._refresh_auto_offset()
        key = self._TIMEFRAMES.get(timeframe.upper())
        if key is None:
            raise DataError(f"unsupported MT5 timeframe: {timeframe}")
        raw = self._mt5.copy_rates_from_pos(self.symbol, getattr(self._mt5, key), 0, count)
        if raw is None or len(raw) == 0:
            code, message = self._mt5.last_error()
            raise DataError(f"MT5 copy_rates_from_pos failed: ({code}, {message!r})")
        bars: list[Bar] = []
        offset = timedelta(minutes=self.broker_utc_offset_minutes)
        for item in raw:
            raw_time = datetime.fromtimestamp(int(item["time"]), tz=timezone.utc)
            bars.append(
                Bar(
                    time_utc=raw_time - offset,
                    open=float(item["open"]),
                    high=float(item["high"]),
                    low=float(item["low"]),
                    close=float(item["close"]),
                    tick_volume=int(item["tick_volume"]),
                    spread_points=float(item["spread"]),
                    timeframe=timeframe.upper(),
                )
            )
        return bars

    def fetch_both(self, execution_count: int = 500, context_count: int = 500) -> tuple[list[Bar], list[Bar]]:
        return (
            self.fetch_bars("M15", execution_count),
            self.fetch_bars("H4", context_count),
        )

    def account_info(self) -> dict[str, Any]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        return _mt5_record_to_dict(self._mt5.account_info())

    def terminal_info(self) -> dict[str, Any]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        return _mt5_record_to_dict(self._mt5.terminal_info())

    def symbol_info(self) -> dict[str, Any]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        return _mt5_record_to_dict(self._mt5.symbol_info(self.symbol))

    def symbol_tick(self) -> dict[str, Any]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        return _mt5_record_to_dict(self._mt5.symbol_info_tick(self.symbol))

    def positions(self) -> list[dict[str, Any]]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        raw = self._mt5.positions_get(symbol=self.symbol)
        return [_mt5_record_to_dict(item) for item in (raw or [])]

    def orders(self) -> list[dict[str, Any]]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        raw = self._mt5.orders_get(symbol=self.symbol)
        return [_mt5_record_to_dict(item) for item in (raw or [])]

    def check_order(self, request: dict[str, Any]) -> dict[str, Any]:
        """Run MT5's order check without submitting anything.

        When the terminal returns no result (a connection/rollover hiccup, not a
        structured rejection) ``last_error()`` is captured and surfaced instead
        of a bare ``retcode=None`` so a failure can be diagnosed rather than
        guessed at.
        """
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        raw = self._mt5.order_check(request)
        if raw is None:
            code, message = self._mt5.last_error()
            return {
                "retcode": None,
                "comment": None,
                "no_result": True,
                "last_error_code": code,
                "last_error_message": message,
            }
        return _mt5_record_to_dict(raw)

    def history_deals_get(self, since: int, until: float) -> list[dict[str, Any]]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        raw = self._mt5.history_deals_get(int(since), int(until))
        return [_mt5_record_to_dict(item) for item in (raw or [])]

    def open_positions(self, symbol: str | None = None) -> list[dict[str, Any]]:
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        raw = self._mt5.positions_get(symbol=symbol) if symbol else self._mt5.positions_get()
        return [_mt5_record_to_dict(item) for item in (raw or [])]

    def close_position(
        self,
        *,
        ticket: int,
        symbol: str = "XAUUSD",
        comment: str = "goldbot user close",
    ) -> dict[str, Any]:
        """Close one open position by MT5 ticket with a market order."""
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        mt5 = self._mt5
        raw_positions = mt5.positions_get(ticket=int(ticket))
        if not raw_positions:
            raise DataError(f"no open position with ticket {ticket}")
        pos = raw_positions[0]
        position_type = int(getattr(pos, "type", 0)) # 0=BUY, 1=SELL
        volume = float(pos.volume)
        price_type = mt5.ORDER_TYPE_SELL if position_type == 0 else mt5.ORDER_TYPE_BUY
        tick = mt5.symbol_info_tick(symbol)
        price = float(tick.bid) if position_type == 0 else float(tick.ask)
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": volume,
            "type": price_type,
            "position": int(ticket),
            "price": price,
            "deviation": 20,
            "magic": int(getattr(pos, "magic", 0) or 0),
            "comment": comment,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        return _mt5_record_to_dict(mt5.order_send(request))

    def send_order(self, request: dict[str, Any]) -> dict[str, Any]:
        """Submit an order. Only the guarded demo-order path may call this."""
        if self._mt5 is None:
            raise DataError("MT5DataFeed.connect() must be called first")
        return _mt5_record_to_dict(self._mt5.order_send(request))

    def close(self) -> None:
        if self._mt5 is not None:
            self._mt5.shutdown()
            self._mt5 = None


def aggregate_bars(bars: Sequence[Bar], timeframe: str, hours: int) -> list[Bar]:
    """Aggregate lower-timeframe bars into fixed UTC clock buckets."""
    if hours <= 0:
        raise ValueError("hours must be positive")
    buckets: dict[datetime, list[Bar]] = defaultdict(list)
    for bar in bars:
        bucket = bar.time_utc.replace(
            hour=(bar.time_utc.hour // hours) * hours,
            minute=0,
            second=0,
            microsecond=0,
        )
        buckets[bucket].append(bar)
    result: list[Bar] = []
    for bucket in sorted(buckets):
        group = sorted(buckets[bucket], key=lambda item: item.time_utc)
        result.append(
            Bar(
                time_utc=bucket,
                open=group[0].open,
                high=max(item.high for item in group),
                low=min(item.low for item in group),
                close=group[-1].close,
                tick_volume=sum(item.tick_volume for item in group),
                spread_points=group[-1].spread_points,
                timeframe=timeframe,
            )
        )
    return result


def make_synthetic_bars(
    *,
    start_utc: datetime | None = None,
    count: int = 600,
    minutes: int = 15,
    base_price: float = 2000.0,
    drift_per_bar: float = 0.12,
    amplitude: float = 6.0,
    wave_period: int = 8,
    spread_points: float = 31.0,
    timeframe: str = "M15",
) -> list[Bar]:
    """Deterministic upward-drifting bars for tests and demos."""
    start = ensure_utc(start_utc or datetime(2026, 1, 5, tzinfo=timezone.utc))
    bars: list[Bar] = []
    previous_close = base_price
    for index in range(count):
        wave = amplitude * math.sin(index / wave_period)
        close = base_price + drift_per_bar * index + wave
        open_price = previous_close
        high = max(open_price, close) + 0.5
        low = min(open_price, close) - 0.5
        bars.append(
            Bar(
                time_utc=start + timedelta(minutes=minutes * index),
                open=open_price,
                high=high,
                low=low,
                close=close,
                tick_volume=100 + index,
                spread_points=spread_points,
                timeframe=timeframe,
            )
        )
        previous_close = close
    return bars


def make_synthetic_macro_store(
    *,
    as_of_utc: datetime | None = None,
    days: int = 520,
) -> PointInTimeStore:
    """Generate deterministic daily macro observations.

    The generated path has falling real yields and a falling broad USD, rising
    ETF holdings, and a neutral-ish COT percentile.  It is a demo fixture, not
    a claim about the real world.
    """
    as_of = ensure_utc(as_of_utc or datetime(2026, 11, 12, tzinfo=timezone.utc))
    end_date = as_of.date()
    start_date = end_date - timedelta(days=days - 1)
    store = PointInTimeStore()
    for index in range(days):
        current_date = start_date + timedelta(days=index)
        progress = index / max(days - 1, 1)
        knowledge = datetime.combine(
            current_date + timedelta(days=1), time(0, 0), tzinfo=timezone.utc
        )
        real_yield = 2.25 - 0.55 * progress + 0.06 * math.sin(index / 21.0)
        # Make the final 20-day change negative so the demo fixture has a
        # clearly gold-positive real-yield impulse at the decision date.
        if index > days - 30:
            real_yield -= 0.02 * (index - (days - 30))
        daily = {
            "DFII10": real_yield,
            "DTWEXBGS": 122.0 - 6.0 * progress + 0.8 * math.sin(index / 31.0),
            "GLD_TONNES": 850.0 + 90.0 * progress + 3.0 * math.sin(index / 17.0),
            "T10YIE": 2.30 + 0.05 * math.sin(index / 26.0),
        }
        for series_id, value in daily.items():
            store.add(
                MacroObservation(
                    series_id=series_id,
                    knowledge_time_utc=knowledge,
                    observation_date=current_date,
                    value=value,
                    source_id=f"synthetic.{series_id}",
                    vintage="synthetic",
                )
            )
        if current_date.weekday() == 4:  # Friday COT release
            store.add(
                MacroObservation(
                    series_id="COT_GOLD_NET",
                    knowledge_time_utc=datetime.combine(
                        current_date, time(20, 30), tzinfo=timezone.utc
                    ),
                    observation_date=current_date,
                    value=120000.0 + 45000.0 * math.sin(index / 45.0),
                    source_id="synthetic.COT_GOLD_NET",
                    vintage="synthetic",
                )
            )
        if current_date.day == 1:
            store.add(
                MacroObservation(
                    series_id="WGC_CB_TONNES",
                    knowledge_time_utc=datetime.combine(
                        current_date + timedelta(days=1), time(0, 0), tzinfo=timezone.utc
                    ),
                    observation_date=current_date,
                    value=35000.0 + 20.0 * progress,
                    source_id="synthetic.WGC_CB_TONNES",
                    vintage="synthetic",
                )
            )
    return store


def vintage_from_column(column: str | None) -> date | None:
    """Return the ALFRED vintage date encoded in a value column name.

    ALFRED CSV downloads encode the vintage as a ``_YYYYMMDD`` suffix on the
    value column, e.g. ``DTWEXBGS_20261201``.  That suffix is the release date
    and therefore the true knowledge time of every value in the column.
    """
    if not column:
        return None
    parts = str(column).rsplit("_", 1)
    if len(parts) != 2 or len(parts[1]) != 8 or not parts[1].isdigit():
        return None
    try:
        return datetime.strptime(parts[1], "%Y%m%d").date()
    except ValueError:
        return None


def load_fred_csv(
    text: str,
    *,
    series_id: str,
    source_id: str,
    value_column: str | None = None,
    knowledge_lag_days: int = 1,
) -> list[MacroObservation]:
    """Load a FRED/ALFRED-style CSV.

    Knowledge-time precedence:

    1. an explicit ``vintage_date`` / ``knowledge_time`` / ``realtime_start``
       column;
    2. an ALFRED ``_YYYYMMDD`` suffix on the value column (the downloaded
       vintage's release date);
    3. the observation date plus a conservative release lag.

    A value can never be known before its observation date, so the knowledge
    time is clamped forward to that date.  This keeps refreshed vintages from
    leaking into a point-in-time replay.
    """
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise DataError("CSV has no header")
    fields = list(reader.fieldnames)
    date_column = "observation_date" if "observation_date" in fields else fields[0]
    if value_column is None:
        candidates = [
            name
            for name in fields
            if name != date_column
            and not name.startswith("vintage")
            and not name.startswith("realtime_")
            and name not in {"knowledge_time"}
        ]
        if not candidates:
            raise DataError("CSV has no value column")
        value_column = candidates[0]
    column_vintage = vintage_from_column(value_column)
    observations: list[MacroObservation] = []
    for row in reader:
        raw_date = (row.get(date_column) or "").strip()
        raw_value = (row.get(value_column) or "").strip()
        if not raw_date or raw_value in {"", ".", "NA"}:
            continue
        observation_date = date.fromisoformat(raw_date[:10])
        knowledge_raw = (
            row.get("vintage_date")
            or row.get("knowledge_time")
            or row.get("realtime_start")
            or ""
        ).strip()
        if knowledge_raw:
            knowledge_time = ensure_utc(
                datetime.fromisoformat(knowledge_raw.replace("Z", "+00:00"))
            )
            vintage = knowledge_raw[:10]
        elif column_vintage is not None:
            knowledge_time = datetime.combine(
                column_vintage, time(0, 0), tzinfo=timezone.utc
            )
            vintage = column_vintage.isoformat()
        else:
            knowledge_time = datetime.combine(
                observation_date + timedelta(days=knowledge_lag_days),
                time(0, 0),
                tzinfo=timezone.utc,
            )
            vintage = None
        observed_at = datetime.combine(observation_date, time(0, 0), tzinfo=timezone.utc)
        if knowledge_time < observed_at:
            knowledge_time = observed_at
        observations.append(
            MacroObservation(
                series_id=series_id,
                knowledge_time_utc=knowledge_time,
                observation_date=observation_date,
                value=float(raw_value),
                source_id=source_id,
                vintage=vintage,
            )
        )
    return observations


def load_treasury_real_yield_csv(
    text: str,
    *,
    series_id: str = "DFII10",
    source_id: str = "treasury_real_yield",
) -> list[MacroObservation]:
    reader = csv.DictReader(io.StringIO(text))
    observations: list[MacroObservation] = []
    for row in reader:
        raw_date = (row.get("Date") or "").strip()
        raw_value = (row.get("10 YR") or "").strip()
        if not raw_date or not raw_value:
            continue
        observation_date = datetime.strptime(raw_date, "%m/%d/%Y").date()
        observations.append(
            MacroObservation(
                series_id=series_id,
                knowledge_time_utc=datetime.combine(
                    observation_date + timedelta(days=1), time(0, 0), tzinfo=timezone.utc
                ),
                observation_date=observation_date,
                value=float(raw_value),
                source_id=source_id,
            )
        )
    return observations


def load_gld_xlsx(
    path: str | Path,
    *,
    series_id: str = "GLD_TONNES",
    source_id: str = "spdr_gld_archive",
) -> list[MacroObservation]:
    from openpyxl import load_workbook

    workbook = load_workbook(Path(path), read_only=True, data_only=True)
    try:
        sheet = workbook["US GLD Historical Archive"]
        rows = sheet.iter_rows(values_only=True)
        header = [str(value) if value is not None else "" for value in next(rows)]
        date_index = header.index("Date")
        value_index = header.index("Tonnes of Gold")
        observations: list[MacroObservation] = []
        for row in rows:
            raw_date, raw_value = row[date_index], row[value_index]
            if raw_date is None or raw_value is None:
                continue
            if isinstance(raw_date, datetime):
                observation_date = raw_date.date()
            else:
                try:
                    observation_date = datetime.strptime(str(raw_date), "%d-%b-%Y").date()
                except ValueError:
                    continue
            try:
                value = float(raw_value)
            except (TypeError, ValueError):
                # The SPDR archive uses non-numeric placeholders such as
                # "US Holiday" on market holidays.  They are not observations;
                # skip them rather than forward-filling a prior value.
                continue
            observations.append(
                MacroObservation(
                    series_id=series_id,
                    knowledge_time_utc=datetime.combine(
                        observation_date + timedelta(days=1), time(0, 0), tzinfo=timezone.utc
                    ),
                    observation_date=observation_date,
                    value=value,
                    source_id=source_id,
                )
            )
        return observations
    finally:
        workbook.close()


def load_gvz_csv(
    text: str,
    *,
    series_id: str = "GVZ_CLOSE",
    source_id: str = "cboe_gvz",
) -> list[MacroObservation]:
    """Load CBOE GVZ daily history as a risk/vol diagnostic series."""
    reader = csv.DictReader(io.StringIO(text))
    observations: list[MacroObservation] = []
    for row in reader:
        raw_date = (row.get("DATE") or row.get("Date") or "").strip()
        raw_value = (
            row.get("GVZ")
            or row.get("CLOSE")
            or row.get("Close")
            or ""
        ).strip()
        if not raw_date or not raw_value:
            continue
        try:
            observation_date = datetime.strptime(raw_date, "%m/%d/%Y").date()
        except ValueError:
            observation_date = date.fromisoformat(raw_date[:10])
        observations.append(
            MacroObservation(
                series_id=series_id,
                knowledge_time_utc=datetime.combine(
                    observation_date + timedelta(days=1),
                    time(0, 0),
                    tzinfo=timezone.utc,
                ),
                observation_date=observation_date,
                value=float(raw_value.replace(",", "")),
                source_id=source_id,
            )
        )
    return observations


def load_cot_csv(
    text: str,
    *,
    series_id: str = "COT_GOLD_NET",
    source_id: str = "cftc_cot",
    contract_code: str = "088691",
) -> list[MacroObservation]:
    reader = csv.DictReader(io.StringIO(text))
    observations: list[MacroObservation] = []
    for row in reader:
        if (row.get("CFTC Contract Market Code") or "").strip() != contract_code:
            continue
        raw_date = (row.get("As of Date in Form YYYY-MM-DD") or "").strip()
        long_raw = (row.get("Noncommercial Positions-Long (All)") or "").strip()
        short_raw = (row.get("Noncommercial Positions-Short (All)") or "").strip()
        if not raw_date or not long_raw or not short_raw:
            continue
        observation_date = date.fromisoformat(raw_date)
        net = float(long_raw.replace(",", "")) - float(short_raw.replace(",", ""))
        observations.append(
            MacroObservation(
                series_id=series_id,
                knowledge_time_utc=datetime.combine(
                    observation_date + timedelta(days=3), time(20, 30), tzinfo=timezone.utc
                ),
                observation_date=observation_date,
                value=net,
                source_id=source_id,
            )
        )
    return observations


def load_cot_zip(
    path: str | Path,
    *,
    series_id: str = "COT_GOLD_NET",
    source_id: str = "cftc_cot",
) -> list[MacroObservation]:
    with zipfile.ZipFile(Path(path)) as archive:
        with archive.open("annual.txt") as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace").read()
    return load_cot_csv(text, series_id=series_id, source_id=source_id)


_ALFRED_KNOWLEDGE_COLUMNS = ("realtime_start", "vintage_date", "knowledge_time")


def _alfred_is_historical_basis(text: str, series_id: str) -> bool:
    """True when an ALFRED CSV carries a real point-in-time knowledge column.

    A genuine vintage download exposes ``realtime_start`` / ``vintage_date`` /
    ``knowledge_time`` per row, so every revision keeps its true release time.
    A bare ``observation_date,SERIES_<vintage>`` download is only the *latest
    snapshot*: it stamps every observation with the download date, which hides
    the entire history from any earlier as-of and silently breaks historical
    backtests.  Such a snapshot must never override the FRED per-observation
    basis.
    """
    first = ""
    for line in text.lstrip("\ufeff").splitlines():
        if line.strip():
            first = line
            break
    fields = {part.strip().lower() for part in first.split(",")}
    return any(name in fields for name in _ALFRED_KNOWLEDGE_COLUMNS)


def _latest_snapshot_release(
    text: str,
    *,
    series_id: str,
) -> tuple[date, date] | None:
    """Return ``(latest observation date, vintage date)`` for an ALFRED snapshot.

    A bare ``observation_date,SERIES_<vintage>`` file is still useful as
    release metadata: the newest observation in it was first knowable on that
    vintage's release date.  It is not a complete point-in-time history, so
    callers must only use it to time the matching newest FRED observation.
    """
    try:
        observations = load_fred_csv(
            text,
            series_id=series_id,
            source_id="alfred_snapshot_metadata",
        )
    except (DataError, ValueError):
        return None
    if not observations:
        return None
    latest = max(
        observations,
        key=lambda item: (item.observation_date or date.min, item.knowledge_time_utc),
    )
    if latest.observation_date is None or not latest.vintage:
        return None
    try:
        vintage_date = date.fromisoformat(latest.vintage)
    except ValueError:
        return None
    return latest.observation_date, vintage_date


def _apply_latest_release_time(
    observations: list[MacroObservation],
    release: tuple[date, date] | None,
) -> list[MacroObservation]:
    """Stamp the newest FRED observation with the matching ALFRED release date.

    Only the newest point is changed.  Assigning one vintage date to the whole
    series would hide all older history before that release.  The release
    metadata is date-only, so knowledge is held until the first instant after
    that UTC date to avoid intraday lookahead.
    """
    if not observations or release is None:
        return observations
    snapshot_observation_date, vintage_date = release
    latest_index = max(
        range(len(observations)),
        key=lambda index: (
            observations[index].observation_date or date.min,
            observations[index].knowledge_time_utc,
        ),
    )
    latest = observations[latest_index]
    if latest.observation_date != snapshot_observation_date:
        return observations
    released_at = datetime.combine(
        vintage_date + timedelta(days=1),
        time(0, 0),
        tzinfo=timezone.utc,
    )
    if released_at <= latest.knowledge_time_utc:
        return observations
    updated = list(observations)
    updated[latest_index] = replace(
        latest,
        knowledge_time_utc=released_at,
        vintage=vintage_date.isoformat(),
    )
    return updated


def load_macro_directory(path: str | Path) -> PointInTimeStore:
    """Load a small local macro directory.

    Recognised files: ``DFII10.csv``, ``DTWEXBGS.csv``, ``T10YIE.csv``,
    their ALFRED vintage equivalents (``ALFRED_DFII10.csv``, etc.),
    ``TREASURY_REAL_YIELD.csv`` (fallback only), ``GLD.xlsx``, ``COT.csv``,
    ``COT.zip``, ``GVZ.csv``.  A genuine per-vintage ALFRED file (one that
    carries a ``realtime_start``-style knowledge column) takes precedence over
    the latest-revision FRED file, so a backtest cannot use a later revision.
    A bare two-column ALFRED *snapshot* does not carry per-observation
    knowledge and would hide the whole history, so it is not used as the
    series whenever FRED is present.  Its vintage date is still used to stamp
    the matching newest FRED observation with the true release date.  When
    both COT files exist, the
    one with the newest observation wins, so refreshing only the ZIP cannot
    leave a stale CSV in force.  Missing files are simply absent; the
    fundamental engine reports them as missing/stale rather than filling them
    silently.
    """
    root = Path(path)
    store = PointInTimeStore()
    fred_files = {
        "DFII10": ("DFII10.csv", "ALFRED_DFII10.csv", "fred_dfii10", "alfred_dfii10"),
        "DTWEXBGS": ("DTWEXBGS.csv", "ALFRED_DTWEXBGS.csv", "fred_dtwexbgs", "alfred_dtwexbgs"),
        "T10YIE": ("T10YIE.csv", "ALFRED_T10YIE.csv", "fred_t10yie", "alfred_t10yie"),
    }
    for series_id, (fred_name, alfred_name, fred_source, alfred_source) in fred_files.items():
        alfred_path = root / alfred_name
        fred_path = root / fred_name
        alfred_text = (
            alfred_path.read_text(encoding="utf-8") if alfred_path.exists() else None
        )
        if alfred_text is not None and _alfred_is_historical_basis(alfred_text, series_id):
            # A genuine per-vintage file: each revision keeps its release time.
            store.add_many(
                load_fred_csv(
                    alfred_text,
                    series_id=series_id,
                    source_id=alfred_source,
                )
            )
        elif fred_path.exists():
            # The FRED latest-revision file still records a conservative
            # per-observation knowledge time (observation + release lag), so it
            # stays visible across historical as-of dates.  Prefer it over a
            # bare ALFRED snapshot, which would collapse all knowledge to the
            # download date and hide the series before that date.  The bare
            # snapshot still supplies the newest release date, which is more
            # accurate than the observation+1 default for weekly series.
            fred_observations = load_fred_csv(
                fred_path.read_text(encoding="utf-8"),
                series_id=series_id,
                source_id=fred_source,
            )
            release = (
                _latest_snapshot_release(alfred_text, series_id=series_id)
                if alfred_text is not None
                else None
            )
            store.add_many(_apply_latest_release_time(fred_observations, release))
        elif alfred_text is not None:
            # No FRED series on disk: fall back to the ALFRED snapshot.  It is
            # latest-only, so it only works for as-of dates at or after its
            # download date, but we load it rather than drop the series.
            store.add_many(
                load_fred_csv(
                    alfred_text,
                    series_id=series_id,
                    source_id=alfred_source,
                )
            )
        elif series_id == "DFII10":
            # Treasury is an evidence/fallback source only; it never
            # double-counts when FRED/ALFRED is present.
            treasury_path = root / "TREASURY_REAL_YIELD.csv"
            if treasury_path.exists():
                store.add_many(
                    load_treasury_real_yield_csv(
                        treasury_path.read_text(encoding="utf-8")
                    )
                )
    gld_path = root / "GLD.xlsx"
    if gld_path.exists():
        store.add_many(load_gld_xlsx(gld_path))

    # COT precedence: a refresh writes both COT.zip (official archive) and a
    # COT.csv derived from the same annual.txt rows.  If an older legacy file
    # is still present, choose whichever source actually has the newest
    # observation instead of blindly trusting the CSV.
    cot_csv = root / "COT.csv"
    cot_zip = root / "COT.zip"
    cot_sources: list[tuple[str, list[MacroObservation]]] = []
    if cot_csv.exists():
        cot_sources.append(
            ("csv", load_cot_csv(cot_csv.read_text(encoding="utf-8")))
        )
    if cot_zip.exists():
        cot_sources.append(("zip", load_cot_zip(cot_zip)))
    if cot_sources:
        def _cot_rank(item: tuple[str, list[MacroObservation]]) -> tuple[date, int, int]:
            dates = [
                observation.observation_date
                for observation in item[1]
                if observation.observation_date is not None
            ]
            # Newest observation wins.  On a tie keep the longer history (the
            # percentile signal needs 60+ weeks); only then prefer the ZIP.
            return (
                max(dates) if dates else date.min,
                len(item[1]),
                1 if item[0] == "zip" else 0,
            )

        _, chosen = max(cot_sources, key=_cot_rank)
        store.add_many(chosen)

    gvz_path = root / "GVZ.csv"
    if gvz_path.exists():
        store.add_many(load_gvz_csv(gvz_path.read_text(encoding="utf-8")))
    return store
