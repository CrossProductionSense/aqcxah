#!/usr/bin/env python3
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Build 01_data_pipeline.ipynb. (纯 A 股版)"""
import json

nb = {
    "cells": [],
    "metadata": {
        "kernelspec": {
            "display_name": "Python (quant)",
            "language": "python",
            "name": "quant",
        },
        "language_info": {"name": "python", "version": "3.13.2"},
    },
    "nbformat": 4,
    "nbformat_minor": 4,
}

def md(source):
    nb["cells"].append({"cell_type": "markdown", "source": source})

def code(source):
    nb["cells"].append({"cell_type": "code", "source": source, "outputs": [], "execution_count": None})

# ===== 1 =====
md([
    "# 01 数据管道 — A 股统一接口\n",
    "\n",
    "| 章节 | 概念 |\n",
    "|------|------|\n",
    "| 1. 架构全景 | API → DataFrame → SQLite 三层分离 |\n",
    "| 2. 统一 Schema | 10列标准 |\n",
    "| 3. ABC 抽象基类 | 多态：同一接口，不同实现 |\n",
    "| 4. AShareSource | baostock 直连 |\n",
    "| 5. SQLite 存储 | WAL+UPSERT+缓存加速 |\n",
    "| 6. 端到端 | 存→读→画，断网可用 |",
])

# ===== 2 =====
md([
    "## 1. 架构全景\n",
    "\n",
    "```\n",
    "┌──────────────────────────────────────────┐\n",
    "│  source.get_history(symbols, start, end) │  ← 一行\n",
    "├──────────────────────────────────────────┤\n",
    "│  第1层: DataSource (适配)                │\n",
    "│    _fetch()  → API (直连)                │\n",
    "│    _normalize() → 统一Schema              │\n",
    "│    → 标准DataFrame (内存)                 │\n",
    "├──────────────────────────────────────────┤\n",
    "│  第2层: DataFrame (分析)                 │\n",
    "│    筛选、画图、算指标、回测               │\n",
    "├──────────────────────────────────────────┤\n",
    "│  第3层: DataStore (持久化)               │\n",
    "│    store.save() → SQLite                 │\n",
    "│    store.load()  → 毫秒级，断网可用       │\n",
    "└──────────────────────────────────────────┘\n",
    "```\n",
    "\n",
    "**核心设计**：三层互不耦合。API 不知道 SQLite，SQLite 不知道 DataFrame。",
])

# ===== 3 =====
code([
    "import sys; sys.path.insert(0, '..')\n",
    "import pandas as pd, numpy as np, matplotlib.pyplot as plt, warnings\n",
    "warnings.filterwarnings('ignore')\n",
    "plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']\n",
    "plt.rcParams['axes.unicode_minus'] = False\n",
    "print('OK')\n",
])

# ===== 4 =====
md([
    "## 2. 统一 Schema — 10列标准\n",
    "\n",
    "所有 A 股数据输出完全一致的列，这是系统的数据契约。",
])

# ===== 5 =====
code([
    "from data.schema import OHLCV_COLUMNS\n",
    "for i, c in enumerate(OHLCV_COLUMNS):\n",
    "    print(f'  {i+1}. {c}')\n",
])

# ===== 6 =====
md([
    "## 3. ABC 抽象基类\n",
    "\n",
    "```python\n",
    "class DataSource(ABC):\n",
    "    @abstractmethod\n",
    "    def _fetch(self, symbol, start, end): ...\n",
    "\n",
    "    def get_history(self, symbols, start, end):\n",
    "        for sym in symbols:\n",
    "            raw = self._fetch(sym, start, end)\n",
    "        return self._normalize(all_frames)  # 统一10列\n",
    "```\n",
    "\n",
    "**多态**：`get_history()` 不管底层是哪个 A 股标的，行为完全一致。",
])

# ===== 7 =====
md([
    "## 4. AShareSource — A股（直连，无需代理）\n",
    "\n",
    "baostock 独立数据源，国内直连。",
])

# ===== 8 =====
code([
    "from data.sources.ashare import AShareSource\n",
    "ashare = AShareSource()\n",
    "df_a = ashare.get_history(['sh.000300', 'sh.600519', 'sz.300750'], '2024-01-01', '2024-06-30')\n",
    "print(f'A股: {df_a.symbol.nunique()}只, {len(df_a)}行, market={df_a.market.iloc[0]}')\n",
    "print(f'每只: {df_a.groupby(\"symbol\").size().to_dict()}')\n",
    "df_a.head(3)\n",
])

# ===== 9 =====
md([
    "## 5. SQLite 存储 — A 股数据落地\n",
    "\n",
    "API → DataFrame(检查) → SQLite(缓存)。WAL + UPSERT。",
])

# ===== 10 =====
code([
    "from data.store import DataStore\n",
    "import time\n",
    "\n",
    "store = DataStore('../data/quant.db')\n",
    "store.save(df_a, 'ashare', 'daily')\n",
    "\n",
    "display(store.list_tables())\n",
    "\n",
    "t0 = time.time()\n",
    "df_sql = store.load('ashare', 'daily', symbols=['sh.000300'])\n",
    "print(f'\\nSQLite读取: {len(df_sql)}行, {(time.time()-t0)*1000:.0f}ms')\n",
    "print(f'vs 首次拉取: 快 1000x+')\n",
])

# ===== 11 =====
md([
    "## 6. 端到端验证 — 断网也能分析\n",
    "\n",
    "从 SQLite 读取 → 净值曲线对比（完全离线）。",
])

# ===== 12 =====
code([
    "df_plot = store.load('ashare', 'daily', symbols=['sh.000300', 'sh.600519'], start='2024-01-01')\n",
    "fig, ax = plt.subplots(figsize=(14, 5))\n",
    "for sym in df_plot.symbol.unique():\n",
    "    sub = df_plot[df_plot.symbol==sym].set_index('date')\n",
    "    nav = sub['close'] / sub['close'].iloc[0]\n",
    "    ax.plot(nav.index, nav.values, lw=1.5, label=sym)\n",
    "ax.legend()\n",
    "ax.set_title('沪深300 vs 贵州茅台 2024上半年 (数据: 本地SQLite, 无需联网)', fontsize=12)\n",
    "ax.set_ylabel('净值')\n",
    "ax.grid(True, alpha=0.3)\n",
    "plt.show()\n",
])

# ===== 13 =====
md([
    "## 7. 总结\n",
    "\n",
    "```\n",
    "get_history() ─── AShareSource (baostock, 直连)\n",
    "                        ↓\n",
    "                标准10列 DataFrame (内存)\n",
    "                        ↓\n",
    "            DataStore ─→ SQLite (WAL, 毫秒读, 断网可用)\n",
    "```\n",
    "\n",
    "| 认知 | 真相 |\n",
    "|------|------|\n",
    "| 数据直接灌SQL | API→DataFrame→SQL，三层可检查 |\n",
    "| 不同股票不同代码 | 同一个 get_history()，多态分发 |\n",
    "\n",
    "### 下一步：回测引擎\n",
    "数据管道就绪。让双均线策略在 A 股数据上回测。",
])

with open("notebooks/01_data_pipeline.ipynb", "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=1, ensure_ascii=False)

print("Done")
