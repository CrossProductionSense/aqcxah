# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
量化交易系统 — 执行层

从回测到实盘的桥梁:
  Broker(ABC)      — 券商统一接口 (模拟盘/QMT)
  OrderManager     — 订单状态机 (submit→pending→partial→filled)
  PaperBroker      — 模拟盘成交 (立刻可用)
  QMTBroker        — A股实盘 (需券商开通QMT权限)
  RiskGuard        — 独立风控守护 (不与策略同进程)
  PaperTradingEngine — 模拟盘主循环 (实时版BacktestEngine)
"""

from .broker import Broker
from .paper_broker import PaperBroker
from .qmt_broker import QMTBroker
from .oms import OrderManager, OrderStatus
from .risk_guard import RiskGuard
from .paper_engine import PaperTradingEngine

__all__ = [
    "Broker",
    "PaperBroker",
    "QMTBroker",
    "OrderManager",
    "OrderStatus",
    "RiskGuard",
    "PaperTradingEngine",
]
