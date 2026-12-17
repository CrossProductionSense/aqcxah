# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
模拟盘引擎 v5 — 标的池可配 + 策略按需 + 线程并行 + 按日对齐回放

缓存: CachedFetcher → SQLite → 第二次跑 100x 快
标的池: 核心蓝筹(默认) / 全市场 / 自定义
策略: 轻量策略默认勾选, 重策略(SVM/ARIMA)默认不勾
回放: 按交易日分组(时间对齐), 每只标的等权分配资金, 每日统一计价
并行: ThreadPool 按策略并行, 数据只加载一次
历史: 每次运行保存独立时间戳快照到 paper_history/
"""
import json
import sys
import os
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import date, datetime, timedelta
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from data.cache import CachedFetcher
from data.ashare_pool import get_code_list
from data.store import DataStore
from backtest.event import MarketEvent
from backtest.strategy import DualMAStrategy, BuyAndHoldStrategy, Strategy
from strategies.bollinger import BollingerStrategy
from strategies.turtle import TurtleStrategy
from strategies.rsrs import RSRSStrategy
from strategies.qmt_svm import QMTSVMStrategy
from strategies.qmt_arima import QMTARIMAStrategy
from strategies.qmt_index_ma import QMTIndexMAStrategy
from strategies.multifactor import MultiFactorStrategy
from strategies.pairs import PairsStrategy
from strategies.tsmom import TSMOMStrategy
from strategies.faber_trend import FaberTrendStrategy
from strategies.turn_of_month import TurnOfMonthStrategy
from execution.paper_broker import PaperBroker
from execution.oms import OrderManager

STATE_FILE_INDIVIDUAL = PROJECT_ROOT / "data" / "paper_individual.json"
STATE_FILE_COMBO = PROJECT_ROOT / "data" / "paper_combo.json"
HISTORY_DIR = PROJECT_ROOT / "data" / "paper_history"

# ── 核心蓝筹池（~30 只流动性好的大票，模拟盘默认标的池）──
BLUE_CHIP_POOL = [
    "sh.600519", "sh.601318", "sh.600036", "sh.600900", "sh.601899",
    "sh.600276", "sh.601166", "sh.601012", "sh.600887", "sh.601668",
    "sh.600030", "sh.601398", "sh.601088", "sh.600309", "sh.600585",
    "sh.600690", "sh.601601", "sh.600028", "sh.600104", "sh.601857",
    "sz.000858", "sz.000333", "sz.002594", "sz.300750", "sz.000651",
    "sz.000001", "sz.002415", "sz.000725", "sz.300059", "sz.002475",
]

# ── 轻量单标的策略（默认勾选，快）──
DEFAULT_STRATEGIES = {
    "Buy&Hold":   lambda: BuyAndHoldStrategy(),
    "DualMA":     lambda: DualMAStrategy(5, 20),
    "Bollinger":  lambda: BollingerStrategy(20, 2.0),
    "Turtle":     lambda: TurtleStrategy(20, 10, 20, 2.0),
    "RSRS":       lambda: RSRSStrategy(18, 0.5, -0.5),
    "IndexMA":    lambda: QMTIndexMAStrategy("上证50", 5, 20),
    "TSMOM":      lambda: TSMOMStrategy(252, 21),
    "Faber":      lambda: FaberTrendStrategy(200, 21),
    "TurnOfMonth": lambda: TurnOfMonthStrategy(1, 3),
}

# ── 重策略 / 截面策略（默认不勾，慢或逐股票模式下语义不符）──
HEAVY_STRATEGIES = {
    "MultiFactor": lambda: MultiFactorStrategy(top_k=5),
    "Pairs":      lambda: PairsStrategy(60, 2.0, 0.0),
    "SVM":        lambda: QMTSVMStrategy(train_days=120, retrain_freq=20),
    "ARIMA":      lambda: QMTARIMAStrategy(history=120, refit_freq=5),
}

ALL_STRATEGIES = {**DEFAULT_STRATEGIES, **HEAVY_STRATEGIES}

_CACHE_SYMS: list[str] | None = None


def _get_symbols(pool: str = "blue_chip", custom: list[str] | None = None) -> list[str]:
    """
    按标的池返回代码列表。

    pool: "blue_chip"(默认核心蓝筹) / "all"(全市场, 慢) / "custom"(自定义)
    """
    global _CACHE_SYMS
    if pool == "all":
        if _CACHE_SYMS is None:
            _CACHE_SYMS = get_code_list()
        return _CACHE_SYMS
    if pool == "custom":
        return list(custom or [])
    return list(BLUE_CHIP_POOL)


@dataclass
class StrategyReport:
    name: str = ""
    cash: float = 0
    nav: float = 0
    total_return: str = "0.00%"
    positions: dict = field(default_factory=dict)
    buys: list = field(default_factory=list)
    sells: list = field(default_factory=list)
    nav_history: list = field(default_factory=list)
    bench_history: list = field(default_factory=list)
    trade_count: int = 0
    win_rate: str = "—"
    sharpe: float = 0.0
    mdd: str = "0.00%"
    bench_return: str = "0.00%"


def _bench_return(navs: list[tuple], bench_close: dict) -> str:
    """计算 vs 沪深300 的基准收益"""
    if not bench_close or not navs:
        return "—"
    first_d, last_d = navs[0][0], navs[-1][0]
    bench_keys = list(bench_close.keys())
    bench_vals = list(bench_close.values())
    b_first = bench_close.get(first_d, bench_close.get(min(bench_keys) if bench_keys else 0, 0))
    b_last = bench_close.get(last_d, bench_vals[-1] if bench_vals else 0)
    if b_first and b_first > 0:
        return f"{(b_last / b_first - 1) * 100:.2f}%"
    return "—"


def _replay_strategy(name: str, strat: Strategy, df: pd.DataFrame,
                     cash: float, n_symbols: int, bench_close: dict) -> StrategyReport:
    """
    单个策略在标的池上按「交易日分组」回放。

    关键修正（相对旧版逐 symbol 串行）:
      1. 按 date 分组，同一天所有标的的 bar 先喂给策略 → 时间对齐
      2. 每只标的等权分配资金: 预算 = cash * 0.95 / n_symbols
      3. 每日收盘用当天所有标的的价格统一 mark_to_market
    """
    broker = PaperBroker(cash, 0.001, 0.0003)
    oms = OrderManager(broker, 300)
    navs: list[tuple] = []
    buys: list[dict] = []
    sells: list[dict] = []

    budget_per_symbol = cash * 0.95 / max(1, n_symbols)

    for dt, group in df.groupby("date", sort=True):
        prices: dict[str, float] = {}
        for row in group.itertuples(index=False):
            bar = MarketEvent(
                timestamp=row.date,
                symbol=row.symbol,
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                volume=float(row.volume),
            )
            prices[bar.symbol] = bar.close

            signal = strat.on_bar(bar)
            if signal is not None:
                d = signal.direction.value
                if d == "LONG":
                    qty = int(budget_per_symbol / bar.close / 100) * 100
                else:
                    qty = broker.positions.get(signal.symbol, {}).get("quantity", 0)
                if qty and qty > 0:
                    oms.submit(signal.symbol, d, qty)
                    (buys if d == "LONG" else sells).append({
                        "date": str(row.date)[:10], "symbol": signal.symbol,
                        "qty": qty, "price": round(bar.close, 2),
                    })
            oms.update(bar)

        # 当日收盘：所有持仓按当天价格统一计价
        navs.append((dt, broker.mark_to_market(prices)))

    pos_value = sum(p["quantity"] * (p["avg_cost"] or 0) for p in broker.positions.values())
    final_nav = broker.cash + pos_value

    nav_arr = [n for _, n in navs]
    rets = np.diff(nav_arr) / nav_arr[:-1] if len(nav_arr) >= 2 else np.array([])
    vol = float(np.std(rets, ddof=1) * np.sqrt(252)) if len(rets) > 0 else 0.0
    sharpe = float((np.mean(rets) * 252 - 0.025) / vol) if vol > 0 else 0.0
    running_max = np.maximum.accumulate(nav_arr)
    dd = float(np.min((nav_arr - running_max) / running_max)) if len(nav_arr) > 1 else 0.0

    return StrategyReport(
        name=name, cash=broker.cash, nav=final_nav,
        total_return=f"{(final_nav / cash - 1) * 100:.2f}%",
        positions={s: {"qty": p["quantity"], "avg_cost": round(p["avg_cost"], 2)}
                   for s, p in broker.positions.items()},
        buys=buys[-20:], sells=sells[-20:],
        nav_history=navs,
        trade_count=len(buys) + len(sells),
        sharpe=round(sharpe, 3), mdd=f"{dd * 100:.2f}%",
        bench_return=_bench_return(navs, bench_close),
    )


def _load_df_bench(symbols: list[str], start: str, end: str):
    """主线程加载数据 + 基准，返回 (df, n_symbols, bench_close)"""
    cache = CachedFetcher()
    df = cache.get(symbols, start, end)
    if df.empty:
        return df, 0, {}
    n_symbols = df["symbol"].nunique()
    try:
        df_bench = cache.get(["sh.000300"], start, end)
        bench_close = dict(zip(df_bench["date"], df_bench["close"]))
    except Exception:
        bench_close = {}
    return df, n_symbols, bench_close


def _run_strategies_parallel(strategy_factories: dict, df: pd.DataFrame,
                             n_symbols: int, cash: float, bench_close: dict,
                             max_workers: int) -> dict[str, StrategyReport]:
    """并行跑多个策略，返回 {name: StrategyReport}"""
    strategies = {name: factory() for name, factory in strategy_factories.items()}
    results: dict[str, StrategyReport] = {}
    workers = max(1, min(max_workers, len(strategies)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_replay_strategy, name, strat, df, cash, n_symbols, bench_close): name
                for name, strat in strategies.items()}
        for fut in as_completed(futs):
            name = futs[fut]
            report = fut.result()
            results[name] = report
            print(f"  {name:12s} NAV=¥{report.nav:,.0f} ({report.total_return}) "
                  f"vs 沪深300 {report.bench_return} 持仓{len(report.positions)}只")
    return results


class IndividualRunner:
    """PART 1: 每个策略独立拿全部资金运行（标的池 × 策略，线程并行）"""

    def __init__(
        self,
        symbols=None,
        initial_cash=1_000_000,
        strategies: dict | None = None,
        max_workers: int | None = None,
    ):
        self.symbols = symbols if symbols is not None else _get_symbols()
        self.cash = initial_cash
        self.strategy_factories = strategies if strategies is not None else ALL_STRATEGIES
        self.max_workers = max_workers or min(8, os.cpu_count() or 4)
        self.reports: dict[str, StrategyReport] = {}

    def run(self, start=None, end=None):
        if start is None:
            start = (date.today() - timedelta(days=400)).isoformat()
        if end is None:
            end = (date.today() - timedelta(days=1)).isoformat()

        df, n_symbols, bench_close = _load_df_bench(self.symbols, start, end)
        if df.empty:
            return {}
        print(f"📡 {n_symbols} symbols × {len(self.strategy_factories)} strategies "
              f"(cached, {self.max_workers} workers)")

        self.reports = _run_strategies_parallel(
            self.strategy_factories, df, n_symbols, self.cash, bench_close, self.max_workers,
        )
        self._save(df["date"].max(), bench_close)
        return self.reports

    def _save(self, last_date, df_bench=None):
        last_str = str(last_date)[:10]
        state = {
            "last_date": last_str, "cash": self.cash,
            "reports": {n: {
                "nav": r.nav, "total_return": r.total_return,
                "positions": r.positions, "trade_count": r.trade_count,
                "sharpe": r.sharpe, "mdd": r.mdd, "win_rate": r.win_rate,
                "bench_return": r.bench_return,
                "buys": r.buys, "sells": r.sells,
                "nav_history": [(str(t)[:19], float(n)) for t, n in r.nav_history[-252:]],
            } for n, r in self.reports.items()},
        }
        STATE_FILE_INDIVIDUAL.parent.mkdir(parents=True, exist_ok=True)
        with open(STATE_FILE_INDIVIDUAL, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, default=str)

        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        snap = {**state, "timestamp": datetime.now().isoformat()}
        snap_path = HISTORY_DIR / f"paper_{last_str}.json"
        with open(snap_path, "w", encoding="utf-8") as f:
            json.dump(snap, f, indent=2, default=str)

    @staticmethod
    def load_state():
        if STATE_FILE_INDIVIDUAL.exists():
            with open(STATE_FILE_INDIVIDUAL, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    @staticmethod
    def load_history():
        """返回所有历史快照"""
        if not HISTORY_DIR.exists():
            return []
        snaps = []
        for fp in sorted(HISTORY_DIR.glob("paper_*.json")):
            with open(fp, "r", encoding="utf-8") as f:
                snaps.append(json.load(f))
        return snaps


class ComboRunner:
    """
    PART 2: 用户指定权重的多策略组合。

    语义: 每个策略独立回测 → 各得日收益率 → 按权重合并日收益率 → 组合净值。
    （与 risk/combiner.py 的 StrategyCombiner 同构，但用用户固定权重。）
    """

    def __init__(
        self,
        weights: dict,
        cash: float = 1_000_000,
        symbols=None,
        max_workers: int | None = None,
    ):
        self.weights = {n: float(w) for n, w in weights.items()}
        self.cash = cash
        self.symbols = symbols if symbols is not None else _get_symbols()
        self.max_workers = max_workers or min(8, os.cpu_count() or 4)

    def run(self, start=None, end=None) -> StrategyReport:
        if start is None:
            start = (date.today() - timedelta(days=400)).isoformat()
        if end is None:
            end = (date.today() - timedelta(days=1)).isoformat()

        df, n_symbols, bench_close = _load_df_bench(self.symbols, start, end)
        if df.empty:
            return StrategyReport(name="Combo")

        factories = {name: ALL_STRATEGIES[name] for name in self.weights if name in ALL_STRATEGIES}
        reports = _run_strategies_parallel(factories, df, n_symbols, self.cash,
                                           bench_close, self.max_workers)

        # 每个策略的日收益率（日期集合一致，按位置对齐）
        daily_rets = {}
        for name, r in reports.items():
            navs = [n for _, n in r.nav_history]
            if len(navs) > 1:
                daily_rets[name] = np.diff(navs) / navs[:-1]

        if not daily_rets:
            return StrategyReport(name="Combo")

        min_len = min(len(r) for r in daily_rets.values())
        combined = np.zeros(min_len)
        for name, rets in daily_rets.items():
            w = self.weights.get(name, 0.0)
            combined += w * rets[-min_len:]

        # 组合净值
        nav = self.cash * np.cumprod(1 + combined)
        first_date = next((t for t, _ in next(iter(reports.values())).nav_history), None)
        combo_navs = [(first_date + pd.Timedelta(days=i), float(nav[i]))
                      for i in range(len(nav))] if first_date is not None else []

        vol = float(np.std(combined, ddof=1) * np.sqrt(252)) if len(combined) > 0 else 0.0
        sharpe = float((np.mean(combined) * 252 - 0.025) / vol) if vol > 0 else 0.0
        running_max = np.maximum.accumulate(nav)
        dd = float(np.min((nav - running_max) / running_max)) if len(nav) > 1 else 0.0
        final_nav = float(nav[-1]) if len(nav) > 0 else self.cash

        # 汇总持仓与交易
        positions: dict = {}
        buys, sells = [], []
        for r in reports.values():
            for s, p in r.positions.items():
                positions.setdefault(s, {"qty": 0, "avg_cost": 0.0})
                positions[s]["qty"] += p["qty"]
            buys.extend(r.buys)
            sells.extend(r.sells)

        return StrategyReport(
            name="Combo", cash=self.cash, nav=final_nav,
            total_return=f"{(final_nav / self.cash - 1) * 100:.2f}%",
            positions=positions, buys=buys[-20:], sells=sells[-20:],
            nav_history=combo_navs,
            trade_count=len(buys) + len(sells),
            sharpe=round(sharpe, 3), mdd=f"{dd * 100:.2f}%",
            bench_return=_bench_return(combo_navs, bench_close),
        )


def seed_all(cash=1_000_000, symbols=None, strategies=None, max_workers=None):
    """一次性跑所选策略, 生成种子数据"""
    print("=" * 60)
    print(f"  PART 1: 独立策略 (每个 ¥{cash:,}, {len(symbols or _get_symbols())} 只标的)")
    print("=" * 60)
    runner = IndividualRunner(
        symbols=symbols, initial_cash=cash,
        strategies=strategies, max_workers=max_workers,
    )
    return runner.run()
