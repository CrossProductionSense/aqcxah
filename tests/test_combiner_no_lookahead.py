"""
多策略组合引擎前视测试 — 防「组合层全样本前视」

背景（2026-09-11 修复）:
  `risk/combiner.py` 原实现先把**整段回测**的全部日收益一次性喂给 allocator，
  定出*一个固定权重*，再把它乘回整段收益 —— 等于「2018 年那一段的组合权重，
  是用 2025 年的数据算出来的」。allocator.py 自己的注释写着「过去协方差 ≠
  未来协方差」，实现连「过去」都没做到。

  同时净值横轴用 `first_date + pd.Timedelta(days=i)`（日历日步进），
  与单策略净值、与基准指数对不齐。

本测试的两条核心不变量:
  1. **截断不变性**：把数据截断到 75% 重跑，cutoff 之前的权重序列必须逐条一致。
     若组合层偷看了未来，截断后权重就会变。
  2. **横轴是真实交易日**：组合净值日期必须全部落在输入的交易日集合内。
     日历日步进会产生周末/节假日，直接暴露。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from test_academic_strategies import _single  # noqa: E402
from backtest.strategy import DualMAStrategy  # noqa: E402
from strategies.bollinger import BollingerStrategy  # noqa: E402
from risk.combiner import StrategyCombiner  # noqa: E402
from risk.allocator import (  # noqa: E402
    EqualAllocator, InvVolAllocator, MaxSharpeAllocator,
)

REBALANCE_DAYS = 21
MIN_HISTORY = 20


def _mk(df, allocator=None):
    c = StrategyCombiner(
        strategies={
            "双均线": DualMAStrategy(5, 20),
            "布林带": BollingerStrategy(20, 2.0),
        },
        allocator=allocator or InvVolAllocator(),
        rebalance_days=REBALANCE_DAYS,
        min_alloc_history=MIN_HISTORY,
    )
    c.run(df)
    return c


# ── 1. 核心不变量：权重不依赖未来收益 ──

def test_weights_do_not_depend_on_future():
    """
    截断数据重跑，cutoff 之前的再平衡权重必须逐条一致。

    这条断言在旧实现下必然失败：旧实现用整段（含 cutoff 之后）的收益定权重，
    截断后权重就变了。
    """
    df = _single(days=800, seed=3)
    dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    cutoff = dates[int(len(dates) * 0.75)]

    full = _mk(df)
    trunc = _mk(df[df["date"] <= cutoff])

    w_full = full.get_weights_history()
    w_trunc = trunc.get_weights_history()
    assert len(w_full) >= 3 and len(w_trunc) >= 3, (
        f"再平衡次数太少（full={len(w_full)} trunc={len(w_trunc)}），测试无效"
    )

    common = [d for d in w_trunc.index if d <= cutoff and d in w_full.index]
    assert len(common) >= 3, f"cutoff 前共同再平衡点仅 {len(common)} 个"

    for d in common:
        for col in w_full.columns:
            a, b = float(w_full.loc[d, col]), float(w_trunc.loc[d, col])
            assert abs(a - b) < 1e-12, (
                f"前视偏差！再平衡日 {d.strftime('%Y-%m-%d')} 的策略「{col}」权重 "
                f"随未来数据改变：完整跑={a:.6f} 截断跑={b:.6f}"
            )

    print(f"  cutoff={cutoff.strftime('%Y-%m-%d')} 前 {len(common)} 个再平衡点权重逐条一致")
    print("✓ 组合权重不依赖未来收益")


# ── 2. 净值前缀同样不受未来影响 ──

def test_nav_prefix_matches_on_truncation():
    df = _single(days=800, seed=3)
    dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    cutoff = dates[int(len(dates) * 0.75)]

    full = _mk(df)
    trunc = _mk(df[df["date"] <= cutoff])

    nav_full = {pd.Timestamp(d): v for d, v in full.combined_nav}
    nav_trunc = {pd.Timestamp(d): v for d, v in trunc.combined_nav}
    common = [d for d in nav_trunc if d <= cutoff and d in nav_full]
    assert len(common) >= 100, f"共同净值点仅 {len(common)}"

    worst = max(abs(nav_full[d] - nav_trunc[d]) / nav_full[d] for d in common)
    assert worst < 1e-10, f"净值前缀不一致，最大相对偏差 {worst:.2e}"
    print(f"  {len(common)} 个净值点前缀一致，最大相对偏差 {worst:.2e}")
    print("✓ 组合净值前缀不依赖未来数据")


# ── 3. 横轴必须是真实交易日（旧实现用日历日） ──

def test_nav_axis_uses_real_trading_days():
    df = _single(days=800, seed=3)
    c = _mk(df)

    input_days = set(pd.DatetimeIndex(df["date"]).normalize())
    axis = pd.DatetimeIndex([pd.Timestamp(d) for d, _ in c.combined_nav]).normalize()

    assert axis.is_monotonic_increasing, "净值日期轴非单调递增"
    assert len(axis) == len(set(axis)), "净值日期轴有重复"

    stray = sorted(set(axis) - input_days)
    assert not stray, (
        f"组合净值横轴出现 {len(stray)} 个非交易日（旧实现用日历日步进的症状）："
        f"{[str(d.date()) for d in stray[:5]]}"
    )

    weekends = [d for d in axis if d.weekday() >= 5]
    assert not weekends, f"净值横轴含 {len(weekends)} 个周末日"
    print(f"  {len(axis)} 个净值日期全部落在输入交易日集合内，无周末/节假日")
    print("✓ 横轴使用真实交易日")


# ── 4. 权重只在再平衡日变化，且间隔正确 ──

def test_weights_change_only_at_rebalance():
    df = _single(days=800, seed=3)
    c = _mk(df)
    wh = c.get_weights_history()

    assert len(wh) == c.n_rebalances + 1, (
        f"权重记录数 {len(wh)} != 再平衡次数+1 {c.n_rebalances + 1}"
    )

    pos = {d: i for i, d in enumerate(c.aligned_returns.index)}
    idxs = [pos[d] for d in wh.index]
    deltas = [b - a for a, b in zip(idxs[:-1], idxs[1:])]
    assert deltas, "只有一个权重点，无间隔可验"
    # 首个再平衡点位于 min_alloc_history，之后每 rebalance_days 一次。
    # 因首点索引 = min_alloc_history，第一个 delta 可能不足 rebalance_days，
    # 从第二个 delta 起必须严格等于 rebalance_days。
    if len(deltas) > 1:
        assert all(d == REBALANCE_DAYS for d in deltas[1:]), (
            f"再平衡间隔异常: {deltas}（期望除首个外均为 {REBALANCE_DAYS}）"
        )
    print(f"  再平衡 {c.n_rebalances} 次，间隔 {deltas[:4]}... （周期 {REBALANCE_DAYS}）")
    print("✓ 权重仅在再平衡日变化且间隔正确")


# ── 5. 历史不足时退化为等权 ──

def test_allocator_sees_only_past_data():
    """
    最有力的断言：用探针 allocator 记录**每次被调用时收到的历史长度**。

    若组合层有前视，allocator 会收到包含未来数据的序列（长度 = 全样本）；
    若正确，第 k 次调用收到的长度应恰为 `min_alloc_history + k*rebalance_days`
    —— 即「只看到到该再平衡日为止、且不含当日」的历史。
    """
    from risk.allocator import Allocator

    class _SpyAllocator(Allocator):
        def __init__(self):
            self.lens: list[int] = []

        def allocate(self, daily_returns, capital):
            lengths = {len(v) for v in daily_returns.values()}
            assert len(lengths) == 1, f"各策略历史长度不一致: {lengths}"
            self.lens.append(lengths.pop())
            n = len(daily_returns)
            return {name: capital / n for name in daily_returns}

    df = _single(days=800, seed=3)
    T = 799                       # 对齐后收益序列长度（800 个交易日 → 799 个收益）
    spy = _SpyAllocator()
    c = _mk(df, allocator=spy)

    assert spy.lens, "allocator 从未被调用"
    assert len(spy.lens) == c.n_rebalances, (
        f"allocator 调用 {len(spy.lens)} 次 != 再平衡 {c.n_rebalances} 次"
    )
    expected = [MIN_HISTORY + k * REBALANCE_DAYS for k in range(len(spy.lens))]
    assert spy.lens == expected, (
        f"allocator 收到的历史长度异常:\n  实际 {spy.lens[:6]}...\n"
        f"  期望 {expected[:6]}...（= min_alloc_history + k*rebalance_days）"
    )
    assert max(spy.lens) < T, (
        f"allocator 曾收到 {max(spy.lens)} 个观测，接近全样本 {T} → 疑似前视"
    )
    print(f"  allocator 被调用 {len(spy.lens)} 次，历史长度 "
          f"{spy.lens[0]} → {spy.lens[-1]}（全样本 {T}，从未见未来）")
    print("✓ allocator 只收到严格过去的数据")


def test_equal_weight_is_initial_prior():
    """weights_history[0] 是「无信息先验」= 等权，位于第 0 个交易日；
    首次真正调用 allocator 的再平衡点应落在 min_alloc_history。"""
    df = _single(days=400, seed=5)
    c = _mk(df, allocator=InvVolAllocator())
    assert len(c.weights_history) >= 2, "再平衡点不足"

    pos = {d: i for i, d in enumerate(c.aligned_returns.index)}

    first_date, first_w = c.weights_history[0]
    vals = list(first_w.values())
    assert all(abs(v - vals[0]) < 1e-12 for v in vals), f"首个权重非等权: {first_w}"
    assert pos[first_date] == 0, f"初始权重点应在索引 0，实际 {pos[first_date]}"

    reb_date, _ = c.weights_history[1]
    assert pos[reb_date] == MIN_HISTORY, (
        f"首次再平衡在索引 {pos[reb_date]}，期望 {MIN_HISTORY}(= min_alloc_history)"
    )
    print(f"  索引 0：初始等权 {vals[0]:.3f}；索引 {pos[reb_date]}：首次再平衡")
    print("✓ 初始等权先验正确，首再平衡落在 min_alloc_history")


# ── 6. MaxSharpe 随机搜索可复现 ──

def test_allocator_determinism():
    rng = np.random.default_rng(7)
    rets = {f"S{i}": rng.normal(0.0004, 0.01, 300) for i in range(4)}

    a = MaxSharpeAllocator(seed=42).allocate(rets, 1.0)
    b = MaxSharpeAllocator(seed=42).allocate(rets, 1.0)
    c = MaxSharpeAllocator(seed=43).allocate(rets, 1.0)

    assert a == b, f"同种子结果不一致（不可复现）: {a} vs {b}"
    assert a != c, "不同种子结果相同，随机搜索可能失效"
    print(f"  seed=42 两次结果完全一致；seed=43 结果不同")
    print("✓ MaxSharpe 随机搜索可复现")


# ── 7. lookback 参数真正生效（原为死参数） ──

def test_lookback_is_actually_used():
    """
    原实现的 `lookback` 定义了却从未使用。若它仍是死参数，
    不同 lookback 必然给出**完全相同**的权重。
    """
    rng = np.random.default_rng(11)
    # 前 200 天低波动、后 100 天高波动 —— 使不同回看窗口估计出不同协方差
    low = rng.normal(0.0004, 0.005, (2, 200))
    high = rng.normal(0.0004, 0.030, (2, 100))
    block = np.hstack([low, high])
    rets = {"A": block[0], "B": block[1]}

    short = MaxSharpeAllocator(lookback=30, seed=1).allocate(rets, 1.0)
    long_ = MaxSharpeAllocator(lookback=290, seed=1).allocate(rets, 1.0)

    assert short != long_, (
        f"lookback=30 与 lookback=290 结果相同 → lookback 仍是死参数: {short}"
    )
    print(f"  lookback=30  → {({k: round(v,4) for k,v in short.items()})}")
    print(f"  lookback=290 → {({k: round(v,4) for k,v in long_.items()})}")
    print("✓ lookback 参数真正生效")


# ── 8. 回归证据：旧实现的两处症状 ──

def test_old_behavior_symptoms():
    """
    复刻旧实现的两个症状，证明上面第 1、3 条断言确实有牙齿。
    """
    df = _single(days=800, seed=3)
    input_days = set(pd.DatetimeIndex(df["date"]).normalize())

    # 症状 A：日历日步进产生非交易日
    n = 300
    first = pd.Timestamp(df["date"].iloc[0])
    old_axis = pd.DatetimeIndex(
        [first + pd.Timedelta(days=i) for i in range(n)]
    ).normalize()
    stray = sorted(set(old_axis) - input_days)
    assert stray, "旧日历日轴未产生非交易日，回归证据不成立"

    # 症状 B：全样本定权重 → 截断后权重会变
    rng = np.random.default_rng(3)
    rets = {"A": rng.normal(0.0005, 0.01, 500), "B": rng.normal(0.0003, 0.02, 500)}
    w_full = InvVolAllocator().allocate(rets, 1.0)                      # 全样本
    w_trunc = InvVolAllocator().allocate({k: v[:250] for k, v in rets.items()}, 1.0)
    assert w_full != w_trunc, "全样本与截断样本权重相同，回归证据不成立"

    print(f"  症状A：旧日历日轴产生 {len(stray)} 个非交易日，如 "
          f"{[str(d.date()) for d in stray[:3]]}")
    print(f"  症状B：全样本权重 {({k: round(v,3) for k,v in w_full.items()})} "
          f"≠ 截断权重 {({k: round(v,3) for k,v in w_trunc.items()})}")
    print("✓ 第 1、3 条断言可区分新旧实现（非恒真）")


if __name__ == "__main__":
    print("=" * 66)
    print("--- 1. 权重不依赖未来收益 ---")
    test_weights_do_not_depend_on_future()
    print("\n--- 2. 净值前缀不受未来影响 ---")
    test_nav_prefix_matches_on_truncation()
    print("\n--- 3. 横轴为真实交易日 ---")
    test_nav_axis_uses_real_trading_days()
    print("\n--- 4. 权重仅在再平衡日变化 ---")
    test_weights_change_only_at_rebalance()
    print("\n--- 5. allocator 只看到过去 ---")
    test_allocator_sees_only_past_data()
    print("\n--- 6. 初始等权先验 ---")
    test_equal_weight_is_initial_prior()
    print("\n--- 7. 随机搜索可复现 ---")
    test_allocator_determinism()
    print("\n--- 8. lookback 真正生效 ---")
    test_lookback_is_actually_used()
    print("\n--- 9. 回归证据 ---")
    test_old_behavior_symptoms()
    print("=" * 66)
    print("ALL TESTS PASSED")
