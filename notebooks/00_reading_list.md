# 📖 量化交易书单 — 补课内容

> 55 本书，来自 awesome-systematic-trading。按学习阶段排序，标注优先级。

---

## 🔥 第一优先级（现在就买/借，边学边读）

### 1. 编码入门（先读这本）
| 书 | 作者 | 为什么读 |
|----|------|---------|
| **Python for Finance** | Yves Hilpisch | Python金融分析基础，你的系统全部基于它 |
| **Trading Evolved** | Andreas Clenow | Python写策略的实战入门 |
| **Python for Algorithmic Trading** | Yves Hilpisch | 从想法到云部署全流程 |

### 2. 系统化交易核心（三本必读）
| 书 | 作者 | 为什么读 |
|----|------|---------|
| **Systematic Trading** | Robert Carver | 系统化交易方法论，你正在做的事 |
| **Algorithmic Trading: Winning Strategies** | Ernest Chan | 策略原理与理由，回测→实盘的坑 |
| **Building Winning Algorithmic Trading Systems** | Kevin Davey | 从数据挖掘到蒙特卡洛到实盘 |

### 3. 组合与风险（进阶必读）
| 书 | 作者 | 为什么读 |
|----|------|---------|
| **Active Portfolio Management** | Grinold & Kahn | 量化组合管理圣经 |
| **Quantitative Momentum** | Gray & Vogel | 动量策略实战指南 |
| **Machine Trading** | Ernest Chan | ML在交易中的应用 |

---

## 📚 第二优先级（按兴趣选读）

### 初学者补充
- The Little Book of Common Sense Investing — John C. Bogle（指数投资常识）
- Introduction To Algo Trading — Kevin J. Davey（算法交易入门）
- Algorithmic Trading and DMA — Barry Johnson（直连交易机制）

### 传记与思维
- **My Life as a Quant** — Emanuel Derman（物理学家的量化之路，思想启发）
- How I Became a Quant — Barry Schachter（25位量化人访谈）
- Dark Pools — Scott Patterson（AI交易机器的崛起）

### 技术分析
- The Art and Science of Technical Analysis — Adam Grimes（市场结构）
- Quantitative Technical Analysis — Howard Bandy（量化技术分析）
- The New Trading for a Living — Alexander Elder（心理学+纪律+风控）

### 市场微观结构
- Trading and Exchanges — Larry Harris（市场微观结构实践）
- Inside the Black Box — Rishi Narang（量化与高频入门）
- An Introduction to High-Frequency Finance — Gençay et al.（高频金融）

### 机器学习
- **Advances in Financial Machine Learning** — Marcos López de Prado（ML量化经典，难度高）
- Machine Learning for Algorithmic Trading — Stefan Jansen（ML交易实战，2版）
- Machine Learning for Asset Managers — López de Prado（小而精）
- Machine Learning in Finance — Dixon et al.（理论到实践）
- Artificial Intelligence in Finance — Yves Hilpisch（Python指南）

### 期权与杠杆
- Option Volatility and Pricing — Sheldon Natenberg（期权圣经）
- Leveraged Trading — Robert Carver（杠杆交易专业方法）

---

## 🎓 推荐学习顺序（结合你的项目）

```
现在（配合项目开发）:
  1. Python for Finance（打基础）
  2. Systematic Trading（学方法论，你正在实现它）
  3. Algorithmic Trading: Winning Strategies（学策略原理）

之后（优化你的系统）:
  4. Building Winning Algorithmic Trading Systems（学系统构建）
  5. Active Portfolio Management（学组合理论）
  6. Quantitative Momentum（学因子策略）

远期（拓展能力）:
  7. Advances in Financial Machine Learning（ML量化）
  8. Trading and Exchanges（微观结构）
  9. Option Volatility and Pricing（期权）
```

---

## 📌 与项目模块的对应

| 书 | 对应项目模块 |
|----|-------------|
| Systematic Trading | risk/ 风控层 + execution/ 执行层 |
| Algorithmic Trading: Winning Strategies | strategies/ 策略库 |
| Building Winning Systems | backtest/ 回测引擎 |
| Active Portfolio Management | risk/allocator.py 资金分配 |
| Machine Trading | strategies/qmt_svm.py 等ML策略 |
| Advances in Financial ML | 未来 ML 策略扩展方向 |


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
