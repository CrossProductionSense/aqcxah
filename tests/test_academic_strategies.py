# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
学术移植策略测试 — 从 awesome-systematic-trading 移植的 8 个策略

重点不是"能赚钱"，而是三件正确性:
  1. 无前视偏差 —— 截断数据重跑，历史信号必须逐条一致
  2. 调仓周期正确 —— rebalance_days 真的每 N 个交易日调一次
  3. 截面策略能持满 top_k —— 一个调仓日的多笔买卖信号不会被吞掉

另含一个"地面真值"测试: 用已知 Beta 的合成数据验证 BAB 确实选出低 Beta 组。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import numpy as np

from backtest.engine import BacktestEngine
from backtest.event import MarketEvent

from strategies.tsmom import TSMOMStrategy
from strategies.faber_trend import FaberTrendStrategy
from strategies.paired_switching import PairedSwitchingStrategy
from strategies.turn_of_month import TurnOfMonthStrategy
from strategies.betting_against_beta import BettingAgainstBetaStrategy
from strategies.residual_momentum import ResidualMomentumStrategy
from strategies.skewness_factor import SkewnessFactorStrategy
from strategies.seasonality_12m import Seasonality12MStrategy

INDEX = "sh.000300"


# ── 合成数据 ──

def _panel(days=700, n_stocks=12, seed=11) -> pd.DataFrame:
    """
    生成含基准指数的多标的面板数据。

    第 k 只股票的 Beta = 0.4 + 0.12k（已知真值，供 BAB 测试使用），
    特质波动随 k 变化，使低波/偏度/动量因子也有区分度。
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2019-01-02", periods=days, freq="B")
    mkt = rng.normal(0.0004, 0.011, days)

    frames = []

    def _mk(sym, rets):
        close = 100 * np.exp(np.cumsum(rets))
        return pd.DataFrame({
            "symbol": sym, "date": dates,
            "open": close * 0.995, "high": close * 1.010,
            "low": close * 0.990, "close": close,
            "volume": 1e6, "amount": close * 1e6,
            "market": "test", "interval": "daily",
        })

    frames.append(_mk(INDEX, mkt))
    for k in range(n_stocks):
        beta = 0.4 + 0.12 * k
        idio = rng.normal(0.0002, 0.008 + 0.001 * (k % 5), days)
        frames.append(_mk(f"S{k:02d}", beta * mkt + idio))

    # 与引擎一致的排序（engine.py 按 symbol,date 排序）
    return pd.concat(frames).sort_values(["symbol", "date"]).reset_index(drop=True)


def _single(days=800, seed=3) -> pd.DataFrame:
    """单标的数据 — 给择时类策略用"""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2020-01-02", periods=days, freq="B")
    close = 100 * np.exp(np.cumsum(rng.normal(0.0006, 0.014, days)))
    return pd.DataFrame({
        "symbol": "sh.510300", "date": dates,
        "open": close * 0.995, "high": close * 1.012,
        "low": close * 0.988, "close": close,
        "volume": 1e6, "amount": close * 1e6,
        "market": "test", "interval": "daily",
    })


def _collect_signals(strategy, df) -> list[tuple]:
    """
    绕开引擎直接喂 bar，收集策略产生的全部信号。
    按引擎 _run_multi 的方式逐日分组、组内按 symbol 顺序推送。
    """
    sigs = []
    for _, group in df.groupby("date"):
        for _, row in group.iterrows():
            sig = strategy.on_bar(MarketEvent.from_row(row.to_dict()))
            if sig is not None:
                sigs.append((sig.timestamp, sig.symbol, sig.direction.value))
    return sigs


# ── 1. 冒烟：每个策略都能产生交易 ──

def test_all_strategies_trade():
    """8 个策略在合成数据上都应产生交易，且收益在合理范围内"""
    panel, single = _panel(), _single()

    cases = [
        ("TSMOM",      TSMOMStrategy(),                      single, 1.0, 1),
        ("Faber",      FaberTrendStrategy(),                 single, 1.0, 1),
        ("月末效应",    TurnOfMonthStrategy(),                single, 1.0, 1),
        ("BAB",        BettingAgainstBetaStrategy(top_k=5),  panel,  0.2, 100),
        ("残差动量",    ResidualMomentumStrategy(top_k=5),    panel,  0.2, 100),
        ("偏度因子",    SkewnessFactorStrategy(top_k=5),      panel,  0.2, 100),
        ("12月周期",    Seasonality12MStrategy(top_k=5),      panel,  0.2, 100),
    ]

    for name, strat, df, pct, lot in cases:
        r = BacktestEngine(df, strat, 1_000_000, 0.001, 0.0003,
                           position_percent=pct, lot_size=lot).run()
        print(f"  {name:10s} trades={r.total_trades:4d} return={r.total_return*100:7.2f}% "
              f"sharpe={r.sharpe_ratio:6.3f} MDD={r.max_drawdown*100:6.2f}%")
        assert r.total_trades > 0, f"{name} 没有产生任何交易"
        assert -1 < r.total_return < 10, f"{name} 收益超出合理范围"

    # 股债轮动需要两个标的
    two = _panel(days=500, n_stocks=0)
    two = pd.concat([
        two.assign(symbol="sh.510300"),
        _single(days=500, seed=9).assign(symbol="sh.511010"),
    ]).sort_values(["symbol", "date"]).reset_index(drop=True)
    st = PairedSwitchingStrategy()
    r = BacktestEngine(two, st, 1_000_000, 0.001, 0.0003,
                       position_percent=1.0, lot_size=1).run()
    print(f"  {'股债轮动':10s} trades={r.total_trades:4d} return={r.total_return*100:7.2f}% "
          f"sharpe={r.sharpe_ratio:6.3f}")
    assert r.total_trades > 0, "股债轮动没有产生任何交易"
    print("✓ 8 个策略均正常产生交易")


# ── 2. 无前视偏差 ──

def test_no_lookahead():
    """
    截断数据重跑，已产生的历史信号必须逐条一致。
    若策略偷看了未来数据，截断后的信号序列就会与完整跑的前缀不同。
    """
    panel, single = _panel(), _single()

    cases = [
        ("TSMOM",    lambda: TSMOMStrategy(),                     single),
        ("Faber",    lambda: FaberTrendStrategy(),                single),
        ("月末效应",  lambda: TurnOfMonthStrategy(),               single),
        ("BAB",      lambda: BettingAgainstBetaStrategy(top_k=5), panel),
        ("残差动量",  lambda: ResidualMomentumStrategy(top_k=5),   panel),
        ("偏度因子",  lambda: SkewnessFactorStrategy(top_k=5),     panel),
        ("12月周期",  lambda: Seasonality12MStrategy(top_k=5),     panel),
    ]

    for name, make, df in cases:
        cutoff = df["date"].sort_values().unique()[int(len(df["date"].unique()) * 0.75)]

        full = _collect_signals(make(), df)
        trunc = _collect_signals(make(), df[df["date"] <= cutoff])
        expected = [s for s in full if s[0] <= cutoff]

        assert trunc == expected, (
            f"{name} 存在前视偏差：截断后 {len(trunc)} 条信号 "
            f"与完整跑的前 {len(expected)} 条不一致"
        )
        print(f"  {name:10s} 截断前 {len(trunc):3d} 条信号与完整跑一致")

    print("✓ 无前视偏差")


# ── 3. 调仓周期正确 ──

def test_rebalance_cadence():
    """
    rebalance_days 必须真的是"每 N 个交易日调一次"。

    这条直接回归旧版 CrossSectionalStrategy 的缺陷：
    旧实现用累计交易日数做门槛，预热期一过就变成每日调仓。
    """
    panel = _panel(days=700)
    n_days = panel["date"].nunique()

    for rb in (21, 63):
        class _Counting(SkewnessFactorStrategy):
            def __init__(self, **kw):
                super().__init__(**kw)
                self.plan_count = 0

            def _plan_rebalance(self):
                ok = super()._plan_rebalance()
                if ok:
                    self.plan_count += 1
                return ok

        strat = _Counting(top_k=5, rebalance_days=rb)
        _collect_signals(strat, panel)

        # 预热期约 skew_days，之后每 rb 个交易日一次
        usable = n_days - strat.skew_days
        expected = usable // rb
        assert abs(strat.plan_count - expected) <= 1, (
            f"rebalance_days={rb}: 实际调仓 {strat.plan_count} 次, "
            f"预期约 {expected} 次（若接近 {usable} 说明退化成了每日调仓）"
        )
        print(f"  rebalance_days={rb:3d} → 调仓 {strat.plan_count:2d} 次 (预期约 {expected})")

    print("✓ 调仓周期正确")


# ── 4. 截面策略能持满 top_k ──

def test_cross_sectional_holds_full_topk():
    """
    一个调仓日会产生多只股票的买卖信号，它们必须全部发出。

    旧实现只对当日第一个 bar 的 symbol 发信号、其余静默丢弃，
    导致组合实际只持有 1 只股票。
    """
    panel = _panel(days=700)

    for name, strat in [
        ("BAB",     BettingAgainstBetaStrategy(top_k=5)),
        ("偏度因子", SkewnessFactorStrategy(top_k=5)),
    ]:
        engine = BacktestEngine(panel, strat, 1_000_000, 0.001, 0.0003,
                                position_percent=0.2, lot_size=100)
        engine.run()

        held = {s: q for s, q in engine.portfolio.positions.items() if q > 0}
        assert len(held) == 5, f"{name} 实际持仓 {len(held)} 只, 应为 5 只"
        assert INDEX not in held, f"{name} 误把基准指数买进了组合"
        print(f"  {name:10s} 持仓 {len(held)} 只: {sorted(held)}")

    print("✓ 截面策略持满 top_k, 且排除了基准指数")


# ── 5. 地面真值：BAB 应选出已知的低 Beta 股 ──

def test_bab_recovers_known_low_beta():
    """
    合成数据里第 k 只股票的 Beta = 0.4 + 0.12k 是已知真值。
    BAB 选 top_k=5 就应该恰好选出 S00-S04 这 5 只最低 Beta 的。
    """
    panel = _panel(days=700, n_stocks=12)
    strat = BettingAgainstBetaStrategy(top_k=5)
    BacktestEngine(panel, strat, 1_000_000, 0.001, 0.0003,
                   position_percent=0.2, lot_size=100).run()

    expected = {"S00", "S01", "S02", "S03", "S04"}
    assert strat._current_holdings == expected, (
        f"BAB 选出 {sorted(strat._current_holdings)}, 应为 {sorted(expected)}"
    )
    print(f"  BAB 选出 {sorted(strat._current_holdings)} = 真值最低 Beta 的 5 只")
    print("✓ BAB 因子方向正确")


# ── 6. 月末效应的日历逻辑 ──

def test_turn_of_month_calendar():
    """月末效应应每月买卖各一次，且买入日落在月末附近"""
    single = _single(days=800)
    strat = TurnOfMonthStrategy()
    sigs = _collect_signals(strat, single)

    buys = [s for s in sigs if s[2] == "LONG"]
    sells = [s for s in sigs if s[2] == "EXIT"]

    n_months = single["date"].dt.to_period("M").nunique()
    assert abs(len(buys) - n_months) <= 2, f"买入 {len(buys)} 次, 数据跨越 {n_months} 个月"
    assert abs(len(buys) - len(sells)) <= 1, "买卖次数应基本配对"

    # 买入日必须落在当月下旬
    for ts, _, _ in buys:
        assert ts.day >= 20, f"买入日 {ts.date()} 不在月末附近"

    print(f"  {n_months} 个月 → 买入 {len(buys)} 次 / 卖出 {len(sells)} 次, 买入日均在下旬")
    print("✓ 月末效应日历逻辑正确")


if __name__ == "__main__":
    print("=" * 60)
    print("--- 1. 冒烟测试 ---")
    test_all_strategies_trade()
    print("\n--- 2. 前视偏差 ---")
    test_no_lookahead()
    print("\n--- 3. 调仓周期 ---")
    test_rebalance_cadence()
    print("\n--- 4. 截面持仓完整性 ---")
    test_cross_sectional_holds_full_topk()
    print("\n--- 5. BAB 地面真值 ---")
    test_bab_recovers_known_low_beta()
    print("\n--- 6. 月末效应日历 ---")
    test_turn_of_month_calendar()
    print("=" * 60)
    print("ALL TESTS PASSED")
