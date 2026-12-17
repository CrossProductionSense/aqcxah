# free signals: https://194-242-56-10.sslip.io/m/gh
"""
时间序列动量 (TSMOM) — Moskowitz, Ooi & Pedersen (2012)

论文: Time Series Momentum, Journal of Financial Economics
      https://pages.stern.nyu.edu/~lpederse/papers/TimeSeriesMomentum.pdf
原始夏普: 0.576 (波动率 20.5%, 月度调仓)

原始规则:
  投资域为 24 个商品期货 + 12 个货币对 + 9 个发达市场股指 + 13 个国债期货。
  每月末看每个品种过去 12 个月的超额收益：为正做多、为负做空。
  仓位与该品种的事前波动率成反比，月度调仓。

本次移植的偏离（重要）:
  1. 只做多 —— 引擎的 Portfolio 只实现了 LONG/EXIT，没有做空。
     原策略的空头腿退化为「空仓」，因此实测夏普不会等于论文的 0.576。
  2. 仓位不做波动率倒数缩放 —— 信号只有买入/平仓二值，无法表达连续仓位。
     若要还原这一层，在组合层用 risk/sizing.py 的 VolTargetSizer 配合。
  3. 用简单历史收益判断方向，不算超额收益（未扣无风险利率）。

与本项目已有策略的区别:
  「动量因子」(price_factors.py) 是**截面**动量——在一堆股票里挑涨得最多的。
  TSMOM 是**时序**动量——只看每个品种自己的历史，与其他品种无关，
  因此它天然是择时/趋势策略，可单标的运行，也可多标的各自独立运行。
"""

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


class TSMOMStrategy(Strategy):
    """时间序列动量 — 过去N日收益为正则持有，为负则空仓"""

    name = "时间序列动量(TSMOM)"
    category = "趋势跟踪"
    description = "过去12个月收益为正则持有、为负则空仓(Moskowitz-Ooi-Pedersen, 论文夏普0.576)"

    def __init__(self, lookback_days: int = 252, check_days: int = 21):
        """
        Args:
            lookback_days: 回看窗口，默认 252 个交易日 ≈ 12 个月
            check_days:    每隔多少个交易日检查一次方向，默认 21 ≈ 月度
        """
        super().__init__()
        self.lookback_days = lookback_days
        self.check_days = check_days
        # 每个标的独立维护状态（TSMOM 是逐品种独立的时序策略）
        self._in_position: dict[str, bool] = {}
        self._bars_seen: dict[str, int] = {}
        self._last_check: dict[str, int] = {}

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        sym = bar.symbol
        self._bars_seen[sym] = self._bars_seen.get(sym, 0) + 1
        self._in_position.setdefault(sym, False)
        self._last_check.setdefault(sym, 0)

        prices = list(self._price_history[sym])
        # 数据不足 lookback 窗口，无法计算
        if len(prices) < self.lookback_days + 1:
            return None

        # 距上次检查满 check_days 天才再检查（首次在数据足够时立即检查，
        # 避免用 % check_days 从第 0 天取模导致首个可用检查点被跳过）
        if self._bars_seen[sym] - self._last_check[sym] < self.check_days:
            return None
        self._last_check[sym] = self._bars_seen[sym]

        # 过去 lookback_days 的收益（只用到当前 bar 及之前，无前视偏差）
        past_return = prices[-1] / prices[-self.lookback_days - 1] - 1

        if past_return > 0 and not self._in_position[sym]:
            self._in_position[sym] = True
            return self._bid(bar)

        if past_return <= 0 and self._in_position[sym]:
            self._in_position[sym] = False
            return self._ask(bar)

        return None
