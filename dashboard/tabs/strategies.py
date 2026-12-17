"""策略页 — 单标的策略对比 + 截面因子对比 + 相关性矩阵"""
import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import date, timedelta

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

from data.store import DataStore
from data.cache import CachedFetcher
from backtest.engine import BacktestEngine
from backtest.strategy import BuyAndHoldStrategy, DualMAStrategy
from strategies.bollinger import BollingerStrategy
from strategies.turtle import TurtleStrategy
from strategies.rsrs import RSRSStrategy
from strategies.multifactor import MultiFactorStrategy
from strategies.pairs import PairsStrategy
from strategies.qmt_svm import QMTSVMStrategy
from strategies.qmt_arima import QMTARIMAStrategy
from strategies.qmt_index_ma import QMTIndexMAStrategy
from strategies.fifty_two_week_high import FiftyTwoWeekHighStrategy
from strategies.tsmom import TSMOMStrategy
from strategies.faber_trend import FaberTrendStrategy
from strategies.turn_of_month import TurnOfMonthStrategy
from strategies.paired_switching import PairedSwitchingStrategy
from strategies.betting_against_beta import BettingAgainstBetaStrategy
from strategies.residual_momentum import ResidualMomentumStrategy
from strategies.skewness_factor import SkewnessFactorStrategy
from strategies.seasonality_12m import Seasonality12MStrategy
from risk.combiner import StrategyCombiner
from risk.allocator import InvVolAllocator, EqualAllocator

# 截面因子回测用的一篮子沪深300蓝筹股（硬编码，避免逐只查询全市场）
CROSS_SECTION_POOL = [
    "sh.600519", "sh.600036", "sh.601318", "sh.600900", "sh.601899",
    "sh.600276", "sh.601166", "sh.601012", "sh.600887", "sh.601668",
    "sh.600030", "sh.601398", "sh.601088", "sh.600309", "sh.600585",
    "sz.000858", "sz.000333", "sz.002594", "sz.300750", "sz.000651",
]


@st.cache_data(ttl=7200)
def run_all_strategies(symbol="sh.000300"):
    """单标的策略对比 — 全部在同一个标的上跑（近一年）"""
    store = DataStore("data/quant.db")
    start = (date.today() - timedelta(days=365)).isoformat()
    end = date.today().isoformat()
    df = store.load("ashare", "daily", symbols=[symbol], start=start)
    if df.empty:
        from data.sources.ashare import AShareSource
        ashare = AShareSource()
        df = ashare.get_history([symbol], start, end)
        store.save(df, "ashare", "daily")

    # ── 单标的策略（含移植的择时/日历类）──
    strategies = {
        "① Buy&Hold (基准)":    BuyAndHoldStrategy(),
        "② DualMA (5/20)":      DualMAStrategy(5, 20),
        "③ Bollinger (20,2)":   BollingerStrategy(20, 2.0),
        "④ Turtle (20/10)":      TurtleStrategy(20, 10, 20, 2.0),
        "⑤ 52W High (250/60)":  FiftyTwoWeekHighStrategy(250, 60),
        "⑥ RSRS (18,±0.5)":     RSRSStrategy(18, 0.5, -0.5),
        "⑦ MultiFactor (top5)": MultiFactorStrategy(top_k=5),
        "⑧ Pairs (Z±2)":        PairsStrategy(60, 2.0, 0.0),
        "⑨ QMT SVM (120d)":     QMTSVMStrategy(train_days=120, retrain_freq=20),
        "⑩ QMT ARIMA (2,1,2)":  QMTARIMAStrategy(history=120, refit_freq=5),
        "⑪ QMT 上证50 MA":      QMTIndexMAStrategy("上证50", 5, 20),
        "⑫ TSMOM (252d)":       TSMOMStrategy(252, 21),
        "⑬ Faber (200d)":       FaberTrendStrategy(200, 21),
        "⑭ 月末效应":            TurnOfMonthStrategy(1, 3),
    }

    reports = {}
    daily_rets = {}
    errors = {}

    progress = st.progress(0, "运行中...")
    total = len(strategies)
    for i, (name, strat) in enumerate(strategies.items()):
        progress.progress((i + 1) / total, f"回测: {name}")
        try:
            engine = BacktestEngine(df, strat, 1_000_000, 0.001, 0.0003, lot_size=1)
            r = engine.run()
            reports[name] = r
            navs = np.array([n for _, n in r.nav_history])
            if len(navs) > 1:
                daily_rets[name] = np.diff(navs) / navs[:-1]
        except Exception as e:
            errors[name] = str(e)[:80]
    progress.empty()

    # 组合（只用产生收益数据的策略）
    if daily_rets:
        combiner = StrategyCombiner(
            {k: strategies[k] for k in daily_rets if k in strategies},
            InvVolAllocator(), 1_000_000,
        )
        try:
            combo_report = combiner.run(df)
            corr_matrix = combiner.get_correlation_matrix()
        except Exception:
            combo_report = None
            corr_matrix = pd.DataFrame()
    else:
        combo_report = None
        corr_matrix = pd.DataFrame()

    return df, reports, daily_rets, combo_report, corr_matrix, errors


def _run_cross_sectional():
    """截面因子对比 — 在沪深300蓝筹池上跑 4 个移植的因子策略"""
    start = (date.today() - timedelta(days=365 * 3)).isoformat()
    end = date.today().isoformat()
    symbols = ["sh.000300"] + CROSS_SECTION_POOL

    cache = CachedFetcher()
    with st.spinner("拉取股票池数据（指数 + 20 只蓝筹）..."):
        df = cache.get(symbols, start, end)

    factors = {
        "BAB 低Beta":      BettingAgainstBetaStrategy(top_k=5),
        "残差动量":         ResidualMomentumStrategy(top_k=5),
        "偏度因子":         SkewnessFactorStrategy(top_k=5),
        "12月周期":         Seasonality12MStrategy(top_k=5),
    }

    reports, errors = {}, {}
    progress = st.progress(0, "运行截面因子...")
    for i, (name, strat) in enumerate(factors.items()):
        progress.progress((i + 1) / len(factors), f"回测: {name}")
        try:
            # 等权 5 只 → 每只约 20% 资金
            engine = BacktestEngine(df, strat, 1_000_000, 0.001, 0.0003,
                                    position_percent=1.0 / 5, lot_size=100)
            reports[name] = engine.run()
        except Exception as e:
            errors[name] = str(e)[:80]
    progress.empty()
    return reports, errors


def _run_paired_switching():
    """股债轮动 — 沪深300ETF vs 国债ETF"""
    start = (date.today() - timedelta(days=365 * 3)).isoformat()
    end = date.today().isoformat()
    cache = CachedFetcher()
    with st.spinner("拉取股票/债券 ETF 数据..."):
        df = cache.get(["sh.510300", "sh.511010"], start, end)
    engine = BacktestEngine(df, PairedSwitchingStrategy(), 1_000_000, 0.001, 0.0003,
                            position_percent=1.0, lot_size=1)
    return engine.run()


def _report_rows(reports: dict) -> list[dict]:
    rows = []
    for name, r in sorted(reports.items()):
        rows.append({
            "策略": name,
            "收益": f"{r.total_return*100:.2f}%",
            "Sharpe": f"{r.sharpe_ratio:.3f}",
            "MDD": f"{r.max_drawdown*100:.2f}%",
            "Calmar": f"{r.calmar_ratio:.3f}",
            "交易": r.total_trades,
            "胜率": f"{r.win_rate*100:.0f}%" if r.total_trades > 0 else "—",
            "盈亏比": f"{r.profit_factor:.2f}" if r.total_trades > 0 else "—",
        })
    return rows


def _net_value_chart(reports: dict, title: str):
    n = len(reports)
    colors = plt.cm.tab10(np.linspace(0, 1, max(n, 1)))
    fig, ax = plt.subplots(figsize=(12, 6))
    for (name, r), color in zip(reports.items(), colors):
        navs = np.array([n for _, n in r.nav_history])
        dates = [t for t, _ in r.nav_history]
        ax.plot(dates, navs / 1_000_000, lw=0.9, color=color, label=name)
    ax.axhline(y=1, color="gray", ls="--", alpha=0.3)
    ax.legend(ncol=2, fontsize=8, loc="upper left")
    ax.set_title(title, fontweight="bold")
    ax.set_ylabel("Net Value")
    ax.grid(True, alpha=0.3)
    fig.autofmt_xdate()
    st.pyplot(fig)
    plt.close(fig)


def show():
    st.title("全部策略对比")
    st.caption("单标的策略在同一标的上对比 + 截面因子在一篮子股票上对比")

    # ══════════════════════════════════════════
    # 第一区：单标的策略对比
    # ══════════════════════════════════════════
    st.subheader("一、单标的策略对比（沪深300，近一年）")

    with st.spinner("正在计算所有策略回测..."):
        df, reports, daily_rets, combo_report, corr_matrix, errors = run_all_strategies()

    if errors:
        with st.expander(f"⚠ {len(errors)} 个策略异常（点击展开）"):
            for name, err in errors.items():
                st.caption(f"{name}: {err}")

    # ── 汇总表 ──
    st.markdown("#### 绩效汇总")
    rows = _report_rows(reports)
    if combo_report is not None:
        rows.append({
            "策略": "🏆 组合 (InvVol)",
            "收益": f"{combo_report.total_return*100:.2f}%",
            "Sharpe": f"{combo_report.sharpe_ratio:.3f}",
            "MDD": f"{combo_report.max_drawdown*100:.2f}%",
            "Calmar": f"{combo_report.calmar_ratio:.3f}",
            "交易": "—", "胜率": "—", "盈亏比": "—",
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # ── 净值对比图 ──
    st.divider()
    st.subheader("净值曲线全景对比")
    _net_value_chart(reports, f"All {len(reports)} Strategies + Combo (CSI 300, 近一年)")

    # ── 回撤对比 ──
    st.subheader("回撤曲线对比")
    fig2, ax2 = plt.subplots(figsize=(12, 4))
    colors = plt.cm.tab10(np.linspace(0, 1, max(len(reports), 1)))
    for (name, r), color in zip(reports.items(), colors):
        navs = np.array([n for _, n in r.nav_history])
        if len(navs) < 2:
            continue
        running_max = np.maximum.accumulate(navs)
        dd = (navs - running_max) / running_max * 100
        dates = [t for t, _ in r.nav_history]
        ax2.plot(dates, dd, lw=0.6, color=color, alpha=0.7, label=name)
    ax2.axhline(y=-5, color="orange", ls="--", alpha=0.4, lw=0.8)
    ax2.set_ylabel("Drawdown %")
    ax2.set_xlabel("Date")
    ax2.legend(ncol=2, fontsize=7, loc="lower left")
    ax2.grid(True, alpha=0.3)
    fig2.autofmt_xdate()
    st.pyplot(fig2)
    plt.close(fig2)

    # ── 相关性矩阵 ──
    st.divider()
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("策略日收益相关性")
        if not corr_matrix.empty:
            fig3, ax3 = plt.subplots(figsize=(6, 6))
            short_names = {k: k.split("(")[0].strip() for k in corr_matrix.columns}
            labels = [short_names.get(c, c) for c in corr_matrix.columns]
            im = ax3.imshow(corr_matrix, cmap="RdYlGn", vmin=-1, vmax=1, aspect="auto")
            ax3.set_xticks(range(len(labels)))
            ax3.set_yticks(range(len(labels)))
            ax3.set_xticklabels(labels, rotation=45, ha="right", fontsize=7)
            ax3.set_yticklabels(labels, fontsize=7)
            for i in range(len(labels)):
                for j in range(len(labels)):
                    val = corr_matrix.iloc[i, j]
                    ax3.text(j, i, f"{val:.2f}", ha="center", va="center",
                             fontsize=6, color="white" if abs(val) > 0.4 else "black")
            ax3.set_title("Strategy Return Correlation", fontweight="bold", fontsize=10)
            plt.colorbar(im, shrink=0.8)
            st.pyplot(fig3)
            plt.close(fig3)

    with col2:
        st.subheader("组合资金分配 (InvVol)")
        st.markdown("""
        **波动率倒数加权** — 最稳健的方法:
        - 高波动策略 → 分得少
        - 低波动策略 → 分得多
        - 只依赖波动率持续性(可预测)
        - 不碰收益预测(不可预测)
        """)

    if combo_report is not None:
        st.divider()
        st.subheader("组合绩效")
        valid_sharpes = [r.sharpe_ratio for r in reports.values() if not np.isnan(r.sharpe_ratio)]
        avg_sharpe = np.mean(valid_sharpes) if valid_sharpes else 0
        cols = st.columns(4)
        cols[0].metric("组合 Sharpe", f"{combo_report.sharpe_ratio:.3f}",
                       delta=f"{combo_report.sharpe_ratio - avg_sharpe:.3f} vs 均值")
        cols[1].metric("组合 MDD", f"{combo_report.max_drawdown*100:.2f}%")
        cols[2].metric("组合收益", f"{combo_report.total_return*100:.2f}%")
        cols[3].metric("组合波动", f"{combo_report.annual_volatility*100:.1f}%")

    # ══════════════════════════════════════════
    # 第二区：截面因子对比（需要一篮子股票排名）
    # ══════════════════════════════════════════
    st.divider()
    st.subheader("二、截面因子对比（沪深300蓝筹池，Top5，近三年）")
    st.caption("这 4 个因子需要在一篮子股票里打分排名选 TopN，无法在单标的上跑。"
               "均为 long-only 退化版（引擎不支持做空）。")

    try:
        xreports, xerrors = _run_cross_sectional()
    except Exception as e:
        st.error(f"截面因子回测失败: {e}")
        xreports, xerrors = {}, {}

    if xerrors:
        with st.expander(f"⚠ {len(xerrors)} 个因子异常"):
            for name, err in xerrors.items():
                st.caption(f"{name}: {err}")

    if xreports:
        st.dataframe(pd.DataFrame(_report_rows(xreports)), use_container_width=True, hide_index=True)
        _net_value_chart(xreports, "Cross-Sectional Factors (沪深300蓝筹池, Top5)")

    # ══════════════════════════════════════════
    # 第三区：股债轮动（需股票+债券两个 ETF）
    # ══════════════════════════════════════════
    st.divider()
    st.subheader("三、股债轮动（沪深300ETF vs 国债ETF，近三年）")
    try:
        p_report = _run_paired_switching()
        st.dataframe(pd.DataFrame(_report_rows({"股债轮动 (510300/511010)": p_report})),
                     use_container_width=True, hide_index=True)
    except Exception as e:
        st.error(f"股债轮动回测失败: {e}")
