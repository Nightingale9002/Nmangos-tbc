# [寻路] 移动/追击与碰撞个案（Blink、水下追击、召唤物吸附、拴绳、悬空点）— 2026-08-19 ~ 2026-10-13（本章合并自 9 章：[地图] 湿地·维尔加挖掘场桥 — 宠物/服务端单位站到桥下、[机制] 法师闪现 Blink 落点修复 — 2026-08-30 完成（先 navmesh 有路径 / 无路径才碰撞）、[机制] 法师闪现 Blink：WMO 斜坡穿模修复 + 落点方案重做 — 2026-09-04（navmesh 目标点 + 通用碰撞 + 不钻底）、[机制] 召唤物被吸附到 vmap 地板 → 全局改为"只向上兜底"（不再向下吸）— 2026-09-16 已改（本地，待推云）、[机制] 不稳定邪能小鬼（22474）出生成后卡闪避：拴绳半径 30 码 < 门到炮 40~50 码 — 2026-09-16 已修（本地，待推云）、[机制] 标记"禁止战斗移动"的单位仍会追击：HandleMovementOnAttackStart 未查 IsCombatMovement — 2026-09-16 已改（本地，待推云）、[数据] 2026-09-30 能源舰「guid 5540055 会走上天上」＝路径点 z 悬空 9.65 码（`dev/147`）、[工具/数据] 2026-10-01 路径点悬空扫描的**口径大修**：上一版"3 万可疑点"里绝大多数是工具假阳性（真可疑 438 条 / 103 个生物）、[寻路] 黑色沼泽鳄鱼"直线穿岸" = 水下追击的直线捷径把刚算好的 navmesh 走廊丢掉 —— 2026-10-13）

> **合章说明（2026-10-16）**：本章由 9 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。
> **分节提示（症状相近、层次不同，不要混为一谈）**：能源舰 guid 5540055 是**数据侧**路径点悬空；路径点悬空扫描口径大修是**扫描这类数据用的工具口径**；召唤物被吸附是**全局吸附策略**（引擎侧）。三者症状相近但层次不同，本章各自独立成节。

### 2026-12-06：按危险性质检查路线与落点（替代同日全量只验落点）

站长确认按危险性质划分，替代同日先前“所有危险只看落点”的规则：焦土、持续范围伤害、旋风和会引怪的路径检查沿途；视野、攻击或治疗距离、治疗覆盖、场地边界和站位方向只检查实际落点。起点已处于危险内可以先逃出，不要求逐段单调远离；离开后不能重新进入，也不能穿过其他持续危险。中间绕行节点不附加视野、覆盖或方向约束，最终实际落点统一准入。加亚莱延迟炸弹格只约束落点，保留穿过炸弹到空隙的机制。夜之魇后续按站长明确指示，在紧急躲火时暂时放行视野和治疗覆盖，优先坦克方向的安全出口；安全后普通回位恢复这些要求。夜之魇后续再明确：治疗看不到当前阶段坦克或 DPS 看不到 Boss 时可穿过 30129 焦土恢复视野，最终落点仍无火，恢复视野后按正常规则避火；两径向坦位都着火时仅主坦承伤，取消第三点带位。其他持续危险和其他路径的落点条件不因此放宽。原生 `PathFinder` 的可执行性、完整路径或可执行前缀，以及 `MoveSpline` 的物理、碰撞、移动所有权仍负责路径通行与执行。

公共入口：`HazardsValue.cpp → HazardChecksRoute()/HazardRouteSafe()/HazardPathSafe()/RouteAroundHazards()/PlanGroundRoute()`、`PullbackSafety.cpp → RouteSafe()/LiveHazardRouteSafe()/MoveAllowed()/PathAllowed()`、`CastAvoidance.h → SegmentSafe()/RemainingPathSafe()`、`PartyPositionCoordinator.h → PathSafeFromHazards()/CheckedCombatPositionRoute()`。公共点移动 `EncounterPositioning.h → MoveToPoint()` 直接寻路到安全目标，取消强制先完成额外逃离段；专门的紧急躲避入口保留。各遭遇入口继续只检查实际落点的站位条件；持续伤害沿途检查和必要绕行由公共分类层统一执行，引怪检查保留现有目标许可，不在各 Boss 内重复实现。

`tests/BotHazardPathTest.py` 验证共享移动续行与落点拒绝，`tests/EndpointSafetyTest.py` 抽取遭遇与追击生产函数验证同一规则；地图、单位、危险区和导航均为受控替身。夜之魇本轮实战、版本范围及清理回执见 [夜之魇策略](PlayerBots_夜之魇策略.md)，不能把离线检查当作其他 Boss 已实测。

### ⚠️ 已被取代的旧结论（先看这里）
- **2026-08-30 的 Blink 落点方案**（「先问 navmesh 有无路径，无路径才碰撞」+「碰撞层 WMO 必须先过 LOS 门」+ 无条件 `-2 + GetHeight 向下重搜`）⇒ 已被 **2026-09-04 的《法师闪现 Blink：WMO 斜坡穿模修复 + 落点方案重做》明写取代**（原文：「2026-09-04 定版，取代 2026-08-30 的『直线 LOS 门』方案——旧方案在斜坡上会误拒 navmesh 终点，且 WMO 命中后无条件 `-2 + GetHeight 向下重搜` 会钻到模型下方穿模」）。以 2026-09-04 那章为准。
- **路径点悬空扫描上一版的"30,697 个可疑点（25.8%）"** ⇒ 已被本章《路径点悬空扫描的**口径大修**》就地更正：绝大多数是工具假阳性（mmtile 文件名未零填充、取层用 min/max 区间、`poly_height_at()` 法线退化），修好后真可疑只有 **438 条 / 103 个生物**；旧口径共清掉 **60,512 条**错误判定、补回 **1,270 条**漏报。
- **《口径大修》上一轮把 `5540055 pt4` 当作"旧口径漏报的反例"** ⇒ 已被该章就地更正为**错的**（该 XZ 只有一层楼板，旧口径同样会报可疑）。
- **水下追击的"直线捷径"** ⇒ 已被《黑色沼泽鳄鱼"直线穿岸"》定案为**不是通用正确解法**：旧码无条件 `path.clear()` 把刚算好的 navmesh 走廊扔掉，两栖怪被误伤；以该章为准，并见 T05 的互链。

---

### [地图] 湿地·维尔加挖掘场桥 — 宠物/服务端单位站到桥下

#### 现象
- 玩家站在**湿地维尔加挖掘场 (Area 118)**的一座**模型桥 (WMO)**上时，跟随的宠物 (以及任何由服务端计算位置的单位) 会**绕路走到桥下地面**，而不是站到桥面上。

#### 玩家坐标（桥面）
```
Map: 0 (东部王国)  Zone: 11 (湿地)  Area: 118 (维尔加挖掘场)
X: -3438.508   Y: -1787.874   Z: 23.84 (桥面)
GroundZ: 16.39  FloorZ: 16.39 (桥下地面)
```

#### 判定结论
- 桥是**模型桥 (WMO)**，有栏杆/桥墩/独立模型（非 GameObject，DB 里查不到 Bridge GameObject）。
- **玩家位置 = 客户端计算**（有桥面碰撞，能站桥上）。
- **宠物/生物位置 = 服务端计算**，服务端在桥位置读到的地面高度是 **16.39 (桥下)**，而非桥面 23.84。
- 桥所在 tile 的 vmap/.map 数据**实际都存在**（见下 vmap tile 分析修正），但服务端高度查询 (GetHeightInRange) 在该点仍读回 **16.39 (桥下)**，未命中桥面 23.84。
  → 属于 vmap 内**桥面 WMO 层未被服务端高度查询命中**（同类多层地形问题，与 Duskwood 洞穴案同源）。

#### vmap tile 分析（2026-08-18 已修正）
> 早期误用未翻转坐标认为 tile 缺失，实际是查错了文件名。

- 桥坐标 (-3438.5, -1787.9)：grid=(25,28) → **翻转后 gx=38, gy=35**（见本文档[机制]章）。
- **对应文件实际都存在**：.map=`0003835.map`、.vmtile=`000_35_38.vmtile`、.mmtile=`0003835.mmtile`。
- 之前记录的 `000_28_25.vmtile` (未翻转) 不是服务端真正读取的文件，所以"缺失"是误报。
- 真正问题：vmap 存在但服务端 GetHeightInRange 未命中桥面 → 桥面 WMO 碰撞层未写入/未被查询到。

#### extractor 日志（08-16 全量生成）
- extractor 正常完成 (DBC/地图/vmap/mmaps 均成功)。
- 湿地 WMO 均被 Converting；桥所在 tile 的 vmtile 已生成（000_35_38.vmtile 存在），此前'未生成'是查错文件名的误报。

#### 待办/方向（未处理）
- [ ] 确认这座桥的具体 WMO 文件名（ADT 解析未完成）。
- [ ] 顺 GetHeightInRange 排查：为何 vmap 数据存在却未命中桥面（多层取层，与 Duskwood 洞穴案同源）。
- [ ] 若只是个别桥受影响，可考虑 DB 悬浮 GameObject 规避（不优雅，待定）。

> ✅ 后续进展（合章标注，2026-10-16）：本条待办已在 [寻路/地形] 09-29/30 的 `WorldModel.cpp` → `frontFacesOnly` 修复与 `GridMap.cpp` → [FIX-2 v2] 修复中解决（湿地桥 `vmapH10` 由 `NONE` → 23.7740、`GroundZ/FloorZ` 16.39 → 23.76/23.77，站桥下仍取地面 16.367，未被吸到桥面），详见本文件 T03。

---

### [机制] 法师闪现 Blink 落点修复 — 2026-08-30 完成（先 navmesh 有路径 / 无路径才碰撞）（2026-08-30）

> 涉及文件：`src/game/Spells/Spell.cpp`（落点计算）、`src/game/Spells/SpellEffects.cpp`（EffectLeapForward / EffectTeleportUnits 传送处理）。
> 属源码改动，需**重新编译部署 mangosd** 才生效（非 DB 改动，`.reload` 无效）。

> ⚠️ 2026-10-16 合章标注：本章方案（"先 navmesh 有路径 / 无路径才碰撞"）已被 **2026-09-04 的《法师闪现 Blink：WMO 斜坡穿模修复 + 落点方案重做》明写取代**（旧方案在斜坡上会误拒 navmesh 终点，且 WMO 命中后无条件 `-2 + GetHeight 向下重搜` 会钻到模型下方穿模），**以 2026-09-04 那章为准**。

#### 需求（站长三连约束）
1. **天上（跳起/下落/飞行）放闪现不能被"没有路径"卡住**——空中起点脚下无 navmesh 可行走路径，
   PathFinder 会报 NOPATH / NOT_USING_PATH 导致整个施法被取消、原地不动。
2. **不能穿过 ADT 地面穿模**——落点/路径不得钻进地形里面（山脊/陡坡/悬崖壁）。
3. **不能穿过 WMO 模型**（建筑墙面）。
4. **跳起/原地闪现应像普通闪现一样正常远闪**（顺地形），不能因为 WMO 起伏/坡面卡在原地。

#### 关键发现：法师闪现真实走 `SPELL_EFFECT_LEAP`（Effect=29），不是 TELEPORT_UNITS
- 玩家实际用的法师 Blink **1953**（`BLINK_1`）：`Effect1=29(=SPELL_EFFECT_LEAP)`、
  `EffectImplicitTargetB1=55(=TARGET_LOCATION_CASTER_FRONT_LEAP)`。
- 所以 1953 走 **`Spell::EffectLeapForward`**（SpellEffects.cpp），**不是** `EffectTeleportUnits`。
- 之前对 `EffectTeleportUnits`（仅匹配 spell 38203/38643）的所有 PATH-CHECK 改动，**对 1953 完全不生效**
  ——这就是之前反复改却"没效果"的根因。**改闪现必须改 `EffectLeapForward`。**

#### 最终设计：先问 navmesh 有无路径，有路径用 navmesh，无路径才碰撞
不再用 flag（IsFlying/IsJumping/IsFalling）或离地高度猜分支，统一流程：

```
Spell.cpp（TARGET_LOCATION_CASTER_FRONT_LEAP）：
  只算"简单直线目标" = prevPos + dist*cos/sin(朝向)，z 保持当前高度（仅水面吸附）。
  不做任何碰撞、不依赖 flag；它只是给 EffectLeapForward 的一个初始目标。

EffectLeapForward（1953 实际走的）：
  读直线目标 (x,y,z) → 跑 PathFinder：
  ├─ 有路径（NORMAL | INCOMPLETE）
  │    → 用 navmesh 落点 getActualEndPosition()（顺地形，闪到远处地面）。
  │    地面 / 跳起 / 下落段(fall=1) 只要 navmesh 命中起点多边形都走这里。
  └─ 无路径（NOPATH | SHORTCUT | NOT_USING_PATH）→ 不 block，做碰撞校正：
       ADT：纯 ADT 高度符号翻转 → 停前一点（不穿 ADT）
       WMO：LOS 判明 - LOS 通过→放行(地形起伏)，LOS 遮挡→GetHitPosition 停墙面
       落点 = 校正后的点。
  最后 NearTeleportTo。
```

- **"有没有路径"由 navmesh 自己回答**，最准确——彻底绕开 flag/高度阈值的不可靠。
- 跳起下落段 `fall=1` 但离地近（起点命中 navmesh）→ 有路径 → navmesh 远闪，不再卡原地。
- 真高空（起点离 navmesh 几十码，如高跳崖/飞行顶）→ 无路径 → 碰撞校正落点，不 block 也不穿地。

#### 碰撞校正细节（无路径分支，EffectLeapForward 内）
把 `施法者位置 → 直线目标` 连成直线，每 **2 码**采样，逐点两层检测：
1. **ADT（符号翻转）**：`GetHeightStatic(x,y,z, checkVMap=false)`，纯 ADT 静态地形、无 vmap/WMO、
   无搜索距离限制。`d = 路径z − ADT面z` 相邻两点符号翻转（正↔负）＝直线穿过 ADT 面 → 停**前一个采样点**。
2. **WMO（LOS 门控 + 碰撞）**：先 `IsInLineOfSight`——LOS 通过说明只是可越过的缓坡/起伏 → 放行继续走；
   仅 LOS 被挡（真墙/峭壁）才 `GetHitPosition` 竖直扫掠 → 停在模型表面命中高度。

> ⚠️ WMO 层**必须先过 LOS**，否则 `GetHitPosition` 会把前方地形小幅起伏也判成"挡墙"，
> 导致跳起/原地朝起伏地形闪时第一步(<2码)就停下、看似"原地不动"。

> ⚠️ 2026-10-16 合章标注：上面这条「WMO 层必须先过 LOS」的门控与"无路径才碰撞"的分支被 2026-09-04 那章判为**在斜坡上会误拒 navmesh 终点**（斜坡/坡脊的直线弦必然切入坡面），已随该方案一并被取代；以 2026-09-04 那章为准。

#### 踩过的坑（务必记录）
- `G3D::Vector3` **无 distance()**，距离用 `(a-b).magnitude()`；const 初始化会 C2737。
- `TerrainInfo::GetGrid` 是 **private**，不能直接调 `gmap->getHeight`；
  应走 public 的 `TerrainInfo::GetHeightStatic(_,_,_, checkVMap=false)`。
- 判断分支用 navmesh 有无路径，而非 flag：跳起**下落段** `MOVEFLAG_JUMPING=false`、`FALLING=true`，
  无法用 flag 区分"普通跳起"和"真下落"，用 PathFinder 结果判定最准。
- 闪现实测 spell id 可能是 **1953**(BLINK_1 走 Effect_LEAP)，务必确认走 EffectLeapForward 还是
  EffectTeleportUnits，改错函数无效。
- 之前层层堆叠的校正（FINAL-LAND GetHeight 兜底、startAboveADT clamp、LOS 门控移来移去、
  大范围 GetHeightInRange）均已移除，恢复正常版简洁直线目标 + navmesh 判路。

#### 验证结果（本地实测，用户确认）
- 原地闪 / 跳起闪：全部 navmesh(0x1 NORMAL / 0x4 INCOMPLETE) → 远闪顺地形，落点 z 随地形起伏。
- 无 `WMO-STOP/ADT-STOP`（无断点）出现——说明真实场景都能 navmesh 到远处，未触发碰撞。
- 真高空（无 navmesh 路径）会进碰撞分支防穿（该场景未在本次日志触发，逻辑保留）。
- 状态：本地编译部署实测通过；**源码已 scp 到云端 `/root/Nmangos-tbc/src/game/Spells/`，
  云端待下次编译部署生效**（同步时未编译）。调试日志已全部移除。

---

### [机制] 法师闪现 Blink：WMO 斜坡穿模修复 + 落点方案重做 — 2026-09-04（navmesh 目标点 + 通用碰撞 + 不钻底）（2026-09-04）

> 涉及文件：`src/game/Spells/SpellEffects.cpp`（EffectLeapForward）
> 属源码改动，需重新编译部署 mangosd 生效。
> **2026-09-04 定版，取代 2026-08-30 的"直线 LOS 门"方案**——旧方案在斜坡上会误拒
> navmesh 终点，且 WMO 命中后无条件 `-2 + GetHeight 向下重搜` 会钻到模型下方穿模。

#### 现象（用户报告）
- 站在 WMO 斜坡上朝坡上闪现：紧挨着的坡面碰撞处理错误，角色穿模（落到斜坡壳下方）。
- 复现点：map=1 (-3727, -4418) 一带 WMO 斜坡（薄 WMO 顶壳浮在 ADT 上约 2 码）。

#### 日志证据（临时 [BLINKDBG] 日志已移除）
- 斜坡命中：`WMO-STOP res=(-3729.32,-4420.37,30.24)`（命中 z 就是坡面高度）
- 旧逻辑随后 `res.z -= 2` → `GetHeight` 从坡壳**下方**向下搜到坡下 ADT **26.62**
  → 落点低于坡面 ~3.6 码 = 穿模根因。
- 另：斜坡上 navmesh 给出 INCOMPLETE 终点（坡脊 z≈30.6），但被"起点到终点直线 LOS"
  误判为挡墙丢弃（直线弦在坡脊处切入坡面）→ 只能走直线分支 → 方向/z 都错。

#### 根因
1. z 修正无条件 `-2 + GetHeight 向下重搜`：WMO 命中后从坡壳下方搜，只会搜到坡下
   更低层（ADT），从不判断是否已钻到模型下面。
2. navmesh 结果被"直线 LOS"门控：斜坡/坡脊的直线弦必然切入坡面 → navmesh 终点被弃。

#### 最终方案
```
navmesh 有真实路径(NORMAL|INCOMPLETE) -> 目标点 = navmesh 终点（z 顺可行走表面）
navmesh 无路径(真高空/水面等)        -> 目标点 = 直线终点
两种目标点都走同一套直线碰撞步进（不穿墙/不穿坡/不穿 WMO）：
  逐 2 码采样：起点 = 玩家实际坐标 +2（跳起时即跳起高度 +2）
              终点 = 目标 +2
    1) ADT：纯 ADT 面与采样线符号翻转 -> 停前一个安全采样点
    2) WMO：LOS 被挡 -> GetHitPosition 表面命中点即停（停在表面）
       （LOS 被挡但拿不到命中点 = WMO-MISS 病态：停上一安全点，不放行穿墙）
最终 z 分三种：
  WMO 表面命中          -> z = 命中高度（不再 -2 / 不再向下重搜，绝不钻底）
  整条直线可通行(NO-STOP)-> z = 直线飞行高度：
                              navmesh 目标 = 可行走表面高度，顺地形落地；
                              直线目标(空中/跳起/水面) = 保持当前高度不掉地，物理自然下落
  ADT 抬升 / WMO-MISS    -> 停上一安全点，从采样线上方下探贴地（只命中表面，不钻壳）
```
- 空中/跳起：采样线起点即玩家实际高度（跳起高度），不拉到 navmesh 地面高度；
  空中闪现不掉到地上（站长要求）。
- 绕墙场景：目标点在墙后但可绕行时，碰撞步进在墙面处停住，不会直线穿墙
  （避免旧"无条件信任 INCOMPLETE"导致的绕墙穿模回归）。
- 全流程不依赖 flag/离地高度猜分支，仅由 PathFinder 有无路径 + 碰撞结果决定。

#### 验证
- 本地编译部署实测通过（站长确认 OK，已自行 push + 云端部署 + 重启）。
- 调试日志已全部移除（本记录对应提交为日志移除后的干净版）。

---

### [机制] 召唤物被吸附到 vmap 地板 → 全局改为"只向上兜底"（不再向下吸）— 2026-09-16 已改（本地，待推云）（2026-09-16）

- **现象（同一类问题的第 3 起）**：动态生成的单位被引擎**向下吸附**到 vmap 地面，落到可见地板之下：
  1. WMO 平台悬于露天 ADT 之上被吸到远处 ADT 层（见 `Unit.cpp` → 原 `[BOUNDED-HEIGHT]` 注释处（原 :12597，行号可能已漂移），map530 -1154,1907）；
  2. **急救任务**患者被吸进床里（床是客户端 GO，服务端 vmap 没有它）→ commit `81a1018d04`；
  3. 本次**不稳定邪能小鬼**：脚本点 z=155.07/156.60（门内可见地板），被吸到 vmap 地板 **153.9**（玩家 `.gps` 实测 GroundZ=FloorZ=153.9），于是卡在传送门里。
- **定性（上游 vs 我们）**：`CreatureCreatePos::SelectFinalPoint`（含 `else if (!staticSpawn) cr->UpdateAllowedPositionZ(...)`）与 `Creature::Create` 里的调用点**上游逐字节相同** → "生成时吸附"是 **cmangos 主分支既有设计**；`SetNextCreatureSpawnKeepZ` 才是本 fork 加的（上游无）。差别只在 `Unit::UpdateAllowedPositionZ` 实现：上游无条件吸（`if (z > maxZ) z = maxZ; else if (z < groundZ) z = groundZ;`），本 fork 已收窄（水中豁免 / `GetHeightInRange` 4 码有界 / 落差 ≤10 码护栏）。
- **修法（站长定案"方案 B"）**：`Unit::UpdateAllowedPositionZ` 里**删除向下吸附**，只保留向上兜底：
  `if (z < groundZ && groundZ - z <= 10.0f) z = groundZ;`
  - 语义：脚本/DB 给的 Z 高于地面时**信任它**；低于地面仍被提起（防掉地下/穿地照旧）；10 码护栏照旧（防 GetHeight 回退到错误层导致无限下坠抖动）。
  - 影响面：只影响**动态生成**（`staticSpawn=false`：召唤/宠物/图腾/脚本 spawn）；DB 静态刷点本来就不走吸附。风险：脚本故意生成在半空的怪不再被拉下来（会悬空）。
  - `SetNextCreatureSpawnKeepZ`（一次性钩子）保留，供急救等"必须钉死 Z"的场景使用。

---

### [机制] 不稳定邪能小鬼（22474）出生成后卡闪避：拴绳半径 30 码 < 门到炮 40~50 码 — 2026-09-16 已修（本地，待推云）（2026-09-16）

- **现象**：小鬼从传送门出来就"卡在门里、反复卡闪避"。
- **证据（本地日志）**：`[LEASH] EVADE guid=5860258…5860287` 每 3 秒整批刷（临时 guid 段即召唤出来的小鬼）。
- **根因**：`CombatManager.cpp` → 拴绳续期判定处（原 :117-118，行号可能已漂移） —— "距上次续期位置 > **LeashRadius（默认 30 码，`World.cpp` → LeashRadius 默认值处（原 :713，行号可能已漂移））** 且 15 秒（`Pursuit`）未续期" → 强制 EVADE。小鬼在门边生成（北 2188.34/5476.63、南 1981.73/5315.39），而被魅惑的火炮在 **39.7 码（北）/ 49.8 码（南）** 外 → 一出生长距离超限，EVADE 把它拉回出生点（= 传送门），再 AttackStart → 再超限 → 死循环。（打到目标会续期，但它当时动不了。）
- **修复**：`npc_warp_gate::JustSummoned` 里对 22474 加 **`GetCombatManager().SetLeashingDisable(true)`**（与同文件被魅惑火炮自己的做法一致）。
- **相关**：小鬼的出生 Z 问题见上一条（vmap 吸附 / `SetNextCreatureSpawnKeepZ`）。

---

### [机制] 标记"禁止战斗移动"的单位仍会追击：HandleMovementOnAttackStart 未查 IsCombatMovement — 2026-09-16 已改（本地，待推云）（2026-09-16）

- **触发**：玩家对被魅惑的火炮使用**宠物攻击指令**时，火炮会移动（`PetHandler.cpp` → 宠物攻击指令分支（原 :252-254，行号可能已漂移）：`AttackStop() → MotionMaster()->Clear() → AI()->AttackStart(target)`）。
- **根因**：`UnitAI::HandleMovementOnAttackStart`（`UnitAI.cpp` → 该函数（原 :345，行号可能已漂移））只挡 `UNIT_STAT_CAN_NOT_REACT` / `UNIT_STAT_PROPELLED`，**没有检查 `IsCombatMovement()`**（即 `UNIT_STAT_NO_COMBAT_MOVEMENT`），于是无条件 `MoveChase(...)`。而火炮是 `Scripted_NoMovementAI`（`sc_creature.h` → 该类定义（原 :229-237，行号可能已漂移），构造里 `SetCombatMovement(false)`），本就该站桩。
- **修法**：`if (!m_unit->hasUnitState(UNIT_STAT_CAN_NOT_REACT) && IsCombatMovement())` → 让 `SetCombatMovement(false)` 在攻击启动路径上也生效（同时覆盖 EventAI 的 `NO_COMBAT_MOVEMENT` 动作与所有 `Scripted_NoMovementAI` 脚本）。
- **确认（站长 2026-09-16）**：「宠物攻击指令会让火炮移动」**确为问题**——火炮应当站桩。同批被提到的另一条"自动还击"现象经判定为**小鬼自爆**（`SPELL_UNSTABLE_EXPLOSION` / `SPELL_UNSTABLE_FEL_IMP_TRANSFORM`），与火炮无关，**非 bug**。
- **同类路径核对**：宠物指令的**跟随/停留**分支（`PetHandler.cpp` → 跟随/停留分支（原 :176-193，行号可能已漂移））只改 `CharmInfo` 命令状态、不发移动指令；"被魅惑单位跟着玩家跑"是 `PetAI` 的行为，而火炮因 `StaticFlags2` 带 `ACTION_TRIGGERS_WHILE_CHARMED` 会保留自己的脚本 AI（`SetCharmState("")` → `nullptr`，`Unit.cpp` → 被魅惑单位不换 AI 处（原 :10080-10098，行号可能已漂移） 不换 AI），故不会跟随移动 ✅。
- **未改的同类点（留档）**：`UnitAI::DoStartMovement`（`UnitAI.cpp` → 该函数（原 :818，行号可能已漂移））同样不查 `IsCombatMovement()`，但只在"逃跑结束重新追击"等少数路径被调用，暂无实际症状，故未动。

---

### [数据] 2026-09-30 能源舰「guid 5540055 会走上天上」＝路径点 z 悬空 9.65 码（`dev/147`）（2026-09-30）

- 现象（站长）：guid **5540055**（map 554 = 能源舰 The Mechanar，`Mechanar Tinkerer` entry 19716，`MovementType=4` 路径）
  **会走上天上**。
- 数据：该怪 5 点路径 `creature_movement`，pt1/2/3/5 的 z ≈ 0~0.006，**pt4 (211.347, -101.717) 的 z = 9.806**。
- 核高度（新工具 `_agent_tmp/wp_scan.py`：读 `mmaps` 导航面逐点比对）：
  **pt4 处导航面只有 0.154 一个面**（没有 9.8 的平台）⇒ 该点悬空 **+9.65 码** ✓ 与现象吻合。
  全图扫描（554 共 71 个路径点）**只有 2 处异常**：本处，以及 5540059（Tempest-Forge Destroyer）pt2
  ——后者与上游 tbc-db 参考库路径基本一致（都是 z≈0），属导航面覆盖问题，**本次未动**。
- 归因：本行与 `tbcmangos_orig` / `wotlkmangos` **逐值一致**（上游 cmangos 数据本身就错），
  而上游 tbc-db (`tbcdb_ref`) 里这个 guid 是**另一条 10 点、z 全 ≈0** 的路径 ⇒ 上游数据错误。
- 修复（`dev/147`）：`UPDATE creature_movement SET PositionZ = 0.005 WHERE Id=5540055 AND Point=4`（带旧值守卫 + 回滚文件）。
  保留了原路线；若站长更希望直接用参考库那条 10 点路线，可另开 SQL（参考库 pt1 挂移动脚本 `1971601`，注意我们库里没有该脚本 id）。
- 状态：本地已应用 ✓（pt4 z = 0.005）；`dev/147` 与回滚已上云，`DRYRUN` 确认 **142/143/145/146/147** 会在 04:06 一并应用。
- 待游戏内验证：该怪第 4 个路径点不再爬升，整条路径贴地。

---

### [工具/数据] 2026-10-01 路径点悬空扫描的**口径大修**：上一版"3 万可疑点"里绝大多数是工具假阳性（真可疑 438 条 / 103 个生物）（2026-10-01）

#### 一、为什么要修（两个已确认的 bug + 一个更大的）
上一轮全图扫描给出"30,697 个可疑点（25.8%）"，其中 176 条被列为"疑似 XZ 错位"。复核后发现**数字基本是工具造的**：

1. **mmtile 文件名没零填充 mapId**（`dev/tools/ray_ground_probe.py` 旧版用 `"%u%02u%02u"`，服务端是
   `mmaps/%03i%02i%02i.mmtile`，见 `src/game/MotionGenerators/MoveMap.cpp` → mmtile 读取格式处（原 :48，行号可能已漂移）；生成器 `contrib/mmap/src/MapBuilder.cpp` → 文件名格式化处（原 :1225，行号可能已漂移）同样零填充）。
   后果：**mapId < 100 的 11 张图**（0/1/30/33/34/36/43/47/48/70/90）**50,492 个路径点**被判"该点无导航面"，
   其中 **50,201 条是假阳性**。本地实锤：`0003232.mmtile` 存在、`03232.mmtile` 不存在。
   （另：地图集合不同会差几百条，上一版报告里的 50,964 与本轮 50,492 差异来自此。）
2. **取层用 min/max 区间**：落在同一 XZ 的所有面合成 `[min,max]`，z 落进区间就算"贴地" ⇒
   悬在二层平台、而该 XZ 恰好还有一层高空面的点被漏掉。实测（21 图 108,465 点隔离变量）：
   **纯漏报 873 条、误报 0 条**（旧口径的可疑集合是新口径的真子集）。
   ⚠️ **更正**：上一轮把 `5540055 pt4`（能源舰悬空 9.65 码，dev/147 已修）当作"旧口径漏报的反例"是**错的** ——
   该 XZ 只有一层楼板（[0.1541, 0.1541]），旧口径同样会报可疑。

   > ⚠️ 2026-10-16 合章标注：本段"上一轮把 `5540055 pt4` 当作旧口径漏报的反例"已被本条就地更正推翻（原 :7157 附近），以本条更正后的结论为准。
3. **（本轮新发现，影响最大）`poly_height_at()` 只用前三点叉积算法线**：前三点近共线时，
   法线退化 ⇒ 高度被外推到 **±1000~4800 码**。实测某 tile 901/16140 个多边形的旧法线是坏的，
   覆盖点算出的"地面"是 **4811.72**，而该多边形自身顶点 y 范围只有 [263.61, 267.08]。
   这一条单独制造了 **21,742 条假阳性**（占旧口径可疑数的 83%）：修完前两个 bug 后可疑 30,776 → 10,392，
   而上一版里"|dz|>300 疑似 XZ 错位 176 条"中的 **110 条**、以及"5 条高置信孤立点"**全部变成贴地**。
   修法：`poly_surface_at()` 用 Newell 法线 + clamp 到顶点 y 范围 + 退化标记。

#### 二、还有两处"看数据时才会踩到"的口径问题
4. **没区分会飞/会水的生物**：`creature_template.InhabitType` 位掩码（1 陆 / 2 水 / 4 空）。
   全库 `|dz|>8` 的 4,175 条里 **3,504 条是会飞的**（例如 `530/79000 Skyguard Scout`、`23188 Dragonmaw Transporter`）。
   注意 `InhabitType=3`（陆+水）是全库 92,866 个点的默认值，**不能**据此认定是水面生物。
5. **`INNER JOIN creature_template` 静默丢点**：`creature.id = 0` 的刷点（随机 entry / 刷怪组候选）
   join 不到模板 ⇒ **596 个生物的 8,222 个路径点**直接从结果里消失（上一版 119,384 vs 111,162 的差额）。
   已改 LEFT JOIN 并标"无模板"。**这本身值得单独记一笔**：`creature.id=0`（我们库里共 1,189 个刷点）
   的巡逻路径在任何"join 模板"的体检脚本里都会隐形。

#### 三、修好之后的可信结论（本次全库重跑：56 张图 / 119,384 点）
- 贴地 108,150（90.6%）／悬空 4,106／穿地 3,996／多层 2,290 ⇒ **可疑 10,392（8.7%）**；
  `|dz|>8` 4,175；无面 842；缺 tile **0**。
- **剔除会飞与多层后，真正值得看的只有 438 条 / 103 个生物**（其中 232 条的名字本身就是飞行单位，
  如 Lesser Nether Drake 21004 / Dragonmaw Sky Stalker 23030 ⇒ 建议直接按名字排除）。
- 8 张图对比：**554 = 0 可疑**（dev/147 生效）、**552 = 0**、**555 = 0**、545 = 11、556 = 186、0 = 1,198、1 = 1,960、530 = 5,739。
  - 其中 **585 的 404 条、546 的 190 条全部是会飞的**；556 的 186 条里 183 条会飞、只 3 条纯陆
    ⇒ 上一版"这几张图整图几百个点都填错了"的判断**不成立**。
- 旧口径共清掉 **60,512 条错误判定**（假阳性），同时**补回 1,270 条漏报**。

#### 四、真可疑清单里**最值得站长实地看一眼**的 5 条（证据强度已标注）
| # | map | guid | entry | 名称 | pt | dz | 判读 |
|---|---|---|---|---|---|---|---|
| 1 | 530 | 5309112（+5309113） | 18470 | Bonelasher | 14 | **+30.46** | **中强（最像数据错）**：`InhabitType=1`（纯陆），31/31 点一致浮在单层导航面上方 +16~+30，邻域 ±8 码 0/25 列有贴近该高度的面 |
| 2 | 1 | 23440（+23436） | 19918 | Time Watcher | 29 | **−162.16** | **中强但不可定论**：34 点里 32 点在 −147~−162、位置 `(-8714,-4326)`、z≈−60~−150 更像水下生物，与 `InhabitType=1` 矛盾 ⇒ 先看它在不在水里 |
| 3 | 0 | 1559 | 815 | Bookie Herod | 1 | **−196.94** | **中强**：3 点路径 z 极差仅 0.49（−22.85~−22.37），而刷点本体 z = **31.06** ⇒ 形态像坐标问题 |
| 4 | 36 | 3600118 | 4075 | Rat（死亡矿井） | 13 | −253.09 | **中，且判读明确：不要改 z** —— 邻域 14/25 列有面落在 48.89±2（差 0.10）⇒ z 有旁证，是**该 XZ 缺了那层导航面** |
| 5 | 1 | 23074 | 5460 | Centipaar Sandreaver | 11 | −50.32 | **中（同 #4）**：邻域 7/25 列贴合 z（差 0.19）⇒ **导航面缺块** |

#### 五、本次改动与工具状态
- `dev/tools/ray_ground_probe.py`：命名零填充修复 + `faces_at()`/`classify_z()` 五档分类 + Newell 法线/clamp/退化标记
  （新增 `tile_indices()`/`tile_name()` 等；`MMTILE_NAME_FORMAT = "%03u%02u%02u"`）。
- `dev/tools/check_go_bake.py`：跟随命名与取层口径调整（12 行）。
- 回归测试 7 项全 PASS：`5540055` 全贴地且 **map 554 整图 0 可疑**；`5540059 pt2` 判贴地（与 vmap 实测楼板 z≈0.027 一致，
  不再需要"多层"中间态）；map 0/1 各抽 40 点 **40/40 找到 mmtile**；索引与暴力对拍 0 不一致。
- **剩余局限（重要）**：① 分块图（0/1/36/530/564…）上 vmap 射线旁证不可用（`spawn=0`），本清单基本只有 mmaps 一路证据；
  ② 没有可信的"真实地形"旁证（`.map` 解析已被证伪），代偿手段是 ±8 码 5×5 邻域探测；
  ③ "多层"2,290 条是**刻意弃权**，真悬在多层的错点会被吞进这一档；④ `InhabitType` 默认值 3 不可靠（最大残余不确定性）；
  ⑤ 未覆盖刷点 z / gameobject / `waypoint_scripts` / "全点同坐标的退化路径"。
- 交付物：`_agent_tmp\delegation\wp_scan_fixed\{REPORT.md, wp_suspects_fixed.tsv, wp_candidates_fixed.tsv(438), tally_fixed.tsv, delta_vs_old.tsv, probe_point.py}`；
  上一版（有 bug 的）快照在 `old_buggy/`，便于复算对比。
- **本轮结论不涉及任何数据修改**：站长尚未对 438 条做任何决定（本次只交清单与判读）。

---

### [寻路] 黑色沼泽鳄鱼"直线穿岸" = 水下追击的直线捷径把刚算好的 navmesh 走廊丢掉 —— 2026-10-13（2026-10-13）

> 🔗 **与 T05 互链（重要）**：本条的根因是水下追击分支无条件 `path.clear()`（把刚算好的 26 点 navmesh 走廊换成两点直线），与 T05《[水移动] 水中移动问题总结》里「双方都在水中且会游泳 → 直线游到目标深度」属**同一分支家族**。T05 那句"直线"**不是通用正确解法** —— 对两栖怪（`CanWalk() && CanSwim()`）会被误伤；必须两处一起读，否则后人会把"直线"当成正确解法。

- 现象（站长在**云端**抓到，用 aura 10909 标记了那只怪）：map=269 的 **`Darkwater Crocolisk (17952)`** 追击时直穿岸边/地形，不走 navmesh ✓

- 日志证据（云端 `Server.log` 2026-10-13 11:19:56；`[PFDBG]` 只对带 aura **10909** 的生物打印，见 `MotionGenerators/PfDebug.h` → 门控处（原 :18-24，行号可能已漂移））：
  - `[PFDBG] FINAL map=269 start(-1919.14880371,7103.28222656,17.97760391) end(-2016.09997559,7131.47070312,22.66418648) type=1 npts=26`
    ⇒ PathFinder **算出 26 点正常走廊**（type=1 = `PATHFIND_NORMAL`，不是没算出来）
  - `[PFDBG] SPLINE type=1 npts=2` + `pt0/pt1` = 起点/终点（与 FINAL 的 start/end **逐字相同**）⇒ 实际下发的是**两点直线** ✗
  - `MoveSplineInit water-rewrite pt(-1919.1488,7103.2822) … waterLevel=18.17689323 walkInWater=0 canSwim=1` ⇒ 它在水里（z 17.98 < 水面 18.18）、可游泳 ✓

- 根因：`MotionGenerators/TargetedMovementGenerator.cpp` → 水下追击分支（旧码，原 :734，行号可能已漂移）
  `if (ownerInWater && !walkInWater && owner.CanSwim())` **无条件** `path.clear()`，只塞回
  `getStartPosition()` 与 `(x,y,z)` ⇒ 把上面同文件 `:724` 刚算好的走廊**扔掉** ✗（行号可能已漂移）。
  判据只排除了 `WALK_IN_WATER`，**漏掉"能上岸的两栖生物"**：`17952` 的 `InhabitType = 3`（GROUND|WATER）
  ⇒ `CanWalk() && CanSwim()` 同时为真（定义见 `Entities/Creature.h` → 两个谓词定义处（原 :653-654，行号可能已漂移））✗
  该分支本意（原注释 728-733）是给**纯游泳者**（鱼）用的：水下 navmesh 是海床，走廊会让它潜到水底、
  停在目标下方、反复重寻 ⇒ 所以给直线 ✓ —— 两栖怪被误伤 ✓

- 修法（`[PATH-WATER 2026-10-13]`，只改这一支）：
  ```cpp
  bool const usableCorridor = !(getPathType() & (PATHFIND_NOPATH | PATHFIND_INCOMPLETE)) && path.size() >= 2;
  bool const keepCorridor   = owner.CanWalk() && usableCorridor && !targetInWater;
  if (!keepCorridor) { path = { start, (x,y,z) }; setPathType(PATHFIND_NORMAL); }   // ← 与旧行为逐字相同
  ```
  - **为什么 `usableCorridor` 不能省**：旧码这一支是无条件 `setPathType(PATHFIND_NORMAL)` 的，顺手把 NOPATH 抹掉了；
    若保留走廊却仍是 NOPATH，流程会走到同文件 `:805` 再寻一次、在同文件 `:817`（`if (getPathType() & PATHFIND_NOPATH) return false`）
    **直接放弃追击 ⇒ 怪脱战回家** ✗ 比"穿岸"更糟。带上它 ⇒ 走廊不可用时与旧码完全一致 ✓（行号可能已漂移）
  - `targetInWater` 是同文件 `:702` 现成变量（`i_target->IsInWater() || 泳动标志`）⇒ 无新逻辑、无接口/DB 改动 ✓（行号可能已漂移）
  - 影响面（逐个组合核对过）：陆地生物 / 纯水生（全库 50 个模板）/ `WALK_IN_WATER` / 两栖追**水里**目标 —— **全都不变** ✓；
    唯一变化 = **两栖怪在水里追岸上目标** ⇒ 改走 navmesh 走廊 ✓。非追击类移动（漫游/巡逻/回家）不受影响（这段只在 Chase 里）✓
  - 注意别拿 `InhabitType=3` 的总数当影响面：库里 16,171 个模板 / 73,643 个刷点标着 3，但上游 DB 把大量陆地怪
    （Talbuk、Dragonmaw Peon、各种 Trigger…）也标成 3 ✗；进入该分支还需 `owner.IsInWater()` 为真 ⇒ 只有真在水里的才算 ✓

- 验证方式（探针自带，无需额外工具）：给鳄鱼挂 aura 10909 后看 `[PFDBG]`
  ① 站**岸上**被追 → `SPLINE npts` 应从 2 变成 **20+**（走廊 ✓，另有一行 `ownerInWater 两栖保留走廊 npts=…` 可确认命中新分支）；
  ② 你**游在水里**被追 → 仍应是 2 点（原意图保留 ✓）；③ 纯水生（鱼）→ 仍 2 点 ✓；④ 不挂 10909 = 零日志 ✓

- 状态：本地 Release 编译 + 本地 `deploy_local_halaa.ps1` 部署 ✓（md5 `E20F5793A38AA9239C388D5E978F505A`）；
  **云端待站长发话同步**（同步后随夜间重启生效）✓

- 顺带发现（同一份日志，未改、与鳄鱼无关）：`[MOVETO-BELOWFLOOR] Entry 21114 DBGuid 74150 dest(1903.96,5551.51,258.17) floor=263.72 diff=-5.54 → z clamped to floor`
  = **Station Technician（21114, map 530）** 的刷点 `creature.guid 74150` z 比地面低 **5.54 码** ✗（我们的 clamp 只兜住移动，刷点本身是错的）
  ⇒ 建议单独一条数据修复；`[PFDBG]` 探针目前是 `ERROR:` 级 ✗（长期留痕按口径应改 `sLog.outString`），要不要顺手降级。

### 云端 GUID 5850185 巡逻停在尾点（2026-12-14）

`WaypointMovementGenerator.cpp` → `SendNextWayPointPath()` 在延长移动轨迹时，普通巡逻的尾点查找会留下 `end()` 迭代器。旧代码从 `end()` 重试，在云端 libstdc++ 的探针中取回了尾点本身，和位置包里反复发往当前点的零位移轨迹一致。现从当前有效路点重试，环形巡逻回到首点，线性巡逻沿原路折返，脚本护送在尾点结束轨迹延长并由脚本收尾。
