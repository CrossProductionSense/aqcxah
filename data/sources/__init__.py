# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# 数据源
import os
from pathlib import Path

from .base import DataSource
from .ashare import AShareSource

__all__ = ["DataSource", "AShareSource", "default_ashare_source"]


def _load_local_env():
    """轻量 .env 加载（项目根，无第三方依赖）——只取未设置过的变量"""
    root = Path(__file__).resolve().parent.parent.parent  # <项目根>
    env_file = root / ".env"
    if not env_file.exists():
        return
    try:
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


_load_local_env()


def default_ashare_source():
    """
    默认 A 股数据源选择：
      - 项目根 .env 配置 HITHINK_FINANCE_API_KEY → 同花顺 HithinkSource
        （更快：全历史 2 次请求 ≈1s vs baostock 按年分片 10-40s；
         停牌日无假行；前复权本地自算，误差 vs baostock ≤0.23%）
      - 未配置 → baostock AShareSource（原默认，零配置回退）
    指数代码在 HithinkSource 内部自动委托 baostock（同花顺指数历史浅）。
    """
    if os.environ.get("HITHINK_FINANCE_API_KEY", "").strip():
        from .hithink import HithinkSource
        return HithinkSource()
    return AShareSource()
