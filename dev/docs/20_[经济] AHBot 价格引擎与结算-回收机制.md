# [经济] AHBot 价格引擎与结算/回收机制 — 2026-09-01 ~ 2026-09-26（本章合并自 11 章：[机制] ahbot 动态市场价格（商品类/Class 7）— 2026-09-01（源码改动，云端未部署）、[经济] AHBot：分解套利整改 + 收购熔断 + 报价每日限额（2026-09-18）、[经济] 放宽价格天花板 + 取消静态价地板（`ahbot.conf` + 代码）—— 2026-09-20、[经济] 结算周期放宽到每天 + 数量门槛提高 + 加结算日志 —— 2026-09-20、[经济] AHBot 回收侧：`BuyPerCycle = 2` 让所有整组挂单卖不掉（纯配置已修）—— 2026-09-21、[经济] AHBot 结算机制优化（反养价 + 摊平价格）+ 拍卖行成交日志 —— 2026-09-21、[经济] 成对材料比例：**以站长口径 3:1 为准**，且必须做成可配置参数 —— 2026-09-25（分析结论，未改数据）、[经济] AH 市场商人：成对材料「共同定价」—— 数据层已建（ahbot_price_pair）—— 2026-09-25（本地 + 云端已建表）、[经济] 成对定价 v2：用「虚拟商品」做基准（防递归 + 双向信号汇总）—— 数据结构已建（本地 + 云端）、[经济] 复合锭纳入成对定价：ahbot_price_recipe 表已建（仅本地）—— 2026-09-25、[经济] 价格最小步进（MinMoveCopper）：低价品不再被整数取整抹平 —— 2026-09-26）

> **合章说明（2026-10-16）**：本章由 11 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。

### ⚠️ 已被取代的旧结论（先看这里）
- `5162`（成对材料「共同定价」= **v1** 数据层，`ahbot_price_pair`）⇒ **已被 `5187`（成对定价 v2：用「虚拟商品」做基准、防递归 + 双向信号汇总）取代**，以 v2 为准（`ahbot_virtual_price` + `ahbot_price_pair` 的 `virtual_item`/`equiv_*`，2026-09-25 两库已建）。
- `5120` 的「以站长口径 3:1 为准，且必须做成可配置参数（分析结论，**未改数据**）」⇒ 权威**落地件**是 T21 的 `5061`/`dev/122`（本地 + 云端已应用）；`5120` 自身只作口径与配方的留档。
- `2395` 设的 `BuyPerCycle = 2`（`0` → 2 件/项/周期）⇒ **已被 `3351` 实测推翻并改为 `20`**：`BuyPerCycle = 2` 会让所有"整组挂单"（10/20 单位）**永远一条都不买**（配额数的是"单位"、买断是整单成交），以 `3351` 为准。
- `3219` 的配置值（`PriceCeil = 10000` / `PriceFloor = 0`）与 `3287` 的配置值（`FlowSettleHours = 24` / `FlowMinUnits = 20`）⇒ **均已被 `3410`（反养价 + 摊平价格）覆盖**为 `PriceFloor / PriceCeil = 0 / 0`、`FlowSettleHours = 1`、`FlowMinUnits = 100`、`FlowRatio = 300`、`FlowMoveUpPct / FlowMoveDownPct = 1 / 1`，以 `3410` 为准。
- （方向相左，非取代）`3287`（提高数量门槛 + 放宽结算周期）与 `3351`（回收侧被 `BuyPerCycle` 卡死、整组挂单卖不掉）方向相左，须在同一节按时间线摆开读。
- （状态词，不能混排）`1593`（ahbot 动态市场价格）明写 **"云端未部署"**，不得与"已上线"的条目混排。

---

### [机制] ahbot 动态市场价格（商品类/Class 7）— 2026-09-01（源码改动，云端未部署）

> ⚠️ 2026-10-16 合章标注：本章状态为**"云端未部署"**（代码未 scp、配置未改、未重载），不得与后续"已上线/已生效"的条目混排。


#### 需求
- 现状：ahbot 买卖价全用静态配置（AuctionHouseBot.Value.* + subclass 覆盖）。对"产出多、用量少"的
  物资，真实市场价低于 ahbot 静态价，但 ahbot 仍按静态价无限收购 → 高价接盘过剩物资。
- 目标：实时监控拍卖行每物品价格，让 ahbot 按市场价动态调整（先只作用于商品类 Class 7；
  现代交易所式价格曲线功能留待后续）。

#### 实现（本 commit，本地编译通过）
1. **市场价监控** AuctionHouseBot::UpdateMarketPrices()（每 DynamicRefresh 秒，默认 60s）：
   扫描三个拍卖行的**玩家**上架（排除 ahbot 自己的），每物品×每拍卖行取**单价中位数**（buyout÷堆叠）
   作为市场价；内存缓存 + **持久化到 tbccharacters.ahbot_price**（item, price, auction_house，
   复用旧版未用表，仅价格变化时写库），重启/.ahbot reload 重读。
2. **买卖动态封顶**（仅 ITEM_CLASS_TRADE_GOODS=7）：
   itemWorth = min(静态价, 市场价) → 收购最多按市场价（不再按静态价接盘过剩物资）；
   上架也按市场价（不再挂高于市场的死价）。ahbot_items 手动覆盖值优先级最高。
3. **命令**：.ahbot item <id> 对商品类显示各拍卖行市场价。
4. **配置**（写入运行中的 ahbot.conf，未动 dist，云端未改）：
   AuctionHouseBot.Value.Dynamic = 1、AuctionHouseBot.Value.DynamicRefresh = 60。

#### 部署状态
- 本地：代码已编译通过；x64_Debug/ahbot.conf 已加 Dynamic=1。
- 云端：**按用户要求暂未动**（代码未 scp、配置未改、未重载）。待用户确认后再同步部署。


#### 做市商升级（本 commit，本地编译通过，云端未部署）
- 明确不模拟 ahbot 持仓（虚拟、无邮箱），只模拟做市商报价行为。
- **双边报价**：bid = mid×(1−spread)、ask = mid×(1+spread)，spread 半宽默认 5%（MarketMaker.Spread），
  上限 20%（SpreadMax）。
- **mid（报价中枢）**：玩家上架单价中位数的 EMA 平滑（Smoothing=50%，首帧用中位数播种），
  持久化到 ahbot_price（数据库为价格源，改库 + .ahbot reload 生效）。
- **价差自适应**：波动大（|中位数−mid|/mid 高）或市场薄（上架数 < ThinListings=3）→ 拉宽价差。（2026-10-16 更正：`MarketMaker.Spread`/`SpreadMax`/`ThinListings` 这三个键在 `src/modules/PlayerBots`（ahbot）源码与 `ahbot.conf.dist.in` 里不存在；原记录已失效）
- **买侧**：只收价格 ≤ bid 的挂单（不再按静态价无限接盘）；BuyPerCycle（默认 0=不限）
  每物品每扫描周期买入配额。
- **卖侧**：按 ask 上架（封顶静态价），不挂死价。
- 命令：.ahbot item <id> 显示各拍卖行 mid/bid/ask/spread/上架数。
- 影响范围仍限商品类（Class 7）；ahbot_items 手动覆盖优先级最高。

#### 后续规划（未实现）
- 现代交易所式价格曲线：ahbot_price 升级为时间序列（记录历史快照），支持走势/均线/波动判定。




#### 猎人自动射击卡死（已修复，commit c908ca5b2，待上云）
- **现象**：平射在"取消后快速重按 / 移动打断后重按 / 云端延迟下单次取消"后卡死：
  图标常亮、按键不再发施法包，只能移动或切目标恢复。
- **根因**（本地+数据包级完整复现）：
  1. 客户端（小黑兔代理 2.53）在取消后短时间内重按平射时，进入 cast→~30-250ms 后自取消 的循环
     （每次 cast 后客户端自动发 CMSG_CANCEL_AUTO_REPEAT + CMSG_CANCEL_CAST）。
  2. 服务器每次"正确地"清掉自动射击槽——但新注册的首箭需要 ~500ms 预备（FirstCast windup），
     取消包总在首箭前到达，箭永远射不出 → 客户端状态机冻结（纯客户端问题，服务器收不到按键包）。
- **修复（风暴盾）**：记录平射槽注册时刻（Unit::m_AutoShotRegisterTime），新注册后 700ms
  首箭窗口内（Unit::IsAutoShotInFirstShotWindow）忽略 CMSG_CANCEL_AUTO_REPEAT 及对应取消施法
  （SpellHandler.cpp 两个 cancel 处理器），让首箭射出、客户端恢复。
- **验证**：本地快速开关 10+ 次 / 单次取消重按 / 移动打断自动恢复 —— 全部正常不再卡。
- **待办**：push c908ca5b2 后在云端无人窗口跑 cloud_mm_deploy.sh 部署，用真实延迟场景复验
  （云端曾出现"单次取消即卡"，风暴盾同样覆盖：延迟取消包晚于重注册到达时会被窗口忽略）。

#### ahbot 商品三级分类架构（dev/055(整合版，原057-059)，架构先行：只铺框架不改行为）
- **目标**：商品分三类——0=默认不动(不进做市商book, 仍走原有loot流程供给)；1=市场商品(做市商book+央行流动定价，现状)；2=低级商品(做市商book+单价固定=price列/卖店价，防"无限刷低级材料卖ahbot"印钞)。
- **架构落点**：
  - dev/057 SQL：ahbot_catalog 加 category(默认0) + price(默认0) 列；现有 107 行回填 category=1(保持现状)。
  - 代码：LoadCatalogOverrides 读两新列；GetCatalogEntry 补拷 policy/category/price(顺带修复 policy 此前未拷出的缺陷)；IsCatalogItem 排除 category=0；loot 供给仅跳过 book 成员(category=0 回到 loot 流程)；GetCatalogFixedPrice() + QuoteCatalog/UpdateMarketPrices/买侧 的 category=2 固定价分支(当前无 category=2 行 → 全部惰性不生效)。
  - MM 初始化/买卖不再依赖 Chance.Sell/Buy(可设 0 专注做市商)：Initialize 全量装载；买侧 chanceBuy||(market&&catalog) 进门、非 book 物品仍需 chance 掷点。
- **用法(以后)**：把物品行 category 改为 0/2 + 填 price(SellPrice) → .ahbot reload 即生效；category=1 无需显式(无行默认即市场商品)。category=2 的 supply 充足沿用 transition ×3。

---

### [经济] AHBot：分解套利整改 + 收购熔断 + 报价每日限额（2026-09-18）

**起点（站长观察）**：存在一个套利空间 —— **收购拍卖行的装备 → 分解 → 卖附魔材料**。

#### 1. 价格发现机制的真实形状（先搞清楚再动手）

- 机制：`AuctionHouseBot::UpdateMarketPrices()` 每个刷新周期（`MarketMaker` / `Value.DynamicRefresh = 60s`）扫全盘，
  对每个物品算：全盘最低单价中位数、挂单深度、**玩家挂单件数与最低要价**、bot 自己的挂单；
  然后按"**自己的买卖流水**"做长周期结算（`FlowSettleHours`）移动报价锚：
  `flow_bought`（bot 从玩家手里买进）≫ `flow_sold`（玩家从 bot 买走）→ 报价下跌 `FlowMoveDownPct`；
  反向 → 上涨 `FlowMoveUpPct`；需要 `flow_total ≥ FlowMinUnits` 且一边 ≥ `FlowRatio%` 才动。
- ⚠️ **致命限制（本次实测确认）**：`ahbot_market_state.price_ref > 0` 的行是**操作员钉价行**（2026-10-16 更正：原写「`price_ref > 0` 的行是操作员钉价行」，实为钉价判据是 **`enabled && price > 0 && (category == 1 || 2)`**；`price_ref` 只是持久化的"上一日收盘价"，本身不构成钉价。证据：`src/game/AuctionHouseBot/AuctionHouseBot.cpp` → `UpdateMarketPrices()` 的启动钳制 ~301 行 `bool opPinned = op.enabled && op.price > 0 && (op.category == 1 || op.category == 2);` 与运行钳制 ~1125 行 `if (op.enabled && op.category == 1 && op.price > 0)`，以及 ~280 行注释 "load persisted quotes (the previous day's closing price)"。本文件后文「材料钉价去掉（`dev/090`）」一节（审计行号 2556）写的是 `price > 0` = 操作员定价，口径正确；**两处口径以后者为准**），
  代码在钉价分支直接 `continue` → **整套价格发现对它们完全旁路**。云端共 **134 行**是这种状态，
  包含全部附魔材料、源生、绝大多数材料。
- 站长实测案例：卖出 1,218 个大块棱光碎片 → `flow_bought = 1218`、`spent = 11,394 金`
  **流水记下来了，但报价仍然是 10.80 金没动**（因为它是钉价行）。
- 结构性问题：拍卖行 **bot 挂单 146,987 条 / 372,079 件（115.9 万金），玩家只有 3 条** →
  玩家挂单信号≈0，"发现"只能靠流水驱动。
- bot 累计 **花掉 14,826 金 / 买进 1,469 件、收入 2,921 金 → 净投放 11,905 金**进经济（旧配置 `BuyPerCycle = 0` = 无限收购）。

#### 2. 套利量化（`/root/de_arbitrage.py`，云端实测）

- bot 在卖的可分解装备 **3,452 种**，其中 **2,847 种（82%）的分解期望价值 > 售价**；
- 最高 +841%：`15931 奥术之星` 售价 1.01 金 / 分解值 9.52 金；蓝装挂单最低 **0.04 金**、紫装最低 **3.40 金**，
  而分解产物 `22449 大块棱光碎片` 10.80 金 / `22450 虚空水晶` 25.00 金。

#### 3. 落地改动

**（a）材料价按分解期望重定** —— `dev/084_附魔材料价按分解期望重定.sql`
- 方法：约束「装备售价 P_i ≥ Σ(分解产出 x_ij × 材料价 p_j) ÷ relax」，从当前价迭代收缩（`/root/de_final2.py`）；
- 站长定案：**以方案1（压材料价）为主 + 材料价适当留高** → `relax = 1.5`（允许最多 50% 分解利润）
  + **地板 = 原价 15% 或卖店价**（避免低级材料被压成 0）；
- 30 种材料新价（金）：虚空水晶 25.00→**14.29**、大块棱光碎片 10.80→**2.73**、强效位面精华 6.00→**2.66**、
  强效不灭精华 6.00→**0.96**、连结水晶 4.00→**1.66**、小块棱光碎片 3.60→**1.32**、奥法之尘 1.20→**0.47** …；
- 效果：可套利装备 **2,847 → 约 700 件**，其中 >50% 利润的**只剩 4 件**；
- 备份表 `ahbot_market_state_bak_20260918_ench`（一条 UPDATE 可回滚）。

**（b）收购熔断（两道闸）** —— 站长定案："按 50 人在线，每天释放硬限制 5000 金以内；
在线时间不均匀，以周期为单位不合适；同时每周期也要有限制，防止一上来就吃完；每周期限制 100 金，
一个物品被抬到 100 金一组说明供给很有限，不应继续收购；真有人找到漏洞，那也算他的奖励。"
- **日闸（主闸）**：`MarketMaker.MaxGoldPerDay = 50000000`（5000 金/24h），
  **跨重启连续**（`ahbot_daily_budget` 表，`dev/086`；否则每晚重启会把预算重置成漏洞）；
- **周期闸**：`MarketMaker.MaxGoldPerCycle = 1000000`（100 金/周期）—— 纯硬闸，
  **单件价格超过周期预算就永远不买**（价格掉不下来就不收）；
- 保留原有的**每项件数闸** `BuyPerCycle = 2 件/项/周期`；

> ⚠️ 2026-10-16 合章标注：这里设的 `BuyPerCycle = 2` 已被 `[经济] AHBot 回收侧：BuyPerCycle = 2 让所有整组挂单卖不掉（纯配置已修）—— 2026-09-21` 实测推翻并改为 `20`，以那一章为准。

- 触发时打 `error` 级日志（`[AHBOT] BUY BREAKER TRIPPED (daily) / (per-cycle)`），日志串一律 ASCII
  （MSVC 按 GBK 解析，中文字符串会**偶发**吃掉引号导致 `error C2001`）。

**（c）报价每日上下移动限额** —— 站长要求"报价一天上下移动限额 10%"
- `MarketMaker.MaxDailyMovePct = 10`；新增字段 `ahbot_market_state.day_price / day_start`（`dev/085`）
  持久化 24h 窗口基准；落库前把新报价夹在「基准 ±10%」内，窗口满 24h 用当前报价重设基准；
- 为什么需要：结算窗口调成 6h 后，一天最多结算 4 次 × 下跌 5% ≈ 单日最多跌 18.5%，超过 10% 的要求。

**（d）装备价与地板：不动** —— 站长定："装备地板就是卖店价，这是为了买装备更便宜"
（所以**没有**给装备加"分解价值地板"；那是另一条路，会让装备涨价）。

**（e）AHBot 调参**（`/opt/mangos/etc/ahbot.conf`，备份 `.bak_tune_20260918_1749` / `.bak_breaker2_20260918_1808`）
| 项 | 原值 → 新值 |
|---|---|
| `Chance.Sell` / `Chance.Buy` | 25 / 25 → **15 / 15** |
| `Loot.Creature.Rare` | 20,20,5,8 → **8,8,2,3** |
| `Loot.Creature.RareElite` | 20,20,5,8 → **5,5,1,2** |
| `Loot.Disenchant` | 5,6,20,20 → **3,4,10,15** |
| `FlowSettleHours` / `FlowMinUnits` / `FlowRatio` / `FlowMoveUpPct` | 24h / 20 / 150% / 1% → **6h / 8 / 120% / 3%** |
| `BuyPerCycle` | 0（无限）→ **2 件/项/周期** |

#### 4. 观测与测试工具（云端）

| 工具 | 用途 |
|---|---|
| `bash /opt/mangos/ahbot_watch.sh` | 市场面板：流水/钉价行/收购强度/挂单来源/配置值 |
| `python3 /root/de_arbitrage.py` | 套利分析：3,452 种可分解装备逐个对比售价 vs 分解值 |
| `python3 /root/de_relax.py` | 材料价方案扫描（relax 1.0/1.25/1.5/2.0 四档对比） |
| `python3 /root/de_final2.py` | 最终方案（`FLOOR=0/15/30 RELAX=1.5` 可调），并打印可直接用的 SQL 片段 |
| `UPDATE ahbot_daily_budget SET gold_spent = 0` | 手动放开当日预算 |

**测试价格发现的方子**：小号挂一批低于 bot 报价的物品 → bot 吃单 → 面板第【1】节 `flow_bought` 上升 →
过 `FlowSettleHours` 后报价按 `FlowMoveDownPct` 下移（且受每日 10% 上限约束）；
反向（买光 bot 的货）→ `flow_sold` 上升 → 报价上移。

#### 5. ⚠️ 另一处本地/云端不一致（务必知道）

本地库的 `ahbot_market_state` 价格与云端**不同**（例：大块棱光碎片 本地 3.60 金 / 云端 10.80 金），
且本地流水几乎全为 0 → **本地测 AHBot 行为不能代表线上**。本次已把本地 `ahbot.conf` 与云端全部对齐
（备份 `ahbot.conf.bak_sync_20260918_1801`），材料价也已用同一份 dev SQL 应用到本地。

---

### [经济] 放宽价格天花板 + 取消静态价地板（`ahbot.conf` + 代码）—— 2026-09-20

> ⚠️ 2026-10-16 合章标注：本章的配置值（`PriceCeil = 10000` / `PriceFloor = 0`）**已被 `[经济] AHBot 结算机制优化（反养价 + 摊平价格）+ 拍卖行成交日志 —— 2026-09-21` 覆盖**（改为 `PriceFloor / PriceCeil = 0 / 0`，关闭静态价钳制），以 09-21 那一章为准。


#### 1. 站长判断

`ahbot_market_state` 的价格上下限都建立在 **`staticPrice = BuyPrice × Value.<品质>[class]%`** 上，
而那几个 `Value.*` 百分比是**人为随意设的**，不能代表"正常区间"。所以
**`PriceCeil = 300`（300% × 静态价）太低、挡住了正常上涨，应当取消。**

#### 2. ⚠️ 陷阱：`PriceCeil = 0` 不是"取消"，方向正好相反

```cpp
uint32 ceil = staticPrice * std::max<uint32>(100, m_mmPriceCeil) / 100;
//                          ^^^^^^^^^^^^^^^^^^^^^ 语义是"天花板最低也得是静态价的 100%"
```

所以填 `0` 会让天花板从 300% **压到 100%（比默认还紧 3 倍）** —— 一个会**静默办错事**的坑。
以后想"取消"某个百分比类开关，先看它是 `max(100, x)` 还是 `min(100, x)`。

#### 3. 改动

**代码**（`AuctionHouseBot.cpp`，两处：启动钳制 / 运行钳制）—— 让 `0` 真表示"无上限"：

```cpp
uint32 hi   = (staticPrice && m_mmPriceCeil)
                  ? (uint32)((uint64)staticPrice * std::max<uint32>(100, m_mmPriceCeil) / 100) : 0;
uint32 ceil = (staticPrice && m_mmPriceCeil)
                  ? (uint32)((uint64)staticPrice * std::max<uint32>(100, m_mmPriceCeil) / 100) : 0;
```

下游本来就是 `if (hi && …)` / `if (ceil && …)` → **0 天然等于"不钳制"**，所以只要让配置为 0 时算出 0 即可。

**配置**（`/opt/mangos/etc/ahbot.conf`，备份 `/root/ahbot.conf.bak_20260920_ceilfloor`）：

| 项 | 原 | 现 | 说明 |
|---|---|---|---|
| `MarketMaker.PriceCeil` | 300 | **10000** | 站长选"B + 宽兜底"：100 × 静态价，实际等于取消，但留一道"明显离谱"的闸 |
| `MarketMaker.PriceFloor` | 5 | **0** | 取消"5% × 静态价"那段地板 |

**地板不需要改代码**：它用的是 `std::min<uint32>(100, m_mmPriceFloor)`，**填 0 会真的算出 0**，
之后由下面这条硬道理接管（保留）：

```cpp
if (proto->SellPrice > floor) floor = proto->SellPrice;   // 防"拍卖行买了卖给商人"稳赚
```

#### 4. ⚠️ 两个必须知道的后遗症

**① 天花板放宽后，"只涨不跌"的棘轮失去兜底。**
降价必须有真实卖压（代码注释原话："卖不动不是降价的理由"），所以会出现：
一波单向买入把价推高 → 之后既没人买也没人卖 → 流水归零 → **价格可能永久卡在高位**。
另有一条"慢速拉高再回卖给 bot"的路径（先把报价养高、再卖回），
封顶它的是 `BuyPerCycle = 2`（每周期每件只收 2 单位）与 `MaxGoldPerDay = 5000 金` 熔断。

**② 取消静态地板后，29 件附魔材料【完全没有下限】。**
125 个 book 材料里 **96 件有卖店价**（源生系列 4 金、魔莲花 1 金…）→ 仍受卖店价保护；
但 **29 件 `SellPrice = 0`**，而且正好是最重要的那批：
虚空水晶 22450、强效位面精华 22446、强效不灭精华 16203、大块棱光碎片 22449、
强效虚空精华 11175、次级位面精华 22447、连结水晶 20725、奥法之尘 22445 …
→ 它们**没有任何下限**，理论上可一路衰减（单步 −5%、每天最多 −10%，所以衰减是慢的）。
这正是 `dev/084` 当年设地板的理由（"取消地板会让强效星界精华/大块微光碎片/灵魂之尘 掉到 0.01~0 金，属畸形值"）。
**要保险就把 `PriceFloor` 设回 `1`（1% 静态价）—— 纯配置，不用编译。**

#### 5. 生效

- **配置**：mangosd 启动时读取 → 随重启生效
- **代码**：需编译 → 已同步云端源码树（md5 `2d9fa6b4…`，与本地逐字节一致），
  **随 09-21 04:06 nightly** 编译上线（判据实测：1 条编译命令，含 `AuctionHouseBot.cpp`）

---

### [经济] 结算周期放宽到每天 + 数量门槛提高 + 加结算日志 —— 2026-09-20

> ⚠️ 2026-10-16 合章标注：本章的配置值（`FlowSettleHours = 24` / `FlowMinUnits = 20`）**已被 `[经济] AHBot 结算机制优化（反养价 + 摊平价格）+ 拍卖行成交日志 —— 2026-09-21` 覆盖**（改为 `FlowSettleHours = 1` / `FlowMinUnits = 100` / `FlowRatio = 300` / `FlowMoveUpPct / FlowMoveDownPct = 1 / 1`）——本章只保留"为什么当初这么调"的推理链。另：本章（提高门槛、放宽周期）与下一章 `3351`（回收侧被配额卡死）**方向相左**，须按时间线一起读。


#### 1. 站长的判断链

1. 静态价是人为随意设的，不该当"正常区间"上界 → **已放宽天花板**（见上一节）
2. 放宽天花板后，"只涨不跌"的棘轮失去兜底 → 需要补偿控制
3. 补偿办法：**过滤掉小额成交量**（提高数量门槛）+ **放宽结算周期到每天**（少动、动得有意义）
4. 买卖限额已有：买入侧有 `BuyPerCycle = 2`（每周期每件）+ `MaxGoldPerCycle` / `MaxGoldPerDay` 熔断；
   卖出侧由挂单量（`MaxItemUnits = 200` / `QuoteExposurePct` / 阶梯）自然约束

#### 2. 改动

**配置**（`/opt/mangos/etc/ahbot.conf`，备份 `ahbot.conf.bak_20260920_settle`）：

| 项 | 原 | **现** | 上游默认 |
|---|---|---|---|
| `MarketMaker.FlowSettleHours` | 6 | **24** | 24 |
| `MarketMaker.FlowMinUnits` | 8 | **20** | 20 |

（`FlowRatio = 120`、`FlowMoveUpPct = 3`、`FlowMoveDownPct = 5` 未动；上游默认分别是 150 / 1 / 5。）

> 也就是说：**这两项回到了上游默认值**。当初被调成 6h/8 是为了在小服务器上"能触发"，
> 现在为了稳定性又调回去 —— 但因为我们同时加了日志，这次是**有数据可依据的**，不再是拍脑袋。

**代码**（`AuctionHouseBot.cpp`，+17 行，仅结算块）：**加结算日志**，每次结算且有流水时写一行：

```
[AHBOT] SETTLE item=%u house=%u boughtGold=%u soldGold=%u upBp=%d downBp=%d buyers=%u old=%u new=%u result=%s
```
（上面是 2026-10-01 复核后的**实际**格式串；早期版本写的是 `bought/sold/total/gate`，已随市场模型改版漂移。）
`result` 取值：`up` / `down` / `balanced`（量够但不够单边） / `under-gate`（量不够）。
用 `sLog.outString`（**2026-10-01 起**；此前是 `outError`）→ 同样无条件进 `Server.log`，
但不再带 `ERROR:` 前缀（理由见「[运维] 2026-10-01 日志噪音普查」一节）。

#### 3. 效果量化

| | 改前（6h / 8） | **改后（24h / 20）** |
|---|---|---|
| 每天结算次数 | **最多 4 次** | **1 次** |
| 单次触发所需流水 | 该 6h 窗口 ≥8 单位 | 该 24h 窗口 ≥20 单位 |
| **每日最大涨幅** | 10%（4×3%，被日闸截断） | **3%** |
| **每日最大跌幅** | 10%（4×5%，被日闸截断） | **5%** |

→ **上涨速度从"最多 10%/天"降到"最多 3%/天"** —— 这正好补上了刚被放宽的天花板。
把价格翻一倍现在需要**持续约 24 天、每天买走 ≥20 单位**，那条"养高再回卖"的路径基本被封死。

#### 4. ⚠️ 一个必须知道的行为（日志会暴露它）

结算时**无论量够不够，流水计数器都会被清零**：

```cpp
state.flowBought = 0;  state.flowSold = 0;   // 无条件清零
```

所以**低于门槛的流水是"被丢弃"，不是"累积到下期"**。
含义：某件货如果每天都只有 5 单位流水，它**永远不会调价**（价格冻结）——
这符合"过滤小额成交量"的意图，但要清楚这是**冻结**而不是"慢慢攒够再动"。
`result=under-gate` 的日志行会告诉我们有多少货处在这种状态，之后可以据此决定要不要改成"累积"。

#### 5. 生效

- 配置：mangosd 启动时读取 → 随重启生效
- 代码：已同步云端源码树（md5 `6adc26e4…`，与本地逐字节一致）→ **随 09-21 04:06 nightly** 编译上线

---

### [经济] AHBot 回收侧：`BuyPerCycle = 2` 让所有整组挂单卖不掉（纯配置已修）—— 2026-09-21

> ⚠️ 2026-10-16 合章标注：本章是"纯配置已修"，**生效时点 = 随下一次 mangosd 启动读取配置**（当时为夜间维护窗口 04:06 拉起，未单独重启）；它与上一章 `3287`（提高门槛/放宽周期）方向相左，两条须放在同一节按时间线读。


#### 1. 现象（站长实测）

> 「我在拍卖行的挂单一直没 bot 买入。」

线上实查（`tbccharacters`）：玩家挂单共 **6 条（全是站长的）**，`item_count` = 20 / 10 / 20 / 20 / 20 / 10，
**全部 `> 2`**；单价全部落在 bot 的回收区间内（Silk Cloth 300 vs 291–324、Runecloth 800 vs 768–856、
Netherweave 1300 vs 1303–1454、Ancient Lichen 2688 vs 3024–3374），物品也都确实在做市商 book 里（`category=1`）。
⇒ **不是价格问题**。另外线上 `ahbot_market_state.flow_bought` 全部为 0（没有新的回收流水）。

#### 2. 根因：配额数的是「单位」，而买断是「整单成交」

```cpp
if (mmBuyState && m_mmBuyPerCycle)
{
    if (mmBuyState->buyoutsThisCycle + item->GetCount() > m_mmBuyPerCycle)
        continue;                                  // 整单跳过
    mmBuyState->buyoutsThisCycle += item->GetCount();
}
```

- `MarketMaker.BuyPerCycle` 的语义是 **每周期（≈`Value.DynamicRefresh`=60 秒）每件最多吸收多少「单位」**，
  **不是"单数"** —— 以前的口径容易被读成"每周期最多 2 单"，**这是误判点**。
- 因为**买断是整单成交**（拍卖行无法只买一条挂单的一部分），判据会**整单跳过**：
  堆叠数大于该配额的挂单 **永远** 不会被回收 —— 不是"只买 2 个"，而是"一条都不买"。
- 于是 `BuyPerCycle = 2` 在人人挂整组（10/20 个）的服务器上 ⇒ **回收功能整体静默失效**：
  没有任何报错，只在数据上表现为 `flow_bought` 恒为 0（历史 `spent > 0` 的记录都来自 1~2 个的小单）。

#### 3. 修法：**纯配置**（不改代码）

`/opt/mangos/etc/ahbot.conf`（备份 `/root/ahbot.conf.bak_20260921_buypercycle`；该文件 LF、无 BOM）：

| 键 | 原 | 现 | 说明 |
|---|---|---|---|
| `MarketMaker.BuyPerCycle` | 2 | **20** | 每周期每件最多吸收 20 单位 ⇒ 20 个/组的满组能成交（成交一次即用满当周期配额，下一条等下一个 60 秒周期）|

> **曾经**想把它拆成"每周期单位配额 + 单笔堆叠上限（新增 `BuyMaxStack`）"两个键并已写好代码；
> **站长定：没必要** —— 这个配置本来就是"最多买多少个（单位）"，把值调到 ≥ 玩家常见堆叠大小即可，
> 拆键等于凭空多一个机制。**该代码改动已整条撤回**（未推送，工作区已还原）。
> 两道金币闸不变：`MaxGoldPerCycle = 100 金/周期`、`MaxGoldPerDay = 5000 金/24h`。

#### 4. 生效与验收

- 线上 conf 已改；⛔ **没有为它单独重启**：查的时候线上有 **3 名玩家**，
  站长定规「**有玩家在线时禁止重启服务器**」（已写进 handoff 的 P0）。
- 生效路径：夜间维护窗口（阿里云 04:00 关机 / 04:05 开机 → 04:06 nightly）。**即使不需要编译**，
  nightly 也会走"mangosd 未运行则拉起"这一步把服务起回来 ⇒ **配置随这次启动读取生效**。
- 验收：重启后 `ahbot_market_state.flow_bought` / `spent` 开始增长；站长那 6 条挂单被逐条买走。

#### 5. 教训

1. **数量/百分比类配额必须先问"单位是什么"**：`BuyPerCycle` 数的是**单位**，而判据与"整单成交"耦合
   ⇒ 值必须 ≥ 玩家常见堆叠大小，否则是完全静默的失效（"配额 2" ≠ "每周期买 2 单"）。
2. 这类失效**没有任何日志**，只能靠观测量发现（`flow_bought = 0` + 玩家挂单堆积）——
   以后调这类参数，先定一个"可观测的验收指标"。
3. 对称地看：卖侧的挂单是按**满组**打的（`QuoteCatalog` 用 `maxstack` 打包），回收侧却按"单位"限额 ——
   两侧的计量单位不一致，就是这次踩坑的土壤。

---

### [经济] AHBot 结算机制优化（反养价 + 摊平价格）+ 拍卖行成交日志 —— 2026-09-21

> ⚠️ 2026-10-16 合章标注：本章的配置表**覆盖**了前面的 `3219`（价格天花板/地板）与 `3287`（结算周期/数量门槛）两组值，凡与本章冲突一律以本章为准。


#### 1. 动机（站长定案）

- 上一节关掉探针后，剩下的可套利路径是"**养价**"：每天买 ≥20 单位 → 锚价 +3%/天 → 出货时挂 106% 锚价 →
  在 5000 金/天的日闸内稳赚小额。要压掉它 ⇒ **提高门槛与单边要求 + 把价格变动摊平 + 按买家去重**。
- 静态价上下限（`PriceFloor/PriceCeil`）**无意义**：最初的价格是随手设的，不能当"正常区间"；
  改成"**以当前价格为准 + 每小时/每天的变动上限**"来约束。

#### 2. 配置（`/opt/mangos/etc/ahbot.conf`，备份 `ahbot.conf.bak_20260921_mech`）

| 键 | 原 | 现 | 含义 |
|---|---|---|---|
| `FlowMinUnits` | 20 | **100** | 单次结算的证据门槛（单位数）|
| `FlowRatio` | 120 | **300** | 单边比要求（3:1）|
| `FlowSettleHours` | 24 | **1** | 结算窗口 = 1 小时 |
| `FlowMoveUpPct` / `FlowMoveDownPct` | 3 / 5 | **1 / 1** | 每次结算最多 1% ⇒ **每小时 ≤1%** |
| `MaxDailyMovePct` | 10 | 10（不变）| **每天 ≤±10%**（`day_price/day_start` 持久化）|
| `PriceFloor` / `PriceCeil` | 0 / 10000 | **0 / 0** | 关闭静态价钳制（0 = 不钳制）|

#### 3. 代码（`AuctionHouseBot.cpp/.h`、`AuctionHouseMgr.cpp`、`ahbot.conf.dist.in`）

1. **涨价按买家去重**（反养价核心）：新增 `soldBuyers[8] / soldBuyerCount`，每次"玩家买走我们挂单"记录买家低 guid
   （`AuctionHouseMgr` 的 `DeductInventory(...)` 增加 `buyerGuid` 参数）；结算时**涨价要求 `soldBuyerCount >= 2`**，
   否则 `result=up-blocked-1buyer`（写进结算日志）。**降价不设该限制** —— 单个玩家大量砸货是真实的供给过剩信号，
   且"跌得比涨得快"是该机制有意的保护（宁可低也不要虚高）。
2. **方差对称化**：`ValueWithVariance` 原式 `urand(0, 2V+1) − V` 值域是 `[−V, +V+1]`（上沿多 1%），
   改为 `[−V, +V]`。影响：回收上限由 106% 变回 105%（`V=5`），堵掉"挂上限必被吃"的尾巴。
3. **结算时钟持久化**：`lastSettleTime` 原来只在内存 ⇒ **每次重启都会"提前结算一次"**、24h 时钟被重置；
   现持久化到 `ahbot_market_state.last_settle_time`（读入 + 结算时写回）。
4. **拍卖行成交日志**（经济追踪）：在**唯一成交结算点** `AuctionEntry::AuctionBidWinning()` 写
   ① `tbccharacters.auction_history` 一行（`time/house/item_template/item_count/unit_price/total_price/seller_guid/buyer_guid/seller_is_bot/buyer_is_bot`）；
   ② 一条 `[AHTRADE] …` 日志（**2026-10-01 起用 `sLog.outString`**：以前是 ERROR 级，
   现在不带 `ERROR:` 前缀但仍**无条件**进 `Server.log`，见「[运维] 2026-10-01 日志噪音普查」一节）。
   ⚠️ **落盘**：DB 行刻意写在成交事务（`BeginTransaction`）**之外** ⇒ 自己独立提交、不被后续回滚带走；
   再加日志文件一份 ⇒ 两道保险（站长要求）。

#### 4. 生效

- **dev SQL**：`dev/099_ahbot机制优化与成交日志.sql`（**全静态**：只有 `CREATE TABLE IF NOT EXISTS auction_history`；
  显式库名 `tbccharacters`，因为 `apply_dev_sql.sh` 的默认库是 `tbcmangos`）。
  - ⚠️ **2026-09-22 改造**：原版本用 `SET @exist := (SELECT COUNT(*) FROM information_schema.COLUMNS …)` +
    `PREPARE/EXECUTE` 守卫 `ADD COLUMN`（MySQL 不支持 `ADD COLUMN IF NOT EXISTS`），属"逻辑查询"。
    按站长定规「**SQL 里不用逻辑查询、一律静态写死值**」已改掉：新增列 **`last_settle_time` 于 2026-09-22
    用静态 `ALTER TABLE` 在本地库与云端库直接建好**（云端实测 `SHOW COLUMNS` 返回
    `last_settle_time int unsigned NO '' 0`），文件里只留建表语句；那句 ALTER 写进文件注释备"全新库重建"。
    这样重跑不会撞 1060 Duplicate column 卡住 marker 队列，队列里也不再有任何查询/判断。
- 云端源码树已手工同步（cpp 按云端 CRLF、其余 LF；备份 `/root/_srcbak_*_20260921_2*`）；
  nightly dry-run 实测：`would apply 099` + 需编译 `AuctionHouseMgr.cpp.o`、`AuctionHouseBot.cpp.o` ⇒ **今晚 04:06 生效**。
- ⛔ **本次没有重启**（当时线上有玩家；站长定规：有玩家在线禁止重启）。

#### 5. 取舍与待观察

- `FlowMinUnits = 100` 是**每 1 小时窗口**的门槛 ⇒ 冷门商品可能长期不动价（这正是"证据驱动"的代价）。
  观察 `[AHBOT] SETTLE … result=under-gate` 的占比再调；若觉得太死，可把 `FlowSettleHours` 设回 24（门槛变"每天 100 单位"），
  但那样"每次 1%"就变成"每天 1%"——两者必须一起改。
- 重启后的第一个窗口：买家集合是内存态（DB 只持久化流水）⇒ 该窗口不会因去重而涨价（保守方向，会自愈）。
- `BuyDepth` 仍是 **0**（回收 = 100% 锚价，做市商没有价差）—— 站长尚未定；若要恢复价差设 5~10。
- 成交日志量级：预计每天数百~数千行，`auction_history` 无清理策略，长期需留意（后续可加按天归档）。

#### 6. 探针单（`MarketMaker.ProbeUnits`）2026-09-22 关闭（站长要求）

- **机制**：做市商会按参考价的 85%/75%/65%/55%/45% 五档各挂一小单（`ProbeUnits` 件）试探需求 ——
  下单 `AuctionHouseBot.cpp`（原 :510-536；行号可能已漂移，请按上下文符号名 grep 定位）；扫价时"单价 < 参考价 95%"的自家挂单被归入 probe 档 `:1124-1163`；
  重定价时"探针单跟随新价重锚到它那一档" `:1058`。**默认是关的**（`ahbot.conf.dist.in` = 0），
  但云端 2026-09-04 部署做市商时被设成 **5**、后来是 **1** ⇒ 探针一直在挂。
- **处理（2026-09-22）**：云端 `ahbot.conf` → `MarketMaker.ProbeUnits`（原 :230，行号可能已漂移） 的 `ProbeUnits` **1 → 0**（备份 `ahbot.conf.bak_probeoff_*`），
  随即 `screen -S mangosd -X stuff ".ahbot reload\r"` 热重载，日志确认
  `All config are reloaded from ahbot configuration file.` —— **没重启、没动服**（`.ahbot reload` → `ReloadAllConfig()`，`Chat/Level3.cpp` → `ReloadAllConfig()`（原 :88，行号可能已漂移））。
  ⚠️ 云端 mangosd 实际读的是 **`/opt/mangos/etc/ahbot.conf`**（启动日志 `AHBot using configuration file ../etc/ahbot.conf`，cwd=`/opt/mangos/bin`，
  编译期 `SYSCONFDIR` 决定，见 `SystemConfig.h` → `SYSCONFDIR` 宏（原 :79，行号可能已漂移））；`/opt/mangos/bin/ahbot.conf` 是 2026-09-02 的旧拷贝（仍写着 5），**别拿它当 live**。
- **存量探针单**：关闭那一刻线上还挂着 **481 条**（单价≈参考价 85%/88% 的 bot 挂单，多数是 1 件铜币货，如 2835 劣质石头 8c→7c；
  88% 是 85% 在小额价上的四舍五入产物）。它们已在服务器内存里，**直接删 DB 行不会让它在游戏里消失**（要等重启才重建）
  ⇒ 正确做法是等它们**卖掉或到期**（做市商挂单时长 12–48h）自然消失；关闭后不会再新增。

---

### [经济] 成对材料比例：**以站长口径 3:1 为准**，且必须做成可配置参数 —— 2026-09-25（分析结论，未改数据）

> ⚠️ 2026-10-16 合章标注：本章的 3:1 是**分析结论、未改数据**；同一比例的实际落地件是 T21 的 `[经济] AH 市场商人：附魔材料「1 强效 = 3 次级」对齐（dev/122）—— 2026-09-25`（本地 + 云端已应用），以那一章为准。


- 站长定案：**真实比例是 3:1**（强效精华 : 次级精华 = 3:1；大块棱光碎片 : 小块棱光碎片 = 3:1）。
- ⚠️ 但**库里的转化配方与这个口径不一致，需要留档**：spell_template 里 Effect=24 的精华转化配方（13361 Greater Magic Essence / 13632 / 13739 / 20039 / 32977）都是 **次级×2 → 强效×1（2:1）**；
  棱光碎片则是 **28022：小块×3 → 大块×1**（且 42615 反向 大块×1 → 小块×3，双向印证 3:1 ✓）。
  另外查到两条"来源转化"：45765 Void Shatter = 虚空水晶×1 → 大块棱光碎片×2；42613 Nexus Transformation = 连结水晶×1 → 小块棱光碎片×1。
- ⇒ **结论**：比例不能写死在数据里（数据里精华是 3.00、配方是 2:1、站长口径是 3:1，三者不一致）。**"两件物品共同定价"机制里，比例必须是可配置参数**（每个价格组一条：基准件 / 派生件 / 比例），默认按站长口径 3:1；配方数据只作为参考与留档。
- 当前数据状态（无需改动）：6 组精华 = 精确 3.00；棱光碎片 小块 9112 / 大块 27337（约 3:1，差 1 铜为取整）。

##### AH 改造剩余待办

> **状态（2026-10-01 复核）：3 项全部已落地**（见上一节的状态栏与 `dev/124` / `dev/132` 两章）。
> 本节仅作设计留档；AH 侧目前唯一"未收敛"的是 legacy loot 路径（category 0）的单件挂单量
> —— **站长 2026-10-01 明确：那是对的，不收敛**（只有操作员书目内的 cat1/cat2 按 10 组封顶）。

1. **成对/共同定价机制**（含"比例可配置"）：每周期只重算一次基准价，派生件按比例推得；**已挂单价格不动**；
2. **价格发现参数化**：每买/卖 1 组 ±0.1%、小时上限 1%、天上限 10%（写进 ahbot.conf；现有机制 LadderStep 兼作发现步长 + MaxDailyMovePct，缺小时窗口）；
3. **清理 ahbot_market_state 废弃列**（逐列核对读写点后删）。

---

### [经济] AH 市场商人：成对材料「共同定价」—— 数据层已建（ahbot_price_pair）—— 2026-09-25（本地 + 云端已建表）

> ⚠️ 2026-10-16 合章标注：本章是成对材料「共同定价」**v1**（数据层 `ahbot_price_pair`）⇒ **已被下一章 `[经济] 成对定价 v2：用「虚拟商品」做基准（防递归 + 双向信号汇总）` 取代**，v1 的 `ratio`/`last_base_price` 表在两库保留并被 v2 加列复用（`virtual_item` / `equiv_base` / `equiv_derived`），以 v2 为准。


站长 2026-09-25 指示：*"做两件物品共同定价的机制；注意不同的商品对的比例不一样，并且商品对中任意一件的价格变化都会影响商品对。"*

- **表结构**：dev/ahbot_price_pair_schema.sql（**不带编号** ⇒ 不被 apply_dev_sql.sh 扫描，按项目约定"结构变更手工执行"），已在本地 + 云端建好并复跑验证幂等：
  | 列 | 含义 |
  |---|---|
  | auction_house | 2 = 市场商人 |
  | base_item | **基准件**（价格由市场发现） |
  | derived_item | **派生件**：价格 = base × ratio |
  | ratio | 多少件 base 折 1 件 derived —— **逐对配置**（站长要求：不同对比例不同） |
  | last_base_price / last_sync_time | 周期对账用：记住上次同步时的基准价，用于判断"这一周期是哪一件先动"、避免来回抖动 |
- **首批 7 对**（比例均 3，实测已入库）：次级→强效精华 ×6（魔法/星界/秘法/虚空/不灭/位面）+ 小块棱光碎片→大块棱光碎片 ×1。
- ⚠️ 比例来源冲突已按站长口径处理：**站长口径 3:1 为准**；库内精华转化配方（spell 13361/13632/13739/20039/32977）是 2:1，只作留档；棱光碎片配方 28022 为 3:1 ✓ 与口径一致。

**代码层实现清单（下一轮做，锚点已找好）**：
1. AuctionHouseBot.h/.cpp 加 struct PricePair { uint32 baseItem, derivedItem, ratio, lastBasePrice, lastSyncTime; } + std::vector<PricePair> m_pricePairs;，在 LoadMarketState()（`AuctionHouseBot.cpp` → `LoadInventory()`（原 :1326，行号可能已漂移） 一带同处）（2026-10-16 更正：原写 LoadMarketState()（`AuctionHouseBot.cpp` → `LoadInventory()`（原 :1326，行号可能已漂移） 一带同处），实为 `LoadInventory()`（`AuctionHouseBot.cpp` 约 1668 行；行情对的 SELECT 见 `LoadVpPairs()` 约 711 行）；证据：`AuctionHouseBot.cpp` → `LoadInventory()`）里 SELECT auction_house, base_item, derived_item, ratio, last_base_price, last_sync_time FROM ahbot_price_pair WHERE enabled=1 载入；.ahbot reload 走同一入口。
2. 在**每周期价格更新之后**（现有 flow 调价在 :932-947、写回在 :1030/:1055 一带）调用新的 ReconcilePricePairs()：
   - 对每一对：读双方当前 price_ref；与 last_base_price（及记录的另一侧值）比较，**判断本周期哪一件先动了**；
   - **双向传播**：base 动了 ⇒ derived = base × ratio；derived 动了 ⇒ base = derived / ratio；两件都动 ⇒ 以"相对变化更大的一侧"为准（并记录一条日志说明取了哪一侧）；
   - **只改 ahbot_market_state.price / price_ref，不碰任何已存在的拍卖行挂单价格**（与站长"不再改变已经挂单的定价"一致）；
   - 用带守卫的 UPDATE ... AND price_ref <> 新值 写回，并更新 last_base_price / last_sync_time。
3. 同步把"锭 ← 矿石成本"接进同一处周期重算（同属商品对：矿石 = base，锭 = derived，ratio 取熔炼配方）。
4. 编译 → 本地验证（跑一个周期看日志与表值）→ 云端部署。

---

### [经济] 成对定价 v2：用「虚拟商品」做基准（防递归 + 双向信号汇总）—— 数据结构已建（本地 + 云端）

站长 2026-09-25 设计（原话要点）：*"两件都动应该分别取两个的价格变化；可以用一个虚拟商品作为价格基准 —— 比如铜矿与铜锭，把矿和锭的买卖量都作用到『铜』的价格变化，再用铜的价格反馈给铜矿和铜锭，这样防止递归，并且让两个商品能同时收到信号。"*

**数据结构（已建，两库实测一致）**
- ahbot_virtual_price（新建）：virtual_item（虚拟商品 id，自编号，不对应 item_template）、name、price（虚拟基准价）、flow_bought/flow_sold（**折算成虚拟基准份数**的窗口成交量）、hour_price/hour_start（小时窗口基准）、day_price/day_start（24h 窗口基准）、last_settle_time、enabled。
- ahbot_price_pair（加列）：virtual_item（所属虚拟商品）、equiv_base / equiv_derived（**1 件该物品折算多少份虚拟基准**）。
- 已入库 7 个虚拟商品（6 组精华 + 棱光碎片，价用现值初始化：299/743/2437/6236/9511/17659/9112），7 对全部挂上 virtual_item，equiv_base=1 / equiv_derived=3。
  （矿/锭将来按熔炼配方填 equiv：如 铜锭=1 铜矿石 ⇒ 1、魔铁锭=2 魔铁矿石 ⇒ 2。）

**算法（代码层待实现，锚点已在上一章列好）**
1. 每周期（结算窗口）：对每个虚拟商品，把**所有成员**的净成交按 equiv 折算成虚拟基准份数并求和 ⇒ 得到**一个**信号（两件商品的买卖量自然叠在一起，不存在"谁先谁后"的递归）；
2. 按"**每份 ±0.1%**、**小时 ±1%**、**日 ±10%**"移动**虚拟价**（三个参数进 ahbot.conf；小时/日上限按 hour_price/day_price 窗口判定）；
3. 再把虚拟价按 equiv **反馈**写回每个成员的 price / price_ref：成员价 = 虚拟价 × equiv（**不改任何已挂单的拍卖价格**）；
4. 虚拟价自身也做 price_ref 的持久化与 .ahbot reload 重载；若某成员本周期**单独**有成交，其信号已在第 1 步并入虚拟价 —— 因此"两件都动"时两边的变化会**同时**体现在同一个虚拟价上，再由它统一反馈，天然避免互相拉扯。

---

### [经济] 复合锭纳入成对定价：ahbot_price_recipe 表已建（仅本地）—— 2026-09-25

站长：*"继续做青铜锭等"*。青铜锭/钢锭/魔钢锭/硬化精金锭是**多原料**（以锭/煤块为料），一对一的 pair 表表达不了 ⇒ 新增 **ahbot_price_recipe**（dev/ahbot_price_recipe_schema.sql，不带编号、**只在本地执行**）：

| 产物 | 配方（实测） |
|---|---|
| 青铜锭 2841 | 铜锭×1 + 锡锭×1 |
| 钢锭 3859 | 铁锭×1 + 煤块×1 |
| 魔钢锭 23448 | 魔铁锭×3 + 恒金锭×2 |
| 硬化精金锭 23573 | 精金锭×10 |

**语义（与虚拟商品机制一致、防递归）**：产物价 = Σ(原料价 × 用量)；玩家买卖产物时按用量折算成各原料的**虚拟基准份数**分别累加进对应虚拟商品的 flow（如卖 1 魔钢锭 = 魔铁虚拟 +3×2=6 份、恒金虚拟 +2×2=4 份），统一由虚拟价反馈；只写 price_ref，不碰已挂单。

**✅ 代码已实现（2026-09-26，站长"继续做ahbot部分"）**

上面第 3 条**按站长口径作废**：不做反向折算进原料/虚拟商品的 flow（reverse_flow 一律 0），产物流水只观察 → 清零。实际实现（`src/game/AuctionHouseBot/AuctionHouseBot.cpp`）：

1. 新增 `VpRecipe` + `LoadVpRecipes()`（读 `ahbot_price_recipe WHERE enabled = 1`，按 (房子, 产物) 分组）；
2. 新增 `SettleRecipePrices()`：产物 `price_ref` = Σ(原料 `price_ref` × count)，用既有 `SetMemberPrice()` 写（只在变化时 UPDATE、不碰已挂单）；原料缺价或产物不在书目里 → 跳过并打 `VPRECIPE … skipped`；
3. **单向**：产物 flow 先打日志（观察），随后在**数据库和内存两侧**都清零 —— 内存侧必须清，否则同一周期里"逐件流水结算"仍会用它的成交量推价（那才是真正的反向传导）；
4. 调用点在 `UpdateMarketPrices()` 顶部、`SettleVirtualPrices()` **之后**（材料价刚被虚拟价刷新）；
5. `.ahbot reload` 现在会重读 `ahbot_price_pair` / `ahbot_price_recipe`（`ReloadAllConfig()` 里置两个 loaded 标志）。

**本地实测（13:36–13:44，本地服 + 本地库）**：pairs 19 / recipes 7 加载 ✓；给魔钢锭注入 `flow_bought=500` → `VPRECIPE product=23448 price=44000 (old=44000) bought=500 sold=0 ingredients=2`，flow 随后归零、**价格未被自身成交量推动** ✓（单向成立）；给魔铁矿石注入 `flow_sold=2000`（100 组）→ 折入虚拟 109 的 `flow_sold=100`，强制开窗后 `VPSETTLE virtual=109 bought=0 sold=100 old=4000 new=4040 (bp/stack=10 hourCap=1% dayCap=10%)`（原始 +1000bp 被小时 1% 截断 ＝ 第 ④ 项参数验证）✓；锭价 23424→4040、23445→8080 ✓；**下一周期** `VPRECIPE product=23448 price=44240` = 3×8080 + 2×10000 ✓ ⇒ **矿石 → 锭 → 复合锭全链贯通**（复合锭跟材料价晚一个 60s 周期）；其余产物 2841=120 / 3859=1100 / 23573=120000 与配方一致 ✓；0 崩溃 ✓。
测试注入的合成价格已还原（本地库），**云端未动**。补上回滚件 `dev/rollback/126_回滚_矿锭12组成对定价.sql`（只停机制、不回滚价格，幂等）。

---

### [经济] 价格最小步进（MinMoveCopper）：低价品不再被整数取整抹平 —— 2026-09-26

站长："最小 ±1 铜步进确认"。起因：成对定价按"每份 0.1%"移动虚拟价，但**铜矿/铜锭只有 20 铜**，
0.1% = 0.02 铜 ⇒ 取整后还是 20，机制在低价品上等于失效（同一问题也存在于逐件流水结算的 1% 移动）。

**实现**（`src/game/AuctionHouseBot/AuctionHouseBot.cpp`）
- 新增 `ApplyMinPriceStep(oldPrice, newPrice, direction, minStep)`：`direction > 0` 涨 / `< 0` 跌 / `0` 不动；
  只在"本来就要动、取整后却没变"时补步进；降价不低于 1 铜；`minStep <= 0` = 关闭。
- 两处接入：① `SettleVirtualPrices()` 里**放在小时/日封顶之后** —— 封顶仍是"百分比上限"，
  只有被整数取整抹平时才补最小步进（低价品的 1 铜就是最小可表示变化）；
  ② 逐件流水结算（`[AHBOT] SETTLE`）里 `down` / `up` 两条分支带方向调用（`balanced` 与 `up-blocked-1buyer` 不动价）。
- 新 conf 键 **`AuctionHouseBot.MarketMaker.MinMoveCopper`（默认 1，0 = 关闭）**：已写入本地
  `x64_Debug/ahbot.conf` 与仓库模板 `src/game/AuctionHouseBot/ahbot.conf.dist.in`。（2026-10-16 更正：原写模板中 MinMoveCopper 默认为 1 已写入，实为模板里是 0（关闭），代码默认值才是 1；证据：`ahbot.conf.dist.in` → `AuctionHouseBot.MarketMaker.MinMoveCopper`（约 346 行 = 0），`AuctionHouseBot.cpp` → `UpdateMarketPrices()` 约 997 行）
  ⚠️ **云端 conf 未动**（不加该键时代码按默认 1 走，行为一致；下次部署时可顺手补上这一行）。

**本地实测（13:51–13:52，本地服 + 本地库）**
- 给铜矿石 2770 注入 `flow_sold = 20`（= 1 组）并强制开窗 ⇒
  `VPSETTLE virtual=101 bought=0 sold=1 old=20 new=21 (bp/stack=10 hourCap=1% dayCap=10%)` ✓
  （原始移动 = 0.1% × 20 铜 = 0.02 铜，本该被抹平；且小时上限本会把 hi 算成 20 铜 ⇒ 最小步进在封顶之后仍给出 +1 铜）
- 成员跟随：铜矿石 2770 → **21**、铜锭 2840 → **21**（equiv 1）✓
- **下一周期** `VPRECIPE product=2841 price=121 (old=120)` = 铜锭 21 + 锡锭 100 ⇒ 复合锭自动跟上 ✓
- 0 崩溃/断言 ✓；测试注入的价格已还原（本地库 2770/2840 = 20、虚拟 101 = 20、2841 = 120）

**须知**：低价品上 1 铜即最小可表示变化，所以**实际百分比会大于设计上限**（20 铜涨 1 铜 = 5%）——
这是整数铜的固有结果，站长已知并接受（若哪天想收紧，把 `MinMoveCopper` 设 0 即回到旧行为）。