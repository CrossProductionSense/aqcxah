# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
A股全市场证券池 — 股票 / 指数 / ETF, 从 baostock 实时获取

用法:
  from data.ashare_pool import fetch_all_stocks, fetch_all_indices, fetch_all_etfs, search_securities
  stocks = fetch_all_stocks()   # {名称 (sh.600519): sh.600519, ...}
  indices = fetch_all_indices() # {沪深300 (sh.000300): sh.000300, ...}
  etfs = fetch_all_etfs()       # {沪深300ETF (sh.510300): sh.510300, ...}
  hits = search_securities("300")  # 同时搜股票/指数/ETF

缓存: 首次调用约几秒~十几秒, 之后内存秒读.
"""

ALL_STOCKS_CACHE: dict[str, str] | None = None
ALL_INDICES_CACHE: dict[str, str] | None = None
ALL_ETFS_CACHE: dict[str, str] | None = None


def _recent_weekday() -> str:
    """返回最近一个工作日的 YYYY-MM-DD（用于 baostock 接口避开周末返回空）"""
    from datetime import date, timedelta
    d = date.today()
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.isoformat()


def fetch_all_stocks() -> dict[str, str]:
    """
    从 baostock 获取全市场 A 股列表 (~5000 只)
    过滤: ST/退市
    """
    global ALL_STOCKS_CACHE
    if ALL_STOCKS_CACHE is not None:
        return ALL_STOCKS_CACHE

    import baostock as bs
    bs.login()
    try:
        rs = bs.query_stock_basic()
        result = {}
        while rs.next():
            row = rs.get_row_data()
            code, name, _, _, stype, status = row
            if stype == '1' and status == '1' and 'ST' not in name and '退' not in name:
                result[f'{name} ({code})'] = code
        ALL_STOCKS_CACHE = result
        return result
    finally:
        bs.logout()


def fetch_all_indices() -> dict[str, str]:
    """
    从 baostock 获取 A 股主要指数列表 (~500 只)
    指数代码特征: sh.000xxx / sz.399xxx
    """
    global ALL_INDICES_CACHE
    if ALL_INDICES_CACHE is not None:
        return ALL_INDICES_CACHE

    import baostock as bs
    bs.login()
    try:
        # query_all_stock 不传 day 时默认今天，遇到周末/节假日会返回空，
        # 故显式回退到最近的工作日。
        rs = bs.query_all_stock(day=_recent_weekday())
        result = {}
        while rs.next():
            row = rs.get_row_data()
            code, trade_status, name = row[0], row[1], row[2]
            # 只留可交易、且为指数代码段（沪市 sh.000 / 深市 sz.399）
            if trade_status != '1':
                continue
            if code.startswith('sh.000') or code.startswith('sz.399'):
                result[f'{name} ({code})'] = code
        ALL_INDICES_CACHE = result
        return result
    finally:
        bs.logout()


def fetch_all_etfs() -> dict[str, str]:
    """
    从 baostock 获取 A 股 ETF 列表
    ETF 代码特征: 沪市 51/56/58 开头, 深市 15/16 开头
    """
    global ALL_ETFS_CACHE
    if ALL_ETFS_CACHE is not None:
        return ALL_ETFS_CACHE

    import baostock as bs
    bs.login()
    try:
        rs = bs.query_all_stock(day=_recent_weekday())
        result = {}
        while rs.next():
            row = rs.get_row_data()
            code, trade_status, name = row[0], row[1], row[2]
            if trade_status != '1':
                continue
            tail = code.split('.')[-1]
            is_etf = (code.startswith('sh.') and (tail.startswith('51')
                                                  or tail.startswith('56')
                                                  or tail.startswith('58'))) or \
                     (code.startswith('sz.') and (tail.startswith('15')
                                                  or tail.startswith('16')))
            if is_etf:
                result[f'{name} ({code})'] = code
        ALL_ETFS_CACHE = result
        return result
    finally:
        bs.logout()


def get_code_list() -> list[str]:
    """返回纯股票代码列表"""
    return list(fetch_all_stocks().values())


def search_securities(term: str, limit: int = 100) -> list[tuple[str, str, str]]:
    """
    统一搜索股票 + 指数 + ETF, 返回 [(显示标签, 代码, 类型), ...]
    类型 ∈ {"股票", "指数", "ETF"}
    """
    term = (term or "").upper().strip()
    if not term:
        return []

    hits: list[tuple[str, str, str]] = []
    for pool, typ in [
        (fetch_all_stocks(), "股票"),
        (fetch_all_indices(), "指数"),
        (fetch_all_etfs(), "ETF"),
    ]:
        for label, code in pool.items():
            # 同时匹配名称和代码（去掉市场前缀后也匹配，方便敲 600519 / 000300）
            code_tail = code.split('.')[-1]
            if term in label.upper() or term in code.upper() or term in code_tail:
                hits.append((label, code, typ))
            if len(hits) >= limit:
                return hits
    return hits


def is_index_or_etf(code: str) -> bool:
    """判断代码是否为指数/ETF（用于自动决定 lot_size=1）"""
    if not code:
        return False
    return (code.startswith('sh.000') or code.startswith('sz.399')  # 指数
            or code.startswith('sh.51') or code.startswith('sh.56')
            or code.startswith('sh.58')                             # 沪 ETF
            or code.startswith('sz.15') or code.startswith('sz.16'))  # 深 ETF
