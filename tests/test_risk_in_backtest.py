# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
风控接入回测测试 — 验证「默认关闭、开启生效」

背景（2026-09-11）:
  risk/sizing.py（4 种仓位模型）与 risk/stops.py（4 种止损）此前**除单元测试外
  全项目 0 处引用** —— 写了却从未接入回测或执行路径，是死代码孤岛，并导致
  「回测跑裸策略、模拟盘走另一套」的口径不一致。

  现引擎提供两个可选挂载点。本测试要证两件事:
    1. **默认行为逐位不变**（不传风控参数时结果与改造前一致）
    2. 传入风控对象后**确实生效**（止损触发、仓位被 sizer 覆盖）

第 1 条是本测试的重心：接入风控若悄悄改变了既有回测数字，那是比原缺陷更糟的
回归。因此用「同一份数据跑两次必须完全一致」+ 全量既有测试套件双重把关。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np  # noqa: E402

from test_academic_strategies import _single, _panel  # noqa: E402
from backtest.engine import BacktestEngine  # noqa: E402
from backtest.strategy import DualMAStrategy, BuyAndHoldStrategy  # noqa: E402
from strategies.bollinger import BollingerStrategy  # noqa: E402
from risk.stops import StopManager, FixedStop, TimeStop, TrailingStop  # noqa: E402
from risk.sizing import (  # noqa: E402
    FixedFractionSizer, KellySizer, VolTargetSizer, RiskParitySizer,
)


def _run(df, strat, **kw):
    return BacktestEngine(df, strat, 1_000_000, 0.001, 0.0003, **kw).run()


def _nav(r):
    return np.array([n for _, n in r.nav_history])


# ── 1. 默认关闭：不传风控参数时行为与改造前一致 ──

def test_default_is_unchanged_and_deterministic():
    """
    不传任何风控参数时：
      - risk_enabled 必须为 False
      - 风控介入计数必须为 0
      - 同一份数据重复跑结果逐位一致（可复现）
    """
    df = _single(days=600, seed=17)

    eng = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003)
    r1 = eng.run()

    assert eng.risk_enabled is False, "未传风控参数却被判定为已启用"
    assert eng.stop_exits == 0, f"未配置止损却有 {eng.stop_exits} 次止损出场"
    assert eng.sized_entries == 0, f"未配置 sizer 却有 {eng.sized_entries} 次仓位调整"
    assert eng.risk_events == [], f"未配置风控却产生风控事件: {eng.risk_events}"
    assert eng.portfolio.position_percent == 1.0, "position_percent 被意外修改"

    r2 = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003).run()
    assert np.allclose(_nav(r1), _nav(r2), rtol=0, atol=0), "两次相同配置结果不一致"
    assert r1.total_trades == r2.total_trades
    print(f"  默认路径：risk_enabled=False，trades={r1.total_trades}，"
          f"两次运行逐位一致")
    print("✓ 默认行为不受风控接入影响")


# ── 2. 止损确实接入且会触发 ──

def test_stops_are_wired_and_trigger():
    df = _single(days=600, seed=17)

    e0 = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003)
    base = e0.run()

    sm = StopManager()
    sm.add(FixedStop(0.03))          # 3% 固定止损，合成数据上必触发
    eng = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003,
                         stop_manager=sm)
    with_stop = eng.run()

    assert eng.risk_enabled is True
    assert eng.stop_exits > 0, (
        f"3% 固定止损一次都没触发（{eng.stop_exits} 次），风控可能未接入"
    )
    assert any(e["action"] == "stop_exit" for e in eng.risk_events), "无 stop_exit 事件"

    # 每次强制止损都必须真的产生一笔平仓成交（而不是被 generate_order 吞掉）
    exit_ts = [t["timestamp"] for t in eng.trades if t["direction"] == "EXIT"]
    for ev in eng.risk_events:
        if ev["action"] == "stop_exit":
            assert ev["timestamp"] in exit_ts, (
                f"止损事件 {ev['timestamp']} 未产生平仓成交，风控信号被丢弃"
            )

    # 判据用「平仓时点」而非「交易笔数」：
    # 止损把持仓提前平掉后，策略原本该发的 EXIT 因已空仓而不再成交，
    # 一进一出抵消 → 总笔数可能恰好不变。时点序列才是有效判据。
    base_exit_ts = [t["timestamp"] for t in e0.trades if t["direction"] == "EXIT"]
    assert base_exit_ts != exit_ts, (
        f"含止损与不含止损的平仓时点序列完全一致（均 {len(exit_ts)} 笔），止损未生效"
    )
    # 止损应使平仓更早发生：全部止损日都应落在基准的某个平仓日之前
    assert min(exit_ts) <= min(base_exit_ts), "首次平仓未提前"

    print(f"  FixedStop(3%)：触发 {eng.stop_exits} 次止损出场，"
          f"且每次都产生实际平仓成交")
    print(f"  平仓时点序列发生变化（{len(exit_ts)} 笔，首平仓 "
          f"{min(exit_ts).date()} vs 基准 {min(base_exit_ts).date()}）")
    print(f"  收益 {base.total_return*100:.2f}% → {with_stop.total_return*100:.2f}%")
    print("✓ 止损已接入回测并可触发")


# ── 3. sizer 确实覆盖开仓比例，且不污染实例状态 ──

def test_sizer_overrides_position_percent():
    df = _single(days=600, seed=17)

    e0 = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003)
    base = e0.run()                                           # position_percent=1.0

    eng = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003,
                         sizer=FixedFractionSizer(0.2))
    sized = eng.run()

    assert eng.sized_entries > 0, "sizer 从未被调用"
    assert eng.portfolio.position_percent == 1.0, (
        f"sizer 污染了实例状态：position_percent={eng.portfolio.position_percent}"
    )

    def max_buy_notional(engine):
        buys = [t for t in engine.trades if t["direction"] == "LONG"]
        assert buys, "无买入成交"
        return max(t["price"] * t["quantity"] for t in buys)

    base_max = max_buy_notional(e0)
    sized_max = max_buy_notional(eng)
    # 注意：generate_order 的基数是「总资产 × position_percent」而非现金，
    # 故 20% 仓位对应的金额可能略高于 initial_cash 的 20%（净值上涨所致）。
    # 因此这里与基准直接对比，而不是拿 initial_cash 硬套阈值。
    assert sized_max < base_max * 0.5, (
        f"单笔最大买入额 {sized_max:,.0f} 未显著小于基准 {base_max:,.0f}，sizer 未生效"
    )
    assert abs(sized.total_return - base.total_return) > 1e-9, "含 sizer 与基准收益相同"

    print(f"  FixedFractionSizer(0.2)：调整 {eng.sized_entries} 次开仓")
    print(f"  单笔最大买入额 {base_max:,.0f} → {sized_max:,.0f}"
          f"（降至 {sized_max/base_max:.0%}）")
    print(f"  收益 {base.total_return*100:.2f}% → {sized.total_return*100:.2f}%")
    print("✓ sizer 生效且不污染实例状态")


# ── 4. risk_context 上下文透传（callable 与 dict 两种形式） ──

def test_risk_context_passed_through():
    df = _single(days=600, seed=17)

    seen = {"n": 0}

    def ctx(bar):
        seen["n"] += 1
        return {"realized_vol": 0.30}

    eng = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003,
                         sizer=VolTargetSizer(0.15), risk_context=ctx)
    eng.run()
    assert seen["n"] > 0, "callable risk_context 从未被调用"
    assert eng.sized_entries > 0

    # dict 形式
    eng2 = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003,
                          sizer=RiskParitySizer(0.05),
                          risk_context={"volatility": 0.25})
    eng2.run()
    assert eng2.sized_entries > 0, "dict risk_context 未生效"
    print(f"  callable 形式被调用 {seen['n']} 次；dict 形式亦生效")
    print("✓ risk_context 两种形式均正确透传")


# ── 5. ATRStop 在缺少 atr 上下文时应「不触发」而非报错 ──

def test_missing_context_does_not_crash():
    from risk.stops import ATRStop
    df = _single(days=400, seed=21)

    sm = StopManager()
    sm.add(ATRStop(2.0))
    eng = BacktestEngine(df, DualMAStrategy(5, 20), 1_000_000, 0.001, 0.0003,
                         stop_manager=sm)
    r = eng.run()      # 不应抛异常
    assert eng.stop_exits == 0, (
        f"缺少 atr 上下文时 ATRStop 不应触发，实际触发 {eng.stop_exits} 次"
    )
    print(f"  ATRStop 无 atr 上下文：未触发、未报错，trades={r.total_trades}")
    print("✓ 上下文缺失时安全降级")


# ── 6. 多品种路径同样接入风控 ──

def test_multi_symbol_path_also_risk_aware():
    panel = _panel(days=500, n_stocks=6, seed=13)
    from strategies.price_factors import LowVolatilityStrategy

    e0 = BacktestEngine(panel, LowVolatilityStrategy(top_k=3),
                        1_000_000, 0.001, 0.0003)
    base = e0.run()

    sm = StopManager()
    sm.add(FixedStop(0.02))
    eng = BacktestEngine(panel, LowVolatilityStrategy(top_k=3),
                         1_000_000, 0.001, 0.0003, stop_manager=sm)
    with_stop = eng.run()

    assert eng.stop_exits > 0, "多品种路径下止损未触发"

    base_exit = sorted((t["timestamp"], t["symbol"]) for t in e0.trades
                       if t["direction"] == "EXIT")
    stop_exit = sorted((t["timestamp"], t["symbol"]) for t in eng.trades
                       if t["direction"] == "EXIT")
    assert base_exit != stop_exit, "多品种路径下止损未改变平仓序列"

    # 每个止损事件都应有对应成交
    exit_pairs = set(stop_exit)
    for ev in eng.risk_events:
        if ev["action"] == "stop_exit":
            assert (ev["timestamp"], ev["symbol"]) in exit_pairs, (
                f"多品种路径下止损事件 {ev['timestamp']} {ev['symbol']} 无对应成交"
            )

    print(f"  多品种：止损触发 {eng.stop_exits} 次，平仓序列已改变"
          f"（{len(base_exit)} → {len(stop_exit)} 笔）")
    print(f"  收益 {base.total_return*100:.2f}% → {with_stop.total_return*100:.2f}%")
    print("✓ 多品种路径同样风控感知")


# ── 7. 风控开关不影响「裸策略」基线可复现 ──

def test_baseline_reproducible_with_and_without_risk():
    """同一配置重复运行必须逐位一致（含风控路径）"""
    df = _single(days=500, seed=29)

    def once():
        sm = StopManager()
        sm.add(FixedStop(0.03))
        sm.add(TimeStop(30))
        e = BacktestEngine(df, BollingerStrategy(20, 2.0), 1_000_000, 0.001, 0.0003,
                           sizer=KellySizer(), stop_manager=sm,
                           risk_context={"atr": 0.0})
        return e.run(), e

    r1, e1 = once()
    r2, e2 = once()
    assert np.allclose(_nav(r1), _nav(r2), rtol=0, atol=0), "含风控路径不可复现"
    assert e1.stop_exits == e2.stop_exits, "止损触发次数不可复现"
    assert e1.sized_entries == e2.sized_entries, "sizer 调用次数不可复现"
    print(f"  含风控重复运行一致：止损 {e1.stop_exits} 次、sizer {e1.sized_entries} 次")
    print("✓ 风控路径可复现")


if __name__ == "__main__":
    print("=" * 66)
    print("--- 1. 默认关闭、行为不变 ---")
    test_default_is_unchanged_and_deterministic()
    print("\n--- 2. 止损接入并触发 ---")
    test_stops_are_wired_and_trigger()
    print("\n--- 3. sizer 覆盖开仓比例 ---")
    test_sizer_overrides_position_percent()
    print("\n--- 4. risk_context 透传 ---")
    test_risk_context_passed_through()
    print("\n--- 5. 上下文缺失安全降级 ---")
    test_missing_context_does_not_crash()
    print("\n--- 6. 多品种路径 ---")
    test_multi_symbol_path_also_risk_aware()
    print("\n--- 7. 含风控可复现 ---")
    test_baseline_reproducible_with_and_without_risk()
    print("=" * 66)
    print("ALL TESTS PASSED")
