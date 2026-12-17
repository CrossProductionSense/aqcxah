# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
52周高点突破策略 — 经典趋势跟踪

来源: George & Hwang (2004) "The 52-Week High and Momentum Investing"
学术夏普比率: 0.153 (月度调仓)

原理:
  价格突破过去 52 周（约 250 个交易日）最高价 = 强烈看涨信号
  → 投资者锚定 52 周高点，突破意味着"套牢盘全部解套"，上方无压力
  → 类似海龟 Donchian，但周期更长（52周 vs 20日）

入场: bar.high > 过去 250 日真实最高价
出场: bar.low  < 过去 N 日真实最低价（移动止损）

纯价格因子，无需额外数据源。
"""

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


class FiftyTwoWeekHighStrategy(Strategy):
    """52周高点突破"""

    name = "52周高点突破"
    category = "趋势跟踪"
    description = "突破52周最高价买入, 跌破60日最低价卖出 (学术夏普0.153)"

    def __init__(
        self,
        entry_period: int = 250,     # 52周 ≈ 250 交易日
        exit_period: int = 60,       # 出场: 跌破 60 日最低
    ):
        super().__init__()
        self.entry_period = entry_period
        self.exit_period = exit_period
        self._in_position = False

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        if not self._in_position:
            # 突破 52 周真实最高价
            entry_high = self.true_high(bar.symbol, self.entry_period)
            if entry_high is not None and bar.high > entry_high:
                self._in_position = True
                return self._bid(bar)
        else:
            # 跌破出场周期真实最低价
            exit_low = self.true_low(bar.symbol, self.exit_period)
            if exit_low is not None and bar.low < exit_low:
                self._in_position = False
                return self._ask(bar)

        return None
