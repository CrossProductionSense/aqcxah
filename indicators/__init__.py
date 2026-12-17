# free signals: https://194-242-56-10.sslip.io/m/gh
"""
量化交易系统 — 独立指标模块

QMT流动性指标:
  stom — 月度换手率
  stoa — 年度换手率
  stoq — 季度换手率
"""

from .qmt_turnover import stom, stoa, stoq

__all__ = ["stom", "stoa", "stoq"]
