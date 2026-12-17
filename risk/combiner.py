"""
多策略组合引擎 — 把多个独立的策略净值合并成组合净值

输入:
  多个策略在同一个数据集上跑的结果（各自的日净值序列）

输出:
  按分配方案加权合并后的组合净值 + BacktestReport

原理:
  1. 每个策略独立回测 → 获取各策略日净值序列
  2. 按交易日对齐（取交集）
  3. **在每个再平衡日，仅用该日之前的收益决定权重**，再应用到其后区间
  4. 按滚动权重合并日收益率 → 组合净值
  5. 生成绩效报告

── 防前视修复（2026-09-11）──
原实现存在两处缺陷：

  ① **组合层全样本前视**：先把整段回测的全部日收益一次性喂给 allocator 定出
     *一个固定权重*，再把这个权重乘回整段收益。等于「2018 年那一段的组合权重，
     是用 2025 年的数据算出来的」。虽然 allocator.py 的注释写着「过去协方差 ≠
     未来协方差」，实现连「过去」都没做到。
  ② **净值日期轴用日历日**：`first_date + pd.Timedelta(days=i)` 是日历日步进，
     导致组合净值横轴与单策略净值、与基准指数对不齐（周末节假日被当成有收益的日）。

现改为：
  - 滚动分配：第 t 日只用 `R[:t]`（严格早于 t）估计权重，信息不足时退化为等权
    （等权是「无信息先验」，也是 allocator.py 自己认定的基准）
  - 净值横轴改用对齐后的**真实交易日索引**（取自各策略 nav_history）

不可回退：旧行为是前视缺陷而非可选口径，故不提供开关。
"""

import numpy as np
import pandas as pd

from backtest.engine import BacktestEngine
from backtest.analytics import generate_report, BacktestReport
from .allocator import Allocator, InvVolAllocator


class StrategyCombiner:
    """
    多策略组合引擎（滚动分配，防前视）

    用法:
        combiner = StrategyCombiner(
            strategies={
                "DualMA": DualMAStrategy(5, 20),
                "Turtle": TurtleStrategy(20, 10),
                "RSRS":   RSRSStrategy(18, 0.5, -0.5),
            },
            allocator=InvVolAllocator(),
            rebalance_days=21,
        )
        report = combiner.run(df_csi)
    """

    def __init__(
        self,
        strategies: dict[str, object],
        allocator: Allocator | None = None,
        initial_cash: float = 1_000_000,
        slippage: float = 0.001,
        commission_rate: float = 0.0003,
        rebalance_days: int = 21,
        min_alloc_history: int = 20,
    ):
        """
        Args:
            strategies:        {策略名: 策略实例}
            allocator:         资金分配器 (默认 InvVol)
            initial_cash:      总初始资金
            slippage:          滑点
            commission_rate:   手续费率
            rebalance_days:    权重再平衡周期（交易日）。默认 21 ≈ 月度，
                               与 baselines 的再平衡周期保持一致口径。
            min_alloc_history: 首次启用 allocator 所需的最少历史交易日数；
                               不足时按等权分配（无信息先验，避免用噪声定权重）。
        """
        if rebalance_days < 1:
            raise ValueError(f"rebalance_days 必须 >= 1，得到 {rebalance_days}")
        if min_alloc_history < 1:
            raise ValueError(f"min_alloc_history 必须 >= 1，得到 {min_alloc_history}")

        self.strategies = strategies
        self.allocator = allocator or InvVolAllocator()
        self.initial_cash = initial_cash
        self.slippage = slippage
        self.commission_rate = commission_rate
        self.rebalance_days = rebalance_days
        self.min_alloc_history = min_alloc_history

        # 存储中间结果
        self.individual_reports: dict[str, BacktestReport] = {}
        self.daily_returns: dict[str, np.ndarray] = {}
        self.aligned_returns: pd.DataFrame = pd.DataFrame()
        self.combined_nav: list[tuple] = []
        self.weights: dict[str, float] = {}          # 最近一期权重
        self.weights_history: list[tuple] = []       # [(日期, {策略: 权重}), ...]
        self.n_rebalances: int = 0

    # ── 主流程 ──

    def run(self, df: pd.DataFrame) -> BacktestReport:
        """执行多策略组合回测（滚动分配，无前视）"""
        print("=" * 50)
        print("多策略组合回测（滚动分配，防前视）")
        print("=" * 50)

        # ── Step 1: 每个策略独立回测，收集带日期的净值序列 ──
        navs_by_name: dict[str, pd.Series] = {}
        for name, strategy in self.strategies.items():
            engine = BacktestEngine(
                df=df,
                strategy=strategy,
                initial_cash=self.initial_cash,
                slippage=self.slippage,
                commission_rate=self.commission_rate,
            )
            report = engine.run()
            self.individual_reports[name] = report

            if len(report.nav_history) > 1:
                idx = pd.DatetimeIndex(
                    [pd.Timestamp(t) for t, _ in report.nav_history]
                )
                s = pd.Series(
                    [float(v) for _, v in report.nav_history], index=idx
                )
                # 同一交易日多行 → 保留最后一条；再按时间排序
                s = s[~s.index.duplicated(keep="last")].sort_index()
                navs_by_name[name] = s

            print(f"  {name:12s} return={report.total_return*100:6.2f}%  "
                  f"sharpe={report.sharpe_ratio:6.3f}  MDD={report.max_drawdown*100:6.2f}%")

        if len(navs_by_name) < 1:
            return BacktestReport()

        # ── Step 2: 按交易日对齐（取交集，避免不同策略日期错位）──
        nav_df = pd.DataFrame(navs_by_name).sort_index().dropna(how="any")
        if len(nav_df) < 3:
            print("  ⚠ 对齐后交易日不足（<3），无法构建组合")
            return BacktestReport()

        dropped = len(pd.DataFrame(navs_by_name)) - len(nav_df)
        if dropped > 0:
            print(f"  对齐：共同交易日 {len(nav_df)} 天（丢弃 {dropped} 天非共同日）")

        rets_df = nav_df.pct_change().iloc[1:]
        self.aligned_returns = rets_df
        self.daily_returns = {c: rets_df[c].to_numpy() for c in rets_df.columns}

        # ── Step 3: 滚动分配 + 合并收益（核心防前视逻辑）──
        combined, w_hist = self._roll_allocate(rets_df)

        # ── Step 4: 组合净值（真实交易日横轴）──
        cum = np.cumprod(1.0 + combined)
        nav_hist: list[tuple] = [(nav_df.index[0], float(self.initial_cash))]
        nav_hist += [
            (d, float(self.initial_cash * cum[i]))
            for i, d in enumerate(rets_df.index)
        ]
        self.combined_nav = nav_hist
        self.weights_history = w_hist

        # ── Step 5: 生成组合报告 ──
        report = generate_report(
            nav_history=nav_hist,
            trades=self._merge_trades(),
            initial_cash=self.initial_cash,
        )

        last_w = self.weights_history[-1][1] if self.weights_history else {}
        print(f"\n  再平衡次数: {self.n_rebalances}（周期 {self.rebalance_days} 交易日，"
              f"首次启用历史 {self.min_alloc_history} 天）")
        if last_w:
            self.weights = {n: v * self.initial_cash for n, v in last_w.items()}
            print("  末次权重: " + "  ".join(f"{n}={v:.1%}" for n, v in last_w.items()))
        print(f"\n  组合:  return={report.total_return*100:.2f}%  "
              f"sharpe={report.sharpe_ratio:.3f}  MDD={report.max_drawdown*100:.2f}%")

        return report

    def _roll_allocate(
        self, rets_df: pd.DataFrame
    ) -> tuple[np.ndarray, list[tuple]]:
        """
        Rolling 权重分配 —— 防前视的核心。

        在再平衡日 t：只用 `R[:t]`（严格早于 t 的收益）估计权重，应用到第 t 日
        及其后，直到下一个再平衡日。第 t 日之前无历史可依时按等权。

        Returns:
            (combined_returns, [(日期, {策略: 权重}), ...])
        """
        cols = list(rets_df.columns)
        R = rets_df.to_numpy(dtype=float)
        T, S = R.shape

        w = np.full(S, 1.0 / S, dtype=float)   # 等权：无信息先验
        combined = np.zeros(T)
        w_hist: list[tuple] = [(rets_df.index[0], dict(zip(cols, w)))]
        self.n_rebalances = 0

        for t in range(T):
            due = (t >= self.min_alloc_history
                   and (t - self.min_alloc_history) % self.rebalance_days == 0)
            if due:
                # 严格截断到 t 之前 —— 绝不把第 t 日及其后的收益喂给 allocator
                hist = {cols[j]: R[:t, j] for j in range(S)}
                alloc = self.allocator.allocate(hist, 1.0)
                new_w = np.array([float(alloc.get(c, 0.0)) for c in cols])
                total = new_w.sum()
                if np.isfinite(total) and total > 0:
                    w = new_w / total
                    self.n_rebalances += 1
                    w_hist.append((rets_df.index[t], dict(zip(cols, w))))
            combined[t] = float(w @ R[t])

        return combined, w_hist

    def _merge_trades(self) -> list[dict]:
        """合并所有策略的交易记录"""
        # 简化：策略本身不导出交易列表，我们通过 on_bar 信号来记录
        return []

    # ── 查询接口 ──

    def get_correlation_matrix(self) -> pd.DataFrame:
        """策略日收益相关性矩阵（基于对齐后的共同交易日）"""
        if self.aligned_returns.empty or self.aligned_returns.shape[1] < 2:
            return pd.DataFrame()
        return self.aligned_returns.corr()

    def get_weights_history(self) -> pd.DataFrame:
        """权重随时间的变化表（index=再平衡日, columns=策略）"""
        if not self.weights_history:
            return pd.DataFrame()
        df = pd.DataFrame(
            [w for _, w in self.weights_history],
            index=pd.DatetimeIndex([d for d, _ in self.weights_history]),
        )
        return df

    def individual_sharpes(self) -> dict[str, float]:
        """各策略的 Sharpe"""
        return {n: r.sharpe_ratio for n, r in self.individual_reports.items()}
