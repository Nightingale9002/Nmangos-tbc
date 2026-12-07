# 移动所有权重构

> 2026-12-08，审查并协调后的实施正文。替代工作区临时方案中“只改下游优先级”和“直接替换全部机制 owner”的迁移步骤。

## 目标与共同约定

站长明确：优先保证 Boss 策略，合并同类移动请求，不因小问题挡住主要改动。Boss 策略决定本帧最终移动意图，座位、分散、带位、躲锥和危险绕行向该意图提供目标及约束，复用既有公共移动执行链。

与“审查夜之魇策略及近期改动”对话完成写者和本地构建/运行交接。其夜之魇主路径已使用 `BossMechanic`，本批修改公共调用链，不能把对方旧产物的战斗当成本批实测。

## 原方案的必要修正

- `MovementOwnership.h → Allows()` 允许相同 owner 续行及替换；不同 owner 才比较优先级。`Release()` 目前只比较 owner。同名请求若仍由多个独立执行器提交，旧执行器的取消或安全持位可能停止后来请求。统一调度和完整生命周期迁移属于实现工作，不是要求站长另行审批的前置条件。
- `MotionMaster.h → MovementScope` 提供 `onlyIfNative` 继承选项；`ExecuteSeatMove()` 原来显式嵌套 Seat，且预约、停步、持位和坦克状态操作也写死 Seat。仅调整外层 scope 不足以让算法继承调用方意图。
- 仅把 `MoveToPartySlotAction::Execute()` 提到120，保留 `TickMechanic()/UpdateExplosionSlots()` 的70准入，会在未完成的120路线跨帧续行时自阻塞。应同步迁移整个调用链。
- 当前夜之魇由 `nightbane.cpp → Tick()` 调用公共移动入口，`TickMechanic()` 返回 `movementHandled=true`；不是“主 Tick 仅预约，PartySlot 实际执行”。之前低权限日志属于更早产物，不能倒推当前路径。
- `Native` 也是空闲哨兵，原生击退、恐惧和控制的保护还依赖 MotionMaster 的物理/生成器门。必须保留这些检查。
- 光环分离的安全计算位于 `HazardsValue.cpp`，实际提交位于 `DpsFsm.cpp → TickAuraSeparation()`；跟踪锥形还涉及 FSM 的提交、持位及所有权查询，不能只改 Maulgar 文件。

## 已实现的首批公共链迁移

本批属于共享机制函数和公共接口调整，不新增 Boss 目录、物理计算或移动执行器。

1. `EncounterPositioning.h → ExecuteSeatMove()` 要求调用方显式传入 owner。Scope、Reserve、Hold、StopOwned、带 Boss 和 tankcarry 的 Stop/Poll/Launch 使用同一参数。
2. `EncounterPositioning.h → MechanicMovementOwner()` 根据现有提供方选择意图。专属遭遇位置使用 BossMechanic；独立读条断视线、光环分离、跟踪锥形仍继承各自现有执行器身份，保证其清理与续行一致。
3. `TickMechanic()/UpdateExplosionSlots()` 和 `PartyPositionActions.cpp → MoveToPartySlotAction::Execute()` 使用同一选择结果。Akilzon 风暴、圣女带位、SpawnAnchor、摩摩尔音爆及公共爆炸持位的显式机制操作同步并入 BossMechanic。
4. FSM 普通座位调用显式传 Seat，公共执行器不再替调用方决定权限。普通座位仍保留被 Escape 接管的既有能力；本批没有删除 Seat/Formation 枚举。
5. 既有 `[SPREAD-MOVE]` 增加 owner 字段，便于区分算法与本次提交意图。
6. `SharedDamagePositioning.h → Maintain()` 的 Owns/Stop/Hold 同步使用 BossMechanic，覆盖共享伤害站位的续行、到达和失效清理；保留旧目标点匹配，避免清理不同目标的后来路线。该补齐发生在本轮实战之后，另有离线回归和最终构建，没有追加第二场实战。

没有改目标点、路径算法或每 tick 选怪重评分。继续使用 MotionMaster、公共危险准入、PreparedRoute/Route 和 tankcarry。

## 后续合并方向

先在现有 FSM/定位分发中选定有效意图，再把锥形、读条断视线、光环分离及普通座位对应的同类请求汇入该意图；通用危险成为 Boss 规划的约束。同一次迁移覆盖来源交接、迟到取消、安全持位、跨帧续行、Scope/Reserve/Hold/Stop/Owns、请求 owner 查询和路线状态。目标是一个有效意图协调执行，避免独立执行器仅因枚举同名而互相停步。

Seat/Formation 最终退为选点方式；普通战斗按其实际意图提交，Boss 场景服从 Boss 最终意图。现有自动/手动回位的取消隔离及原生物理门继续保留。上述后续工作已在本次授权方向内，不另设设计确认关卡；本批交付不宣称整个枚举收敛已完成。

## 验证记录

- 本批模块提交 `019d7e56`。保留其他会话未提交修改，只提交本主题涉及的代码及回归。
- WSL Ubuntu-20.04，构建树 `/root/nb-build`，两次完整 mangosd 构建均 `MAKE_RC=0/errors=0`。实测产物 full MD5 `3ddacdbc348bdd48294a272e9fae34fa`、strip `0a3021b7251ca125c4921b84ca6584bb`；补齐共享伤害生命周期后的最终产物 full `bcb12cc3de38172ab876a89b663c7dc1`、strip `2e54d84f6eba95e73d0c3146d77f0a6e`。最终产物没有替换正在运行的本地服务，不混写实测版本。
- 核心 `dev/tests/bot_movement_ownership.cpp` 通过。公共站位及共享伤害生产函数抽取回归95项、坦克交接55项通过；夜之魇实际分发路径抽取及对应负对照通过。覆盖跨帧续行、到达停步/持位、坦克继承 owner、普通座位不能取消 Escape，以及 Boss 意图压过普通反应。新增共享伤害失效清理及保留后来路线检查；还原旧共享伤害 owner 的负对照明确复现持位/取消失败。游戏对象/寻路在这些离线测试中使用替身。
- 本轮一次实际战斗：普通摩摩尔 map555/entry18708，五名固定装备公共 bot（防骑、戒律牧、战斗贼、冰法、兽王猎），清场后原生 nativepull。278个静态刷点清单包含70个 id0 刷点，涵盖 entry 和 squad 两类随机组；已有实际生成日志中的条目与候选集相符。实例16的传送前清场回执 players0/kept1/removed0/helpers0/beforeTeleport1。
- 实际战斗样本覆盖123.3秒，Boss最低3.12%，坦克、猎人、治疗三人死亡后按预设阈值正常终止，未击杀。观测到出圈/回位及27条节流的 launched 样本，同时仍有 reserve、hazard-route、planning-deferred；样本数不是完整调用次数或持续时间。部分坦克 reserve 样本伴随腾空，落地后恢复 launched，不能将这些拒绝直接归因为低级 owner 抢占。
- **实战未通过整体打法验收。** 本场没有迁移前对照，不能把伤亡归因于本批提权，也不能仅凭编译及离线结果宣称摩摩尔已修好。路线危险准入和规划暂缓留作现有证据，不在所有权补丁里绕过危险检查。
- 收尾完成：脱战后观察者到map1，五人完整 summon 两遍，每遍5条成功回执，再leave/remove并正常登出；全服 online0、本轮 group0 已回读。准备阶段的地图专属命令误用和战士 charge 等待均未实际交战，保存于 preparation1/2，并在完整清理后继续到本次实际开战。
- 完整临时证据位于工作区 `_agent_tmp/movement_ownership_20261208/`；重点为 `combat_summary.json`、`actual_random_spawns.json`、`postflight_verification.json` 和原生日志。无云端部署，无 push。
