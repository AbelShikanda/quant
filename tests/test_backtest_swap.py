from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from goldbot.backtest import BacktestRunner
from goldbot.contracts import PositionState
from goldbot.data import (
    BarSeries,
    aggregate_bars,
    make_synthetic_bars,
    make_synthetic_macro_store,
)
from goldbot.manifest import load_manifest

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "config" / "scope.gold.v1.yaml"


def _runner(rate: float, offset: int = 0) -> BacktestRunner:
    # Bypass the heavy StrategyEngine construction; _swap_cost only needs these.
    runner = BacktestRunner.__new__(BacktestRunner)
    runner.swap_usd_per_lot_per_night = rate
    runner.swap_triple_weekday = 2  # Wednesday
    runner.swap_triple_multiplier = 3.0
    runner.broker_utc_offset_minutes = offset
    return runner


def _utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _position(open_time: datetime, volume: float = 0.01) -> PositionState:
    return PositionState(
        position_id="pos-1", volume=volume, open_price=2000.0, open_time_utc=open_time
    )


def test_single_overnight_rollover_is_charged_once() -> None:
    runner = _runner(-69.95)
    position = _position(_utc(2026, 1, 5, 10, 0))  # Monday
    cost = runner._swap_cost(position, _utc(2026, 1, 6, 10, 0))  # Tuesday
    assert cost == -69.95 * 0.01


def test_wednesday_rollover_carries_triple_swap() -> None:
    runner = _runner(-69.95)
    position = _position(_utc(2026, 1, 5, 10, 0))  # Monday
    # Crosses Tuesday 00:00 and Wednesday 00:00 (triple) -> 1 + 3 = 4 charges.
    cost = runner._swap_cost(position, _utc(2026, 1, 7, 1, 0))
    assert cost == 4 * -69.95 * 0.01


def test_intraday_trade_has_no_swap() -> None:
    runner = _runner(-69.95)
    position = _position(_utc(2026, 1, 5, 10, 0))
    assert runner._swap_cost(position, _utc(2026, 1, 5, 14, 0)) == 0.0


def test_zero_rate_means_no_financing() -> None:
    runner = _runner(0.0)
    position = _position(_utc(2026, 1, 5, 10, 0))
    assert runner._swap_cost(position, _utc(2026, 1, 9, 10, 0)) == 0.0


def test_resolve_swap_rate_from_points_mode_spec(tmp_path) -> None:
    specs = {
        "swap_long": -69.95,
        "swap_mode": 1,
        "point": 0.01,
        "trade_tick_size": 0.01,
        "trade_tick_value": 1.0,
    }
    path = tmp_path / "broker_specs.json"
    path.write_text(json.dumps(specs), encoding="utf-8")
    runner = BacktestRunner.__new__(BacktestRunner)
    rate = runner._resolve_swap_rate(
        {"costs": {"swap": "modeled_if_held_overnight"}}, path
    )
    assert rate == -69.95


def test_resolve_swap_rate_is_zero_when_policy_off(tmp_path) -> None:
    path = tmp_path / "broker_specs.json"
    path.write_text(json.dumps({"swap_long": -69.95, "swap_mode": 1}), encoding="utf-8")
    runner = BacktestRunner.__new__(BacktestRunner)
    assert runner._resolve_swap_rate({"costs": {"swap": "none"}}, path) == 0.0


def test_resolve_swap_rate_explicit_override_wins() -> None:
    runner = BacktestRunner.__new__(BacktestRunner)
    rate = runner._resolve_swap_rate(
        {
            "costs": {"swap": "modeled_if_held_overnight"},
            "swap_long_per_lot_per_night": -10.0,
        },
        None,
    )
    assert rate == -10.0


def test_close_trade_deducts_overnight_swap(tmp_path) -> None:
    # Full path: manifest policy + broker spec -> resolved rate -> trade PnL.
    specs = {
        "swap_long": -69.95,
        "swap_mode": 1,
        "point": 0.01,
        "trade_tick_size": 0.01,
        "trade_tick_value": 1.0,
    }
    specs_path = tmp_path / "broker_specs.json"
    specs_path.write_text(json.dumps(specs), encoding="utf-8")

    manifest = load_manifest(GOLD)
    bars = make_synthetic_bars(count=8)
    h4 = aggregate_bars(bars, "H4", 4)
    as_of = bars[-1].time_utc + timedelta(minutes=15)
    macro = make_synthetic_macro_store(as_of_utc=as_of, days=60)
    runner = BacktestRunner(
        manifest=manifest,
        execution_bars=BarSeries(bars, "M15"),
        context_bars=BarSeries(h4, "H4"),
        macro_store=macro,
        initial_equity=10000.0,
        broker_specs_path=specs_path,
    )
    position = PositionState(
        position_id="pos-1",
        volume=0.01,
        open_price=2000.0,
        open_time_utc=_utc(2026, 1, 5, 10, 0),  # Monday
    )
    trade = runner._close_trade(
        position=position,
        exit_time=_utc(2026, 1, 6, 10, 0),  # Tuesday: one rollover
        exit_price=2000.0,
        exit_reason="test",
        trade_mae=0.0,
        trade_mfe=0.0,
    )
    assert trade.swap == -69.95 * 0.01
    assert trade.pnl == trade.swap  # no price move, no commission
