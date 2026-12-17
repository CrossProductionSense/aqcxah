# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
财务因子 Point-in-Time 取数测试 — 防「财报前视」偏差

背景（2026-09-11 修复）:
  旧实现在 fundamental_factors.py 里用 `date.today().year` 取财报，且整段回测
  复用同一份缓存快照 —— 等于拿 2026 年的财报去做 2020 年的选股。

本测试的核心不变量:
    **任何 as_of 下取到的财报，其披露日 pubDate 必须 <= as_of。**

这与 test_academic_strategies.test_no_lookahead 的「信号一致性断言」不同：
后者用截断数据重跑比对信号前缀，对「用 today() 取数」这类 bug 是免疫的
（today() 在两次运行里返回同一个值，信号当然一致）。财务前视必须用
**数据时点断言**才能抓住。

全部离线：用确定性假数据源，不触网。
"""
import sys
from collections import deque
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from strategies.fundamental_factors import (  # noqa: E402
    FundamentalFactorStrategy,
    ROEStrategy,
    SmallCapStrategy,
    ValueFactorStrategy,
    _parse_pub_date,
)
from strategies.cross_sectional import CrossSectionalStrategy  # noqa: E402

SYMBOL = "sh.600519"

# ── 确定性假数据源：模拟 A 股真实披露节奏 ──
# 一季报 4/25、中报 8/15、三季报 10/25、年报次年 3/31（确定性，便于断言边界）
def _build_disclosure() -> dict[tuple[int, int], tuple[str, str]]:
    out: dict[tuple[int, int], tuple[str, str]] = {}
    for y in range(2018, 2027):
        out[(y, 1)] = (f"{y}-04-25", f"{y}-03-31")
        out[(y, 2)] = (f"{y}-08-15", f"{y}-06-30")
        out[(y, 3)] = (f"{y}-10-25", f"{y}-09-30")
        out[(y, 4)] = (f"{y + 1}-03-31", f"{y}-12-31")
    return out


DISCLOSURE = _build_disclosure()


class _StubSource:
    """确定性假数据源。仅实现被调用到的 get_financial_data。"""

    def __init__(self):
        self.calls: list[tuple[int, int]] = []

    def get_financial_data(self, symbol: str, year: int, quarter: int) -> dict:
        self.calls.append((year, quarter))
        hit = DISCLOSURE.get((year, quarter))
        if not hit:
            return {}
        pub, stat = hit
        # roeAvg 随报告期单调变化，便于断言「取到的是哪一期」
        roe = 0.05 + 0.01 * (year - 2019) + 0.001 * quarter
        return {
            "pubDate": pub,
            "statDate": stat,
            "roeAvg": f"{roe:.6f}",
            "epsTTM": "2.5",
            "totalShare": "1.0e9",
        }


def _mk(Cls=ROEStrategy, **kw):
    """构造策略并把数据源换成假源（不触网）"""
    strat = Cls(**kw)
    strat._source = _StubSource()
    return strat


# ── 1. 核心不变量：pubDate <= as_of ──

def test_pit_never_uses_future_report():
    """
    扫描 2019-01-01 ~ 2026-09-01 的每个月初，断言取到的财报披露日 <= as_of。

    这条断言在旧实现下必然失败 —— 旧实现无论 as_of 是哪天，都返回「此刻
    可得的最新一期」（2026Q2，披露于 2026-08-15）。
    """
    strat = _mk()
    n_checked, n_hit = 0, 0

    d = date(2019, 1, 1)
    while d <= date(2026, 9, 1):
        strat._pit_cache.clear()
        fin = strat._get_financial(SYMBOL, as_of=d)
        if fin:
            pub = _parse_pub_date(fin)
            assert pub is not None, f"as_of={d}: 取到的财报缺 pubDate"
            assert pub <= d, (
                f"前视偏差！as_of={d} 却取到披露日为 {pub} 的财报"
                f"（报告期末 {fin.get('statDate')}）"
            )
            n_hit += 1
        n_checked += 1
        # 下个月初
        d = (date(d.year + (d.month // 12), d.month % 12 + 1, 1))

    assert n_checked > 80, f"扫描点太少: {n_checked}"
    assert n_hit > 60, f"命中太少: {n_hit}/{n_checked}"
    print(f"  {n_checked} 个月度时点全部满足 pubDate <= as_of（命中 {n_hit}）")
    print("✓ 财务因子无前视偏差")


# ── 2. 取到的必须是「当时可得的最新一期」 ──

def test_pit_picks_latest_disclosed():
    strat = _mk()

    cases = [
        # (as_of, 期望报告期末, 说明)
        (date(2020, 3, 30), "2019-09-30", "年报披露前一天 → 只能看到三季报"),
        (date(2020, 3, 31), "2019-12-31", "年报披露当天 → 当天即可见"),
        (date(2020, 4, 24), "2019-12-31", "一季报披露前一天 → 仍是年报"),
        (date(2020, 4, 25), "2020-03-31", "一季报披露当天 → 切到一季报"),
        (date(2020, 8, 14), "2020-03-31", "中报披露前一天 → 仍是一季报"),
        (date(2020, 8, 15), "2020-06-30", "中报披露当天 → 切到中报"),
        (date(2017, 1, 1), None, "早于全部数据 → 空"),
    ]
    for as_of, expect_stat, note in cases:
        strat._pit_cache.clear()
        fin = strat._get_financial(SYMBOL, as_of=as_of)
        got = fin.get("statDate") if fin else None
        assert got == expect_stat, (
            f"as_of={as_of}（{note}）期望 statDate={expect_stat}，实际 {got}"
        )
        print(f"  as_of={as_of}  →  {got or '（无）':<12}  {note}")
    print("✓ PIT 选择逻辑正确（披露日当天即可见）")


# ── 3. 缺 as_of 必须硬失败，不得静默降级 ──

def test_requires_as_of():
    """
    若允许 as_of 缺省，就会静默退化成「用最新财报」= 前视。
    按 fail-loudly 原则，必须抛错。
    """
    strat = _mk()
    strat._as_of = None
    try:
        strat._get_financial(SYMBOL)  # 不传 as_of，且实例上也没设
    except RuntimeError as e:
        assert "as_of" in str(e)
        print(f"  未设 as_of 时正确抛错：{str(e)[:52]}...")
        print("✓ 缺时点硬失败，不会静默前视")
        return
    raise AssertionError("未设 as_of 时未抛错 —— 静默降级会导致前视偏差")


# ── 4. 生命周期：_plan_rebalance 必须注入 _as_of ──

def test_plan_rebalance_injects_as_of():
    strat = _mk()

    # 模拟一天的 bar 已推进 → _trade_days 记录了当前交易日
    strat._trade_days = [date(2021, 3, 1)]
    strat._price_history[SYMBOL] = deque([1.0, 2.0, 3.0, 4.0, 5.0], maxlen=400)

    assert strat._as_of is None, "初始 _as_of 应为 None"
    strat._plan_rebalance()  # 池子不够会返回 False，但 _as_of 应已注入
    assert strat._as_of == date(2021, 3, 1), f"_as_of 未注入: {strat._as_of}"

    # 且据此取数时，取到的是 2020 年报（2021-03-31 披露 > 03-01 → 应为 2020Q3）
    fin = strat._get_financial(SYMBOL)
    assert fin.get("statDate") == "2020-09-30", fin.get("statDate")
    print(f"  调仓日 2021-03-01 → _as_of 注入成功，取到 {fin.get('statDate')}")
    print("✓ 基类正确向子类注入调仓时点")


# ── 5. 缓存正确性：原始缓存按 (symbol,y,q)，PIT 缓存按 (symbol,as_of) ──

def test_cache_layers():
    strat = _mk()
    src: _StubSource = strat._source

    strat._get_financial(SYMBOL, as_of=date(2020, 5, 1))
    first = len(src.calls)
    strat._get_financial(SYMBOL, as_of=date(2020, 5, 1))     # 同 as_of → 全缓存
    assert len(src.calls) == first, "同一 as_of 重复取数未走缓存"

    strat._get_financial(SYMBOL, as_of=date(2021, 5, 1))     # 换 as_of → 需新取
    assert len(src.calls) > first, "更换 as_of 后未重新取数（PIT 缓存键错误）"

    # 原始缓存不应随 as_of 重复拉同一期
    before = len(src.calls)
    strat._get_financial(SYMBOL, as_of=date(2020, 5, 1))
    assert len(src.calls) == before, "原始财报缓存未命中（(symbol,y,q) 键失效）"
    print(f"  原始请求 {len(src.calls)} 次（缓存复用正常）")
    print("✓ 双层缓存键正确，PIT 结果不跨时点串用")


# ── 6. 三个策略在 PIT 下仍能正常打分 ──

def test_all_three_score_under_pit():
    as_of = date(2020, 5, 1)
    for Cls, label in [(SmallCapStrategy, "小市值"),
                       (ValueFactorStrategy, "价值(B/M)"),
                       (ROEStrategy, "ROE")]:
        strat = _mk(Cls)
        strat._as_of = as_of
        strat._price_history[SYMBOL] = deque([50.0] * 5, maxlen=400)
        score = strat._score_stock(SYMBOL)
        assert score is not None, f"{label} 在 PIT 下打分为 None"
        fin = strat._get_financial(SYMBOL)
        assert _parse_pub_date(fin) <= as_of, f"{label} 取到了未来财报"
        print(f"  {label:10s} score={score:>16.4f}  用报告期={fin.get('statDate')}")
    print("✓ 三个财务因子在 PIT 下均可正常打分")


# ── 7. 回归证据：旧实现在同一断言下必然失败 ──

def test_old_behavior_would_fail():
    """
    复刻旧实现（date.today().year 取最新一期），证明第 1 条断言确实有牙齿：
    它不是「恒真断言」，而是能区分新旧实现的判别式。
    """
    src = _StubSource()
    y = date.today().year
    old_fin = {}
    for yy in (y, y - 1):
        for q in (4, 3, 2, 1):
            old_fin = src.get_financial_data(SYMBOL, yy, q)
            if old_fin:
                break
        if old_fin:
            break

    assert old_fin, "假源未提供今年数据，回归证据不成立"
    old_pub = _parse_pub_date(old_fin)
    as_of = date(2020, 6, 30)
    assert old_pub > as_of, (
        f"旧实现取到 pubDate={old_pub}，未晚于 as_of={as_of}，回归证据不成立"
    )
    print(f"  旧实现：as_of={as_of} 却取到披露于 {old_pub} 的财报（前视）")
    print("✓ 第 1 条断言可区分新旧实现（非恒真）")


if __name__ == "__main__":
    print("=" * 62)
    print(f"--- 1. 核心不变量 pubDate <= as_of ---")
    test_pit_never_uses_future_report()
    print("\n--- 2. 取当时可得的最新一期 ---")
    test_pit_picks_latest_disclosed()
    print("\n--- 3. 缺时点硬失败 ---")
    test_requires_as_of()
    print("\n--- 4. 基类注入 _as_of ---")
    test_plan_rebalance_injects_as_of()
    print("\n--- 5. 双层缓存 ---")
    test_cache_layers()
    print("\n--- 6. 三策略 PIT 打分 ---")
    test_all_three_score_under_pit()
    print("\n--- 7. 回归证据 ---")
    test_old_behavior_would_fail()
    print("=" * 62)
    print("ALL TESTS PASSED")
