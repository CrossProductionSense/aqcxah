# free signals: https://194-242-56-10.sslip.io/m/gh
"""
残差动量因子 — Blitz, Huij & Martens (2011)

论文: Residual Momentum
      https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2319861
原始夏普: 0.24 (波动率 9.7%, 月度调仓)

原始规则:
  每月对所有股票用过去 36 个月数据、以 Fama-French 三因子为自变量做回归，取残差收益。
  按「过去 12 个月（剔除最近 1 个月）的残差累计收益 ÷ 同期残差标准差」排名，
  做多最高十分位、做空最低十分位，等权、月度调仓。

为什么值得做（相对裸动量）:
  裸动量赚的钱里混着大量的风格/行业 Beta 暴露——涨得多的股票往往只是
  因为它所在的板块在涨。剔除掉对市场的回归成分后剩下的「残差动量」，
  是真正属于个股自身的动量，波动率显著更低（论文里 9.7% vs 裸动量的 21.8%），
  在动量崩溃（momentum crash）时回撤也小得多。

本次移植的偏离（重要）:
  1. 只做多，不做空最低十分位——引擎不支持做空，实测夏普不会等于论文值。
  2. **单因子回归代替三因子**：本项目没有 Fama-French 因子数据（SMB/HML 需要
     全市场账面市值比与规模分组构建），因此退化为对基准指数的 CAPM 单因子回归，
     只剔除市场 Beta，不剔除规模和价值暴露。
  3. 回归窗口用 252 日而非论文的 36 个月——引擎的价格 deque 上限是 400 根 bar。

使用要求:
  回测的 DataFrame 必须**包含基准指数**（默认 sh.000300），指数自动排除出选股池。
  回测时传 position_percent=1/top_k。
"""

import numpy as np
from .cross_sectional import CrossSectionalStrategy


class ResidualMomentumStrategy(CrossSectionalStrategy):
    """残差动量选股 — 剔除市场Beta后的个股自身动量"""

    name = "残差动量因子"
    category = "截面Alpha"
    description = "对指数回归剔除Beta后, 买残差动量最强的TopN(Blitz-Huij-Martens, 论文夏普0.24)"

    def __init__(
        self,
        top_k: int = 10,
        lookback_days: int = 252,
        skip_days: int = 21,
        rebalance_days: int = 21,
        index_symbol: str = "sh.000300",
    ):
        """
        Args:
            top_k:          持仓只数
            lookback_days:  动量窗口，默认 252 ≈ 12 个月
            skip_days:      跳过最近 N 日，默认 21 ≈ 1 个月（避开短期反转）
            rebalance_days: 调仓间隔，默认 21 ≈ 月度
            index_symbol:   回归基准，必须在回测数据里
        """
        super().__init__(
            top_k=top_k,
            rebalance_days=rebalance_days,
            min_history=lookback_days + skip_days,
        )
        self.lookback_days = lookback_days
        self.skip_days = skip_days
        self.index_symbol = index_symbol
        self.exclude_symbols = {index_symbol}

    def _score_stock(self, symbol):
        if symbol not in self._price_history or self.index_symbol not in self._price_history:
            return None

        n = self.lookback_days + self.skip_days
        sp = list(self._price_history[symbol])
        ip = list(self._price_history[self.index_symbol])
        if len(sp) < n + 1 or len(ip) < n + 1:
            return None

        s = np.asarray(sp[-(n + 1):], dtype=float)
        i = np.asarray(ip[-(n + 1):], dtype=float)
        if np.any(s[:-1] <= 0) or np.any(i[:-1] <= 0):
            return None

        r_stock = np.diff(s) / s[:-1]
        r_index = np.diff(i) / i[:-1]

        # OLS 单因子回归: r_stock = alpha + beta * r_index + residual
        var_i = np.var(r_index)
        if var_i < 1e-12:
            return None
        beta = np.cov(r_stock, r_index, ddof=0)[0, 1] / var_i
        alpha = r_stock.mean() - beta * r_index.mean()
        residual = r_stock - (alpha + beta * r_index)

        # 剔除最近 skip_days 的残差（避开短期反转）
        window = residual[:-self.skip_days] if self.skip_days > 0 else residual
        if len(window) < 2:
            return None

        sd = np.std(window, ddof=1)
        if sd < 1e-12:
            return None

        # 累计残差收益 ÷ 残差波动，做信息比率式的标准化
        return float(window.sum() / sd)
