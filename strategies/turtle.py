# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
海龟交易系统 — Richard Dennis 1983 年完整原版

原始海龟系统四模块:
  ① 入场: Donchian Channel — 价格突破 N 日真实最高价
  ② 止损: 入场价 - K×ATR (Wilder 真实波幅)
  ③ 加仓: 每涨 0.5×ATR 加一次, 最多 max_units 次 (金字塔)
  ④ 出场: 价格跌破 M 日真实最低价 (Donchian Channel 出场)

关键认知:
  - 胜率极低 (真实海龟 ~35%), 盈亏比极高
  - ATR = max(H-L, |H-C_prev|, |L-C_prev|) — Wilder 真波幅
  - 入场用 bar.high > 真实最高价 (不是 close > 最高收盘价)
  - 出场用 bar.low < 真实最低价
"""

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


class TurtleStrategy(Strategy):
    """海龟交易系统 — 完整 Donchian + Wilder ATR"""

    def __init__(
        self,
        entry_period: int = 20,     # 入场 Donchian: 突破N日真实最高
        exit_period: int = 10,      # 出场 Donchian: 跌破M日真实最低
        atr_period: int = 20,       # ATR 计算周期 (原始20)
        atr_stop: float = 2.0,      # 止损 ATR 倍数 (原始2.0)
        add_unit: float = 0.5,      # 加仓间隔 ATR 倍数 (原始0.5)
        max_units: int = 4,         # 最大加仓次数 (原始4)
    ):
        super().__init__()
        self.entry_period = entry_period
        self.exit_period = exit_period
        self.atr_period = atr_period
        self.atr_stop = atr_stop
        self.add_unit = add_unit
        self.max_units = max_units
        self._in_position = False
        self._entry_price = 0.0
        self._units = 0
        self._last_add_price = 0.0
        self._stop_price = 0.0
        self._highest_since_entry = 0.0

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        need = max(self.entry_period, self.atr_period)
        n = len(list(self._price_history[bar.symbol]))
        if n < need:
            return None

        atr = self.true_atr(bar.symbol, self.atr_period)
        if atr is None:
            return None

        # ════════════════ 入场 ════════════════
        if not self._in_position:
            # Donchian 突破: bar.high 必须 > N 日真实最高价
            entry_high = self.true_high(bar.symbol, self.entry_period)
            if entry_high and bar.high > entry_high:
                self._in_position = True
                self._entry_price = bar.close
                self._last_add_price = bar.close
                self._highest_since_entry = bar.close
                # 原始止损: entry - N * ATR
                self._stop_price = bar.close - self.atr_stop * atr
                self._units = 1
                return self._bid(bar)
        else:
            self._highest_since_entry = max(self._highest_since_entry, bar.close)

            # ════════════════ 止损 ════════════════
            # 原始海龟止损: 价格跌到 entry - 2*ATR
            if bar.close <= self._stop_price:
                self._in_position = False
                self._units = 0
                return self._ask(bar)

            # ════════════════ 加仓 ════════════════
            if self._units < self.max_units:
                add_level = self._last_add_price + self.add_unit * atr
                if bar.close >= add_level:
                    self._last_add_price = bar.close
                    # 每次加仓后止损线也上移
                    self._stop_price = bar.close - self.atr_stop * atr
                    self._units += 1
                    return self._bid(bar)

            # ════════════════ 出场 ════════════════
            # Donchian 出场: bar.low < M 日真实最低价
            exit_low = self.true_low(bar.symbol, self.exit_period)
            if exit_low and bar.low < exit_low:
                self._in_position = False
                self._units = 0
                return self._ask(bar)

            # 移动止损: 最高点回落 2*ATR (未在原始海龟中, 但常见增强)
            trailing_stop = self._highest_since_entry - self.atr_stop * atr
            if bar.close <= trailing_stop and self._units > 0:
                self._stop_price = max(self._stop_price, trailing_stop)

        return None
