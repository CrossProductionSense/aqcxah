# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
截面选股策略基类 — 多股票打分排名

子类只需实现 _score_stock(symbol) -> float，
框架自动处理: 每 rebalance_days 个交易日调仓、排名选TopN、买卖信号。

调仓机制:
  引擎按日推送多个标的的 bar，同一调仓日的买卖信号无法一次性返回，
  因此调仓时先把差集存入 _pending_buy / _pending_sell 队列，
  再随各标的的 bar 逐个排空（卖出优先，先释放现金）。
  当日无 bar 的标的顺延补发。_current_holdings 只在信号真正发出时才增删。

用法:
    class MyFactorStrategy(CrossSectionalStrategy):
        name = "我的因子"
        category = "截面Alpha"
        description = "..."

        def _score_stock(self, symbol):
            return float(...)

注意:
  回测时须传 position_percent=1/top_k，否则第一笔买入会吃掉全部资金。
"""

from datetime import date

from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent


class CrossSectionalStrategy(Strategy):
    """截面选股策略基类 — 按交易日定期排名选 TopN"""

    # 子类覆盖
    name = "截面策略"
    category = "截面Alpha"
    description = ""

    def __init__(
        self,
        top_k: int = 10,
        rebalance_days: int = 20,
        min_history: int = 20,
    ):
        super().__init__()
        self.top_k = top_k
        self.rebalance_days = rebalance_days
        self.min_history = min_history
        # 不参与选股的标的（如基准指数），子类按需填入
        self.exclude_symbols: set[str] = set()
        self._current_holdings: set[str] = set()  # 已真正发出买入信号的股票
        self._trade_days: list = []               # 记录所有交易日（去重）
        self._days_since_rebalance: int = 0       # 距上次成功调仓的交易日数
        self._pending_sell: set[str] = set()      # 待发卖出信号队列
        self._pending_buy: set[str] = set()       # 待发买入信号队列
        # 当前调仓时点（由 _plan_rebalance 注入）。需要 point-in-time 取数的
        # 子类（财务因子等）读它来确保只用「该日之前已披露」的数据。
        self._as_of: date | None = None

    def _score_stock(self, symbol: str) -> float | None:
        """单只股票得分 — 子类实现"""
        raise NotImplementedError

    def _plan_rebalance(self) -> bool:
        """
        制定本轮调仓计划：对全池打分排名，把差集存入待发队列。

        返回 True 表示计划生成成功（可选标的够 top_k），
        返回 False 表示池子还不够，本轮跳过、下个交易日再试。
        """
        # 注入当前调仓时点。财务因子等需要 point-in-time 取数的子类通过
        # self._as_of 读取，避免把该日之后才披露的数据用进选股（前视偏差）。
        self._as_of = self._trade_days[-1] if self._trade_days else None

        scores = {}
        for sym in list(self._price_history.keys()):
            if sym in self.exclude_symbols:
                continue
            s = self._score_stock(sym)
            if s is not None:
                scores[sym] = s

        if len(scores) < self.top_k:
            return False

        # 排名选 TopN
        ranked = sorted(scores, key=scores.get, reverse=True)[: self.top_k]
        new_holdings = set(ranked)

        # 卖出 = 已持有但已落选；买入 = 入选但尚未持有
        self._pending_sell = self._current_holdings - new_holdings
        self._pending_buy = new_holdings - self._current_holdings
        return True

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)

        d = bar.timestamp.date() if hasattr(bar.timestamp, 'date') else bar.timestamp

        # 新交易日 → 推进调仓计数（同日多只股票只推进一次）
        if not self._trade_days or self._trade_days[-1] != d:
            self._trade_days.append(d)
            self._days_since_rebalance += 1

            # 满 rebalance_days 个交易日才调仓，且计划成功才归零计数
            if self._days_since_rebalance >= self.rebalance_days:
                if self._plan_rebalance():
                    self._days_since_rebalance = 0

        # 排空待发队列：卖出优先（先释放现金），再买入。
        # 当日没有 bar 的标的会顺延到它下次出现时补发。
        if bar.symbol in self._pending_sell:
            self._pending_sell.discard(bar.symbol)
            self._current_holdings.discard(bar.symbol)
            return self._ask(bar)

        if bar.symbol in self._pending_buy:
            self._pending_buy.discard(bar.symbol)
            self._current_holdings.add(bar.symbol)
            return self._bid(bar)

        return None
