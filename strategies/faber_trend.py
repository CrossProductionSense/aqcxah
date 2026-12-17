# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
资产类别趋势跟踪 (Faber) — Mebane Faber (2007)

论文: A Quantitative Approach to Tactical Asset Allocation
      https://papers.ssrn.com/sol3/papers.cfm?abstract_id=962461
原始夏普: 0.502 (波动率 10.4%, 月度调仓)

原始规则:
  用 5 个资产等权构建组合（原论文为全球 ETF：SPY / EFA / IEF / VNQ / GSG）。
  每月末检查：只在价格站上 10 个月简单均线之上时持有该资产，否则持有现金。
  QuantConnect 版本用 210 日 SMA 近似 10 个月。

本次移植的偏离:
  1. 用 200 日 SMA（A股每年约 242 个交易日，10 个月 ≈ 200 日）。
  2. 每个标的独立判断，等权由回测时的 position_percent 控制
     （5 个标的就传 position_percent=0.2）。
  3. 只做多/空仓，与原策略一致——Faber 本来就是「持有或持现金」，无空头腿，
     因此这是本次移植里最忠实于原文的一个。

A 股适用标的（传 lot_size=1）:
  sh.510300 沪深300ETF / sh.511010 国债ETF / sh.518880 黄金ETF
  sh.513100 纳指ETF   / sh.512890 红利低波ETF

与「双均线」的区别:
  双均线是两条均线交叉（短线 vs 长线），偏交易；
  Faber 是价格 vs 单条长均线 + 月度低频检查，偏资产配置的防守开关，
  换手极低，主要作用是熊市离场而非捕捉涨幅。
"""

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


class FaberTrendStrategy(Strategy):
    """Faber 趋势跟踪 — 价格站上长期均线则持有，跌破则持现金"""

    name = "资产趋势跟踪(Faber)"
    category = "趋势跟踪"
    description = "收盘价站上200日均线则持有、跌破则空仓, 月度检查(Faber战术资产配置, 论文夏普0.502)"

    def __init__(self, sma_days: int = 200, check_days: int = 21):
        """
        Args:
            sma_days:   长期均线周期，默认 200 个交易日 ≈ 10 个月
            check_days: 每隔多少个交易日检查一次，默认 21 ≈ 月度
        """
        super().__init__()
        self.sma_days = sma_days
        self.check_days = check_days
        self._in_position: dict[str, bool] = {}
        self._bars_seen: dict[str, int] = {}

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        sym = bar.symbol
        self._bars_seen[sym] = self._bars_seen.get(sym, 0) + 1
        self._in_position.setdefault(sym, False)

        # 月度检查，中途不动作（低换手是这个策略的核心特征）
        if self._bars_seen[sym] % self.check_days != 0:
            return None

        ma = self.sma(sym, self.sma_days)
        if ma is None:
            return None

        if bar.close > ma and not self._in_position[sym]:
            self._in_position[sym] = True
            return self._bid(bar)

        if bar.close <= ma and self._in_position[sym]:
            self._in_position[sym] = False
            return self._ask(bar)

        return None
