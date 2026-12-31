# PlayerBots 王子（Prince Malchezaar，532/15690）策略与性能

> 定位：卡拉赞 10 人首领。号码：王子 **15690**；召唤的地狱火 **17646**（`Netherspite Infernal`，rank=0，75 级；
> 与夜之魇/虚空幽龙共用这个 entry，`17645` 是 `Infernal Relay` 出生辅助物）。
> 现存实现分散在 `EncounterPositioning.h`（暗影新星半径逃离 + 坦克贴墙）、`encounters/prince/prince.cpp → TryBurst()`
> （60% 转阶段爆发，2026-12-12 已从 FSM 迁出）、`EncounterSpreadPolicy.h → HealingTargetRules()`（虚弱期间不可治疗）、
> 以及老的引擎策略 `prince malchezaar too close`（`KarazhanDungeonTriggers/Strategies`）。

## 2026-12-31 王子地狱火和英勇

下列结论替代旧文中把 17646 当作优先击杀目标的建议和自动团队爆发说明。

- 地狱火按地面危险源处理。EncounterPositioning.cpp → TickExplosionBand() 在分配王子站位之前按危险区缓存周期登记危险源。脚下不安全时放弃等待和回位，交给公共避险。30860 的数据半径为 20 码。
- karazhan.cpp → OnCreatureRespawn() 记录本实例战中的地狱火。SetData() 在王子离开战斗状态时按 GUID 清除，保留战后迟到召唤的清理。
- prince.cpp → TryBurst() 保留 60% 的个人爆发，停止自动施放英勇和嗜血，保留真人指令。
- 2026-12-31 修订，替代战斗站位固定两端高度的旧判断。PartyPositionCoordinator.h → SlotHasLosTo() 在已知施法者时按双方碰撞高度，与 Object.cpp → IsWithinLOSInMap() 的目标法术视线一致。EncounterPositioning.cpp → UpdateTankWall() 复核缓存点及到位后的实际视线。候选点投影后复核导航终点，地形通行仍用移动碰撞体。同日更正，首轮探针误用导航局部编号，38,984 组结果作废。核对卡拉赞 9 个 VMAP 分块、地板高度及遮挡后，三处王子计划站位和一处小怪点周围的 38,984 组静态可达样本中，旧判定误放 8,186 组、误拒 6 组，新判断与施法视线逐组一致。王子近身失去视线的 70 组方向与形态组合，在 4.5 码内采样未找到同时距目标 5 码内且通视的直达替代点。目标位置由离线采样生成，不能推断实战发生率或保证脱困。白字命中不能证明技能可用。
- 2026-12-31 后续修订。上条站位与施法一致的结论仅适用于第一条射线。Spell.cpp → CheckCast() 和 CheckTarget() 对明确指定目标的敌对负面法术，原视线失败后由 HasPlayerHeightSpellLos() 在双方脚下各加玩家碰撞高度，补查一次包含 M2 的视线。仅限比玩家高且不由玩家控制的敌对生物，双向适用。卡拉赞静态地形重放中，原 70 组近身遮挡有 50 组原地恢复，20 组仍被遮挡。未改怪物追击、Bot 站位预判或实际碰撞，未做副本实战。

## 1. 现在实际管了什么

| 机制 | 代号 | 代码位置 | 语义 |
|---|---|---|---|
| 暗影新星 | 30852 | `EncounterPositioning.h → TickExplosionBand()` | 读 boss 是否在读 30852、按 DBC 半径+3 码算安全圈；在读条或自己被虚弱时按逃生点跑 |
| 坦克贴墙 | — | 同上 → `UpdateTankWall()` / `PrinceTankWallTarget()` | 坦克（不是被虚弱的人）把王子按墙点位固定 |
| 虚弱 | 30843 | `EncounterSpreadPolicy.h → HealingTargetRules()` | 治疗不给虚弱目标加血（1 HP + 禁疗） |
| 60% 转阶段爆发 | — | `encounters/prince/prince.cpp → BurstReady()` / `TryBurst()`，经 `BossBurstControl.cpp` 分发 | HP ≤60% 才允许甩爆发；被虚弱的人不参加 |
| 远离王子 | — | `PrinceMalchezaarTooCloseTrigger` + `move away from prince malchezaar` | 远程 30 码 / 近战按 `CloseToCreatureTrigger` 判定太近就退 |

## 2. 缺口（按证据）

1. **`AbilityRules()` 里没有 15690 行** ⇒ 王子战没有任何 `AB_*` 语义（无 LOS、无 spread、无 add 焦点、无 knockback 处理）。
   60% 之后的地狱火 **17646 完全没有策略**：没有 `priorityAdd`、没有参数表行、云端 `ai_playerbot_priority_target`
   也没有 15690/17645/17646 的行（已查）。地狱火在场时全靠通用 AoE/单目标选靶。
2. **`PositionRules()` 里没有 15690 行**：王子只有"新星逃圈"这一条定位机制，没有站位的参数化。
3. 虚弱语义只到"治疗别奶"，没有定义"虚弱的 DPS 要不要停手/该往哪走"；`TickExplosionBand()` 把 `enfeebled`
   直接当成"机制激活"去跑新星逃生点，等于借用新星的逃生逻辑，没有独立的虚弱处理。
4. 老引擎策略（too close / move away）和 FSM 定位是两套入口，谁最后写位置没有明确所有权说明。

## 3. 性能问题（2026-12-11 王子战实测）

**实测数据**（云端 `Server.log` 的 `[DPSFSM-PERF]`，王子战 21:22:58–21:39:02，共 16 分 4 秒）：

| 指标 | 王子战窗口 | 空闲期（21:40–21:56） |
|---|---|---|
| 单次决策平均 | 801 µs | — |
| 单次决策峰值 | **348.9 ms** | 26.3 ms（对照窗口 20:40–21:10） |
| >300 ms 的决策 | **3 次**（21:31:32 348.9 ms、21:37:07 342.0 ms、21:25:49 303.4 ms） | 0 |
| `scans=` 合计 | **34 460**（约 36 次/秒） | 120 / 5 分钟（约 0.4 次/秒） |

**确定性的浪费（代码级，与实测方向一致）**：

1. `EncounterPositioning.h → TickExplosionBand()`：每次调用都 `bot->GetMap()->GetObjectsStore()` **全图遍历**
   找 16524/15690，循环里还对每只候选调 `partypos::EngagedByParty()`。而它在两个位置被调：
   `UpdateExplosionSlots()`（每个 532 上的 bot、每次定位 tick）和 `TickMechanic()`（同一 tick 再走一次）。
   并且**没有"是否进战 / 是否这场的 boss"前置判断** ⇒ 卡拉赞里所有 bot（包括正在打别的 boss、甚至脱战的）
   都在做整图扫描。这直接违反"禁止全图遍历怪物"。
2. `DpsFsm.cpp → TryPrinceBurst(..., groupHaste=true)`：萨满的目标不是王子时，也用 `GetObjectsStore()` 全图扫 15690。
3. `PrinceMalchezaarTooCloseTrigger::IsActive()`：每 tick 一次 `AllCreaturesOfEntryInRange(30 yd)` 网格搜索
   + `EnfeeblePart()` 遍历全队成员查 30843。
4. 60% 之后地狱火一多，AoE 层每个 tick 按 `aoe_probe_max = 6` 依次 `BuildSnapshot()`，扫描量被放大
   （实测战斗期 scans 是空闲期的 ~90 倍）。

## 4. 建议改法（按优先顺序，未实施）

1. **P0 去掉全图扫描**：`TickExplosionBand()` 改成
   ① 先 `!bot->IsInCombat()` 直接 return；
   ② boss 用实例存储取（`GetSingleCreatureFromStorage(16524/15690)`）或按已知 GUID 取，不再遍历 `GetObjectsStore()`；
   ③ 每实例 1 秒缓存一次 boss 解析结果。
   `UpdateExplosionSlots()` 与 `TickMechanic()` 两处调用合并成一次。
2. **P0 王子爆发找 boss**：`TryPrinceBurst(groupHaste=true)` 改用 `bot->GetVictim()` / 实例存储，删掉全图循环。
3. **P1 参数表补行**：`AbilityRules()` 加 `{532, 15690, 0, AB_ADD_FOCUS, ...}` + `CombatRules()` 的 `priorityAdd = 17646`
   （地狱火），让 60% 之后有明确的地狱火焦点；`PositionRules()` 需要时再加行。
4. **P1 SQL 标注**：`ai_playerbot_priority_target` 给 17646 加人工行（prio 按当时口径人工定，不从技能推）。
5. **P2 复测**：同一次王子战采一遍 `[DPSFSM-PERF]`，要求单次决策峰值回落到对照窗口量级（<50 ms），
   scans/s 降到个位数，再谈策略细化。
