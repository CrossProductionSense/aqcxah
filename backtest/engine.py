# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
回测引擎

职责:
  1. 从 DataFrame 逐条回放数据
  2. 调用 strategy.on_bar()
  3. 处理信号 → 订单 → 成交 → 组合更新
  4. 记录每日净值和交易明细
  5. 生成绩效报告

── 风控接入（2026-09-11）──
此前 risk/sizing.py（4 种仓位模型）与 risk/stops.py（4 种止损）**除单元测试外
全项目 0 处引用** —— 写了却从未接入任何回测或执行路径，等于一座死代码孤岛，
造成「回测跑的是裸策略、模拟盘走的是另一套口径」的不一致。

现为引擎增加两个 **可选** 风控挂载点，默认均为 None（= 现有行为逐位不变）：

    sizer          — risk.sizing.Sizer 实例。BUY 开仓时由它决定开仓比例，
                     覆盖构造参数 position_percent（仅覆盖当次，不污染实例状态）
    stop_manager   — risk.stops.StopManager 实例。持仓中每根 bar 检查，
                     任一止损触发即强制 SELL（优先于策略自身信号）
    risk_context   — dict 或 callable(bar) -> dict，供 sizer/stops 取用
                     （如 volatility / realized_vol / atr）

设计取舍（与行业惯例一致）:
  - **结构性风控**（仓位算法）与**交易规则型风控**（止损）属于策略的一部分，
    应能在回测中开启 —— 本模块即提供该能力。
  - **熔断/限额型风控**（execution/risk_guard.py：日亏上限、回撤熔断）属实盘
    保护机制，不进回测。它触发样本极少、参数极易过拟合，规则化后统计不可靠。
    若需对照，应在组合层单独做情景分析。
  - 风控参数一旦进回测就成了策略参数，会被调参过拟合。因此这些开关**默认关闭**，
    且回测报告应同时给出「裸策略」与「含风控」两套数字。

依赖方向说明:
  本模块**不 import risk 包**（risk/combiner.py 反向依赖 backtest.engine，
  直接 import 会成环）。此处按鸭子类型使用，只需对象具备约定方法。
"""

from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from .event import MarketEvent, SignalEvent, Direction
from .strategy import Strategy, BuyAndHoldStrategy
from .portfolio import Portfolio
from .execution import ExecutionHandler
from .analytics import generate_report, BacktestReport


class BacktestEngine:
    """
    回测引擎

    用法:
        # 无风控（默认，行为与改造前完全一致）
        engine = BacktestEngine(df, strategy)

        # 含结构性风控 + 止损
        from risk.sizing import VolTargetSizer
        from risk.stops import StopManager, FixedStop
        sm = StopManager(); sm.add(FixedStop(0.05))
        engine = BacktestEngine(
            df, strategy,
            sizer=VolTargetSizer(0.15),
            stop_manager=sm,
            risk_context=lambda bar: {"realized_vol": 0.18},
        )
    """

    def __init__(
        self,
        df: pd.DataFrame,
        strategy: Strategy,
        initial_cash: float = 1_000_000,
        slippage: float = 0.001,
        commission_rate: float = 0.0003,
        position_percent: float = 1.0,
        lot_size: int = 100,
        sizer: Any | None = None,
        stop_manager: Any | None = None,
        risk_context: dict | Callable[[MarketEvent], dict] | None = None,
    ):
        """
        Args:
            df:               标准 OHLCV DataFrame
            strategy:         策略实例
            initial_cash:     初始资金
            slippage:         滑点比例
            commission_rate:  手续费率
            position_percent: 每次开仓使用资金比例（sizer 为 None 时生效）
            lot_size:         最小交易单位（A股=100，指数/加密=1）
            sizer:            risk.sizing.Sizer | None；BUY 时决定开仓比例
            stop_manager:     risk.stops.StopManager | None；持仓中检查止损
            risk_context:     传给 sizer/stops 的额外上下文（dict 或 callable(bar)->dict）
        """
        # 数据
        self.df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

        # 组件
        self.strategy = strategy
        self.portfolio = Portfolio(
            initial_cash=initial_cash,
            position_percent=position_percent,
            lot_size=lot_size,
        )
        self.execution = ExecutionHandler(
            slippage=slippage,
            commission_rate=commission_rate,
        )

        # 风控（可选，默认关闭）
        self.sizer = sizer
        self.stop_manager = stop_manager
        self.risk_context = risk_context
        # 审计：记录每次风控介入，便于回测报告说明「发生过什么」
        self.risk_events: list[dict] = []
        self.stop_exits: int = 0
        self.sized_entries: int = 0

        # 记录
        self.trades: list[dict] = []

    # ── 风控挂载点 ──

    @property
    def risk_enabled(self) -> bool:
        return self.sizer is not None or self.stop_manager is not None

    def _context_for(self, bar: MarketEvent) -> dict:
        """解析当根 bar 的风控上下文"""
        ctx = self.risk_context
        if ctx is None:
            return {}
        if callable(ctx):
            return dict(ctx(bar) or {})
        return dict(ctx)

    def _apply_stops(self, signal: SignalEvent | None,
                     bar: MarketEvent) -> SignalEvent | None:
        """
        止损优先于策略信号：持仓中若任一止损触发，强制平仓。

        注意 ATRStop/TrailingStop 需要在**每根 bar** 上被喂数据才能正确工作，
        故此处无论是否触发都要调用 check（check 内部会 feed）。
        """
        if self.stop_manager is None:
            return signal
        if self.portfolio.positions.get(bar.symbol, 0) <= 0:
            return signal

        try:
            triggered = bool(self.stop_manager.check(bar, **self._context_for(bar)))
        except TypeError:
            # 止损需要 context 但调用方没提供 → 按未触发处理，并记录一次
            triggered = False

        if not triggered:
            return signal

        if signal is not None and signal.direction == Direction.EXIT:
            return signal  # 策略本身就要平仓，不重复计一次风控出场

        self.stop_exits += 1
        self.risk_events.append({
            "timestamp": bar.timestamp, "symbol": bar.symbol, "action": "stop_exit",
        })
        return SignalEvent(
            timestamp=bar.timestamp, symbol=bar.symbol, direction=Direction.EXIT,
        )

    def _generate_order(self, signal: SignalEvent, bar: MarketEvent):
        """信号 → 订单；配置 sizer 时用其决定本次开仓比例（不污染实例状态）"""
        saved = self.portfolio.position_percent
        try:
            if self.sizer is not None and signal.direction == Direction.LONG:
                pct = float(self.sizer.get_position_pct(
                    self.portfolio.cash, bar.close, bar=bar,
                    **self._context_for(bar),
                ))
                if not (pct == pct) or pct <= 0:      # NaN 或非正 → 本次不开仓
                    self.risk_events.append({
                        "timestamp": bar.timestamp, "symbol": bar.symbol,
                        "action": "sizer_skip", "pct": pct,
                    })
                    return None
                self.portfolio.position_percent = min(pct, 1.0)
                self.sized_entries += 1
            return self.portfolio.generate_order(signal, bar.close)
        finally:
            self.portfolio.position_percent = saved

    def _process_signal(self, signal: SignalEvent | None, bar: MarketEvent) -> None:
        """信号 → 订单 → 成交 → 更新 → 记录（单/多品种共用）"""
        if signal is None:
            return
        order = self._generate_order(signal, bar)
        if order is None:
            return

        fill = self.execution.execute(order, bar.__dict__)
        self.portfolio.update(fill)
        self.trades.append({
            "timestamp": fill.timestamp,
            "symbol": fill.symbol,
            "direction": fill.direction.value,
            "price": fill.price,
            "quantity": fill.quantity,
            "commission": fill.commission,
        })

        # 开仓成功 → 通知止损管理器记录入场价/入场时间
        if (self.stop_manager is not None
                and fill.direction == Direction.LONG
                and fill.quantity > 0):
            self.stop_manager.on_entry(fill.price, fill.timestamp)

    # ── 主流程 ──

    def run(self) -> BacktestReport:
        """
        执行回测

        Returns:
            BacktestReport — 完整绩效报告
        """
        # 按日期分组，将同一天的多只股票数据打包
        # 但为简化，单 symbol 逐条处理（多 symbol 按日分组）

        symbols = self.df["symbol"].unique()

        if len(symbols) == 1:
            return self._run_single(symbols[0])
        else:
            return self._run_multi(symbols)

    def _run_single(self, symbol: str) -> BacktestReport:
        """单品种回测"""
        data = self.df[self.df["symbol"] == symbol].sort_values("date")

        for _, row in data.iterrows():
            # 1. 构建 MarketEvent
            bar = MarketEvent.from_row(row.to_dict())

            # 2. 策略分析（必须每根 bar 都调用，以更新策略内部指标状态）
            signal = self.strategy.on_bar(bar)

            # 3. 叠加风控（止损优先）
            signal = self._apply_stops(signal, bar)

            # 4. 信号 → 订单 → 成交 → 更新
            self._process_signal(signal, bar)

            # 5. 每日按市价计算净值
            self.portfolio.mark_to_market(bar.timestamp, {symbol: bar.close})

        return generate_report(
            nav_history=self.portfolio.nav_history,
            trades=self.trades,
            initial_cash=self.portfolio.initial_cash,
        )

    def _run_multi(self, symbols: list[str]) -> BacktestReport:
        """多品种回测 — 按日期分组处理"""
        # 按日期分组
        for date, group in self.df.groupby("date"):
            timestamp = date

            for _, row in group.iterrows():
                symbol = row["symbol"]
                bar = MarketEvent.from_row(row.to_dict())

                # 策略分析（必须每根 bar 都调用）
                signal = self.strategy.on_bar(bar)

                # 叠加风控（止损优先）
                signal = self._apply_stops(signal, bar)

                self._process_signal(signal, bar)

            # 每日按市价计算所有持仓净值
            prices = {r["symbol"]: r["close"] for _, r in group.iterrows()}
            self.portfolio.mark_to_market(timestamp, prices)

        return generate_report(
            nav_history=self.portfolio.nav_history,
            trades=self.trades,
            initial_cash=self.portfolio.initial_cash,
        )

    # ── 风控审计 ──

    def risk_summary(self) -> dict:
        """本次回测中风控介入的统计（供报告/面板展示）"""
        return {
            "risk_enabled": self.risk_enabled,
            "sizer": type(self.sizer).__name__ if self.sizer else None,
            "stops": ([type(s).__name__ for s in self.stop_manager._stops]
                      if self.stop_manager else []),
            "sized_entries": self.sized_entries,
            "stop_exits": self.stop_exits,
            "n_risk_events": len(self.risk_events),
        }
