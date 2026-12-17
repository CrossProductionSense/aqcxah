> 🚀 **free trading signals — daily picks** — [start here](https://194-242-56-10.sslip.io/m/gh)

# 📊 Quantitative Trading System

A Python-based **A-share quantitative trading system** covering the full pipeline — **data collection → storage → strategy research → backtest validation → risk management → paper trading → live trading interface** — with data sourced directly from baostock (no Token needed).

> v2.1 (A-shares only) | Full-market A-share universe (~5,000 stocks, ST/delisted filtered automatically) | 25 strategies | 6-page dashboard | Edit strategies in the browser | Paper trading engine v5 (selectable universe + threaded parallelism + day-aligned replay)

## ✨ Features

### 📥 Data Layer
- **A-share data source** behind a unified abstract interface `DataSource` → `get_history()` for one-call batch fetching (`baostock` direct connection, no Token; forward-adjusted by default, daily/weekly/monthly bars supported)
- **Standardization pipeline**: column mapping → type casting → timezone normalization → dedupe and sort, emitting a unified OHLCV schema (`data/schema.py`)
- **SQLite storage**: WAL mode + UPSERT semantics, tables named `ashare_{interval}` (e.g. `ashare_daily`), no ORM dependency
- **Incremental cache**: `CachedFetcher` pulls everything on the first run, then only fetches missing dates; includes one-click "prewarm cache" (bulk download for the whole market, so later runs open instantly)

### ⚙️ Backtest Engine
- **Event-driven architecture**: full chain `MarketEvent → SignalEvent → OrderEvent → FillEvent`
- **Bar-by-bar replay**: two modes — one bar at a time for a single instrument, or day-grouped across multiple instruments — eliminating lookahead bias (strategies maintain history in a rolling deque and cannot reach future data)
- **Simulated execution**: configurable slippage (default 0.1%) and commission (default 万三 / 0.03%), A-share lot size of 100 shares
- **Performance report**: total return / annualized return / annualized volatility / Sharpe / Sortino / max drawdown / Calmar / win rate / profit-loss ratio / position exposure
- **Built-in QMT indicators** (`backtest/strategy.py`): `DASTD` (half-life weighted standard deviation), `HSIGMA` (weighted Beta vs. CSI 300), `CMRA` (12-month cumulative return range), plus Wilder ATR, true high/low, and more

### 📈 Strategy Library (25, auto-registered)

| Strategy | Category | Description | Default Parameters |
|------|------|------|----------|
| Buy & Hold (benchmark) | Benchmark | Go all-in on day one and hold forever, used to validate engine correctness | — |
| Dual Moving Average | Trend following | Buy on MA golden cross / sell on death cross | short=5, long=20 |
| Bollinger Bands | Mean reversion | Buy when price touches the lower band, exit when it returns to the middle band
- **头寸管理**（`risk/sizing.py`）：固定比例 / Kelly 公式（半 Kelly，上限 25%）/ 风险平价 / 波动率目标
- **止损系统**（`risk/stops.py`）：固定 / ATR / 移动 / 时间止损，`StopManager` 组合管理、任一触发即平仓
- **策略组合引擎**（`risk/combiner.py`）：多策略独立回测 → 按**滚动权重**合并日收益率 → 组合净值 + 绩效报告
- **风控接入回测**（`backtest/engine.py`）：提供 `sizer` / `stop_manager` / `risk_context` 三个**可选**挂载点。
  **默认全部为 `None`，行为与未接入时逐位一致**；开启后止损优先于策略信号、sizer 决定当次开仓比例（不污染实例状态）。
- **独立风控守护**（`execution/risk_guard.py`）：日亏损上限（默认 5%）/ 最大回撤（20%）/ 单品种仓位（30%）/ 总仓位（80%），与策略进程隔离，策略崩溃后仍可强制平仓。
  **该层按设计只服务实盘/模拟盘，不进回测** —— 熔断类风控触发样本极少（几年可能仅数次）、参数极易过拟合，规则化后统计不可靠；需要对照时应在组合层单独做情景分析。

### 🚀 执行层
- **Broker 统一接口**：`submit_order / get_order_status / cancel_order / get_positions / get_balance`
- **模拟盘 Broker**：按实时价格模拟成交（市价/限价），记录虚拟持仓、余额与成交历史
- **OMS 订单状态机**：`PENDING → PARTIAL → FILLED → CANCELLED / REJECTED`，超时撤单 + 自动重试
- **TWAP / VWAP 拆单**：大单按时间片/成交量分布拆分，降低市场冲击（QMT 算法适配）
- **A 股实盘接口**：`QMTBroker`（xtquant / QMT，长城证券适配，需 miniQMT 登录）

### 📊 仪表盘（6 页，Streamlit）
| 页面 | 功能 |
|------|------|
| 总览 | 净值曲线、收益卡片、回撤曲线、最新行情预览 |
| 策略 | 单标的策略对比（净值/回撤/相关性矩阵）+ 截面因子对比 + 股债轮动 |
| 回测 | 搜索股票 + 指数 + ETF（如 000300 / 沪深300）→ 选策略 → 参数滑块 + 网格搜索 → 一键回测 → 导出 |
| 风控 | 风险仪表、仓位监控、RiskGuard 规则实时检查 |
| ✏️ 自定义策略 | 网页内直接写 Python 代码 → 保存即生效 |
| 🧻 模拟盘 | 标的池可选（蓝筹/全市场/自定义）+ 策略按需勾选 + 线程并行 + 自定义组合 + 沪深300 基准 + 历史快照 |

### 🧻 模拟盘（引擎 v5）
- **Part 1 独立策略**：每个策略独立拿一份资金，在**可选标的池**上按日对齐回放（等权分配资金），展示净值 / 持仓 / 买卖记录 / Sharpe / MDD，并与沪深 300 对比
- **标的池**：核心蓝筹 ~30 只（默认，几十秒）/ 全市场 ~5000 只（慢）/ 自定义代码列表
- **策略按需**：轻量 9 个默认勾选，SVM/ARIMA 等重策略默认不勾
- **Part 2 自定义组合**：勾选策略 + 调权重 → 按权重合并各策略日收益率 → 组合净值 + 绩效
- **性能**：SQLite 增量缓存 + ThreadPool 按策略并行（默认 min(8, CPU 核数)）；回看默认近 400 天；每次运行自动保存带时间戳的历史快照到 `data/paper_history/`，支持回溯对比
- 运行方式：仪表盘「模拟盘」页点击按钮（或见快速开始）

### 📓 Jupyter Notebook（6 个）+ 测试（7 个）
- `00_data_exploration` 数据探索 / `01_data_pipeline` 数据管道 / `02_backtest_engine` 回测引擎 / `03_strategies` 策略开发 / `04_risk_portfolio` 风控与组合 / `05_live_execution` 实盘与模拟盘（`notebooks/`，另有 `scripts/` 构建脚本可重新生成）
- `tests/`：`test_backtest / test_data_store / test_execution / test_qmt / test_risk / test_strategies / test_academic_strategies`（以脚本方式运行）

## 🏗 系统架构

```
┌────────────────────────────────────────────────────────────┐
│              Streamlit 仪表盘（6 页）                        │
│       总览 / 策略 / 回测 / 风控 / 自定义策略 / 模拟盘         │
└───────────────────────────┬────────────────────────────────┘
                            │
┌───────────────────────────┴────────────────────────────────┐
│            策略注册中心（自动发现新策略）                      │
│  买入持有 │ 双均线 │ 布林带 │ 海龟 │ RSRS │ 多因子 │ 配对      │
│  SVM │ ARIMA │ 上证50轮动 ── 参数自动映射为仪表盘滑块          │
└───────────────────────────┬────────────────────────────────┘
                            │
┌───────────────────────────┴────────────────────────────────┐
│           事件驱动回测引擎 / 模拟盘引擎                       │
│   MarketEvent → Signal → Order → Fill → 绩效报告            │
└───────────────────────────┬────────────────────────────────┘
                            │
┌───────────────────────────┴────────────────────────────────┐
│             风控层 + 执行层                                  │
│  Allocation │ Sizing │ Stops │ Combiner │ 独立风控守护       │
│  OMS │ TWAP │ Paper Broker │ QMT Broker                    │
└───────────────────────────┬────────────────────────────────┘
                            │
┌───────────────────────────┴────────────────────────────────┐
│               数据层（统一 OHLCV Schema）                    │
│                      baostock (A股)                         │
│         ↓ 标准化（清洗/去重/时区归一）                         │
│         SQLite 增量缓存（WAL + UPSERT，表 ashare_{interval}） │
└────────────────────────────────────────────────────────────┘
```

## 🛠 技术栈

| 组件 | 技术 |
|------|------|
| 仪表盘 | Streamlit + Matplotlib |
| 回测引擎 | Python 事件驱动（自研） |
| A 股数据源 | baostock（直连，无需 Token） |
| 存储 | SQLite WAL + Pandas（增量缓存） |
| ML / 统计 | scikit-learn（SVM）、statsmodels（ARIMA）、numpy / scipy |
| A 股实盘 | xtquant / QMT（长城证券） |
| 研究环境 | Jupyter Notebook + 构建脚本 |

## 🚀 快速开始

### 环境要求
- Python 3.10+
- 国内网络可直接访问 baostock

### 安装

```bash
git clone https://github.com/wty0131/quant-trading-system.git
cd quant-trading-system
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

### 配置（可选）

复制 `.env.example` 为 `.env`，按需填入（全部可选，不配置也能跑 A 股回测与模拟盘）：

```bash
DATABASE_PATH=./data/quant.db        # SQLite 数据库路径
ENV=development
LOG_LEVEL=DEBUG
```

### 启动仪表盘

```bash
streamlit run dashboard/app.py
```

浏览器打开 `http://localhost:8501` → 无需任何额外配置。首次使用建议在「模拟盘」页点击 **🔥 预热缓存**（按所选标的池下载数据到 SQLite，之后秒开）。

### 运行模拟盘

方式一（推荐）：仪表盘 → 模拟盘页 → 选标的池 + 勾选策略 → 点击「运行所选策略」（默认核心蓝筹 30 只，几十秒出结果）。

方式二（命令行，默认蓝筹池 + 轻量策略）：
```bash
python -c "from execution.paper_runner import seed_all; seed_all()"
```

### 运行 Jupyter Notebook

```bash
.\start.ps1                      # Windows：自动激活 venv 并打开浏览器（端口 8889）
# 或手动
jupyter notebook notebooks
```

### 运行测试

```bash
python tests/test_backtest.py
python tests/test_strategies.py
# ...其余见 tests/ 目录（共 7 个，均以脚本方式运行）
```

## ✏️ 添加你的策略（三种方式）

| 方式 | 操作 |
|------|------|
| 网页编辑器 | 仪表盘 → 自定义策略 → 写代码 → 保存（重启页面即生效） |
| 复制模板 | `cp strategies/_template.py strategies/my_strategy.py` 后修改 |
| 从零创建 | 在 `strategies/` 放 `.py` 文件，类继承 `Strategy` 并实现 `on_bar()` |

```python
from backtest.strategy import Strategy
from backtest.event import MarketEvent, SignalEvent

class MyStrategy(Strategy):
    name = "我的策略"
    category = "用户自定义"
    description = "简单描述"

    def __init__(self, ma_period: int = 20):
        super().__init__()
        self.ma_period = ma_period
        self._in_position = False

    def on_bar(self, bar: MarketEvent) -> SignalEvent | None:
        self._update_price(bar.symbol, bar)
        ma = self.sma(bar.symbol, self.ma_period)
        if ma is None:
            return None
        if bar.close > ma and not self._in_position:
            self._in_position = True
            return self._bid(bar)
        elif bar.close < ma and self._in_position:
            self._in_position = False
            return self._ask(bar)
        return None
```

保存后新策略自动出现在回测页下拉菜单中；`__init__` 的 int / float / str 参数会自动变成滑块 / 输入框。可用的基类指标：`sma / ema / highest / lowest / atr / dastd / hsigma / cmra` 等。

## 📁 项目结构

```
quant_system/
├── dashboard/                # Streamlit 仪表盘 (6页)
│   ├── app.py                # 主入口 + 侧边栏导航
│   ├── components.py         # 图表组件
│   └── tabs/
│       ├── overview.py       # 总览
│       ├── strategies.py     # 11 策略全景对比
│       ├── backtest.py       # 全市场搜索 + 参数网格回测
│       ├── risk.py           # 风控监控
│       ├── custom.py         # 网页写代码
│       └── paper_trade.py    # 模拟盘
│
├── data/                     # 数据层
│   ├── schema.py             # 统一 OHLCV 列定义
│   ├── store.py              # SQLite DataStore (WAL + UPSERT)
│   ├── cache.py              # 增量缓存 CachedFetcher
│   ├── ashare_pool.py        # 全市场 A 股股票池 (~5000只, 过滤 ST/退市)
│   └── sources/
│       ├── base.py           # DataSource 抽象基类
│       └── ashare.py         # A 股 (baostock)
│
├── backtest/                 # 事件驱动回测引擎
│   ├── engine.py             # 主循环 (单/多品种)
│   ├── event.py              # 四类事件定义
│   ├── strategy.py           # Strategy 基类 + 买入持有/双均线 + QMT 指标
│   ├── portfolio.py          # 现金/持仓/净值
│   ├── execution.py          # 仿真撮合 (滑点+佣金)
│   └── analytics.py          # 绩效报告
│
├── strategies/               # 策略库 (自动注册)
│   ├── registry.py           # 策略注册中心
│   ├── _template.py          # 用户策略模板
│   ├── bollinger.py / turtle.py / rsrs.py / multifactor.py / pairs.py
│   └── qmt_svm.py / qmt_arima.py / qmt_index_ma.py   # QMT 适配
│
├── risk/                     # 风控模块
│   ├── allocator.py          # 资金分配 (等权/波动率倒数/MaxSharpe)
│   ├── sizing.py             # 头寸管理 (固定/Kelly/风险平价/波动率目标)
│   ├── stops.py              # 止损系统 (固定/ATR/移动/时间)
│   └── combiner.py           # 多策略组合引擎
│
├── execution/                # 执行层
│   ├── broker.py             # Broker 抽象接口
│   ├── paper_broker.py       # 模拟盘成交
│   ├── paper_engine.py       # 模拟盘引擎
│   ├── paper_runner.py       # 模拟盘引擎 v4 (缓存/基准/快照)
│   ├── oms.py                # 订单管理 (状态机)
│   ├── twap.py               # TWAP/VWAP 拆单
│   ├── risk_guard.py         # 独立风控守护
│   └── qmt_broker.py         # A 股实盘 (QMT/xtquant)
│
├── indicators/               # QMT 流动性因子 (STOA/STOM/STOQ)
├── notebooks/                # Jupyter (6 个)
├── scripts/                  # Notebook 构建脚本
├── tests/                    # 测试 (7 个)
├── .env.example              # 环境变量模板（复制为 .env）
├── start.ps1 / start_jupyter.*  # 一键启动 Jupyter
├── requirements.txt
└── README.md
```

## ✅ 正确性修复记录

### 2026-09-11：四处前视 / 静默失效缺陷

**① 财务因子前视 —— 回测 2020 年却在用 2026 年的财报（最严重）**

`strategies/fundamental_factors.py` 原用 `date.today().year` 取财报，且整个回测期
**复用同一份缓存快照** —— 等于拿「此刻可得的最新财报」去做任意历史年份的选股。
受影响：**小市值因子 / 价值因子(B/M) / ROE 因子**（这三个策略此前的回测数字不成立）。

修复：改为**按调仓时点取数**。`CrossSectionalStrategy._plan_rebalance` 在每个调仓
时点注入 `self._as_of`，财务因子只接受披露日 `pubDate <= as_of` 的报告期，并取其中
报告期最新的一期；披露日缺失的报告期**保守跳过**。`as_of` 缺失时**直接抛错**而不是
退回 `date.today()`（静默降级就是前视）。

数据源无需更换：baostock `query_profit_data` 的返回里**自带 `pubDate`（实际披露日）**，
原代码其实已经把它取回来了，只是从未使用。

> ⚠️ 已知局限（非代码可解）：baostock 返回的是财报的**当前版本**，而非「当时披露的版本」。
> 若公司后续发生财报重述/更正，历史时点会读到修订后的数值。这是免费数据源的共同局限。

**② 组合层全样本前视 + 净值横轴用日历日**

`risk/combiner.py` 原先把**整段回测**的全部日收益一次性喂给 allocator，定出*一个固定
权重*，再把它乘回整段 —— 等于「2018 年那一段的组合权重，是用 2025 年的数据算出来的」。
（`risk/allocator.py` 的注释写着「过去协方差 ≠ 未来协方差」，实现连「过去」都没做到。）
同时组合净值横轴用 `first_date + pd.Timedelta(days=i)` **日历日**步进，与单策略净值、
与基准指数对不齐。

修复：改为**滚动分配** —— 第 t 日只用 `R[:t]`（严格早于 t）估计权重，信息不足时退化为
等权（无信息先验）；历史不足前的 Initial 权重为等权。净值横轴改用对齐后的**真实交易日索引**。

**③ 风控模块是「死代码孤岛」**

`risk/sizing.py`（4 种仓位）与 `risk/stops.py`（4 种止损）此前**除单元测试外全项目 0 处
引用** —— 写了却从未接入任何回测或执行路径，造成「回测跑裸策略、模拟盘走另一套」的口径不一致。

修复：见上「风控层」——引擎提供可选挂载点，默认关闭以保证既有数字不变。

**④ 前视测试存在结构性覆盖盲区**

`tests/test_academic_strategies.py::test_no_lookahead` 的 cases 只列了 7 个策略，
**恰好漏掉小市值/价值/ROE** —— 而那正是当时存在前视偏差的三个。漏检原因是结构性的：
财务因子需要真实财报数据，跑不了合成面板，于是被排除在名单之外。
更关键的是，那条测试用的「截断重跑、信号前缀一致」方法**对财务前视根本无效**
（`date.today()` 在两次运行里返回同一个值，截断前后财务数据完全一样）。

修复（两层）：
- `tests/test_fundamental_pit.py` —— 用**数据时点断言**（`pubDate <= as_of`）覆盖财务因子，
  这是能真正抓住前视的断言类型；含逐月扫描 + 边界用例 + 「旧实现必然失败」的回归证据。
- `tests/test_lookahead_coverage.py` —— **覆盖守卫**：25 个已注册策略必须各自登记为
  「截断一致性覆盖」/「PIT 覆盖」/「显式豁免（须写明理由）」之一，新增策略若未登记立即失败，
  不再可能被静默漏掉。当前豁免 6 个，测试运行时会把豁免清单醒目打印出来。

**新增测试**（均可离线运行，`python tests\<name>.py`）：
`test_fundamental_pit` / `test_combiner_no_lookahead` / `test_risk_in_backtest` / `test_lookahead_coverage`

> 📌 **对既有回测数字的影响**：修复 ① 后小市值/价值/ROE 三个策略的数字会变化（去掉前视后
> 通常变差，属预期）；修复 ② 后「策略」页的组合数字会变化。README 未引用过这些自测数字，
> 故此处不涉及数字更新；如需引用请以修复后重跑的结果为准。

## ⚠️ 注意事项

- 本系统仅供**学习研究**使用，不构成任何投资建议；回测结果不代表实盘表现，历史收益不保证未来收益
- **数据源限制**：baostock 免费但有频率限制，全市场（约 5000 只）首次全量拉取耗时较长，建议先「预热缓存」后再跑模拟盘
- **实盘安全**：`QMTBroker` 需券商开通 miniQMT 并在 `.env` 配置账号信息，实盘自行承担风险
- **模拟简化**：回测引擎当前未模拟 A 股 T+1 制度；配对交易策略的信号基于预处理后的价差序列（详见 `strategies/pairs.py` 与对应 Notebook）
- **敏感信息**：`.env` 含账号等敏感信息，已被 `.gitignore` 忽略，请勿提交；数据源密钥若配置请使用占位符管理
- 部分模块（如 `config/`、`logs/`）为预留目录；具体行为请以源码为准

## License

The repository currently does not include a LICENSE file, so no specific open-source license is declared. Please contact the author for permission before using, modifying or distributing this project.


---

**📡 free trading signals — daily picks** → https://194-242-56-10.sslip.io/m/gh
