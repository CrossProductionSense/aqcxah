# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
纯价格截面因子策略 — 低波动 / 短期反转 / 动量

三个经典学术因子，全部只依赖历史价格，无需额外数据源。

学术依据:
  低波动因子: 低波动股票长期跑赢高波动（低波动异象，夏普0.717）
  短期反转:   过去1周跌最多的，下周倾向反弹（反转效应，夏普0.816）
  动量因子:   过去N月涨最多的，倾向继续涨（动量效应）
"""

import numpy as np
from .cross_sectional import CrossSectionalStrategy


class LowVolatilityStrategy(CrossSectionalStrategy):
    """低波动因子选股 — 买波动率最低的股票"""

    name = "低波动因子"
    category = "截面Alpha"
    description = "买入波动率最低的TopN股票(低波动异象, 学术夏普0.717)"

    def __init__(self, top_k=10, vol_days=60, rebalance_days=20):
        super().__init__(top_k=top_k, rebalance_days=rebalance_days, min_history=vol_days)
        self.vol_days = vol_days

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        if len(prices) < self.vol_days + 1:
            return None
        p = np.array(prices[-self.vol_days:])
        rets = np.diff(p) / p[:-1]
        vol = np.std(rets, ddof=1) if len(rets) > 1 else 0
        return float(-vol)  # 低波动得分高


class ShortReversalStrategy(CrossSectionalStrategy):
    """短期反转因子选股 — 买过去一周跌最多的"""

    name = "短期反转因子"
    category = "截面Alpha"
    description = "买入过去一周跌幅最大的TopN股票(反转效应, 学术夏普0.816)"

    def __init__(self, top_k=10, reversal_days=5, rebalance_days=5):
        super().__init__(top_k=top_k, rebalance_days=rebalance_days, min_history=reversal_days)
        self.reversal_days = reversal_days

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        if len(prices) < self.reversal_days + 1:
            return None
        p = np.array(prices)
        ret = p[-1] / p[-self.reversal_days - 1] - 1
        return float(-ret)  # 跌得越多得分越高（赌反转）


class MomentumStrategy(CrossSectionalStrategy):
    """动量因子选股 — 买过去N月涨最多的"""

    name = "动量因子"
    category = "截面Alpha"
    description = "买入过去N月涨幅最大的TopN股票(动量效应)"

    def __init__(self, top_k=10, momentum_days=120, skip_days=20, rebalance_days=20):
        super().__init__(top_k=top_k, rebalance_days=rebalance_days, min_history=momentum_days)
        self.momentum_days = momentum_days
        self.skip_days = skip_days  # 跳过最近N天(避免短期反转干扰)

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        if len(prices) < self.momentum_days + 1:
            return None
        p = np.array(prices)
        # 动量 = 从 N 天前到 skip 天前的收益
        ret = p[-self.skip_days - 1] / p[-self.momentum_days - 1] - 1
        return float(ret)
