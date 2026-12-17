# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
股债轮动 (Paired Switching) — Maewal & Bock (2011)

论文: Paired-switching for tactical portfolio allocation
      https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1917044
原始夏普: 0.691 (波动率 9.5%, 季度调仓) —— 本次移植清单里论文夏普最高的一个

原始规则:
  选两个**负相关**的资产作为一对（论文用先锋基金 VFINX 股票型 / VUSTX 长期国债型）。
  每季度末比较两者上一季度的收益率，全仓买入表现较好的那个，持有一个季度。
  季末重复。

为什么有效:
  股债长期负相关，牛市持股、熊市转债，用最粗暴的动量规则做仓位切换。
  换手极低（一年 4 次），且天然带止损属性。

本次移植的偏离:
  只做多，与原策略一致——原策略本来就是二选一全仓，无空头腿。
  这是本次移植里结构最忠实的一个。

A 股示例标的（回测时传 lot_size=1）:
  sh.510300  沪深300ETF   （股票腿）
  sh.511010  国债ETF       （债券腿）
  也可换成 sh.510500 中证500ETF / sh.511260 十年国债ETF 等组合。

注意:
  回测的 DataFrame 必须**同时包含两个标的**，否则策略不会产生任何信号。
  position_percent 传 1.0（全仓单一标的）。
"""

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


class PairedSwitchingStrategy(Strategy):
    """股债轮动 — 每季度比较两标的收益，全仓买入赢家"""

    name = "股债轮动(Paired Switching)"
    category = "资产配置"
    description = "每季度比较股票ETF与国债ETF的上季度收益, 全仓买入赢家(论文夏普0.691)"

    def __init__(
        self,
        symbol_a: str = "sh.510300",
        symbol_b: str = "sh.511010",
        lookback_days: int = 63,
        hold_days: int = 63,
    ):
        """
        Args:
            symbol_a:      资产 A，默认沪深300ETF（股票腿）
            symbol_b:      资产 B，默认国债ETF（债券腿）
            lookback_days: 排名回看窗口，默认 63 个交易日 ≈ 一个季度
            hold_days:     持有周期，默认 63 个交易日 ≈ 一个季度
        """
        super().__init__()
        self.symbol_a = symbol_a
        self.symbol_b = symbol_b
        self.lookback_days = lookback_days
        self.hold_days = hold_days

        self._trade_days: list = []
        self._days_since_switch: int = 0
        self._current_holding: str | None = None   # 已真正买入的标的
        self._pending_sell: set[str] = set()
        self._pending_buy: set[str] = set()

    def _period_return(self, symbol: str) -> float | None:
        """标的过去 lookback_days 的收益率"""
        if symbol not in self._price_history:
            return None
        prices = list(self._price_history[symbol])
        if len(prices) < self.lookback_days + 1:
            return None
        return prices[-1] / prices[-self.lookback_days - 1] - 1

    def _plan_switch(self) -> bool:
        """
        制定切换计划：比较两腿上一周期收益，赢家进待买队列、输家进待卖队列。
        返回 False 表示数据还不够，本轮跳过。
        """
        ret_a = self._period_return(self.symbol_a)
        ret_b = self._period_return(self.symbol_b)
        if ret_a is None or ret_b is None:
            return False

        winner = self.symbol_a if ret_a >= ret_b else self.symbol_b

        # 已经持有赢家 → 继续持有，不动
        if self._current_holding == winner:
            return True

        if self._current_holding is not None:
            self._pending_sell.add(self._current_holding)
        self._pending_buy.add(winner)
        return True

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        d = bar.timestamp.date() if hasattr(bar.timestamp, 'date') else bar.timestamp

        # 新交易日 → 推进计数（同日两个标的只推进一次）
        if not self._trade_days or self._trade_days[-1] != d:
            self._trade_days.append(d)
            self._days_since_switch += 1

            if self._days_since_switch >= self.hold_days:
                if self._plan_switch():
                    self._days_since_switch = 0

        # 排空待发队列：先卖后买，释放现金给赢家
        if bar.symbol in self._pending_sell:
            self._pending_sell.discard(bar.symbol)
            if self._current_holding == bar.symbol:
                self._current_holding = None
            return self._ask(bar)

        if bar.symbol in self._pending_buy:
            # 旧持仓还没卖掉就先不买，等下一根 bar（避免现金不足买不进）
            if self._pending_sell:
                return None
            self._pending_buy.discard(bar.symbol)
            self._current_holding = bar.symbol
            return self._bid(bar)

        return None
