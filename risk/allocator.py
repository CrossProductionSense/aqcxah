# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
资金分配 — 1000万怎么分给多个策略？

三种方法:
  EqualAllocator      — 等权 (基准)
  InvVolAllocator     — 波动率倒数加权 (最稳健)
  MaxSharpeAllocator  — Markowitz 最优 Sharpe (理论最优)

核心认知:
  - 等权是基准，任何优化必须比等权好才有意义
  - 波动率倒数 = 让每个策略贡献相同的波动，鲁棒性最好
  - Markowitz 容易过拟合：过去协方差 ≠ 未来协方差
"""

from abc import ABC, abstractmethod
import numpy as np
import pandas as pd


class Allocator(ABC):
    """资金分配器抽象基类"""

    @abstractmethod
    def allocate(
        self,
        daily_returns: dict[str, np.ndarray],
        capital: float,
    ) -> dict[str, float]:
        """
        Args:
            daily_returns: {策略名: 日收益率 array}
            capital:       总资金

        Returns:
            {策略名: 分配金额}
        """
        ...


class EqualAllocator(Allocator):
    """等权分配 — 每个策略分一样多"""

    def allocate(
        self,
        daily_returns: dict[str, np.ndarray],
        capital: float,
    ) -> dict[str, float]:
        n = len(daily_returns)
        if n == 0:
            return {}
        return {name: capital / n for name in daily_returns}


class InvVolAllocator(Allocator):
    """
    波动率倒数加权

    高波动策略分少 → 每个策略对组合贡献相同的波动
    weight_i = (1/vol_i) / sum(1/vol_j)
    """

    def allocate(
        self,
        daily_returns: dict[str, np.ndarray],
        capital: float,
    ) -> dict[str, float]:
        vols = {}
        for name, rets in daily_returns.items():
            if len(rets) < 2:
                vols[name] = 1.0
            else:
                vol = np.std(rets, ddof=1)
                vols[name] = max(vol, 0.001)  # 防除零

        inv_vols = {n: 1.0 / v for n, v in vols.items()}
        total = sum(inv_vols.values())
        if total == 0:
            n = len(daily_returns)
            return {name: capital / n for name in daily_returns}

        return {n: capital * (iv / total) for n, iv in inv_vols.items()}


class MaxSharpeAllocator(Allocator):
    """
    Markowitz 均值-方差优化 — 最大化 Sharpe Ratio

    找到权重 w 使:
      max  (w'r - rf) / sqrt(w'Σw)
      s.t. Σw = 1, w ≥ 0

    注意（2026-09-11 修正）:
      - `lookback` 此前是**死参数**（定义了却从未使用），已改为真正生效：
        协方差/均值只用最近 `lookback` 个观测估计。
      - 随机网格搜索此前**未设种子**，同一输入每次跑出的权重都不同 ——
        对研究系统是不可复现的硬伤。现默认 `seed=42`，可用 seed=None 恢复随机。
      - 「滚动分配」由调用方（StrategyCombiner）负责：它只把 t 之前的收益传进来。
        本 allocator 自身不感知时间，只做「给定历史样本的最优权重」。
    """

    def __init__(self, risk_free: float = 0.025, lookback: int = 252,
                 seed: int | None = 42, n_search: int = 5000):
        """
        Args:
            risk_free: 无风险利率（年化）
            lookback:  用于估计均值/协方差的最大回看天数
            seed:      随机搜索种子（None = 每次不同，不推荐用于研究）
            n_search:  随机搜索次数
        """
        self.risk_free = risk_free
        self.lookback = lookback
        self.seed = seed
        self.n_search = n_search

    def allocate(
        self,
        daily_returns: dict[str, np.ndarray],
        capital: float,
    ) -> dict[str, float]:
        names = list(daily_returns.keys())
        n = len(names)
        if n <= 1:
            return {} if n == 0 else {names[0]: capital}

        # 对齐所有收益序列到相同长度，并截断到 lookback 窗口
        min_len = min(len(r) for r in daily_returns.values())
        use = min(min_len, self.lookback) if self.lookback else min_len
        if use < 2:
            # 样本不足以估计协方差 → 退化为等权
            return {name: capital / n for name in names}

        ret_matrix = np.array([daily_returns[name][-use:] for name in names])
        # shape: (n_strategies, use)

        # 平均收益（年化）
        mu = np.mean(ret_matrix, axis=1) * 252

        # 协方差矩阵（年化）
        sigma = np.cov(ret_matrix) * 252
        sigma = np.atleast_2d(sigma)

        # 随机网格搜索找最优权重（简单粗暴，避免 scipy 依赖）
        rng = np.random.default_rng(self.seed)
        best_sharpe = -np.inf
        best_weights = np.ones(n) / n

        for _ in range(self.n_search):
            w = rng.random(n)
            w = w / w.sum()
            port_ret = float(np.dot(w, mu))
            port_vol = float(np.sqrt(np.dot(w.T, np.dot(sigma, w))))
            if port_vol > 0:
                sharpe = (port_ret - self.risk_free) / port_vol
                if sharpe > best_sharpe:
                    best_sharpe = sharpe
                    best_weights = w

        return {names[i]: capital * float(best_weights[i]) for i in range(n)}
