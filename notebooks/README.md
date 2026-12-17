# 📓 量化研究 — 学习笔记本

> 这是你的量化学习笔记本。按顺序学习，每完成一个在下面打勾。

## 学习路径

```
┌─────────────────────────────────────────────────────────┐
│  阶段 0: 基础知识（先读再动手）                           │
│  ├─ 📖 阅读书单（见 00_reading_list.md）                 │
│  └─ 00_data_exploration.ipynb   数据探索入门             │
│                                                         │
│  阶段 1: 系统搭建（跟着 Notebook 动手）                   │
│  ├─ 01_data_pipeline.ipynb      数据管道与三层架构        │
│  ├─ 02_backtest_engine.ipynb    事件驱动回测引擎         │
│  └─ 03_strategies.ipynb         策略开发与回测           │
│                                                         │
│  阶段 2: 进阶（理解风控与执行）                           │
│  ├─ 04_risk_portfolio.ipynb     风控与多策略组合          │
│  └─ 05_live_execution.ipynb     实盘执行与模拟盘         │
│                                                         │
│  阶段 3: 策略扩展（论文驱动）                             │
│  └─ ../references/strategy_papers.md  40+学术策略清单    │
└─────────────────────────────────────────────────────────┘
```

## 学习进度追踪

| Notebook | 状态 | 核心概念 |
|----------|------|---------|
| 00_data_exploration | ⬜ | Sharpe / MDD / 双均线手工实现 |
| 01_data_pipeline | ⬜ | ABC抽象层 / 三市场统一接口 / SQLite |
| 02_backtest_engine | ⬜ | 事件驱动 / 前瞻偏差 / 逐笔回放 |
| 03_strategies | ⬜ | 6策略原理 / 回测对比 |
| 04_risk_portfolio | ⬜ | 仓位管理 / 止损 / 相关性 / 资金分配 |
| 05_live_execution | ⬜ | Broker / OMS / 模拟盘 |
| 00_reading_list | ⬜ | 55本书单（补课内容） |

## 配套资源

- **策略论文**: `../references/strategy_papers.md` — 40+学术策略，含夏普比率
- **库清单**: `../references/libraries.md` — 97个量化库分类
- **项目README**: `../README.md` — 完整系统文档

## 建议节奏

```
第1周: 书单前3本 + Notebook 00
第2周: Notebook 01 + 02
第3周: Notebook 03
第4周: Notebook 04 + 05
之后: 从 strategy_papers.md 选策略实现
```
