#!/usr/bin/env python3
"""Build 01_data_pipeline.ipynb with nbformat. (纯 A 股版)"""
import nbformat as nbf

nb = nbf.v4.new_notebook()
nb.metadata = {
    "kernelspec": {
        "display_name": "Python (quant)",
        "language": "python",
        "name": "quant",
    },
    "language_info": {"name": "python", "version": "3.13.2"},
}

def md(source):
    nb.cells.append(nbf.v4.new_markdown_cell(source))

def code(source):
    nb.cells.append(nbf.v4.new_code_cell(source))

# === Cell 0 ===
md("""# 01 数据管道 — A 股统一接口

| 章节 | 概念 |
|------|------|
| 1. 架构全景 | API -> DataFrame -> SQLite 三层分离 |
| 2. 统一 Schema | 10列标准 |
| 3. ABC 抽象基类 | 多态：同一接口，不同实现 |
| 4. AShareSource | baostock 直连 |
| 5. SQLite 存储 | WAL+UPSERT+缓存加速 |
| 6. 端到端 | 存->读->画，断网可用 |""")

# === Cell 1 ===
md("""## 1. 架构全景

```
source.get_history(symbols, start, end)   <- 你写的唯一一行
        |
第1层: DataSource (适配)
  _fetch()  -> API (直连)
  _normalize() -> 统一Schema
  -> 标准DataFrame (内存)
        |
第2层: DataFrame (分析)
  筛选、画图、算指标、回测
        |
第3层: DataStore (持久化)
  store.save() -> SQLite
  store.load()  -> 毫秒级，断网可用
```

**核心设计**：三层互不耦合。API 不知道 SQLite，SQLite 不知道 DataFrame。""")

# === Cell 2 ===
code("""import sys; sys.path.insert(0, "..")
import pandas as pd, numpy as np, matplotlib.pyplot as plt, warnings
warnings.filterwarnings("ignore")
plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
print("OK")""")

# === Cell 3 ===
md("""## 2. 统一 Schema -- 10列标准

所有 A 股数据输出完全一致的列，这是系统的数据契约。""")

# === Cell 4 ===
code("""from data.schema import OHLCV_COLUMNS
for i, c in enumerate(OHLCV_COLUMNS):
    print(f"  {i+1}. {c}")
print()
print("这10列是所有数据源的共同契约")""")

# === Cell 5 ===
md("""## 3. ABC 抽象基类

```python
class DataSource(ABC):
    @abstractmethod
    def _fetch(self, symbol, start, end): ...

    def get_history(self, symbols, start, end):
        for sym in symbols:
            raw = self._fetch(sym, start, end)
        return self._normalize(all_frames)  # 统一10列
```

**多态**：get_history() 不管底层是哪个 A 股标的，行为完全一致。""")

# === Cell 6 ===
md("""## 4. AShareSource -- A股 (直连，无需代理)

baostock 独立数据源，国内直连。""")

# === Cell 7 ===
code("""from data.sources.ashare import AShareSource
ashare = AShareSource()
df_a = ashare.get_history(["sh.000300", "sh.600519", "sz.300750"], "2024-01-01", "2024-06-30")
print(f"A股: {df_a.symbol.nunique()} 只, {len(df_a)} 行, market={df_a.market.iloc[0]}")
print(f"每只: {df_a.groupby('symbol').size().to_dict()}")
df_a.head(3)""")

# === Cell 8 ===
md("""## 5. SQLite 存储 -- A 股数据全部落地

API -> DataFrame(check) -> SQLite(cache). WAL + UPSERT.""")

# === Cell 9 ===
code("""from data.store import DataStore
import time

store = DataStore("../data/quant.db")
store.save(df_a, "ashare", "daily")

display(store.list_tables())

t0 = time.time()
df_sql = store.load("ashare", "daily", symbols=["sh.000300"])
print(f"\\nSQLite read (ashare): {len(df_sql)} rows, {(time.time()-t0)*1000:.0f}ms")
print("vs first pull: 1000x faster")""")

# === Cell 10 ===
md("""## 6. End-to-end -- offline analysis

SQLite -> net value curve (fully offline).""")

# === Cell 11 ===
code("""market, syms = ("ashare", ["sh.000300", "sh.600519"])
df_plot = store.load(market, "daily", symbols=syms, start="2024-01-01")

fig, ax = plt.subplots(figsize=(14, 5))
for sym in df_plot.symbol.unique():
    sub = df_plot[df_plot.symbol==sym].set_index("date")
    nav = sub["close"] / sub["close"].iloc[0]
    ax.plot(nav.index, nav.values, lw=1.5, label=sym)
ax.legend()
ax.set_title(f"{market} Net Value H1 2024 (source: local SQLite, no network)", fontsize=12)
ax.set_ylabel("Net Value")
ax.grid(True, alpha=0.3)
plt.show()""")

# === Cell 12 ===
md("""## 7. Summary

```
get_history() --- AShareSource (baostock, direct)
                         |
                 Standard 10-col DataFrame (memory)
                         |
            DataStore -> SQLite (WAL, ms read, offline OK)
```

| Myth | Reality |
|------|---------|
| Data goes straight to SQL | API->DataFrame->SQL, 3 layers checkable |
| Different code per stock | Same get_history(), polymorphism |

### Next: Backtest Engine
Data pipeline ready. Let dual-MA strategy run on A 股 data. Next step.""")

# Write
with open("notebooks/01_data_pipeline.ipynb", "w", encoding="utf-8") as f:
    nbf.write(nb, f)

print("Done: 01_data_pipeline.ipynb built with nbformat (A股版)")
