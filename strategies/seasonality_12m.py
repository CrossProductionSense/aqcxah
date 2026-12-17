# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
12 月周期截面效应 — Heston & Sadka (2008)

论文: Seasonality in the Cross-Section of Stock Returns
      https://papers.ssrn.com/sol3/papers.cfm?abstract_id=687022
原始夏普: 0.34 (波动率 43.7%, 月度调仓)

原始规则:
  投资域为 NYSE / AMEX 市值前 30% 的股票。每月按「一年前同一个月的收益率」
  把股票分成十组，做多赢家组、做空输家组，等权、月度调仓。

为什么会有这种效应:
  个股收益存在年度周期性——同一只股票在每年的同一个月倾向重复相对强弱。
  可能的解释包括财报节奏、分红除权时点、行业的季节性需求、
  以及机构的年度调仓惯例。这是一个纯统计规律，缺乏强因果解释，
  论文自己的波动率也高达 43.7%，属于**高风险高不确定性**的一类。

本次移植的偏离（重要）:
  1. 只做多赢家组，不做空输家组——引擎不支持做空。
  2. 用交易日近似日历月：「一年前的那个月」取
     [-(252+21), -252] 这段窗口的收益率，而非严格按自然月对齐。
  3. 需要至少 273 根 bar 的历史（约 13 个月）才会开始产生信号，
     回测区间太短会一笔都不交易。

风险提示:
  这是本次移植的 8 个策略里学理基础最弱、波动率最高的一个，
  建议只做小仓位验证，不要作为主力策略。

回测时传 position_percent=1/top_k。
"""

import numpy as np
from .cross_sectional import CrossSectionalStrategy


class Seasonality12MStrategy(CrossSectionalStrategy):
    """12月周期截面 — 买一年前同期表现最好的 TopN"""

    name = "12月周期截面"
    category = "截面Alpha"
    description = "买入一年前同一个月涨幅最大的TopN(Heston-Sadka季节性效应, 论文夏普0.34)"

    def __init__(self, top_k: int = 10, year_days: int = 252,
                 month_days: int = 21, rebalance_days: int = 21,
                 index_symbol: str = "sh.000300"):
        """
        Args:
            top_k:          持仓只数
            year_days:      回溯一年的交易日数，默认 252
            month_days:     一个月的交易日数，默认 21
            rebalance_days: 调仓间隔，默认 21 ≈ 月度
            index_symbol:   需排除出选股池的基准指数（回测数据里常含指数，勿选它）
        """
        super().__init__(
            top_k=top_k,
            rebalance_days=rebalance_days,
            min_history=year_days + month_days,
        )
        self.year_days = year_days
        self.month_days = month_days
        self.exclude_symbols = {index_symbol}

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        need = self.year_days + self.month_days + 1
        if len(prices) < need:
            return None

        p = np.asarray(prices, dtype=float)

        # 一年前那个月的区间收益：从 (252+21) 天前 到 252 天前
        start = p[-(self.year_days + self.month_days) - 1]
        end = p[-self.year_days - 1]
        if start <= 0:
            return None

        return float(end / start - 1)  # 当时涨得越多得分越高
