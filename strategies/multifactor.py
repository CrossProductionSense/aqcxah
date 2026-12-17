# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
多因子选股策略 — 综合截面 Alpha（基于 CrossSectionalStrategy 基类）

综合 3 个纯价格因子:
  1. 动量因子: 过去 M 日收益率（强者恒强）
  2. 反转因子: 过去 S 日收益率取负（超跌反弹）
  3. 波动率因子: 过去 V 日波动率取负（低波溢价）
"""

import numpy as np
from .cross_sectional import CrossSectionalStrategy


class MultiFactorStrategy(CrossSectionalStrategy):
    """多因子综合截面选股"""

    name = "多因子选股"
    category = "截面Alpha"
    description = "动量+反转+低波三因子综合打分, 定期调仓选TopN"

    def __init__(
        self,
        top_k: int = 10,
        momentum_days: int = 60,
        reversal_days: int = 5,
        vol_days: int = 60,
        rebalance_days: int = 20,
    ):
        super().__init__(top_k=top_k, rebalance_days=rebalance_days,
                         min_history=max(momentum_days, vol_days))
        self.momentum_days = momentum_days
        self.reversal_days = reversal_days
        self.vol_days = vol_days

    def _score_stock(self, symbol: str) -> float | None:
        prices = list(self._price_history[symbol])
        min_len = max(self.momentum_days, self.vol_days, self.reversal_days)
        if len(prices) < min_len + 1:
            return None

        p = np.array(prices)

        # 1. 动量因子
        mom = (p[-1] / p[-self.momentum_days - 1] - 1) if len(p) > self.momentum_days else 0

        # 2. 反转因子
        rev = -(p[-1] / p[-self.reversal_days - 1] - 1) if len(p) > self.reversal_days else 0

        # 3. 波动率因子（取负，低波加分）
        recent = p[-self.vol_days:]
        rets = np.diff(recent) / recent[:-1]
        vol = np.std(rets, ddof=1) if len(rets) > 1 else 0
        vol_score = -vol * 100

        return float(0.5 * mom + 0.3 * rev + 0.2 * vol_score)
