# 量化交易库清单 — 来自 awesome-systematic-trading

> 97 个实现交易机器人、回测器、指标、定价器的库。按功能分类。
> 来源: https://github.com/paperswithbacktest/awesome-systematic-trading

## 当前项目已使用 vs 可参考

| 库 | 当前状态 |
|----|----------|
| ✅ pandas / numpy / scipy | 已用（核心数据处理） |
| ✅ scikit-learn | 已用（SVM策略） |
| ✅ statsmodels | 已用（ARIMA策略） |
| ✅ streamlit | 已用（仪表盘） |
| ✅ baostock | 已用（A股数据源） |
| ✅ xtquant/QMT | 已用（A股实盘接口） |
| ⚠️ quantstats | 可参考（绩效报告更专业） |
| ⚠️ PyPortfolioOpt | 可参考（组合优化更完整） |
| ⚠️ vectorbt | 可参考（向量化快速回测） |
| ⚠️ backtrader | 可参考（事件驱动框架对比） |

## 回测框架

### 事件驱动（与当前系统同类）
| 库 | 语言 | 说明 |
|----|------|------|
| vnpy | Python | 全功能量化交易平台 |
| zipline | Python | Quantopian 事件驱动回测 |
| backtrader | Python | 事件驱动策略回测 |
| QUANTAXIS | Python | 股票/期货/期权等数据回测 |
| QuantConnect Lean | C#/Python | 专业算法交易引擎 |
| Rqalpha | Python | 可扩展回测框架 |
| nautilus_trader | Python | 高性能事件驱动回测 |
| backtesting.py | Python | 轻量快速回测 |
| zvt | Python | 模块化量化框架 |

### 向量化（可作快速筛选）
| 库 | 语言 | 说明 |
|----|------|------|
| vectorbt | Python | Numba加速，秒级千策略测试 |
| pysystemtrade | Python | Robert Carver《系统交易》配套 |
| bt | Python | Algo和策略树灵活回测 |

## 分析工具

### 指标
| 库 | 说明 |
|----|------|
| ta-lib | 经典技术分析库 |
| pandas-ta | 130+指标，Pandas原生 |
| finta | Pandas金融技术指标 |

### 绩效度量
| 库 | 说明 |
|----|------|
| quantstats | 投资组合分析+专业报告 |
| ffn | 金融函数库 |
| pyfolio | Quantopian 组合与风险分析 |

### 组合优化
| 库 | 说明 |
|----|------|
| PyPortfolioOpt | 有效前沿/Black-Litterman/风险平价 |
| Riskfolio-Lib | 组合优化与战略资产配置 |
| empyrial | 开源量化投资库 |

### 定价
| 库 | 说明 |
|----|------|
| tf-quant-finance | Google TensorFlow量化金融 |
| FinancePy | 衍生品定价与风险管理 |
| PyQL | QuantLib Python封装 |

## 数据源

### 通用
| 库 | 说明 |
|----|------|
| OpenBB Terminal | 综合投资研究终端 |
| TuShare | 中国股票历史数据 |
| AkShare | 中国金融数据接口 |
| pandas-datareader | Pandas远程数据访问 |
| findatapy | 统一接口多源下载 |
| FundamentalAnalysis | 基本面数据包 |

## 机器学习
| 库 | 说明 |
|----|------|
| QLib (Microsoft) | AI量化投资平台 |
| FinRL | 深度强化学习量化 |
| PyMC | 贝叶斯建模 |
| Cvxpy | 凸优化建模 |

## 数据库
| 库 | 说明 |
|----|------|
| Marketstore | 金融时序DataFrame服务器 |
| ArcticDB (Man Group) | 时序和tick高性能存储 |
| Tectonicdb | 订单簿流式数据库 |

## 分布式计算
| 库 | 说明 |
|----|------|
| Ray | 分布式应用框架 |
| Dask | Pandas并行计算 |


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
