# [机制] 飞行/出租车（taxi）总账 — 2026-09-17 ~ 2026-09-24（本章合并自 6 章：[机制] 客户端 2.5.3：点飞行经常提示"离空运站太远"（ERR_TAXITOOFARAWAY）— 2026-09-17 已修（待推云）、[机制] 飞行路线「会走不同路径」的机制排查 —— 2026-09-23（纯分析，**未改任何东西**）、[机制] 「未知的服务器错误」= `ERR_TAXIUNSPECIFIEDSERVERERROR`：它只在"一个航段都没建成"时发出 —— 2026-09-24（诊断日志已加，**行为未改**）、追加：飞行日志改回**可开关**（2026-09-24 站长：复现穿模时没有弹出日志）、【关键机制】飞行中"客户端上报移动被服务端接受" —— 绕过 DBC 航线的真正入口（2026-09-24 定位）、飞行穿模追查（2026-09-24 夜）：云端日志实测 + 提交考古 + 探针升级）

> **合章说明（2026-10-16）**：本章由 6 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。

### ⚠️ 已被取代的旧结论（先看这里）

- `432` 的**归因**（"2.5.3 客户端 + 2.4.3 服务端 DBC 差异导致坐标对不上"）⇒ 已被 `4525` 章正文明确否定（原文 4554 行："本次核对不支持（三份客户端 taxi DBC 与服务端逐字节相同）"）。**`432` 的结论（"通过飞行管理员启动时跳过校验"）仍有效，只有理由作废。**
- `4738` 章内「改成**常开**：所有飞行都自动记录」⇒ 已被 `4738` 章内 2026-10-16 更正**作废**（`TaxiDiagEnabled` 在 `src` 全树已不存在；现状是按玩家由 GM 命令 `.debug taxi` 开启，**默认关**），并已被 `4814`（飞行日志改回可开关）取代。
- `4525` 明写"**纯分析，未改任何东西**"、`4738` 明写"**行为未改**"⇒ 合并时**不得写成已修**，二者当时只加了诊断日志。
- 口径分层（不是取代，是优先级）：`4856`「客户端上报移动被服务端接受」才是"走直线、绕过 DBC 航线"的**真正入口**，`4856` 优先级**高于** `4525`；`4525` 里的 4 条机制（`Tracker::Trim` 是唯一改几何的）**都不是"走直线"的原因**。
- `4814` 是"飞行日志改回可开关"的追加补丁（标题无 `[分类]`），无独立主题，直接作为 `4738` / `4856` / `4962` 这一链的一节。

---

### [机制] 客户端 2.5.3：点飞行经常提示"离空运站太远"（ERR_TAXITOOFARAWAY）— 2026-09-17 已修（待推云）

- **现象（站长报告）**：2.5.3 客户端坐飞机时**经常**提示"离空运站太远"，明明站在飞行管理员旁边也飞不了。
- **根因**：`Player::ActivateTaxiPathTo()`（`src/game/Entities/Player.cpp` → `Player::ActivateTaxiPathTo`，原 :18381，行号可能已漂移）在收到客户端的 `CMSG_ACTIVATETAXI(EXPRESS)` 后，
  会拿**服务端 DBC（TaxiNodes.dbc）里该节点的坐标**与玩家坐标做一次校验，超过 `2*INTERACTION_DISTANCE`（≈31.6 码）
  就回 `ERR_TAXITOOFARAWAY`（客户端本地化即"离空运站太远"）。
  但这条路径**此前已经校验过合法性**：`TaxiHandler` 用 `GetNPCIfCanInteractWith(guid, UNIT_NPC_FLAG_FLIGHTMASTER)`
  确认过"玩家确实站在该飞行管理员身边"（内部含 `INTERACTION_DISTANCE` 距离检查），且节点必须已解锁
  （`IsTaximaskNodeKnown`）。于是当**客户端与服务端 DBC 版本不一致**（本站：2.5.3 客户端 / 2.4.3 服务端 DBC）时，
  节点编号或坐标对不上，就会**误判**成"太远"。

  > ⚠️ 2026-10-16 合章标注：上面这段归因（"客户端 2.5.3 + 服务端 2.4.3 DBC 差异导致坐标对不上"）**已被 `[机制] 飞行路线「会走不同路径」的机制排查 —— 2026-09-23`（本章 4525）否定**，以 `4525` 的 M3 节为准：三份客户端 taxi DBC 与服务端**逐字节相同**，"本次核对不支持"该归因；更可能的真因是那段坐标校验把**平方距离**与 `(2*INTERACTION_DISTANCE)^3` 比较（维度写错）。**本节的结论（"通过飞行管理员启动时跳过校验"）仍然有效，只有理由作废** —— 别再回去对 DBC。

- **修法**（`Player.cpp` → `Player::ActivateTaxiPathTo`，原 :18382，行号可能已漂移）：
  1. 通过飞行管理员启动（`npc != nullptr`）时**跳过**该坐标校验（上面的交互校验已足够）；
  2. 节点没有坐标数据（x/y/z 全 0）时不再回 `ERR_TAXIUNSPECIFIEDSERVERERROR`，只记 debug 日志并继续；
  3. **法术/脚本启动的飞行（`npc == nullptr`）仍保留原校验**，用于拦截异常/作弊请求（例如 `SpellEffects` 的
     EffectSendTaxi、`ScriptMgr` 的 sendTaxiPath）；
  4. 校验命中时补一条 `DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "TAXI: node ... too far, rejected")` 便于以后取证
     （把 `LogFilter_AIAndMovegens = 0` + `LogLevel = 3` 打开即可看到）。
- **副作用/风险**：跳过校验后，**改造过的客户端**理论上可以请求"从任意已解锁节点起飞"（正常客户端永远只发当前节点）；
  代价可接受，且有 `IsTaximaskNodeKnown` + 金钱检查兜底。
- **验证**：需站长在 2.5.3 客户端上复测**之前必报错的那几个飞行管理员**（部署后）；若仍有报错，说明是"节点编号整体错位"，
  那就得对比客户端 MPQ 里的 TaxiNodes.dbc 与服务端 DBC（另一条线）。
- **若站务侧想彻底消除隐患**：让客户端与服务端的 DBC 版本一致（都用 2.4.3 客户端），就没有这类对不上的问题。

---

### [机制] 飞行路线「会走不同路径」的机制排查 —— 2026-09-23（纯分析，**未改任何东西**）

站长问题：*"检查是否有机制导致了飞行路线有不同的路径。"* 结论：**有 4 条，且都不在数据库数据上（数据库侧只有 `taxi_shortcuts` 一张表参与）**。

#### 0. 航线数据来源与选路唯一性
- 航线几何**全部来自 DBC**：`TaxiPath.dbc`(514 行=514 条航线) + `TaxiPathNode.dbc`(13462 个导航点) + `TaxiNodes.dbc`；服务端**没有** `taxi_path*` 数据表，DB 侧唯一影响飞行的是 `taxi_shortcuts`（235 行，本地与云端一致，启动日志 `>> Loaded 235 taxi shortcuts`）。
- `(起点,终点)` → 航线由 `sTaxiPathSetBySource` 决定（`DBCStores.cpp` → 加载 TaxiPath 填 `sTaxiPathSetBySource` 处，原 :536-539，行号可能已漂移，用 DBC 逐行填 map）。实测 514 行里 **`(from,to)` 组合无一条重复** ⇒ 服务端选路**没有歧义**，"同一对起终点飞两条路"在服务端不可能发生。

#### M1 中转接缝裁剪 `Tracker::Trim`（**唯一会改变几何形状的机制**）
- `Tracker::AddRoute` 每加一段就裁一次前一段的接缝：`Taxi.cpp` → `Tracker::AddRoute`（原 :161-163，行号可能已漂移）→ `Trim(m_routes[count-2], m_routes[count-1])`；`Trim` 本体 `Taxi.cpp` → `Tracker::Trim`（原 :381-452，行号可能已漂移）：把前一段的**落点**与后一段的**起点**各裁掉若干导航点，让坐骑"切角"而不是飞进中转点再折返。
- 三级行为：
  1. `taxi_shortcuts` 里 `pathid` 的 `landing` 与 `takeoff` **都非零** ⇒ 用原版预定义接缝裁剪（`Taxi.cpp` → `Tracker::Trim` 的 data 分支，原 :409-414，行号可能已漂移，数据来自 `ObjectMgr::LoadTaxiShortcuts` / `GetTaxiShortcut`，`ObjectMgr.cpp` 原 :6775-6803，行号可能已漂移）。
  2. 数据缺或只写一半 ⇒ **运行时兜底启发式**（`Taxi.cpp` → `Tracker::Trim` 的 fallback 分支，原 :416-450，行号可能已漂移）：两个游标从上一段尾部、下一段头部**锁步**向里推，找到第一对"离中转节点 2D 距离都 > 48 码"的点当作新接缝。代码注释自己写明：*"Retail uses serverside pre-definied junction points… We have a fallback custom automatic runtime trimmer. The result will not match retail and can be visually unpleasing at times."*
  3. 兜底也失败（两段不同地图、地图 id 变化、走到头）⇒ **完全不裁** ⇒ 坐骑飞到中转点再从原路飞出去，肉眼就是"折返绕远"。
- 覆盖率实测（本地库 `taxi_shortcuts` × `TaxiPath.dbc`）：514 条航线中 **takeoff/landing 都非零只有 101 条**，只写一半 **67+67 条**，**完全没行 279 条**。按"真实的 A→B→C 中转组合"枚举，**2670 种里只有 926 种（34.7%）两边数据齐全** ⇒ **约 2/3 的中转衔接走的是 48 码兜底算法**。
- 分大陆：外域 **119/158（75%）**、东部王国 **86/142（61%）**、**卡利莫多只有 30/210（14%）** ⇒ 卡利莫多的多段航线基本全靠兜底。奎岛（节点 **213 破碎残阳基地**）相关 7 条航线**都有数据且方向配套**（入岛航线给 takeoff、出岛给 landing）：781/782 银月城、786/787 祖阿曼、796/797 圣光之愿、807 铁炉堡 ⇒ 奎岛不会因为缺数据而绕远。
- 兜底算法两个**确定性**缺陷（正是"同一条路看着不一样"的来源）：① 两游标**锁步**推进（`++i1, ++i2`），配对的是"第 k 个尾点 ↔ 第 k 个头点"，不是几何最近点对 ⇒ 接缝位置随**两段各自的点数**变化；同一路口、不同航段组合会裁在不同位置。② 只比 **2D 距离、忽略高度与地形** ⇒ 切角线可能穿山穿建筑。
- `taxi_shortcuts` 数据本身无异常：无一条被 `std::min(…, nodeEnd-1)` 夹断（值最大 17，航线点数都够），注释显示来源为"视频核对 / 近似"。

#### M2 中转站由**客户端**决定，服务端从不重新规划
- 客户端把**整条节点链**发上来：`CMSG_ACTIVATETAXI`（2 点，`TaxiHandler.cpp` → `HandleActivateTaxiOpcode`，原 :194-221，行号可能已漂移）或 `CMSG_ACTIVATETAXIEXPRESS`（N 点，`TaxiHandler.cpp` → `HandleActivateTaxiExpressOpcode`，原 :141-179，行号可能已漂移）；服务端只逐段查 `GetTaxiPath` 后依次飞（`Player.cpp` → `Player::ActivateTaxiPathTo` 的 `AddRoutes` 调用，原 :18509，行号可能已漂移）。
- ⇒ "同一目的地走哪几个中转站"取决于该玩家**当前已解锁飞行点掩码**（`m_taxi`）：解锁进度不同的两个玩家，或同一玩家后来解锁了新点，客户端给出的中转链就不同 ⇒ **同一句"去奎岛"能飞出不同路线**。这是客户端行为，不是服务端 bug；`AllFlightPaths`（本服/云端均为 0）会把这个差异放大。

#### M3 客户端 / 服务端 DBC 不一致 —— 本次实测**排除**（标准客户端一致）
- 用 mpyq 按补丁优先级解析三份本地 2.4.3.8606 客户端（`D:\Game\70\2.4.3`、`守护者（LV核心）客户端`、`卡布奇诺TBC纯净客户端`）的 `TaxiPath.dbc` / `TaxiPathNode.dbc` / `TaxiNodes.dbc`，md5 **与本服（`x64_Debug\dbc`）/云端（`/opt/mangos/data/dbc`）逐字节一致**（`ca64ada0…` / `d43ffb83…` / `11a46c1b…`）⇒ 正常客户端**不会**出现"地图上画的线 ≠ 实际飞的线"。
- 但客户端**自身两个语言补丁互相打架**（`patch-zhCN.MPQ` vs `patch-zhCN-2.MPQ`）：
  - `TaxiPathNode`：**412 号航线**差 **5 个点（补了 idx 18-22）+ idx 11-17 相差最大 885 码**；526 号航线差 3 点（10~39 码）；411 号 idx3 差 7.7 码；
  - `TaxiNodes`：**82/83**（银月城/塔奎林）坐骑外观 id 不同（3574 vs 19917），**209/210/211/212/213**（太阳井日常/破碎残阳基地节点）flag 由 `0xFF00FE` 变 `0xFF01FE`。
  - ⇒ 若玩家用**自制或改过 DBC / 带额外补丁的客户端**（例如本机 `守护者（LV核心）客户端` 里那个 mpyq 都读不了的加密 `patch-zhCN-Z.MPQ`），预览与实际就可能真的对不上。**官方纯净客户端不存在这个问题。**
- ⚠️ 顺带修正本文档 432 行那节的归因：把"点飞行常提示离空运站太远(ERR_TAXITOOFARAWAY)"说成"客户端 2.5.3 + 服务端 2.4.3 DBC 差异"，**本次核对不支持**（三份客户端 taxi DBC 与服务端逐字节相同）。更可能的真因是那段坐标校验把**平方距离**与**`(2*INTERACTION_DISTANCE)^3`** 比较（`Player.cpp` → 那段校验所在函数，原 :18474-18488，行号可能已漂移，维度写错，等效容差≈**31.6 码**；上游同样写法）⇒ 节点坐标离飞行管理员稍远就误判。该节结论（"NPC 发起的飞行放行"）仍然有效，只是**理由要改**。

#### M4 断线/重登会丢掉后半段航线（配置决定）
- `LongFlightPathsPersistence = 0`（本地与云端 `mangosd.conf` 均是 0）：`Tracker::Save()` 只保存 **1 条** pathid（`Taxi.cpp` → `Tracker::Save`，原 :56，行号可能已漂移），`Load()` 读回来只飞第一段 ⇒ 多段航线中途掉线/重登，**飞完第一段就停下**、剩余航段被丢弃 ⇒ 与"平时那条路线"不一致。

#### M5 缺腿静默截断（少见）
- `Tracker::AddRoutes`（`Taxi.cpp` → `Tracker::AddRoutes`，原 :191-205，行号可能已漂移）逐段添加，坏段（该段起点节点**该阵营没有坐骑外观** `GetTaxiMountDisplayId`、或 `(from,to)` 组合不存在）直接 `break`，但只要**已加成一段**就返回 true ⇒ 请求 3 段可能只飞 1-2 段就落地下马，表现为"路线不对/没飞到目的地"。

#### 追加（同日）：站长补充症状「有时候 taxi 走直线穿模」——**实测定位：兜底接缝算法把接缝画到山体里**
方法与判据：用本服地形高度图（`x64_Debug/maps/%03u%02u%02u.map`，地形 float V9 129×129/格，与 `GridMap::getHeightFromFloat` 同源）沿每条直线段每 4~10 码采样，比较「该点 Z」与「该点地形高度」。

| 对照 | 段数 | 地形高出直线 >2 码 | >20 码 | 最大穿透 |
|---|---|---|---|---|
| **基线：原版 DBC 相邻航点**（暴雪自己的数据） | 12,804 | **5.27%** | **4.88%** | 349 码 |
| 接缝直线 · 有 `taxi_shortcuts` 数据（data 模式） | 471 | 0.8% | 0.8% | **69 码** |
| 接缝直线 · **兜底算法**（fallback 模式） | 759 | 7.1% | **8.3%** | **346 码** |

- 更严格的判据（地形高出该点 >5 码 **且** 该点离两条航线的原版航点都 >60 码 ⇒ 既在地下、又不在原版航线附近，也就是"既穿地又不在 WMO 内部通道里"）：命中 **53 个真实中转**（fallback 48 / data 5），其中穿透 >100 码 34 个、>200 码 16 个。
- **top 全部集中在铁炉堡（node 6，山洞城）**：穿透 194~345 码、直线段 373~1555 码，例如 `path 312 -> path 438` 穿 345 码 / 直线 667 码、`path 13(暴风城→铁炉堡) -> path 314(铁炉堡→丹巴达尔)` 穿 266 码 / 直线 1400 码、`path 402 -> path 314` 穿 265 码 / 直线 1555 码；其次是 **卡加斯（node 21，荒芜之地峡谷）** 125~128 码、**守望堡（node 45）** 126 码。
- 原因：兜底那套「两个游标锁步推进、找第一对离枢纽 >48 码的点」在铁炉堡必然踩坑——进出铁炉堡的航线是沿**环形山的两侧**走的，第一个满足 48 码条件的点对正好是**跨过整座山**的一对，于是服务器让坐骑**直接从山体里穿过去**（客户端只是沿服务端给的直线段播放，没有地形跟随）。`taxi_shortcuts` 里那些"视频核对"出来的值反而是好的（最大仅 69 码），**问题出在没有数据的 61% 中转上**。
- 离线模拟两种修法（782 个兜底中转，同一判据）：
  | 方案 | 穿透 >20 码的中转 | 最深穿透 | 直线段中位/最大 |
  |---|---|---|---|
  | 现状（锁步） | 60 (7.7%) | 281 码 | 193 / 2669 码 |
  | 兜底改「按直线段长度从小到大找第一条不穿地的」 | **0** | **0** | 103 / 573 码 |
  | 只补数据行（每条航线取模拟最优值） | 25 (3.2%) | 122 码 | 141 / 2884 码 |
- 建议：优先做**代码修法**（`Tracker::Trim` 兜底分支：候选点对按直线段长度排序，用 `m_owner.GetMap()->GetHeight(x,y,z)`（含 vmap）逐点验证，取第一条不穿地的；全都不行就不裁）——改动小、离线可验证、对将来数据缺失自动兜底；`taxi_shortcuts` 可以顺带补，但纯数据只能修 ~60%。本地复现脚本：`_agent_tmp/taxi_terrain*.py`、`taxi_fallback_rules.py`、`taxi_rock_check.py`、`taxi_data_fix_sim.py`。

#### 追加 2（同日）：站长反馈「守望堡附近确实容易穿模，但不是每次都穿」+ **已加诊断日志（只写日志、不改行为）**
- ⚠️ **修正上一段的判断**：上一段里"铁炉堡那批 200~345 码穿透"**不可信**——铁炉堡是**山洞城**，进出航线本来就走在 WMO 内部通道里，而原始 `.map` 地形**不含 WMO 挖空**，所以拿地形高度比对会把它整段判成"在地下"。反证：原版 DBC 自己的 12,804 段里，被判"地形高出 >20 码"的 624 段**绝大多数就在铁炉堡这一圈**（坐标 ≈(-4850,-1000)），说明该判据在 WMO 内部失效。**守望堡（node 45，诅咒之地开阔地形）与卡加斯那批判据才有效**，站长也确认穿模确实出现在守望堡一带（命中记录：`path 381 -> path 262`，兜底接缝、穿透 126 码、直线段 766 码）。
- 因此改为**用服务端自己的高度查询（含 vmap）在真实飞行上取证**。已加诊断日志（`src/game/Entities/Taxi.cpp`，**纯日志，无任何行为改动**；`Trim()` 保持 `static` 原样，`.h` 未改）：
  - `Tracker::AddRoute`：每形成一个中转接缝就打印**接缝类型**（`shortcut-data` / `FALLBACK-trimmer` / `none`）、两条航线的裁剪节点数（含表里的 landing/takeoff 值）、以及接缝直线的长度/ΔZ/地形净空；
  - `Tracker::Prepare`：打印每条腿的裁剪范围（`node range A..B`），并列出这次飞行所有 **>120 码的直线段**（原版长段与接缝直线都会出现）及其地形净空；
  - `Tracker::AddRoutes(std::vector<DestID>)`：打印**客户端请求的完整中转链**（解释"同一目的地为何有时走不同路线"）。
  - 每条采样段给出：`height above point: low-query X yd, +100yd-probe Y yd (worst at ...)`（`low = GetHeight(x,y,z)`、`high = GetHeight(x,y,z+100)`，两个查询都低于该点 Z 才算安全）与 `endpoint clearance 首/尾`。
  - **开关**：GM 命令 `.debug taxi`（`Chat::HandleDebugTaxiCommand`，默认关闭 ⇒ 零开销）。日志前缀统一 `[TAXI-DIAG]`，同时进 `logs/Server.log` 与控制台。
- 本地已编译并部署（2026-09-23 23:43 启动，`x64_Debug\mangosd.exe` md5 `A14A8AB8620D60BA66FA476935F0A308`，启动 9 秒无报错）；**未推云端**。
- **云端同步记录（2026-09-23 23:46，站长指示"把日志版本同步到云"）**：云端源码树 `/root/Nmangos-tbc`（当时 HEAD `19964c635`）**只同步了这次提交的 3 个文件**（scp 覆盖，非 `git reset --hard`；`git push` 到云端仓库因公钥不被云端 git 接受而放弃）：
  - `src/game/Entities/Taxi.cpp` md5 `1623cab9d67802aac1e95fc5e0c10e8e`（诊断日志本体）
  - `src/game/AuctionHouseBot/AuctionHouseBot.cpp` md5 `e8b1dae694035e3b636ccc52dfcbf754`（**同一提交里带的 AHBot 改动**；云端 `ahbot_market_state` 目前没有 `category=2` 行 ⇒ 行为不变，等 `dev/111` 数据上去才生效）
  - `dev/KNOWN_ISSUES.md`（文档）
  - **未同步** `dev/111`（AH 上架商人配方，站长尚未验收）⇒ 夜间 `apply_dev_sql.sh` 不会自动应用它（云端 `dev/` 里没有该文件）。**该状态已于同日 23:59 由站长指示解除——见文末「AHBot 上架商人可交易配方」章节的云端同步记录。**
  - 覆盖前备份：`/root/_prep_taxilog_20260923_2346/{Taxi.cpp,AuctionHouseBot.cpp,KNOWN_ISSUES.md}`（md5 `da464f73…` / `836d8d46…` / `253b4f5a…`）。
  - `Taxi.h` 云端与提交一致**未被改动**（`git diff --name-only HEAD -- src/game/Entities/Taxi.h` 为空）。
  - 生效方式：**04:06 夜间任务** `flock -w 5400 /var/lock/nightly_build.lock /root/nightly_build_restart.sh` —— 它先用 `make -n` 判断要编译 ⇒ 停 mangosd ⇒ `make -C /root/Nmangos-tbc-build -j2`（增量：`Taxi.cpp.o` 是 04:32 的旧产物 ⇒ 至少这 1 个 TU）⇒ 二进制有变化才 `cp` 安装 ⇒ 重启。同步时云端在线 4 人，**没有做任何编译/重启**。
  - 云端日志位置：`sLog.outString` 进 `/tmp/mangosd_run.log`（实测启动行 "taxi shortcuts" 在该文件里出现 91 次）⇒ `[TAXI-DIAG]` 也在这里，grep 即可。
- 复现步骤：进本地测试服 → `.debug taxi` → 飞一次守望堡那条线（最好再飞一次"正常"的线做对照）→ 我读 `Server.log` 里的 `[TAXI-DIAG]` 行判断穿模点落在**接缝直线**还是**原版 DBC 长段**上、以及该点的 `high-probe` 是否明显为正。
- 判读表：① `kind = FALLBACK-trimmer` 且该段 `+100yd-probe` 明显为正 ⇒ 兜底接缝穿山（改 `Trim` 兜底算法）；② `kind = shortcut-data` 但净空为负 ⇒ `taxi_shortcuts` 里那条"近似"值裁过头（改数据）；③ `long-segment` 出现在**没有中转**的单段航线上 ⇒ 原版 DBC 航点本身太稀（要做"长段贴地形补点"）；④ 净空全为负但玩家看到穿模 ⇒ 判据要换成 vmap-only 查询再核。

#### 可选动作（**均未实施**，等站长定）
0. **（本次新增，推荐）** 按上面「追加」一节的代码修法改兜底接缝算法（需本地编译 + 站长游戏内看一次铁炉堡中转确认）。
1. 补 `taxi_shortcuts`（卡利莫多最缺）：改完需重启（表可 `.reload taxi_shortcuts`，按 P0 规矩我们不用 `.reload`）。注意：本库 / `tbcmangos_orig` / `tbcdb_ref` / `wotlkmangos` 都是**同源 235 行**，上游没有更全的版本可抄，只能自己按视频/实测补。
2. 改兜底算法：距离改 3D、接缝取几何最近点对（而非锁步）、跨图/跨地图 id 时保守不裁。
3. 打开 `LongFlightPathsPersistence = 1`（多段航线重登续飞）——注意会改变收费/存档行为（`Taxi.cpp` → `Tracker::Save` / `Tracker::Load`，原 :152、:236，行号可能已漂移），需站长确认。
4. 复核 `Player.cpp` → 那段坐标校验（原 :18474-18488，行号可能已漂移）的容差写法（上游 wart），避免误判"离空运站太远"。

#### 复现用的临时脚本（`_agent_tmp/`，非交付物）
`taxi_dbc_dup.py`（DBC 重复 (from,to) 检查）、`taxi_shortcut_coverage.py` / `taxi_junction_check.py`（覆盖率与中转组合统计）、`taxi_shortcut_by_map.py`（分大陆覆盖率 + 奎岛相关航线）、`taxi_mpq_probe.py` / `taxi_mpq_diff.py` / `taxi_node_decode.py` / `taxi_client_compare.py`（从客户端 MPQ 提取并逐字节/逐行比对 taxi DBC）。

---

### [机制] 「未知的服务器错误」= `ERR_TAXIUNSPECIFIEDSERVERERROR`：它只在"一个航段都没建成"时发出 —— 2026-09-24（诊断日志已加，**行为未改**）

站长补充线索：*"当我飞行穿模的时候，总会提示一个未知的服务器错误"* + *"而且总是我骑在坐骑上的时候"*。

#### 报错源头（已逐字确认）
- 客户端 `Data\locale-zhCN.MPQ` 的 `Interface\FrameXML\GlobalStrings.lua` 里 **`ERR_TAXIUNSPECIFIEDSERVERERROR = "未知的服务器错误"`**（全表唯一匹配；`ERR_TAXIPLAYERALREADYMOUNTED` 是"你已经骑乘了"、`ERR_TAXITOOFARAWAY` 是"离空运站太远"，都不是这条）。
- 服务端**只有一处**会发这个值：`Player::ActivateTaxiPathTo`（`Player.cpp` → `Player::ActivateTaxiPathTo`，原 :18511，行号可能已漂移）——条件是 **`m_taxiTracker.AddRoutes(...)` 返回 false**，即 `m_routes` 为空、**第一段航段就没建成**。
- 三种拒绝原因（`Tracker::AddRoute`）：
  1. **tracker 忙**：`AddRoutes` 开头 `Clear()` 失败（`m_state > TRACKER_STAGING`，也就是"已经在飞/正在准备飞"）⇒ 与"总是骑在坐骑（飞行坐骑）上的时候"最吻合：**客户端在一次飞行进行中又发了一次飞行请求**；
  2. `sObjectMgr.GetTaxiPath(from, to)` 返回 0 ⇒ **客户端给的这对起终点在 DBC 里没有航线**；
  3. 起点节点**该阵营没有飞行坐骑 display**（`GetTaxiMountDisplayId == 0`）。
- ⚠️ 关键区分：如果只是**后续某一段**失败，`AddRoutes` 仍返回 true（只要有一段成功）⇒ **不会**报这个错；所以这条 toast 一定意味着**第一段**失败。

#### 与"穿模"的可能联系（推断，待日志证实）
"飞行途中又被拒一次飞行请求"说明**客户端自己认为要再开一段航程**（服务端并没有让它继续）——这正是"客户端接管移动、直接用直线飞过去"这类观感的典型前置条件；而客户端是"代理 + 现代客户端"时（见上一节）尤其可疑。**目前仍是推断**，因此先加日志取证、不动行为。

#### 已加的诊断日志（只写日志、`.h` 未改；`.debug taxi` 打开，默认零开销）
| 位置 | 内容 |
|---|---|
| `TaxiHandler.cpp` | 客户端每次请求（`CMSG_ACTIVATETAXI` / `CMSG_ACTIVATETAXIEXPRESS`）：完整节点链、坐骑 display、是否处于 `UNIT_STAT_TAXI_FLIGHT`、客户端控制标志 |
| `Tracker::AddRoute`（`Taxi.cpp`） | **每一种拒绝原因**：tracker 忙（带 state）/ 该起终点无 DBC 航线 / 起点节点该阵营无坐骑 display |
| `Tracker::AddRoutes`（`Taxi.cpp`） | 结果：加了几段、尝试了几段、返回值（false 会明确写"client will show 'unknown server error'"） |
| `Player::ActivateTaxiPathTo` | **发 `ERR_TAXIUNSPECIFIEDSERVERERROR` 的现场**（节点链 + 坐骑 + 飞行状态 + tracker state）；以及以前**完全静默**的 `Prepare()` 失败 |
| `Player::OnTaxiFlightEnd` / `OnTaxiFlightEject` | 飞行**结束/被弹出**时的坐标与剩余腿数（判断"服务端计划到哪结束" vs "客户端以为到哪"） |

- 本地已编译部署验证（2026-09-24 01:32 启动，`x64_Debug\mangosd.exe` md5 `A74BFDAFBCC65E334CE5282C25359580`，启动 16 秒，AHBot `401 book items` 正常）。
- **云端已同步这 3 个文件**（md5 `573601d8…`(TaxiHandler) / `df48e79b…`(Taxi) / `8f210884…`(Player)，均为**纯新增**：`git diff --no-index` 显示 0 删除、只有 37/50/39 行新增）；云端对象文件是 04:32~04:36 的旧产物 ⇒ **04:06 夜间会增量编译这 3 个 TU**。
- 复现判读：线上 `grep '\[TAXI-DIAG\]' /tmp/mangosd_run.log`（本地 `logs\Server.log`）——
  `AddRoutes FAILED at Clear(): tracker busy` ⇒ 飞行中重复请求；`no DBC taxi path for pair (X -> Y)` ⇒ 客户端给的节点对服务端不存在（客户端/代理数据问题）；`no taxi mount display for source node X` ⇒ 该节点缺坐骑外观（数据问题，可按节点补）。

#### 改成**常开**：所有飞行都自动记录（站长 2026-09-24："我没法预测哪一次会出 bug"）

> ⚠️ **本节"常开"结论已作废（2026-10-16 更正：原写「改成常开：`Entities/Taxi.cpp:62`、`Maps/TaxiHandler.cpp:45`、`Entities/Player.cpp:18393` 三处 `inline bool TaxiDiagEnabled() { return true; }`」）**：符号 **`TaxiDiagEnabled` 在 `src` 全树已不存在**。现状是**按玩家**由 GM 命令 `.debug taxi` 开启（**默认关**），依据 `src/game/Entities/Taxi.cpp:52`（审计行号 62）与 `src/game/Maps/TaxiHandler.cpp:41`（审计行号 45）的注释 "Enabled per player by the GM command \".debug taxi\" (default off => zero cost)."，读取点为 `Player::IsTaxiDebug()`（`src/game/Entities/Player.h`，返回 `m_taxiTracker.m_debug`）。⇒ 本节以下的"常开""自动记录""`.debug taxi` 只控制采样精度"等描述均不成立：`[TAXI-DIAG]` 行只在 `.debug taxi` 打开后才产生；本节其余内容仅为历史记录，不代表当前代码。

> ⚠️ 2026-10-16 合章标注：本节「改成**常开**」已被本节的 2026-10-16 更正作废、并已被 `追加：飞行日志改回可开关` 取代，以 `Player::IsTaxiDebug()` / `.debug taxi`（默认关）为准。

- 三个文件里各放了一个**常开开关**，事件日志与 `.debug taxi` 解耦：
  - `Entities/Taxi.cpp:62`、`Maps/TaxiHandler.cpp:45`：`inline bool TaxiDiagEnabled() { return true; }`
  - `Entities/Player.cpp:18393`：`static bool TaxiDiagEnabled() { return true; }`
  - 想恢复"只在 `.debug taxi` 时记录"：把 `return true` 改成 `return m_debug` / `return player.IsTaxiDebug()` / `return IsTaxiDebug()`（对应各自的上下文）。**`.debug taxi` 现在只控制采样精度**：常开时每 25 码采一个点、最多 40 点（控开销）；`.debug taxi` 打开时每 10 码、最多 200 点。
- 每次飞行**自动**进日志的行（前缀统一 `[TAXI-DIAG]`，带玩家名/GUID/地图）：
  1. 客户端请求：`CMSG_ACTIVATETAXI[EXPRESS] request … chain: 2 -> 6 -> 213 (3 nodes) | mounted display … taxi flight state … client control lost …`
  2. `itinerary (client request)` / `junction: … kind = shortcut-data|FALLBACK-trimmer|none` / `leg: path … node range …`
  3. 每个 **>120 码**直线段：`long-segment / junction-chord: path A idx X -> path B idx Y | len … yd, dZ … | height above point: low-query … +100yd-probe … | endpoint clearance …`
  4. 拒绝原因（**新增，专为这条报错**）：`AddRoute REFUSED: tracker busy (state N > STAGING)` / `no DBC taxi path for pair (X -> Y)` / `no taxi mount display for source node X (team T), path P`
  5. `AddRoutes result: N leg(s) added, M attempted, return TRUE|FALSE (client will show 'unknown server error')`
  6. `ActivateTaxiPathTo: AddRoutes FAILED => ERR_TAXIUNSPECIFIEDSERVERERROR | … chain …` / `Prepare() FAILED (no reply sent)`
  7. `flight END: path … player pos (x,y,z) map M` / `flight EJECT (clear=…): player pos … tracker state … legs left …`
- 本地已编译部署（01:38 启动，`x64_Debug\mangosd.exe` md5 `EAAB02232B805278EDC5715C22521380`，启动 9 秒，AHBot 401 书目正常）；**云端已同步**（md5 `0282803f…`(TaxiHandler) / `7b0c17f5…`(Taxi) / `275111c1…`(Player)，云端已确认 `if (m_debug)`/`if (IsTaxiDebug()` 事件门**为 0 处**）；云端 `.o` 仍是 04:32~04:36 旧产物 ⇒ **04:06 夜间增量编译这 3 个 TU** 后自动常开。
- 日志量预估：每次飞行约 10~40 行；线上日志在 `/tmp/mangosd_run.log`（`grep '\[TAXI-DIAG\]'`），本地在 `x64_Debug\logs\Server.log`。

#### ⚠️ 运维教训：Windows/MSVC（代码页 936）下**别用 Python 整文件重写带中文注释的源码**
本次为改"常开开关"用 Python `open(..., "w", newline="")` 重写了 `Player.cpp`/`Taxi.cpp`/`TaxiHandler.cpp`，把仓库本来的 **CRLF 换行改成了 LF**，结果 MSVC 按 GBK 解码中文注释时，行尾少掉的那个 `0x0D` 让**悬挂的前导字节吃掉了换行符**，注释与下一行代码粘连，编译报出 `C2181 没有匹配 if 的非法 else` / `C2059` / `C3861 TaxiDiagEnabled 找不到标识符` 等**看似无关**的错误。
- 证据：同一目录里未被重写的 `Unit.cpp`/`AuctionHouseBot.cpp` 都是 **CRLF**（`CRLF == LF` 计数相等）。
- 结论/规则：① 本仓库源码是 **CRLF**，改动后必须保持 CRLF（`bytes.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')` 归一化即可）；② 新加的**注释也一律用 ASCII**（本次所有新诊断代码的注释都是英文，就是为了避开这个坑）；③ 报出"找不到自己刚写的符号/非法 else"这类怪错时，先查换行与编码，别怀疑逻辑。
- 建议修法（未做，等站长定）：`dev/113` —— 只对 **279 件高可信**（本地 zhTW == 官方 zhTW）用官方 zhCN 覆盖 `locales_item.name_loc4`（带旧值守卫 `AND name_loc4='旧值'` ⇒ 幂等），3 件空的补齐，68 件列出人工确认。用"zhTW 也一致"当闸门可规避"官方现代译名在后续资料片被改名"的风险。`locales_item` 启动载入 ⇒ 需重启生效。

---

### 追加：飞行日志改回**可开关**（2026-09-24 站长：复现穿模时没有弹出日志）

站长反馈：*"我刚才飞行的时候复现穿模了，但是没有弹出日志……我们应该把常开的日志关掉，回到可开关的。"*

- 原因：常开版**只写 `sLog`**（服务器日志/控制台），没有发到游戏内 —— 站长在游戏里当然看不到"弹出"；而 `[TAXI-DIAG]` 又只能靠 `.debug taxi` 打开的游戏内提示才直观。⇒ 两头都要：**回到 `.debug taxi` 开关**，并且**打开时同时弹到聊天窗口**。
- 改法（三处，全部 ASCII 注释、保持 CRLF）：
  - `Entities/Taxi.cpp`：删掉 `TaxiDiagEnabled()` 常开函数，7 处 `if (TaxiDiagEnabled())` 回到 `if (m_debug)`；`TaxiDiagLog()` 除了 `sLog.outString` 之外**再加一句 `ChatHandler(&owner).PSendSysMessage(...)`**（新增 `#include "Chat/Chat.h"`）；采样精度仍由 `.debug taxi` 决定（常开时每 25 码 / 最多 40 点，打开时每 10 码 / 最多 200 点）。
  - `Maps/TaxiHandler.cpp`：2 处恢复 `if (_player->IsTaxiDebug())`。
  - `Entities/Player.cpp`：6 处恢复 `if (IsTaxiDebug())`；`ActivateTaxiPathTo` 里发 `ERR_TAXIUNSPECIFIEDSERVERERROR` 的现场日志也**同时弹到聊天窗口**。
- 本地已验证：编译通过（MSVC，全 CRLF、Taxi/TaxiHandler 零非 ASCII）、12:20 重启、启动 16 秒、EventAI 载入正常。
- 用法：站内 GM `.debug taxi` 打开 → 该玩家每次飞行都会在**聊天窗口**逐行弹出 `[TAXI-DIAG] …`，同时进 `logs/Server.log`；飞完再 `.debug taxi` 关掉（默认关，零开销）。

> 🔗 归属于本章「`[机制] 「未知的服务器错误」= ERR_TAXIUNSPECIFIEDSERVERERROR …`」/「`【关键机制】飞行中"客户端上报移动被服务端接受"…`」/「`飞行穿模追查（2026-09-24 夜）…`」这一链：本补丁无独立主题，**取代了 `4738` 的"常开"口径**（回到 `.debug taxi` 可开关，并在打开时同时弹到聊天窗口）。

---

### 【关键机制】飞行中"客户端上报移动被服务端接受" —— 绕过 DBC 航线的真正入口（2026-09-24 定位）

站长判断：*"当我和飞行管理员对话飞行时，肯定有一个机制让我走直线而不是飞固定路线"* —— **成立**，机制不在飞行代码里，而在**移动包处理**里：

- 调用链：`WorldSession::HandleMovementOpcodes`（`MovementHandler.cpp`，原 :379，行号可能已漂移）→ `ProcessMovementInfo`（`:822`）→ `HandleMoverRelocation`（`:760` 的 `plMover->SetPosition(movementInfo.GetPos().x/y/z, o)`）⇒ **玩家位置由客户端包里的坐标决定**。
- 唯一的门是 **`if (!mover->movespline->Finalized()) return false;`（`:830`）** —— 这是**时序门**不是状态门：
  - 服务端飞行样条正在播放时 `Finalized()==false` ⇒ 客户端的移动包被丢 ✓；
  - **两段样条之间**（中转接缝、换地图瞬间、某段刚播完、样条被弹开后的那一瞬）`Finalized()==true` ⇒ 客户端的移动包**被接受**，服务端**把玩家挪到客户端报的坐标**；
  - ⇒ 只要客户端在这瞬间继续自己驱动移动（**代理/现代客户端会**：日志里 `MSG_MOVE_TELEPORT_ACK`、`CMSG_FORCE_FLIGHT_SPEED_CHANGE_ACK … not pending` 就是这一类；作弊器更会），玩家就**按客户端坐标直线前进、完全绕过 DBC 航线**。"有时候正常有时候直线"也正是因为窗口只在样条间隙。
- 旁证：同一文件里 `HandleMoveNotActiveMover`（`:532`）**有** `if (!_player->IsTaxiFlying())` 守卫，而 `ProcessMovementInfo` 没有 ⇒ 属于**漏了状态守卫**，不是有意设计。
- 已加**取证日志**（`.debug taxi` 打开时，`MovementHandler.cpp` 原 :854，行号可能已漂移，只写日志）：
  `[TAXI-DIAG] client movement ACCEPTED while taxi-flying | player … | opcode MSG_MOVE_* | pos (…) -> client says (…) | dist … yd`
  ⇒ 只要出现这一行，就当场证明这次"直线"是**客户端驱动 + 服务端接受**，而不是服务端发错样条。
- **建议修法（两行，待站长定）**：在 `ProcessMovementInfo` 开头补状态守卫
  `if (plMover && plMover->IsTaxiFlying()) return false;`（保留原有 `IsBeingTeleported()` / `!movespline->Finalized()` 判断；只影响玩家自身 mover）。已核：飞行中被这条链路覆盖的其它逻辑只有 `MSG_MOVE_FALL_LAND` 的坠落伤害，而它本来就带 `!IsTaxiFlying()` ⇒ 应该安全。
- **2026-10-01 复核：这条守卫仍未实现**（`MovementHandler.cpp` → `ProcessMovementInfo`，原 :844-902，行号可能已漂移，全函数只有 `[TAXI-DIAG]` 取证日志，
  末尾 `HandleMoverRelocation(movementInfo)` **无条件执行**）。同时核了上游 `mangos-tbc`（HEAD `6904884e4`）：
  **上游也没有**这条守卫（只有同一处 `MSG_MOVE_FALL_LAND` 的 `!IsTaxiFlying()`）⇒ 这不是"我们漏了上游补丁"，
  而是上游本来就没做。
- **飞行侧已经做掉的加固（别和上面这条混起来）**：
  1. **反作弊在飞行中放行**：速度检查 `Anticheat/module/Movement/movement.cpp`（原 :522，行号可能已漂移）与传送检查 `:994`
     都带 `!IsTaxiFlying()` ⇒ 飞行不会被误判（配合 `6ddff89a8` 的"只记录不踢"口径）；
  2. 坠落伤害忽略：`MovementHandler.cpp` 原 :856（行号可能已漂移）`MSG_MOVE_FALL_LAND && !IsTaxiFlying()`；
  3. **服务端航线修复 `88ee04167`**（站长报的"飞行穿模/直飞"那一半）：用本地航线图从链首到链尾重算合法路线、
     `AddRoutes` 未全建成时**拒绝**（不再下发部分航段），并加 `[TAXI-DIAG]` 旋转链探针。
  4. `[TAXI-DIAG]` 取证日志（`.debug taxi` 开关）—— 用来证明"直飞"是客户端驱动而非服务端发错样条。
- **若要补这条守卫**：不建议直接 `return false`（会连带丢掉飞行期间所有移动包的副作用，例如
  `UpdateFallInformation`、落地下机判定、载具/跟随时序）；更稳的写法是在 `HandleMoverRelocation` 前
  只跳过**坐标写入**（taxi 玩家保留其余处理）。**待站长定**。
- 生效：随今晚增量编译（本批 4 个 TU：`Taxi.cpp`、`TaxiHandler.cpp`、`Player.cpp`、`MovementHandler.cpp`）。


##### 线上真实日志证据（2026-09-24 12:42 抓取，此刻线上跑的仍是"常开日志"版本 `cd043200`）
线上 `/tmp/mangosd_run.log` 里已有 **405 行 `[TAXI-DIAG]`**，覆盖 25 次飞行 / 30 个航段。要点：

| 观测 | 数量/内容 | 说明 |
|---|---|---|
| `itinerary`（客户端请求） | 25 | Asggd 316 行、Artemis 42、Spicymode 23 为主 |
| `junction` | **6，全部 `kind = shortcut-data`** | 接缝弦长度 129 / 177 / 56 / 45 yd，`+100yd-probe = 0.0`、端点净空 6~53 yd ⇒ **现场这几趟的接缝裁剪没有穿地形**（与离线结论"data 模式 0.8% 穿"一致） |
| `long-segment` | 270 | 最长 259 yd（`path 784/779`，玩家 Spicymode），probe 全 0.0 |
| **`AddRoute REFUSED: no DBC taxi path for pair (140 -> 100)`** | **2** | 随后 `AddRoutes result: 0 leg(s) added, return FALSE (client will show 'unknown server error')` ⇒ **"未知的服务器错误"实锤** |
| `flight END` / `flight EJECT` | **9 / 15** | 被弹开的比正常结束的还多！位置都在 100 号点（荣耀堡）附近 100 码内 |

**关键结论（合理解释站长"直飞 + 未知的服务器错误"）**：
1. 拒绝的那对是 **140 沙塔尔祭坛（影月谷） → 100 荣耀堡（地狱火半岛）**。查 DBC：**我们 2.4.3 里 140 只连 123/124**，飞往 100 的只有 101/121/128/129/149 —— 也就是说**客户端请求的是一条我们 DBC 里不存在的"直连"**。2.4.3 时代这条线要靠中转；后来的资料片给飞行网加了大量直连，**代理连接的现代客户端持有更新版 TaxiPath，于是它请求直连 ⇒ 服务端拒绝（未知的服务器错误）⇒ 客户端按自己那套继续飞（它自己算的直线）**。
2. 这正好接上上一节：服务端拒绝后并不会接管移动，而 `ProcessMovementInfo` 又没有"飞行中"状态守卫 ⇒ **客户端自己驱动的坐标被服务端照单全收**，于是"走直线、不按固定路线"。
3. `flight EJECT` 15 次：`OnTaxiFlightUpdate` 在样条结束时要求玩家位置与预期节点**完全一致**（0.01 码精度），只要客户端自己挪过位置就对不上 ⇒ 服务端主动弹开这次飞行，`PathMovementGenerator.cpp`（原 :366，行号可能已漂移）的注释正是 *"Some other code messed with our spline before it was completed"* ⇒ 表现为"飞一半停了/掉下来"。
4. 因此：**要根治"直飞"，要么让客户端的飞行网与服务端一致（客户端侧），要么在服务端把飞行中的客户端移动彻底挡住**（上一节那两行守卫），后者能同时减少 EJECT（位置不再被客户端带偏）。

---

### 飞行穿模追查（2026-09-24 夜）：云端日志实测 + 提交考古 + 探针升级

站长反馈：**"每次穿模都是完全飞直线，而且不是每次都能复现，偶尔才行；以前从来没遇到过，最近才开始出现；2.4.3 客户端也能复现。"**

##### 一、云端日志（2026-09-24 10:12–23:02，623 行 `[TAXI-DIAG]`，37 次飞行）

| 事件 | 次数 | 判读 |
|---|---|---|
| `itinerary`（客户端请求） | 37 | 36 建成 / 1 被拒 |
| `AddRoute REFUSED: no DBC taxi path for pair (140 -> 100)` | 1（另 1 次同因） | Asggd 10:59/11:01；`D:\Game\70\2.4.3\dbc\TaxiPath.dbc` 与服务器 **md5 相同**（`CA64ADA0…`）⇒ **标准 2.4.3 客户端请求不出这条**，仍是"更新版飞行网客户端（2.5.3+代理）"那条老问题 |
| `flight END` | 20 | Artemis / 大海铭记不朽 / Everbloom / Spicymode 当天飞行**全部正常结束** |
| `flight EJECT` | **16** | **15 次挤在 Asggd 10:53–11:03 的 9 分钟里**（同一条 100↔101 / 100↔128 反复），另 1 次 14:48 也是他；触发点 = `PathMovementGenerator.cpp`（原 :367，行号可能已漂移）→ `Player::OnTaxiFlightUpdate()`（`Player.cpp`，原 :18683，行号可能已漂移：样条结束瞬间要求玩家坐标与**整条航线最后节点** 0.01 码一致）⇒ 是那个客户端乱发移动包（同时段一堆 `BadOrderAck: MSG_MOVE_TELEPORT_ACK / CMSG_MOVE_SET_CAN_FLY_ACK 不在待确认队列`）把自己位置带偏，**不是穿模** |
| `Initialize Path empty` | 37 | **= 飞行次数 37/37** ⇒ 每次开飞必打一条（Taxi 生成器不填基类 `m_path`），**纯噪声**，以后别当故障 |
| `junction` | 10 | **全部 `kind = shortcut-data`**，弦长 40–177 码，端点净空 6.7–135 码 |
| 地形高于航线 | **0** | 当天全部在外域 map 530；`+100yd-probe` 全 0.0 ⇒ **当天日志里没有任何穿地形证据** |

##### 二、提交考古：四个嫌疑人逐个排除/保留

| 提交 | 日期 | 碰了飞行几何吗 | 结论 |
|---|---|---|---|
| `9eb768fd7` 修复离空运站太远 | 09-17 | **没有**（只改 `Player.cpp` 的 `ActivateTaxiPathTo` 起飞前校验 + `Creature.cpp` 尸体时间） | 但它**改变了"哪些飞行能起飞"**：`npc` 飞行跳过距离校验、源节点无坐标不再报错而是"continue anyway"（那条日志原本只是 `DEBUG_FILTER_LOG`，**默认被过滤 ⇒ 完全看不见**）|
| `d7b3ac8a8` 批次2 上游合并 | 09-22 | **没有**（GO 重生 / 34700 / 战斗日志协议：`GameObject.cpp` `Unit.cpp/h` `Spell.cpp` `boss_laj.cpp` + SQL） | 排除 |
| `29bded4cf` 修传送 use-after-free | 09-22 | 改了 `MotionGenerators/MovementHandler.cpp`（`map->GetPlayer(guid)` 重写 worldport-ack lambda） | **保留为嫌疑人**（见下） |
| `19964c635` 修复传送宕机 | 09-23 | 同文件 8 行：注释明写"cross-map teleport 期间玩家临时脱离 map 实例，`map->GetPlayer()` 返 null ⇒ 远处的传送全部失败" | **保留为嫌疑人**（见下） |

顺带确认：兜底 trimmer / NG 飞行系统来自上游 **2018** 的 `238ea76fb [s2370]` 与 `953ce9e70 Calibrating the new taxi system's flight path auto-trim`，**在我们第一个自有提交（`00b88870e` 2026-07-17）之前就在树里**；2026-08 以来 `Taxi.cpp` / `PathMovementGenerator.cpp` / `TaxiHandler.cpp` 只有我们两次**纯日志**提交。⇒ **几何引擎本身不是最近引入的**。

##### 三、真正的嫌疑：跨地图换图的传送结果没人检查（"完全直线"的来源）

`Player.cpp` 两处调用**直接丢掉了 `TeleportTo` 的返回值**：

| 位置 | 场景 |
|---|---|
| `Player::OnTaxiFlightSplineUpdate()`（原 :18845，行号可能已漂移） | **跨地图换图**：`TRACKER_TRANSFER` 分支先 `OnTaxiFlightSplineEnd()` 再 `TeleportTo(first->mapid, …)` |
| `Player::OnTaxiFlightRouteEnd()`（原 :18696，行号可能已漂移） | **落地**：`TeleportTo(GetMap()->GetId(), destination->x, …)` |

一旦这个 `TeleportTo` 返回 false（09-22 那次改动的症状就是"远处的传送失败"；`TeleportTo` 自身还有 `HasCharmer()`、坐标非法、BG 判断等多个静默 false 出口），代码**不重试也不中断**：玩家留在**旧地图**，而剩下的样条在**新地图**上 ⇒ **客户端拿到的起点在另一张地图 ⇒ 它只能拉一条笔直的线飞过去** ——
完全直线 ✓ / 偶发（取决于这次换图传送是否失败）✓ / 跨地图航线才有 ✓ / 2.4.3 与 2.5.3 都一样（服务端几何）✓ / "以前没遇到"（09-22 之前传送没坏）✓ —— **与站长的四条描述逐条吻合**。

##### 三之补充：换图这一刻，代码其实是"就地终止飞行"，不是"继续飞"

`Player::OnTaxiFlightSplineUpdate()`（跨图分支执行完 `TeleportTo` 之后）**统一 `return false`**（`Player.cpp` 原 :18868，行号可能已漂移，default 分支也是）⇒ `TaxiMovementGenerator::Resume()` 返回 false ⇒ `TaxiMovementGenerator::Update()` 返回 `(movement || Resume)` = false ⇒ **移动生成器被当作结束**（`Finalize()` 会 `clearUnitState(UNIT_STAT_TAXI_FLIGHT)`、清 `UNIT_FLAG_TAXI_FLIGHT/CLIENT_CONTROL_LOST`、把客户端控制权还回去）。也就是说换图的瞬间，服务端把飞行"放掉"了，只指望 worldport-ack 里的 `TaxiFlightResume()` 再拉起来；**传送一旦没成功/没接上，客户端就带着自己的飞行状态自己飞** ⇒ 完全直线。

**修复方向（站长定调：不是让飞行暂停，而是让飞行表现正常）**：换图这一段要"**等传送完成再续飞**"，而不是终止生成器 ——
1. `TaxiMovementGenerator::Resume()` 里判断"下一个节点是否在当前地图"：不在 ⇒ **不下发样条、返回 true（生成器继续活着，下一个 tick 再试）**，绝不给客户端一条起点在另一张地图的样条；
2. 传送本身只启动一次（已在传送中就不重复调 `TeleportTo`，避免把延迟传送不断重置），并用返回值判断失败 → 下一 tick 重试；
3. 传送完成 → worldport-ack → `TaxiFlightResume()` → 用**新地图**的节点重建样条继续飞（和现在的正常路径一致）；
4. 全程保持 `UNIT_STAT_TAXI_FLIGHT` / 客户端控制权不还给客户端 ⇒ 客户端不会自己算路，也就不可能飞直线。

**修复（2026-09-25 落地，站长定调"先做修复，同时保留日志"；按既有经验只改出错点、不加额外兜底）**：
- `Player::OnTaxiFlightSplineUpdate()` 跨图分支：传送**只启动一次**（`!IsBeingTeleported()` 守卫，避免把延迟传送反复重置），**检查 `TeleportTo` 返回值**（失败就停在 TRANSFER、下一 tick 重试，日志打 `*** FAILED - will retry next tick ***`），并且**改为 `return true`**（原来是落到函数末尾 `return false`）⇒ 生成器不再被判为"结束"，`UNIT_STAT_TAXI_FLIGHT` / 客户端控制权全程不还回去。
- `TaxiMovementGenerator::Resume()`：加"**下一个节点是否在当前地图**"判断，不在 ⇒ **不下发样条、返回 true**（生成器等下一个 tick 再看；传送完成由 worldport-ack 与下一 tick 的 `OnTaxiFlightSplineStart` 把 tracker 拉回 FLIGHT）。
- 传送成功 = 正常过图后继续飞；传送失败 = 保留 TRANSFER 重试，**不会再出现"起点在另一张地图的样条"**，客户端也就没有自己算路（飞直线）的机会。
- **没有**改动 `TaxiFlightResume()` 的早退逻辑，也没有加任何超时/强制续飞之类的兜底（试加过又按站长要求撤回）。
- 生效：Player.cpp `777d2d95…` / PathMovementGenerator.cpp `bd779651…`（+ 探针的 Taxi.cpp `5214b5c3…`、MovementHandler.cpp `88b181c4…`）已 scp 到云端 `/root/Nmangos-tbc`，随 **2026-09-25 凌晨夜间流程**编译上线；本地 MSVC 编译通过。
- **验收点**：`.debug taxi` 后飞一趟**跨地图**航线，日志应出现 `cross-map transfer teleport STARTED`（不再是 `FAILED`），且落地后不再有 `STRAIGHT CATCH-UP LINE` / `SEGMENT GOES THROUGH GROUND`；若仍出现 `*** FAILED - will retry next tick ***`，说明是传送本身在失败，下一轮就照那条日志继续查（那属于传送侧问题，不是飞行交接）。

##### 四、本次落地的探针升级（只记日志，不改行为）
- `Taxi.cpp`：`TaxiDiagLog()` 每条都带 **client build**（`GetGameSession()->GetGameBuild()`）⇒ 以后能直接分辨 2.4.3(8606) / 代理客户端；
  - 地形探针改成 **10 码细采样 + `GetHeight(..., true)` 带 VMAP**（旧探针 25 码、只查 `.map`，**看不到守望堡这类 WMO 城墙**，这就是"穿模那次没日志"的技术原因）；
  - 每个航段都做一次穿透预检：**任何一段只要地面高过航线 >0.5 码**就额外打一条 `*** SEGMENT GOES THROUGH GROUND: X yd below ground at Y yd from node Z (path P)`，长段诊断也从"仅 >120 码"放宽为"长段或有穿透"。
- `PathMovementGenerator.cpp`（`TaxiMovementGenerator::Move`）：新增 **`spline sent to client: N points, polyline L yd, direct D yd, ratio R`**（R≈1.000 = 客户端被要求飞一条直线）以及 **`first node N yd from the player`**，>100 码时标 `*** STRAIGHT CATCH-UP LINE TO THE ROUTE START ***`；同样带 client build。
- `Player.cpp`：
  - 起飞前 `chain check`：打出客户端请求的**完整节点链**、npc、玩家坐标/地图、服务端 DBC 里源节点的坐标与**两者间距**，间距 >31.6 码时标注 `*** the legacy (2*INTERACTION_DISTANCE)^3 check would have REFUSED this flight ***`（即 `9eb768fd` 放行了什么）；
  - `TaxiFlightResume()`：打出恢复时的坐标/地图/跟踪器状态/生成器类型，以及**下一个节点离玩家多远**（>100 码标 `*** STRAIGHT CATCH-UP LINE TO THE ROUTE ***`）；
  - `TeleportTo()` 入口：飞行中发生传送时打出**出发/目标地图与坐标**；
  - **`OnTaxiFlightSplineUpdate()` 跨图传送**与 **`OnTaxiFlightRouteEnd()` 落地传送**：现在记录 `TeleportTo` 的返回值，失败即打 `*** FAILED ***`（这就是上面第三节那条嫌疑的直接取证点）。
- `MovementHandler.cpp`：worldport-ack 里打出走了哪个分支（`RESUME` / `INTERRUPT(BG)`）、坐标、地图、`UNIT_STAT_TAXI_FLIGHT`、当前生成器类型。
- **验证方式**：站长上线后 `.debug taxi`（管理员命令，默认关、零开销），**飞一趟跨地图航线**（卡利姆多 ↔ 东部王国 ↔ 外域，例如守望堡方向），日志/游戏内弹窗会直接把上面几类事件打出来。
- **部署状态**：4 个源文件已 scp 到云端 `/root/Nmangos-tbc`（md5 与本地逐一相同：`Taxi.cpp 5214b5c3…`、`Player.cpp 72497d88…`、`PathMovementGenerator.cpp 30f2a71e…`、`MovementHandler.cpp 88b181c4…`），**随 2026-09-25 凌晨夜间流程编译上线**（云端现跑的仍是 `cd043200…` 那版常开日志）；本地 MSVC `game.lib` 已编译通过。

> 🔗 **与 `4856` 的关系（优先级）**：`4856`「客户端上报移动被服务端接受」才是"走直线、绕过 DBC 航线"的**真正入口**；本章的"跨图传送失败 ⇒ 客户端拉直线"是**服务端几何**侧的成因。两者是同一症状的两个层次，**`4856` 优先级更高**；`4525` 里的 4 条机制都不是"走直线"的原因。

> 🔗 **另注（`4738` 的交叉）**：`4738` 的"第一段航段没建成"三种拒绝原因（tracker 忙 / DBC 无航线 / 无飞行坐骑 display）与本章的 `flight EJECT`（16 次、15 次集中在同一玩家 9 分钟里）是"**不是穿模**"的两种噪声，须与真正的穿模现象分开列。