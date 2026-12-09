"""Event-driven M15/H4 backtest harness.

This is the M2 harness: next-bar-open discretionary fills, intrabar stop-first
handling for protective orders, point-in-time macro snapshots, and explicit
costs.  It is intentionally small; walk-forward and OOS splitting are M3 work.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .contracts import (
    Bar,
    PositionState,
    RiskState,
    StrategyDecision,
    Trade,
    ensure_utc,
)
from .data import BarSeries, PointInTimeStore
from .manifest import as_dict, manifest_hash
from .strategy import StrategyEngine


@dataclass
class BacktestResult:
    run_id: str
    scope_id: str
    manifest_hash: str
    started_at_utc: datetime
    finished_at_utc: datetime
    initial_equity: float
    final_equity: float
    trades: list[Trade]
    decisions: list[StrategyDecision]
    metrics: dict[str, float | int]
    data_quality: dict[str, Any] = field(default_factory=dict)
    account_profile: str = "base"
    account_profile_description: str = ""
    high_risk_override: bool = False
    promotion_eligible: bool = True
    risk_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "scope_id": self.scope_id,
            "manifest_hash": self.manifest_hash,
            "started_at_utc": ensure_utc(self.started_at_utc).isoformat(),
            "finished_at_utc": ensure_utc(self.finished_at_utc).isoformat(),
            "initial_equity": self.initial_equity,
            "final_equity": self.final_equity,
            "metrics": self.metrics,
            "trades": [trade.to_dict() for trade in self.trades],
            "decision_count": len(self.decisions),
            "decisions": [decision.to_dict() for decision in self.decisions],
            "data_quality": self.data_quality,
            "account_profile": self.account_profile,
            "account_profile_description": self.account_profile_description,
            "high_risk_override": self.high_risk_override,
            "promotion_eligible": self.promotion_eligible,
            "risk_summary": self.risk_summary,
        }


class BacktestRunner:
    def __init__(
        self,
        *,
        manifest: dict[str, Any],
        execution_bars: BarSeries,
        context_bars: BarSeries,
        macro_store: PointInTimeStore,
        initial_equity: float | None = None,
        record_decisions: bool = True,
        entry_start_utc: datetime | None = None,
        entry_end_utc: datetime | None = None,
        broker_specs_path: str | Path | None = None,
        broker_utc_offset_minutes: int = 0,
    ) -> None:
        self.manifest = manifest
        self.strategy = StrategyEngine(manifest)
        self.execution_bars = execution_bars
        self.context_bars = context_bars
        self.macro_store = macro_store
        self.initial_equity = float(
            initial_equity
            if initial_equity is not None
            else as_dict(as_dict(manifest.get("strategy")).get("sizing")).get("initial_equity", 10000.0)
        )
        self.record_decisions = record_decisions
        self.entry_start_utc = ensure_utc(entry_start_utc) if entry_start_utc else None
        self.entry_end_utc = ensure_utc(entry_end_utc) if entry_end_utc else None
        self.execution_minutes = _timeframe_minutes(
            str(as_dict(manifest.get("market")).get("execution_bar", "M15"))
        )
        self.context_minutes = _timeframe_minutes(
            str(as_dict(manifest.get("market")).get("context_bar", "H4"))
        )
        backtest_config = as_dict(as_dict(manifest.get("strategy")).get("backtest"))
        self.point_value = float(backtest_config.get("point_value", 0.01))
        self.commission_per_lot = float(backtest_config.get("commission_per_lot", 0.0))
        self.slippage_points = float(backtest_config.get("slippage_points", 0.0))
        self.contract_size_oz = float(
            as_dict(as_dict(manifest.get("strategy")).get("sizing")).get("contract_size_oz", 100.0)
        )
        # Overnight financing.  The manifest already declares the policy
        # (`backtest.costs.swap`); the rate is a broker fact taken from the
        # captured symbol spec so backtested costs match the venue.  Rollover
        # nights are counted at broker midnight; the offset is passed in by the
        # caller (0 = treat bar times as already-UTC midnight boundaries).
        self.broker_utc_offset_minutes = int(broker_utc_offset_minutes)
        # `strategy.backtest` carries point/cost values; the declared cost policy
        # lives in the top-level `backtest.costs` section of the manifest.
        scope_backtest = as_dict(manifest.get("backtest"))
        self.swap_usd_per_lot_per_night = self._resolve_swap_rate(
            backtest_config, broker_specs_path, scope_backtest
        )
        self.swap_triple_weekday = int(
            backtest_config.get(
                "swap_triple_weekday", scope_backtest.get("swap_triple_weekday", 2)
            )
        )
        self.swap_triple_multiplier = float(
            backtest_config.get(
                "swap_triple_multiplier",
                scope_backtest.get("swap_triple_multiplier", 3.0),
            )
        )

    def run(self) -> BacktestResult:
        started = ensure_utc(self.execution_bars.bars[0].time_utc) if self.execution_bars.bars else datetime.now(timezone.utc)
        finished = ensure_utc(self.execution_bars.bars[-1].time_utc) if self.execution_bars.bars else started
        run_id = hashlib.sha256(
            f"{self.manifest.get('scope_id')}:{manifest_hash(self.manifest)}:{started.isoformat()}".encode("utf-8")
        ).hexdigest()[:16]
        equity = self.initial_equity
        peak_equity = equity
        current_day = started.date()
        risk_state = RiskState(
            equity=equity,
            starting_equity=self.initial_equity,
            daily_start_equity=equity,
            peak_equity=peak_equity,
        )
        position: PositionState | None = None
        entry_atr = 0.0
        trade_mae = 0.0
        trade_mfe = 0.0
        trades: list[Trade] = []
        decisions: list[StrategyDecision] = []

        for index, bar in enumerate(self.execution_bars.bars):
            day = bar.time_utc.date()
            if day != current_day:
                current_day = day
                risk_state.start_new_day()
            decision_time = bar.time_utc + timedelta(minutes=self.execution_minutes)

            # Protective orders are checked before discretionary decisions.
            if position is not None:
                exit_price, exit_reason = self._protective_exit(position, bar)
                if exit_price is not None:
                    trade = self._close_trade(
                        position=position,
                        exit_time=bar.time_utc + timedelta(minutes=self.execution_minutes),
                        exit_price=exit_price,
                        exit_reason=exit_reason,
                        trade_mae=trade_mae,
                        trade_mfe=trade_mfe,
                    )
                    trades.append(trade)
                    equity += trade.pnl
                    position = None
                    risk_state.update(equity)
                    peak_equity = max(peak_equity, equity)

            if position is not None:
                position.bars_in_trade += 1
                if position.highest_price is None or bar.high > position.highest_price:
                    position.highest_price = bar.high
                trade_mae = min(trade_mae, bar.low - position.open_price)
                trade_mfe = max(trade_mfe, bar.high - position.open_price)

            if position is None:
                mark_equity = equity
            else:
                mark_equity = equity + (bar.close - position.open_price) * position.volume * self.contract_size_oz
            risk_state.update(mark_equity)
            risk_state.peak_equity = max(risk_state.peak_equity, mark_equity)
            if risk_state.daily_pnl <= -risk_state.daily_start_equity * float(
                as_dict(self.manifest.get("risk")).get("daily_loss_halt_pct", 1.5)
            ) / 100.0:
                risk_state.daily_halt = True
            if risk_state.current_drawdown_pct >= float(
                as_dict(self.manifest.get("risk")).get("max_drawdown_flatten_pct", 8.0)
            ):
                risk_state.max_drawdown_halt = True

            decision = self.strategy.decide(
                execution_bars=self.execution_bars,
                context_bars=self.context_bars,
                macro_store=self.macro_store,
                as_of_utc=decision_time,
                equity=equity,
                position=position,
                risk_state=risk_state,
            )
            if decision.decision_type == "ENTER_LONG" and not self._entry_allowed(decision_time):
                decision = replace(
                    decision,
                    decision_type="NO_TRADE",
                    position_size=None,
                    stop_loss=None,
                    take_profit=None,
                    reasons=[
                        *decision.reasons,
                        "entry suppressed: outside the active walk-forward test window",
                    ],
                )
            if self.record_decisions:
                decisions.append(decision)

            if decision.decision_type == "ENTER_LONG" and position is None and index + 1 < len(self.execution_bars.bars):
                next_bar = self.execution_bars.bars[index + 1]
                fill_price = self._entry_fill(next_bar.open, next_bar.spread_points)
                atr_value = float(decision.technical.indicators.get("atr", 0.0))
                position = PositionState(
                    position_id=f"pos-{len(trades) + 1:04d}",
                    side="LONG",
                    volume=float(decision.position_size or 0.0),
                    open_price=fill_price,
                    open_time_utc=next_bar.time_utc,
                    stop_loss=decision.stop_loss,
                    take_profit=decision.take_profit,
                    highest_price=fill_price,
                    entry_atr=atr_value,
                    entry_score=decision.combined_score,
                )
                entry_atr = atr_value
                trade_mae = 0.0
                trade_mfe = 0.0
            elif decision.decision_type == "EXIT" and position is not None and index + 1 < len(self.execution_bars.bars):
                next_bar = self.execution_bars.bars[index + 1]
                fill_price = self._exit_fill(next_bar.open, next_bar.spread_points)
                trade = self._close_trade(
                    position=position,
                    exit_time=next_bar.time_utc,
                    exit_price=fill_price,
                    exit_reason=decision.exit_decision.reason if decision.exit_decision else "strategy_exit",
                    trade_mae=trade_mae,
                    trade_mfe=trade_mfe,
                )
                trades.append(trade)
                equity += trade.pnl
                position = None
                risk_state.update(equity)
                peak_equity = max(peak_equity, equity)

        if position is not None and self.execution_bars.bars:
            last = self.execution_bars.bars[-1]
            trade = self._close_trade(
                position=position,
                exit_time=last.time_utc + timedelta(minutes=self.execution_minutes),
                exit_price=last.close,
                exit_reason="end_of_data",
                trade_mae=trade_mae,
                trade_mfe=trade_mfe,
            )
            trades.append(trade)
            equity += trade.pnl
            position = None

        metrics = _metrics(
            self.initial_equity,
            equity,
            trades,
            decisions,
            contract_size_oz=self.contract_size_oz,
        )
        return BacktestResult(
            run_id=run_id,
            scope_id=str(self.manifest.get("scope_id", "unknown")),
            manifest_hash=manifest_hash(self.manifest),
            started_at_utc=started,
            finished_at_utc=finished,
            initial_equity=self.initial_equity,
            final_equity=equity,
            trades=trades,
            decisions=decisions,
            metrics=metrics,
            data_quality={
                "execution_bars": len(self.execution_bars),
                "context_bars": len(self.context_bars),
                "macro_series": len(self.macro_store.series_ids()),
                "entry_atr_last": entry_atr,
            },
            account_profile=str(self.manifest.get("active_account_profile", "base")),
            account_profile_description=str(
                self.manifest.get("account_profile_description", "")
            ),
            high_risk_override=bool(
                self.manifest.get("profile_high_risk_override", False)
            ),
            promotion_eligible=bool(
                self.manifest.get("profile_promotion_eligible", True)
            ),
            risk_summary=risk_summary_from_manifest(self.manifest),
        )

    def _entry_allowed(self, decision_time: datetime) -> bool:
        if self.entry_start_utc is not None and decision_time < self.entry_start_utc:
            return False
        if self.entry_end_utc is not None and decision_time >= self.entry_end_utc:
            return False
        return True

    def _protective_exit(self, position: PositionState, bar: Bar) -> tuple[float | None, str | None]:
        if position.stop_loss is not None and bar.low <= position.stop_loss:
            return min(bar.open, position.stop_loss), "hard_or_trailing_stop"
        if position.take_profit is not None and bar.high >= position.take_profit:
            return max(bar.open, position.take_profit), "profit_take"
        return None, None

    def _entry_fill(self, price: float, spread_points: float) -> float:
        half_spread = spread_points * self.point_value / 2.0
        slippage = self.slippage_points * self.point_value
        return price + half_spread + slippage

    def _exit_fill(self, price: float, spread_points: float) -> float:
        half_spread = spread_points * self.point_value / 2.0
        slippage = self.slippage_points * self.point_value
        return price - half_spread - slippage

    def _close_trade(
        self,
        *,
        position: PositionState,
        exit_time: datetime,
        exit_price: float,
        exit_reason: str,
        trade_mae: float,
        trade_mfe: float,
    ) -> Trade:
        gross = (exit_price - position.open_price) * position.volume * self.contract_size_oz
        commission = position.volume * self.commission_per_lot * 2.0
        swap = self._swap_cost(position, exit_time)
        pnl = gross - commission + swap
        return Trade(
            trade_id=position.position_id,
            side=position.side,
            volume=position.volume,
            entry_time_utc=position.open_time_utc or exit_time,
            entry_price=position.open_price,
            exit_time_utc=exit_time,
            exit_price=exit_price,
            exit_reason=exit_reason,
            pnl=pnl,
            mae=trade_mae,
            mfe=trade_mfe,
            swap=swap,
        )

    @staticmethod
    def _load_broker_specs(broker_specs_path: str | Path | None) -> dict[str, Any]:
        candidate = (
            Path(broker_specs_path)
            if broker_specs_path is not None
            else Path(__file__).resolve().parent.parent / "reports" / "broker_specs.json"
        )
        try:
            if candidate.exists():
                data = json.loads(candidate.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}
        return {}

    def _resolve_swap_rate(
        self,
        backtest_config: dict[str, Any],
        broker_specs_path: str | Path | None,
        scope_backtest: dict[str, Any] | None = None,
    ) -> float:
        """Signed account-currency swap per lot per rolled-over night.

        Returns 0.0 when the manifest policy says swap is not modelled, so the
        backtester never invents a financing cost the scope did not declare.
        The policy may live under ``strategy.backtest.costs`` or the top-level
        ``backtest.costs`` section; both are honoured.
        """
        configs = [backtest_config, as_dict(scope_backtest)]
        policy: Any = None
        for config in configs:
            costs = as_dict(config.get("costs"))
            if costs.get("swap") is not None:
                policy = costs.get("swap")
                break
        if policy is None:
            for config in configs:
                if config.get("swap") is not None:
                    policy = config.get("swap")
                    break
        if not isinstance(policy, str) or policy.strip().lower() in {
            "",
            "none",
            "off",
            "disabled",
            "not_modeled",
            "no",
        }:
            return 0.0
        for config in configs:
            explicit = config.get("swap_long_per_lot_per_night")
            if explicit is not None:
                try:
                    return float(explicit)
                except (TypeError, ValueError):
                    return 0.0
        specs = self._load_broker_specs(broker_specs_path)
        if not specs:
            return 0.0
        try:
            swap_long = float(specs.get("swap_long", 0.0) or 0.0)
            mode = int(specs.get("swap_mode", 0) or 0)
        except (TypeError, ValueError):
            return 0.0
        if mode == 1:  # points
            point = float(specs.get("point", 0.01) or 0.01)
            tick_size = float(specs.get("trade_tick_size", point) or point)
            tick_value = float(specs.get("trade_tick_value", 0.0) or 0.0)
            if tick_size <= 0.0:
                return 0.0
            return swap_long * (point / tick_size) * tick_value
        if mode in (2, 3, 4):  # base / margin / deposit currency per lot
            return swap_long
        return 0.0

    def _swap_cost(self, position: PositionState, exit_time: datetime) -> float:
        rate = self.swap_usd_per_lot_per_night
        if rate == 0.0 or position.open_time_utc is None:
            return 0.0
        volume = float(position.volume or 0.0)
        if volume <= 0.0:
            return 0.0
        entry = ensure_utc(position.open_time_utc)
        exit_at = ensure_utc(exit_time)
        if exit_at <= entry:
            return 0.0
        offset = timedelta(minutes=self.broker_utc_offset_minutes)
        entry_broker = entry + offset
        exit_broker = exit_at + offset
        # A swap is charged at each broker midnight strictly after entry and up
        # to and including exit.  Standard triples roll over on Wednesdays.
        midnight = entry_broker.replace(hour=0, minute=0, second=0, microsecond=0)
        if midnight <= entry_broker:
            midnight += timedelta(days=1)
        multiplier = 0.0
        cursor = midnight
        while cursor <= exit_broker:
            multiplier += (
                self.swap_triple_multiplier
                if cursor.weekday() == self.swap_triple_weekday
                else 1.0
            )
            cursor += timedelta(days=1)
        if multiplier == 0.0:
            return 0.0
        return multiplier * rate * volume


def _timeframe_minutes(timeframe: str) -> int:
    mapping = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
    return mapping.get(timeframe.upper(), 15)


def risk_summary_from_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return the risk/account fields shown in reports and the dashboard."""
    market = as_dict(manifest.get("market"))
    risk_config = as_dict(manifest.get("risk"))
    sizing_config = as_dict(as_dict(manifest.get("strategy")).get("sizing"))
    return {
        "account_model": market.get("account_model"),
        "leverage_cap": float(risk_config.get("leverage_cap", 1.0)),
        "max_notional_exposure_ratio": float(
            market.get("max_notional_exposure_ratio", 1.0)
        ),
        "per_trade_equity_pct": float(risk_config.get("per_trade_equity_pct", 0.25)),
        "min_lot_risk_cap_pct": float(sizing_config.get("min_lot_risk_cap_pct", 0.0)),
        "daily_loss_halt_pct": float(risk_config.get("daily_loss_halt_pct", 1.5)),
        "max_drawdown_flatten_pct": float(
            risk_config.get("max_drawdown_flatten_pct", 8.0)
        ),
        "contract_size_oz": float(sizing_config.get("contract_size_oz", 100.0)),
        "min_lot": float(sizing_config.get("min_lot", 0.01)),
    }


def compute_metrics(
    initial_equity: float,
    final_equity: float,
    trades: list[Trade],
    decisions: list[StrategyDecision],
    *,
    contract_size_oz: float = 100.0,
) -> dict[str, float | int | None]:
    """Public wrapper for the backtest metric calculation."""
    return _metrics(
        initial_equity,
        final_equity,
        trades,
        decisions,
        contract_size_oz=contract_size_oz,
    )


def _metrics(
    initial_equity: float,
    final_equity: float,
    trades: list[Trade],
    decisions: list[StrategyDecision],
    *,
    contract_size_oz: float = 100.0,
) -> dict[str, float | int | None]:
    wins = [trade.pnl for trade in trades if trade.pnl > 0]
    losses = [trade.pnl for trade in trades if trade.pnl < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    peak = initial_equity
    max_drawdown = 0.0
    equity = initial_equity
    entry_notionals: list[float] = []
    daily_pnl: dict[Any, float] = {}
    for trade in trades:
        entry_notionals.append(trade.entry_price * trade.volume * contract_size_oz)
        exit_time = trade.exit_time_utc or trade.entry_time_utc
        day = exit_time.date()
        daily_pnl[day] = daily_pnl.get(day, 0.0) + trade.pnl
        equity += trade.pnl
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)

    daily_returns: list[float] = []
    equity_for_returns = initial_equity
    for day in sorted(daily_pnl):
        pnl = daily_pnl[day]
        if equity_for_returns > 0:
            daily_returns.append(pnl / equity_for_returns)
        equity_for_returns += pnl

    sharpe_daily = None
    sortino_daily = None
    # Do not annualize a handful of trades into a misleading Sharpe/Sortino.
    if len(daily_returns) >= 20:
        mean_return = sum(daily_returns) / len(daily_returns)
        variance = sum((value - mean_return) ** 2 for value in daily_returns) / (
            len(daily_returns) - 1
        )
        std_dev = math.sqrt(variance)
        if std_dev > 0:
            sharpe_daily = mean_return / std_dev * math.sqrt(252.0)
        downside = [value for value in daily_returns if value < 0]
        if downside:
            downside_dev = math.sqrt(sum(value * value for value in downside) / len(downside))
            if downside_dev > 0:
                sortino_daily = mean_return / downside_dev * math.sqrt(252.0)

    average_entry_notional = (
        sum(entry_notionals) / len(entry_notionals) if entry_notionals else 0.0
    )
    max_entry_notional = max(entry_notionals) if entry_notionals else 0.0
    return {
        "total_return_pct": (final_equity / initial_equity - 1.0) * 100.0 if initial_equity else 0.0,
        "max_drawdown_pct": max_drawdown,
        "trade_count": len(trades),
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate_pct": (len(wins) / len(trades) * 100.0) if trades else 0.0,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": (gross_profit / gross_loss) if gross_loss > 0 else None,
        "expectancy": (sum(trade.pnl for trade in trades) / len(trades)) if trades else 0.0,
        "sharpe_daily_annualized": sharpe_daily,
        "sortino_daily_annualized": sortino_daily,
        "daily_return_count": len(daily_returns),
        "average_entry_notional": average_entry_notional,
        "max_entry_notional": max_entry_notional,
        "average_entry_exposure_pct": (
            average_entry_notional / initial_equity * 100.0 if initial_equity else 0.0
        ),
        "max_entry_exposure_pct": (
            max_entry_notional / initial_equity * 100.0 if initial_equity else 0.0
        ),
        "decision_count": len(decisions),
        "entry_decisions": sum(1 for decision in decisions if decision.decision_type == "ENTER_LONG"),
        "exit_decisions": sum(1 for decision in decisions if decision.decision_type == "EXIT"),
    }
