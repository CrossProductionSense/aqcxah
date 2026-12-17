"""
月末效应 (Turn of the Month) — McConnell & Xu (2008)

论文: Equity Returns at the Turn of the Month
      https://papers.ssrn.com/sol3/papers.cfm?abstract_id=917884
原始夏普: 0.305 (波动率 7.2%)

原始规则:
  在月末前 1 个交易日的收盘buy入指数 ETF，
  在新月第 3 个交易日的收盘卖出。其余时间持有现金。

为什么有效:
  月度资金流的节奏——工资发放与养老金/定投计划的申购集中在月末月初，
  机构的月度考核与再平衡也压在这个窗口。研究发现股票指数的全部正收益
  几乎都集中在这 4 个交易日里，其余交易日合计接近零收益。
  A 股同样存在月末资金面季节性（月末银行考核、季末流动性紧张），值得实测。

本次移植的偏离:
  1. 「月末前 1 个交易日」用**日历工作日**推算，不含 A 股法定节假日
     （引擎在收到 bar 时无法知道下一个交易日是哪天，用未来交易日历会构成前视偏差）。
     因此用「距本月最后一个工作日还有几个工作日」来判断，遇到节假日会有 1-2 天偏移。
     用 buy_before 参数可以把买入窗口放宽，避免恰好落在节假日而整月踏空。
  2. 只做多/持现金，与原策略一致，无空头腿。

适用标的:
  指数 ETF，如 sh.510300 沪深300ETF、sh.510050 上证50ETF（传 lot_size=1）。
  不适合单只个股——这是资金面的市场级效应。
"""

import calendar
from datetime import date, timedelta

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


def _business_days_to_month_end(d: date) -> int:
    """
    今天距离本月最后一个工作日还有几个工作日。
    0 = 今天就是本月最后一个工作日，1 = 还差 1 个工作日。

    只用日历推算，不查询任何未来行情数据，因此无前视偏差。
    """
    last_dom = calendar.monthrange(d.year, d.month)[1]
    end = date(d.year, d.month, last_dom)
    # 把月末回退到最后一个工作日
    while end.weekday() >= 5:
        end -= timedelta(days=1)

    if d >= end:
        return 0

    count = 0
    cur = d
    while cur < end:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            count += 1
    return count


class TurnOfMonthStrategy(Strategy):
    """月末效应 — 月末前买入，新月第N个交易日卖出"""

    name = "月末效应"
    category = "日历效应"
    description = "月末前1个交易日买入、新月第3个交易日卖出(月度资金流季节性, 论文夏普0.305)"

    def __init__(self, buy_before: int = 1, sell_day: int = 3):
        """
        Args:
            buy_before: 月末前几个工作日买入，默认 1。
                        调大可放宽买入窗口，降低撞上节假日而整月踏空的概率。
            sell_day:   新月第几个交易日卖出，默认 3
        """
        super().__init__()
        self.buy_before = buy_before
        self.sell_day = sell_day
        # 逐标的独立维护状态
        self._in_position: dict[str, bool] = {}
        self._cur_month: dict[str, tuple] = {}
        self._month_bar_count: dict[str, int] = {}
        self._buy_month: dict[str, tuple] = {}

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        sym = bar.symbol
        d = bar.timestamp.date() if hasattr(bar.timestamp, 'date') else bar.timestamp
        ym = (d.year, d.month)

        # 跨月 → 重置当月交易日计数
        if self._cur_month.get(sym) != ym:
            self._cur_month[sym] = ym
            self._month_bar_count[sym] = 0
        self._month_bar_count[sym] += 1

        self._in_position.setdefault(sym, False)

        # ── 卖出：进入新的月份后的第 sell_day 个交易日 ──
        if self._in_position[sym]:
            if (self._buy_month.get(sym) != ym
                    and self._month_bar_count[sym] >= self.sell_day):
                self._in_position[sym] = False
                return self._ask(bar)
            return None

        # ── 买入：距本月最后一个工作日不足 buy_before 个工作日 ──
        if _business_days_to_month_end(d) <= self.buy_before:
            self._in_position[sym] = True
            self._buy_month[sym] = ym
            return self._bid(bar)

        return None
