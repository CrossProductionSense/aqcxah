# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
BAB 低 Beta 因子 — Frazzini & Pedersen (2014)

论文: Betting Against Beta, Journal of Financial Economics
      https://pages.stern.nyu.edu/~lpederse/papers/BettingAgainstBeta.pdf
原始夏普: 0.594 (波动率 18.9%, 月度调仓)

原始规则:
  对全市场股票用 1 年滚动窗口估计相对市场指数的 Beta，按 Beta 升序排名，
  分成低 Beta 与高 Beta 两组，两组各自缩放到 Beta=1，
  做多低 Beta 组、做空高 Beta 组，构成零成本零 Beta 组合，月度调仓。

为什么有效:
  受杠杆约束的投资者（公募、养老金）为了追求高收益只能去买高 Beta 股票，
  把高 Beta 股推贵、低 Beta 股压便宜。低 Beta 组的风险调整后收益因此长期占优。

本次移植的偏离（重要）:
  1. 只做多低 Beta 组，不做空高 Beta 组——引擎不支持做空。
     原策略的核心是「零 Beta 对冲」，去掉空头腿后就变成了单纯的低波动/防御风格暴露，
     实测夏普不会等于论文的 0.594，且会带上完整的市场 Beta 敞口。
  2. 不做 Beta 缩放（原文把两组都 rescale 到 Beta=1），引擎无杠杆概念。

Beta 的算法直接复用引擎已有的 QMT 指标:
  backtest/strategy.py 的 hsigma(symbol, index_symbol, period) ——
  半衰期加权的 OLS 回归斜率，比等权 OLS 更看重近期数据。

使用要求:
  回测的 DataFrame 必须**包含基准指数**（默认 sh.000300 沪深300），
  指数本身会被自动排除出选股池，只用来算 Beta。
  回测时传 position_percent=1/top_k。
"""

import numpy as np
from .cross_sectional import CrossSectionalStrategy


class BettingAgainstBetaStrategy(CrossSectionalStrategy):
    """BAB 低 Beta 因子选股 — 买 Beta 最低的 TopN"""

    name = "BAB低Beta因子"
    category = "截面Alpha"
    description = "买入相对沪深300 Beta最低的TopN股票(Frazzini-Pedersen, 论文夏普0.594)"

    def __init__(
        self,
        top_k: int = 10,
        beta_days: int = 252,
        rebalance_days: int = 21,
        index_symbol: str = "sh.000300",
    ):
        """
        Args:
            top_k:          持仓只数
            beta_days:      Beta 估计窗口，默认 252 个交易日 ≈ 1 年
            rebalance_days: 调仓间隔，默认 21 ≈ 月度
            index_symbol:   基准指数，必须在回测数据里
        """
        super().__init__(top_k=top_k, rebalance_days=rebalance_days, min_history=beta_days)
        self.beta_days = beta_days
        self.index_symbol = index_symbol
        # 指数只用于算 Beta，不参与选股
        self.exclude_symbols = {index_symbol}

    def _score_stock(self, symbol):
        beta = self.hsigma(symbol, self.index_symbol, self.beta_days)
        if beta is None or not np.isfinite(beta):
            return None
        return float(-beta)  # Beta 越低得分越高
