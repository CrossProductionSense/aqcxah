# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
A 股数据源 — 同花顺 hithink-finance REST（fuyao.aicubes.cn）
（复用自评估：DSH工作区\输出\hithink-eval）

为什么这样实现（2026-09-08 实测结论，勿轻改）：
  1. 服务端 adjust=forward 复权口径有缺陷：高分红股早期历史会算成负价
     （茅台 2015 前复权 -117.7 vs baostock 143.46），且按请求窗口浮动基准、
     相邻窗口数值不连续。→ 一律用 adjust=none 原始价 + corporate-actions
     事件流在本地做等比前复权（误差 vs baostock ≤0.23%，多数 <0.01%）。
  2. 历史 K 线端点单次窗口 ≤10 年、单次仅一个 thscode → 超窗按 ≤3650 天切片。
  3. 事件流含"预告未来事件"（未到除权日的分红）→ 只应用 ex_date ≤ 本地数据
     末日的事件，否则会把未来分红提前折进历史（601318 曾差 1.97%）。
  4. 指数代码（sh.000xxx / sz.399xxx）：同花顺指数历史只回溯到 ~2021，
     无法满足 2015→今 的 benchmark → 委托 baostock AShareSource 兜底。
  5. 停牌日同花顺不返回行（baostock 会填 volume=0 假行）→ 数据更干净，
     get_history 的去重/对齐逻辑天然兼容。

依赖：requests（已装）。API Key 从环境变量 HITHINK_FINANCE_API_KEY 读取
（各项目 .env 维护，gitignore；无 Key 时抛错提示，不回退模拟数据）。
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

from .base import DataSource

logger = logging.getLogger(__name__)

BASE_URL = "https://fuyao.aicubes.cn"
MAX_WIN_MS = 3650 * 86400 * 1000      # 10 年（365×10 保守口径，实测可用）
RETRY_CODES = {4001, 5001, 5002, 5003}
MAX_RETRIES = 2
TZ = timezone.utc


def _api_key() -> str:
    key = os.environ.get("HITHINK_FINANCE_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "HITHINK_FINANCE_API_KEY 未配置（写在各项目 .env，gitignore 内）。"
            "申请地址: https://fuyao.aicubes.cn/admin"
        )
    return key


def _ms(yyyy_mm_dd: str) -> int:
    """'2015-01-01' → 毫秒 UTC（date 语义按 Asia/Shanghai 日界转换）"""
    dt = datetime.strptime(yyyy_mm_dd, "%Y-%m-%d")
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)


def bs2ths(symbol: str) -> str:
    """baostock 代码 → 同花顺 thscode（仅个股；指数不进本函数）"""
    market, _, code = symbol.rpartition(".")
    if market == "sh":
        return f"{code}.SH"
    if market == "sz":
        return f"{code}.SZ"
    raise ValueError(f"不支持的代码格式: {symbol}")


def is_index_symbol(symbol: str) -> bool:
    """baostock 指数前缀（sh.000xxx / sz.399xxx 等）"""
    return symbol.startswith(("sh.000", "sz.399"))


def _to_clean_date(series_ms) -> pd.Series:
    """date_ms（毫秒）→ 去时区 date（Asia/Shanghai 日界, 与 baostock 对齐）"""
    return pd.to_datetime(series_ms, unit="ms", utc=True).dt.tz_convert(
        "Asia/Shanghai").dt.tz_localize(None).dt.normalize()


def _get(path: str, params: dict, timeout: int = 60) -> dict:
    """带退避重试的 GET；返回业务 data（dict）。非 0 业务码抛 RuntimeError。"""
    url = f"{BASE_URL}{path}"
    headers = {"X-api-key": _api_key()}
    clean = {k: v for k, v in params.items() if v is not None}
    last = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.get(url, params=clean, headers=headers, timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
        except requests.RequestException as exc:
            last = exc
            time.sleep(1.5 * (2 ** attempt))
            continue
        code = payload.get("code", -1)
        if code == 0:
            return payload.get("data") or {}
        if code in RETRY_CODES and attempt < MAX_RETRIES:
            time.sleep(1.5 * (2 ** attempt))
            last = RuntimeError(
                f"hithink code={code} {payload.get('message')} "
                f"(request_id={payload.get('request_id')})")
            continue
        raise RuntimeError(
            f"hithink code={code} {payload.get('message')} "
            f"(request_id={payload.get('request_id')})"
        ) from None
    raise RuntimeError(f"hithink 请求失败: {last}") from last


# ---------------------------------------------------------------------------
# 复权引擎（本地等比前复权, 验证过 vs baostock ≤0.23%）
# ---------------------------------------------------------------------------

def forward_adjust_prices(
    raw: pd.DataFrame, events: pd.DataFrame, price_cols=("open", "high", "low", "close")
) -> pd.DataFrame:
    """
    raw: date/close(+open/high/low) 不复权日线, date 升序
    events: ex_date(去时区 date), div(每股现金), bonus(每股送转)

    前复权价 = raw价 × Π(事件日 > t 的系数)
      现金:  系数 = (除权前收 − div) / 除权前收     [等比例贴现]
      送转:  系数 = 1 / (1 + bonus)
    同一累计系数应用到 OHLC 四价（每股比例不变）。
    """
    out = raw.copy().sort_values("date").reset_index(drop=True)
    if events.empty:
        return out
    evs = events.sort_values("ex_date").reset_index(drop=True)
    # 全部转原生 numpy，规避 pandas3/arrow 的类型陷阱
    dates = pd.to_datetime(out["date"]).to_numpy(dtype="datetime64[ns]")
    closes = pd.to_numeric(out["close"], errors="coerce").to_numpy(dtype=float)
    ev_dates = pd.to_datetime(evs["ex_date"]).to_numpy(dtype="datetime64[ns]")
    ev_div = pd.to_numeric(evs["div"], errors="coerce").to_numpy(dtype=float)
    ev_bonus = pd.to_numeric(evs["bonus"], errors="coerce").to_numpy(dtype=float)
    n = len(out)
    coef = np.ones(n)
    # 由后向前累计：事件日期 > t 的事件作用于 t 及更早的价格
    k = len(evs) - 1
    running = 1.0
    for i in range(n - 1, -1, -1):
        t = dates[i]
        while k >= 0 and ev_dates[k] > t:
            # 除权前收 = 事件日之前的最后交易日收盘（原始价）
            prior = np.searchsorted(dates, ev_dates[k], side="left") - 1
            if prior < 0:
                k -= 1
                continue
            p_prev = float(closes[prior])
            cf = 1.0
            if ev_bonus[k] > 0:
                cf *= 1.0 / (1.0 + float(ev_bonus[k]))
            if ev_div[k] > 0:
                d = float(ev_div[k])
                cf *= (p_prev - d) / p_prev if p_prev > d else 1e-9
            running *= cf
            k -= 1
        coef[i] = running
    for col in price_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce").to_numpy(dtype=float) * coef
    return out


class HithinkSource(DataSource):
    """A股数据源 — 同花顺 hithink REST（个股主源；指数委托 baostock）"""

    market = "ashare"

    def __init__(self, adjust: str = "2"):
        """
        Args:
            adjust: 与 AShareSource 语义对齐（'2' = 前复权, 默认）。
                    '1' 后复权 / '3' 不复权 暂以 AShareSource 语义处理：
                    不复权 → 直接 none；前复权 → 本地等比复权；
                    后复权 → 本地等比后复权（实现相同公式取倒数视角）——
                    当前需求只有前复权（默认），其余值记录并降级前复权。
        """
        self.adjust = adjust
        self._bs_fallback = None  # 懒加载 baostock AShareSource（指数用）

    # ------------------------------------------------------------------
    # DataSource 契约
    # ------------------------------------------------------------------
    def _fetch(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        if is_index_symbol(symbol):
            return self._fetch_bs(symbol, start, end)
        ths = bs2ths(symbol)
        raw = self._fetch_none_ohlcv(ths, start, end)
        if raw.empty:
            return raw
        if self.adjust == "3":
            return raw  # 不复权
        events = self._fetch_events(ths)
        # 只应用已实际发生的除权（ex_date ≤ 本地数据末日）
        last_day = raw["date"].max()
        events = events[events["ex_date"] <= last_day]
        # ⚠️ 占位事件(div=0 且 bonus=0) = 配股等无法自算复权的股本事件
        # (实测: 中信证券 2022-01-27 配股 → 前复权价差 6%)。
        # 同花顺事件流无配股比例/价格字段 → 该票自动回退 baostock 保一致。
        # 只检查拉取窗口 [start, last_day] 内的占位事件——窗口前的事件
        # 不影响窗口内价格的前复权（复权只看"晚于 t 的事件"）。
        start_day = pd.Timestamp(start)
        ph_in_window = events[
            (events["div"] == 0) & (events["bonus"] == 0)
            & (events["ex_date"] >= start_day)
        ]
        if not ph_in_window.empty:
            logger.warning(
                "%s 拉取窗口内含配股类占位事件(div=0,bonus=0) %d 条, 无法"
                "自算复权 → 回退 baostock 拉取", ths, len(ph_in_window))
            return self._fetch_bs(symbol, start, end)
        if self.adjust == "1":
            # 后复权: 对最早一日归一, 系数累计方向相反（此处用 forward 系数倒数不行,
            # 需正算; 当前无需求, 直接返回前复权并告警）
            logger.warning("后复权(adjust=1)未实现精确口径, 返回前复权")
        return forward_adjust_prices(raw, events)

    # ------------------------------------------------------------------
    # 同花顺 REST
    # ------------------------------------------------------------------
    def _fetch_none_ohlcv(self, ths: str, start: str, end: str) -> pd.DataFrame:
        """adjust=none 原始 OHLCV, 按 ≤10 年切片合并"""
        start_ms = _ms(start)
        end_ms = _ms(end)
        frames = []
        s = start_ms
        while s < end_ms:
            e = min(s + MAX_WIN_MS, end_ms)
            data = _get("/api/a-share/prices/historical", {
                "thscode": ths, "interval": "1d",
                "start": s, "end": e, "adjust": "none",
            })
            items = data.get("item") or []
            if items:
                f = pd.DataFrame(items)
                f["date"] = _to_clean_date(f["date_ms"])
                f = f.rename(columns={
                    "open_price": "open", "high_price": "high",
                    "low_price": "low", "close_price": "close",
                    "turnover": "amount",
                })
                for c in ("open", "high", "low", "close"):
                    f[c] = pd.to_numeric(f[c], errors="coerce")
                f["volume"] = pd.to_numeric(f["volume"], errors="coerce")
                f["amount"] = pd.to_numeric(f["amount"], errors="coerce")
                frames.append(f[["date", "open", "high", "low", "close",
                                 "volume", "amount"]])
            s = e + 1
            time.sleep(0.1)  # 温和限速
        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, ignore_index=True)
        return df.drop_duplicates("date").sort_values("date").reset_index(drop=True)

    def _fetch_events(self, ths: str) -> pd.DataFrame:
        """复权因子事件流（全史）"""
        data = _get("/api/a-share/corporate-actions/adjustment-factors",
                    {"thscode": ths})
        items = data.get("item") or []
        if not items:
            return pd.DataFrame(columns=["ex_date", "div", "bonus"])
        ev = pd.DataFrame(items)
        ev["ex_date"] = _to_clean_date(ev["ex_date_ms"])
        ev["div"] = pd.to_numeric(ev.get("dividend_per_share"), errors="coerce").fillna(0)
        ev["bonus"] = pd.to_numeric(ev.get("per_share_bonus"), errors="coerce").fillna(0)
        return ev[["ex_date", "div", "bonus"]]

    # ------------------------------------------------------------------
    # 指数委托 baostock
    # ------------------------------------------------------------------
    def _fetch_bs(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        if self._bs_fallback is None:
            from .ashare import AShareSource  # 延迟导入避免环
            self._bs_fallback = AShareSource(adjust=self.adjust)
        return self._bs_fallback._fetch(symbol, start, end)
