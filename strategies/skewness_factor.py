# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
偏度因子 — Fernandez-Perez, Frijns, Fuertes & Miffre (2018)

论文: The Skewness of Commodity Futures Returns
      https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2671165
原始夏普: 0.482 (波动率 17.7%, 月度调仓)

原始规则:
  投资域是 27 个商品期货。每月用过去 12 个月的日收益率计算三阶矩（偏度），
  按偏度分成五组，做多偏度最低的 20%、做空偏度最高的 20%，等权、月度调仓。

为什么在 A 股同样值得试:
  这是「彩票偏好」(lottery preference) 异象的一种表达——
  投资者天然愿意为「小概率暴涨」的资产多付钱（正偏度 = 右尾长 = 像买彩票），
  于是高正偏度资产被系统性高估、后续收益偏低；负偏度资产被冷落、反而更便宜。
  A 股散户占比高、追题材炒作的行为特征明显，这个溢价理论上应当更强。

本次移植的偏离（重要）:
  1. 商品期货 → A 股股票。因子逻辑（彩票偏好）不依赖商品特性，可迁移，
     但论文夏普 0.482 是商品市场的结果，**不能直接套用到 A 股预期**。
  2. 只做多低偏度组，不做空高偏度组——引擎不支持做空。
  3. 分五组取最低 20% → 直接取偏度最低的 TopN。

回测时传 position_percent=1/top_k。
"""

import numpy as np
from .cross_sectional import CrossSectionalStrategy


class SkewnessFactorStrategy(CrossSectionalStrategy):
    """偏度因子选股 — 买收益率分布偏度最低的 TopN"""

    name = "偏度因子"
    category = "截面Alpha"
    description = "买入过去12个月日收益偏度最低的TopN(彩票偏好异象, 论文夏普0.482)"

    def __init__(self, top_k: int = 10, skew_days: int = 252, rebalance_days: int = 21,
                 index_symbol: str = "sh.000300"):
        """
        Args:
            top_k:          持仓只数
            skew_days:      偏度计算窗口，默认 252 个交易日 ≈ 12 个月
            rebalance_days: 调仓间隔，默认 21 ≈ 月度
            index_symbol:   需排除出选股池的基准指数（回测数据里常含指数，勿选它）
        """
        super().__init__(top_k=top_k, rebalance_days=rebalance_days, min_history=skew_days)
        self.skew_days = skew_days
        self.exclude_symbols = {index_symbol}

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        if len(prices) < self.skew_days + 1:
            return None

        p = np.asarray(prices[-(self.skew_days + 1):], dtype=float)
        if np.any(p[:-1] <= 0):
            return None

        rets = np.diff(p) / p[:-1]
        sd = np.std(rets, ddof=1)
        if sd < 1e-12:
            return None

        # 三阶矩标准化 = 偏度
        skew = np.mean(((rets - rets.mean()) / sd) ** 3)
        if not np.isfinite(skew):
            return None

        return float(-skew)  # 偏度越低得分越高
