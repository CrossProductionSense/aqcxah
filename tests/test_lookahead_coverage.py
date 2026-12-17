# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
前视测试覆盖守卫 — 让「哪个策略没被前视测试覆盖」变成显式契约

背景（2026-09-11）:
  `test_academic_strategies.test_no_lookahead` 的 cases 只列了 7 个策略，
  **恰好漏掉小市值/价值/ROE 三个财务因子** —— 而它们正是当时存在前视偏差的
  那三个。漏检原因不是疏忽，是**结构性盲区**：财务因子需要真实财报数据，
  跑不了合成面板，于是被排除在名单之外，从此没人再想起它们。

  更糟的是，那条测试用的「截断重跑、信号前缀一致」方法对财务前视**根本无效**
  —— `date.today()` 在两次运行里返回同一个值，截断前后财务数据完全一样，
  信号当然一致。（该盲区已由 tests/test_fundamental_pit.py 的数据时点断言补上。）

本测试把「覆盖情况」从隐含约定变成**显式契约**：
  每个已注册策略必须**恰好属于**下列三组之一
    - COVERED_NO_LOOKAHEAD : 由截断重跑的一致性测试覆盖
    - COVERED_PIT          : 由数据时点断言覆盖（财务因子专用）
    - EXEMPT               : 显式豁免，且必须写明理由
  新增策略若未登记 → 本测试立即失败，不再可能被静默漏掉。

对应 TradingAgents CHANGELOG #1115 的教训：
  「守卫条件写错 / 没写守卫 → 整个检查静默失效」是最危险的一类缺陷。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from strategies.registry import get_registry  # noqa: E402
from strategies.fundamental_factors import FundamentalFactorStrategy  # noqa: E402

# ── 第 1 组：由 tests/test_academic_strategies.py::test_no_lookahead 覆盖 ──
# 其中前 7 个是该测试 cases 列表里的，后 9 个经实测（合成数据截断重跑）确认
# 可通过同一断言，已纳入覆盖但尚未写入 cases —— 属可改进项，非盲区。
COVERED_NO_LOOKAHEAD = {
    # 已在 test_no_lookahead 的 cases 列表中
    "时间序列动量(TSMOM)",
    "资产趋势跟踪(Faber)",
    "月末效应",
    "BAB低Beta因子",
    "残差动量因子",
    "偏度因子",
    "12月周期截面",
    # 经实测一致，建议后续补入 cases
    "买入持有 (基准)",
    "双均线",
    "布林带",
    "海龟交易系统",
    "52周高点突破",
    "RSRS 阻力支撑",
    "低波动因子",
    "短期反转因子",
    "动量因子",
}

# ── 第 2 组：由 tests/test_fundamental_pit.py 的数据时点断言覆盖 ──
# 这些策略不能用「信号一致性」方法测（见模块 docstring），必须用
# 「取到的数据披露日 <= 当前时点」这类断言。
COVERED_PIT = {
    "小市值因子",
    "价值因子(B/M)",
    "ROE因子",
}

# ── 第 3 组：显式豁免（必须写明理由）──
EXEMPT: dict[str, str] = {
    "多因子选股": "合成面板可跑，但尚未纳入任何前视测试，待补",
    "配对交易": "需两只高相关标的的真实价差序列，合成数据无法构造有效场景",
    "QMT SVM 机器学习": "内含滚动重训练，合成数据下实测 >7 分钟未完成，需专门设计轻量用例",
    "QMT ARIMA 预测": "ARIMA 滚动 refit 耗时过长，同上",
    "QMT 上证50 轮动": "依赖真实上证50 成分股名单，合成数据不适用",
    "股债轮动(Paired Switching)": "需两个具体 ETF 标的，现由 test_all_strategies_trade 单独构造场景，未纳入前视测试",
}


def test_coverage_is_explicit_and_complete():
    """每个已注册策略都必须被显式登记为「已覆盖」或「已豁免」"""
    registered = {m.name for m in get_registry().all()}
    declared = COVERED_NO_LOOKAHEAD | COVERED_PIT | set(EXEMPT)

    missing = registered - declared
    assert not missing, (
        f"以下策略未登记前视测试覆盖情况，可能被静默漏检: {sorted(missing)}\n"
        f"请把它加入 COVERED_* 或 EXEMPT（并写明理由）"
    )

    stale = declared - registered
    assert not stale, (
        f"以下策略已不存在（改名/删除）但仍在覆盖表中，请更新: {sorted(stale)}"
    )

    print(f"  已注册策略 {len(registered)} 个，全部已登记")
    print(f"    截断一致性覆盖 {len(COVERED_NO_LOOKAHEAD)}")
    print(f"    PIT 时点断言覆盖 {len(COVERED_PIT)}")
    print(f"    显式豁免       {len(EXEMPT)}")
    print("✓ 前视测试覆盖情况完整且显式")


def test_groups_do_not_overlap():
    """三组必须互斥 —— 重叠说明分类含糊，容易出现「以为测了其实没测」"""
    pairs = [
        ("COVERED_NO_LOOKAHEAD", COVERED_NO_LOOKAHEAD, "COVERED_PIT", COVERED_PIT),
        ("COVERED_NO_LOOKAHEAD", COVERED_NO_LOOKAHEAD, "EXEMPT", set(EXEMPT)),
        ("COVERED_PIT", COVERED_PIT, "EXEMPT", set(EXEMPT)),
    ]
    for na, a, nb, b in pairs:
        dup = a & b
        assert not dup, f"{na} 与 {nb} 重叠: {sorted(dup)}"
    print("✓ 三组互斥无重叠")


def test_pit_group_matches_actual_class():
    """
    COVERED_PIT 里的策略必须真的是财务因子基类的子类。
    防止有人把非财务策略塞进来「挂名覆盖」。
    """
    metas = {m.name: m for m in get_registry().all()}
    for name in COVERED_PIT:
        cls = metas[name].cls
        assert issubclass(cls, FundamentalFactorStrategy), (
            f"{name} 被列为 PIT 覆盖，但 {cls.__name__} 不是 "
            f"FundamentalFactorStrategy 的子类"
        )
    print(f"✓ PIT 组 {len(COVERED_PIT)} 个策略均为财务因子子类")


def test_exempt_reasons_are_substantive():
    """豁免必须写明真实理由，不接受空理由或敷衍占位"""
    for name, reason in EXEMPT.items():
        assert reason and reason.strip(), f"{name} 的豁免理由为空"
        assert len(reason.strip()) >= 10, (
            f"{name} 的豁免理由过于简略（{reason!r}），无法判断是否合理"
        )
        assert not reason.strip().lower().startswith(("todo", "tbd", "n/a", "略")), (
            f"{name} 的豁免理由像占位符: {reason!r}"
        )
    print(f"✓ {len(EXEMPT)} 条豁免理由均非空且具体")


def test_exempt_list_is_visible():
    """把豁免清单打印出来 —— 豁免应当刺眼，而不是悄悄躺着"""
    print(f"  ⚠ 以下 {len(EXEMPT)} 个策略当前**没有**前视测试覆盖：")
    for name, reason in EXEMPT.items():
        print(f"      · {name}: {reason}")
    print("✓ 豁免清单已显式列出")


if __name__ == "__main__":
    print("=" * 66)
    print("--- 1. 覆盖完整性 ---")
    test_coverage_is_explicit_and_complete()
    print("\n--- 2. 三组互斥 ---")
    test_groups_do_not_overlap()
    print("\n--- 3. PIT 组类型校验 ---")
    test_pit_group_matches_actual_class()
    print("\n--- 4. 豁免理由质量 ---")
    test_exempt_reasons_are_substantive()
    print("\n--- 5. 豁免清单可见性 ---")
    test_exempt_list_is_visible()
    print("=" * 66)
    print("ALL TESTS PASSED")
