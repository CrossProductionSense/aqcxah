# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
财务截面因子策略 — 小市值 / 价值 / ROE

三个经典财务因子，依赖 baostock 财报数据（ROE/总股本/净资产等）。

学术依据:
  小市值溢价: 小市值股票长期跑赢大市值（规模效应，夏普0.747）
  价值因子:   低市净率(B/M)股票长期跑赢（价值效应，夏普0.526）
  ROE因子:    高净资产收益率公司更优质（盈利能力）

── Point-in-time 取数（防前视，2026-09-11 修复）──
原实现用 `date.today().year` 取「此刻可得的最新财报」，且整段回测复用同一
份快照 —— 等于拿 2026 年的财报去做 2020 年的选股，属严重前视偏差。

现改为按调仓时点 `as_of` 取数：只接受披露日 `pubDate <= as_of` 的财报，
并取其中报告期最新的一期，即「该调仓日当时真正可得的财报」。
`as_of` 由 `CrossSectionalStrategy._plan_rebalance` 在每个调仓时点注入。

数据源：baostock `query_profit_data` 的返回里自带 `pubDate`（实际披露日）
与 `statDate`（报告期末），无需额外数据源。

已知局限（如实声明，非代码可解）：
  baostock 返回的是财报的**当前版本**，而非「当时披露的版本」。若公司后续
  发生财报重述/更正，历史时点会读到修订后的数值。这是免费数据源的共同局限。
"""

from datetime import date, datetime

from .cross_sectional import CrossSectionalStrategy
from data.sources.ashare import AShareSource


def _parse_pub_date(fin: dict) -> date | None:
    """从财报 dict 解析披露日 pubDate；缺失或无法解析返回 None（保守排除）"""
    raw = str((fin or {}).get("pubDate") or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return None


class FundamentalFactorStrategy(CrossSectionalStrategy):
    """财务因子基类 — 按 as_of 做 point-in-time 取数 + 双层缓存"""

    # 单次取数最多向前扫描的季度数（覆盖 A 股最长披露滞后，4 个季度足够，
    # 留 8 个季度余量以应对停牌/补披露等异常）
    MAX_LOOKBACK_QUARTERS = 8

    def __init__(self, top_k=10, rebalance_days=60):
        super().__init__(top_k=top_k, rebalance_days=rebalance_days, min_history=5)
        self._source = AShareSource()
        # 原始财报响应缓存：键 (symbol, year, quarter)。原始响应与 as_of 无关，
        # 故可跨调仓日复用 —— 这是控制 baostock 请求量的关键。
        self._raw_cache: dict[tuple[str, int, int], dict] = {}
        # PIT 选择结果缓存：键 (symbol, as_of)
        self._pit_cache: dict[tuple[str, date], dict] = {}

    def _raw_financial(self, symbol: str, year: int, quarter: int) -> dict:
        """取单期原始财报（带缓存）；任何异常降级为空 dict，不向上抛"""
        key = (symbol, year, quarter)
        if key not in self._raw_cache:
            try:
                self._raw_cache[key] = (
                    self._source.get_financial_data(symbol, year, quarter) or {}
                )
            except Exception:
                self._raw_cache[key] = {}
        return self._raw_cache[key]

    def _get_financial(self, symbol: str, as_of: date | None = None) -> dict:
        """
        取「截至 as_of 已披露」的最新一期财报 —— point-in-time 安全。

        算法：从 as_of 所在季度起向前逐季扫描，返回第一个满足
        `pubDate <= as_of` 的报告期。披露日缺失的报告期一律跳过（保守排除），
        宁可少用数据，也不用错数据。

        Raises:
            RuntimeError: 未能确定 as_of。回测路径由
                `CrossSectionalStrategy._plan_rebalance` 注入 self._as_of；
                直接调用 _score_stock 时须先手动设置 strategy._as_of，
                以免静默退化成「用最新财报」的前视行为。
        """
        if as_of is None:
            as_of = getattr(self, "_as_of", None)
        if as_of is None:
            raise RuntimeError(
                f"{type(self).__name__}: 无法确定取数时点 as_of。财务因子必须"
                "按 point-in-time 取数，否则会用上未来财报。回测中由 "
                "_plan_rebalance 自动注入；手动调用请先设置 strategy._as_of。"
            )

        ckey = (symbol, as_of)
        if ckey in self._pit_cache:
            return self._pit_cache[ckey]

        y, q = as_of.year, (as_of.month - 1) // 3 + 1
        for _ in range(self.MAX_LOOKBACK_QUARTERS):
            fin = self._raw_financial(symbol, y, q)
            if fin:
                pub = _parse_pub_date(fin)
                if pub is not None and pub <= as_of:
                    self._pit_cache[ckey] = fin
                    return fin
            q -= 1
            if q == 0:
                y, q = y - 1, 4

        self._pit_cache[ckey] = {}
        return {}


class SmallCapStrategy(FundamentalFactorStrategy):
    """小市值因子选股 — 买总市值最小的股票"""

    name = "小市值因子"
    category = "截面Alpha"
    description = "买入总市值最小的TopN股票(规模效应, 学术夏普0.747)"

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        if len(prices) < self.min_history:
            return None
        close = prices[-1]
        fin = self._get_financial(symbol)
        total_share = float(fin.get("totalShare", 0) or 0)
        if total_share <= 0:
            return None
        market_cap = total_share * close
        return float(-market_cap)  # 市值越小得分越高


class ValueFactorStrategy(FundamentalFactorStrategy):
    """价值因子选股 — 买低市净率(B/M高)的股票"""

    name = "价值因子(B/M)"
    category = "截面Alpha"
    description = "买入账面价值/市值比最高的TopN股票(价值效应, 学术夏普0.526)"

    def _score_stock(self, symbol):
        prices = list(self._price_history[symbol])
        if len(prices) < self.min_history:
            return None
        close = prices[-1]
        fin = self._get_financial(symbol)
        # 净资产 ≈ 总股本 × 每股净资产，用 epsTTM 和 roe 估算
        roe = float(fin.get("roeAvg", 0) or 0)
        eps = float(fin.get("epsTTM", 0) or 0)
        if eps <= 0 or roe <= 0:
            return None
        # 每股净资产 = eps / roe，账面价值 = 每股净资产 × 总股本
        book_per_share = eps / roe
        total_share = float(fin.get("totalShare", 0) or 0)
        book_value = book_per_share * total_share
        market_cap = total_share * close
        if market_cap <= 0:
            return None
        bm = book_value / market_cap  # 账面/市值比，越高越便宜
        return float(bm)


class ROEStrategy(FundamentalFactorStrategy):
    """ROE因子选股 — 买净资产收益率最高的股票"""

    name = "ROE因子"
    category = "截面Alpha"
    description = "买入净资产收益率最高的TopN股票(盈利能力)"

    def _score_stock(self, symbol):
        fin = self._get_financial(symbol)
        roe = float(fin.get("roeAvg", 0) or 0)
        if roe <= 0:
            return None
        return float(roe)
