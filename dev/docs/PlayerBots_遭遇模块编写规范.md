# PlayerBots 遭遇模块编写规范

> 2026-12-06 站长确认。适用于 `Nmangos-tbc/src/modules/PlayerBots/playerbot` 下所有副本/首领行为。
> 2027-01-02 站长更新。新增或收回到 C++ 的 Boss 专属策略按每个 Boss 一对 encounters/<boss>/<boss>.h 和 .cpp 归属。已有目录直接复用。此条替代下文“参数不写文件、只有状态机建目录”的旧条件。公共机制继续共享，通用默认无需空目录。
>
> 2027-01-02 规则合并更新。以下五表替代原独立规则表和 EncounterSpreadPolicy.h 内嵌的六组静态数组。圣女、卡加斯通过各自 Room() 引用场地参数，克里丹通过 FireNovaRules() 读取两条 25 码规则。伊奇斯沿用 ikiss.cpp → Tick() 专属躲柱。通用选点、危险判断和移动执行仍由公共模块负责。

## 世界库 Boss 规则

表名统一以 `ai_playerbot_` 开头。站位求解、寻路、施法判断和需要跨帧记忆的阶段行为继续写在 C++。

| 表 | 作用 |
|---|---|
| boss | 按 map、entry 登记。registered 控制通用策略挂载，profile_id 关联锥形参数。仅绑定参数的 19894 不自动登记。 |
| boss_rule | trigger、ability、combat、interrupt、movement_lock、block_heal、heal_aura、recovery、dispel_ignore、add_range、cooldown、threat、exempt。GM 的 dpsx 只修改 exempt。 |
| boss_hazard | aura、ground、cast 分别表示点名光环、地面危险源、读条避让。 |
| boss_position | spread、position、tactics、room、cone。共享锥形配置用 map=0、entry=profile_id。 |
| boss_point | 保留 pullhere 的实时读写点位。 |

2027-01-02 莫加尔分组更新，替代此前 boss_group 配置。encounters/maulgar/maulgar.cpp → Groups() 固定四组的集合点、击杀顺序和治疗名额（主坦 2、法师坦 2、双术士组 1、大团 2）。BuildReadyDuties() 按实际职责选择熊坦、法师坦、两名术士和误导猎人，再按实到团员记录职业构成。开怪后沿用已锁定的方案。EncounterGroupPlan.h → BuildAssigned() 继续供各遭遇共享。原按职业配额自动分组器和数据库缓存已移除，旧表只在离线归档中保留，不能通过加表启用。

三张分类表的主键均为 kind、map、entry、rule_key。enabled 控制启用，note 记录说明，params 存该类参数。全局规则可用 map=0 或 entry=0，实际作用域由消费方决定。BossRules.cpp → EncounterPolicies() 在进程首次使用时载入 ability、combat、interrupt、movement_lock、block_heal、position、room、cast，修改后随正常重启生效。其他规则继续走原有缓存周期。不得使用 .reload。

BossStrategyHook.h → Load() 按启用的 trigger 规则挂载。params 中的 name 保留 boss_common 或 boss_编号及角色后缀，idx 控制同组顺序，condition 为触发条件，actions 按顺序保存动作名 name 和数值优先级 priority。CustomStrategy.cpp → LoadActionLines() 优先读取角色自己的同名策略。原 53 条单 Boss 规则中归档 17879 与通用规则重复的一条、18473 的通用逃跑一条，其余 51 条与 3 条通用规则继续生效。原始行保存在分库前备份和 Git 历史中。

治疗和恢复采用本地设置。莱欧瑟拉斯 37641、37676 优先治疗，37641 从 1 层起允许圣盾、冰箱、保护祝福。维萨鲁斯 44335 从 3 层起允许圣盾、冰箱。云端保留维萨鲁斯 11 码分散，本地站位不变。

## 一、四级递进（按顺序升级，不跳级）

1. **通用默认（不写任何东西）**
   直接用通用走位/分散/仇恨/躲避方案。多数坦克站桩、宽松分散的 boss 属于这一档。
   默认档必须能正常打完；没有专属代码不等于“不支持”。

2. **参数表**
   boss 只需要一点参数（内圈半径、固定点、扇区、分散形状、音爆余量等）时，在对应世界库规则表配置，复用现有执行器。

3. **共享机制函数**
   多个 boss 共享同一行为（跑出光环、换位、集火分配）时，在 `EncounterPositioning.cpp → mechanics::`
   写一个可复用函数，多家引用；不按 boss 复制。

4. **专属目录**
   只有真正需要阶段/序列状态机的（Kaelthas 引力、Akilzon 鹰道+风暴、Janalai 炸弹、Nightbane 恐惧）才建目录：

   ```
   playerbot/encounters/<boss>/
     <boss>.h    ← 唯一公共接口，只放外部真正调用的声明/常量
     <boss>.cpp  ← 实现主体
   ```

   外部需要首领接口时只引用 `<boss>.h`。职业循环通过 `EncounterCombat.h` 调用遭遇决策。

升级门槛：先在实战/日志里确认通用方案确实不行，再升表；表不够再升机制函数；只有出现“阶段/序列/点名队列”才建目录。禁止“先建模块再找用途”（Vexallus 式过度实现）。

## 二、文件与头文件约定

- 一个 boss 一个目录，目录名 = boss（小写，如 `janalai/`、`maulgar/`）。
- **一个首领仅一份 .h 和一份 .cpp**（2026-12-23，替代允许按功能增加内部子头的旧约定）。专属逻辑与私有辅助函数放入同一 .cpp，可以用匿名命名空间隔离。已有额外文件随对应首领迁移时整理。
- 例外：模板/必须 inline 的热路径小函数可以留在公共头；其余全部下沉。
- 公共头只声明外部实际调用的函数；被多个 TU 调用的普通函数改为非 inline、在 cpp 定义。
- 参考 `encounters/kargath/kargath.h` 与 `kargath.cpp`。场地参数、进场、坦克拉位、剑刃之舞与目标判断归属该目录，公共站位表注册 `kargath::Formation()`。
- 0KB/空壳文件（如 `MaulgarTargetPolicy.h`）直接删除，不保留占位。

## 三、Boss/Add 查找（硬性）

- **禁止** `bot->GetMap()->GetObjectsStore()` 全图遍历按 entry 找 Boss/Add。
- 统一顺序：
  1. 队友当前目标（`Group::GetFirstMember()` → `Player::GetVictim()`，O(队伍)）；
  2. 本团附近已加载 Cell：`MaNGOS::CreatureListSearcher` + `Cell::VisitAllObjects(x, y, map, searcher, radius, true)`（`true` = 不加载新网格）；
  3. 必要时用 `partypos::ScanHostiles(bot, radius)`（内部就是有界 Cell 查询）。
- 参考实现：`JanalaiTactics.h → ArenaCreatures()`（2026-12-05 用该模式替换了 4 处全图遍历）、`EncounterGroupRuntime.cpp → EnsureCombatReady()`（已知 GUID → 队友交战对象 → 120 码有界扫描）。
- 多候选取“最低 GUID/最近者”的语义要保留，不能改成“第一个命中”。

### 职业循环与遭遇判断（2026-12-23）

已有共享机制优先复用。职业循环需要询问遭遇策略时，先看 PlayerBots 的 `EncounterCombat.h`。跨首领决策由 `EncounterCombat.cpp` 汇总，单个首领专用的接口可直接在该首领已有的 .cpp 中实现，职业代码保留选技能、施法和动作优先级。首领专属阶段状态、目标识别和计时仍归各自的实现文件。公共接口用前置声明，避免调用方为了解一个判断而引入整套首领头文件。

- `EncounterCombat.cpp → PickupFor()` 返回 Default 时继续公共仇恨判断，Wait 要求等待指定坦克，Proceed 放行本次接怪检查。放行不替代其他施法检查。
- `EncounterCombat.h → ThreatFor()` 同时返回伤害准入和是否参与仇恨控制。Default 继续公共判断，Allow 沿用免疫检查，Hold 停手。调用方只在 Applies() 成立时读取 control。副坦和误导接收者的具体计算留在 `gruul.cpp → ThreatFor()`。
- `EncounterCombat.h → PrepareHealing()` 每轮返回无需预铺、只预铺坦克或全团预铺。首领实现负责判断机制窗口。公共治疗执行器仍负责急救优先级、法术选择和蓝量限制。
- `EncounterCombat.cpp → RedirectThreat()` 区分公共处理、专属策略等待和已经施放。只有 Default 可以继续尝试公共误导。
- 第一批迁移盲眼者、馆长、邪蹄和利爪之王艾吉斯的直接调用，清除王子未使用的 include。海度丝和踏潮者的奉献条件合入同一判断。DpsFsm.cpp 仍有其他首领直接依赖。
- 第二批将海度丝、鱼斯拉和踏潮者的直接调用移到共享接口。DpsFsm.cpp 直接引用的首领头文件由 9 个减至 6 个，施法准入和站位等公共头仍有间接依赖。
- `EncounterCombat.cpp → DamageTargets()` 先问踏潮者的群攻条件，再问鱼斯拉岗位。AreaFirst 允许先尝试群攻，失败后仍打指定目标。Hold 表示当前机制禁止普通选怪，Default 表示继续普通选怪。鱼斯拉的同岛、近战、射程、视野和仇恨筛选留在 `lurker.cpp → DamageFocus()`，只有岗位生效才查询优先目标。
- `EncounterCombat.cpp → TankTargets()` 通过 ownsTargets 区分未接管和接管后暂时没有怪。鱼斯拉下潜和踏潮者接怪期间，专属列表即使为空也不会触发普通敌人扫描。仇恨、漏怪与候选顺序仍按本轮状态计算。
- 第三批将凯尔萨斯的飞行和凤凰目标准入、妖术领主的开怪准备与防御窗口、祖尔金的群驱选点和施法排序移入 EncounterCombat。DpsFsm.cpp 直接引用的首领头文件由 6 个减至 3 个，剩余莫加尔、埃基尔松和加亚莱。群驱只检查能提高覆盖人数的落点，同分保留先到的可施法点。施法排序先比较周期伤害类别，再比较单位占用时间的伤害，同分保留原顺序。
- 第四批将莫加尔的定时开怪、护盾与角色走位归入 council，埃基尔松的骑乘、集怪与减速归入 gauntlet，加亚莱的收怪波次、幼龙优先级和种子目标排序归入 waves。DpsFsm.cpp 已无直接引用的 encounters/ 首领头文件。公共头仍有间接依赖，职业循环仍负责技能执行与部分专属分支。新增判断优先合并进同一决策，避免在职业循环中拼接首领内部状态。
- 第五批将 council、gauntlet、waves 的实现分别放回 maulgar.cpp、akilzon.cpp、janalai.cpp，共享声明仍在 EncounterCombat.h。TargetCastAdmission.h 和 BossBurstControl.h 只暴露调用契约与必要的作用域状态，准入、爆发检查的实现分别放在同名 .cpp。调用方自行引入实际使用的类型，不通过这些公共头转引首领策略。以 WSL 编译器生成的 DpsFsm.cpp.o.d 统计，间接引用的首领目录由 14 个减到 12 个，去除了海度丝和莫加尔。
- 第六批将公共站位执行与机制状态移入 EncounterPositioning.cpp，EncounterPositioning.h 保留调用接口和必要类型。夜之魇的空中阶段与接怪、卡加斯的单目标和救场规则由对应首领的 .cpp 实现，职业循环通过 airphase 和 arena 调用。旧 KargathArena.h 已删除。
- 第七批将仍依赖首领实现的分坦、仇恨、逃跑和站位函数移入对应 .cpp。德莉希亚和妖术领主共用 partycontrol::ControlTask，职业循环通过 EncounterCombat 处理控制任务与能量目标，通过 EncounterTactics 获取分组输出目标。WSL 编译器生成的 DpsFsm.cpp.o.d 中已无 encounters/ 头文件。该结果只说明编译依赖已移除，职业循环仍有专属执行分支。
- 第八批（2026-12-23）将祖尔金专属战斗接口归入现有 zuljin.cpp。治疗循环用 ReservedDispelAura() 跳过已预留群驱的麻痹。PlanGroupDispel() 负责选择牧师、同波去重、检查覆盖和排序单驱目标。群驱已分配但只能瞬发或覆盖不足两人时不改为单驱。DpsFsm.cpp 负责执行、保护正在读条的治疗，并且只在群驱施放成功后更新时间。
- 第九批（2026-12-23）将加亚莱每波进入奉献范围的计数、种子宿主筛选和孵化者控制目标判断归入 janalai.cpp。计数跟随接怪坦克，换实例、换波或脱战清空。术士需 15 只，其他输出需 10 只。DpsFsm.cpp 保留职业施法和种子仇恨预算。加亚莱和踏潮共用 EncounterCombat.cpp → TryBlizzardSlow()，由遭遇选择落点、范围内待减速怪物和技能等级，统一核对天赋、未减速目标数量和公共区域施法准入。
- 第十一批（2026-12-23）更新第二批的依赖结论。DpsFsm.cpp、AttackAction.cpp、TargetCastAdmission.cpp、PullActions.cpp、PartyPositionActions.cpp 均应保持对 playerbot/encounters/ 下头文件的直接和间接依赖为零。Windows 查 Release 的 CL.read.1.tlog，Linux 查对应的 .o.d。公共遭遇实现文件可以引用具体首领头。
- 施法准入按每个实际受击目标构造一次 EncounterSpell，保留施法者、控制者、效果掩码和直接目标标记。EncounterCombat.cpp → EncounterSpell::Opening()、PriorityTarget()、ReservedTarget() 返回空值时继续后续检查，返回 false 时立即拒绝，返回 true 时立即放行。公共控制、仇恨、误伤等检查按原顺序穿插执行。
- 站位时通过 EncounterPositioning.cpp → SlotContext() 读取一次风暴与摩摩尔状态。akilzon.cpp → PlanAdvance() 负责集结路线，zuljin.cpp → CheckReturn() 复查原返程路线。Default 走原公共流程，Blocked 拒绝路线，Ready 表示可执行或可沿用。移动和打断施法由 PartyPositionActions.cpp 统一执行。
- 独立验证在 PlayerBots 根目录运行 `c++ -std=c++17 tests/EncounterCombatTest.cpp -o /tmp/encounter-test && /tmp/encounter-test`。Windows 开发者命令行可用 `cl /std:c++17 /EHsc tests\EncounterCombatTest.cpp && EncounterCombatTest.exe`。测试覆盖接怪、误导、追击范围、周期伤害预读、灵魂石候选优先级、群驱覆盖边界、施法优先级、群体救场门槛、幼龙优先级和种子目标排序。同时检查施法回调签名与默认参数。该测试不加载地图、数据库或施法引擎。

### Boss 爆发的归属（2026-12-12）

Boss 的阶段、光环、血量门槛、目标和专属爆发技能选择，放在对应 `encounters/<boss>/<boss>.cpp`。共享 `BossBurstControl` 只负责调用顺序和通用准入；`DpsFsm` 只传入既有职业动作与施法能力，不保存 Boss 身份或阶段判据。Curator、Prince、Kaelthas、Vexallus、Maulgar 已按此拆分。

过载复用 `AuraHazardRules` 的既有参数表，`AuraHazardRules.cpp → TickSeparation()` 调用公共 `EscapeFromHazards()`；删除 FSM 中 `SeparateOverload()` 的独立半径与环形搜索。六个遭遇焦点布尔合并为 `EncounterTactics.cpp → UpdateFocus()` 的决策结果；Aran 的远程恢复判据继续使用 `CombatRules()`，无需另建重复策略。

2026-12-12 验证：完整 Windows 工作区冻结后同步到 WSL `Ubuntu-20.04`，`/root/nb-build` 完成编译和链接，源码前后校验一致；full MD5 `19708c78d4a702b22f2541e507420185`，strip MD5 `1804619da7545a360cc9a7d7ed403b35`。公共危险寻路、战斗分层、移动锁、优先焦点、Boss 爆发策略、共享状态及对应仇恨/急救回归通过；不是整个历史夹具集全绿，旧文本抽取夹具仍有漂移。

同轮仅执行一次实际馆长战斗：10 人原生起手，无强制仇恨/攻击；战前复核含随机刷怪组与巡逻怪的清场，实例仅保留馆长。战斗约 190 秒，Boss 最低血量 28.49%，最终团灭；取得 24 个唤醒快照、10 次爆发成功日志，包含急速射击、狂野怒火、冲动、冰冷血脉等。脱战后观察者回副本外，两遍完整召回，再退组下线，最终自有 11 角色 `online0/group0`。这证明迁移后的爆发路径实际执行，不代表稳定击杀；既有 `SPREAD-CONFIG` 参数告警仍在。原始日志与回执保存在 `_agent_tmp/dpsfsm_migration_20261212/curator_trial_2/`、`CURATOR_ACCEPTANCE.json`。

本轮已完成 WSL 完整编译链接及公共危险寻路、爆发策略、目标选择、AOE 准入等离线回归。游戏实战尚待共享本地服测试窗口；不能把离线结果记作副本实测。

## 四、移动、危险与所有权（禁止重复造轮子）

- 走位/追击/回位/跳跃/脱困/击退/下落：复用 `BotMovement.h`、`BotMovementPrimitives.h`、`JumpAction`、`MotionMaster`。
- 位置所有权：`MovementOwner`、`spread::OwnsPosition()`、`partypos::MechanicOwnsPosition()`；别在模块里自行决定“谁该让位”。
- 危险区：走既有危险模型（`HazardModel.h`、`HazardsValue`、`SafeFromHazards`），模块只提供参数/半径。
- 多阶段固定站位可由遭遇模块通过 `EncounterTactics.h → FormationFor()` 提供预计 Boss 落点、坦克拉位点、远程射程锚点和近战路线段。`PartyPositionCoordinator.h` 的分槽和 `DpsFsm.cpp` 的远程补位共用 `FormationGeometry::AllowsRangedPosition()`，候选点须覆盖全部锚点的射程和视线，并在近战路线范围外。2026-12-20 首个接入的是海度丝，冰相和自然相共用两个固定射程锚点。
- 自动生成的职责槽位、战术分散及 `EncounterSpread` 的 `local` 分槽只为 bot 计算人数、容量与间距。馆长走 `local` 分槽，维萨鲁斯与海度丝走通用战术站位。真人带领的 bot 参与求解，真人坦克仍可作为战斗职责和治疗射程的参照。
- 馆长的远程分槽和普通战术分散共用 `SpreadGeometry.h → AssignGeneratedSlots()`。远程优先排射程上限较短的成员，同上限时优先排射程下限较高的成员，遇到视线、地形或相邻槽位约束时做有限回溯。单锚点的射程与视线经 `EncounterTactics.h → InRangeOfAnchor()` 校验，多锚点逐点使用同一判定。馆长仍由现有规则生成前排和治疗槽位。
- 海度丝的双相战术分槽保留全部通过场地、射程和固定成员校验的候选点，通过 `SpreadGeometry.h → SolveCandidateDomains()` 先求一人一槽的完整解。搜索先处理可用点最少的成员，同候选数量沿用治疗优先和远程短射程优先。完整候选分配还需验证每名 bot 的路径，失败路径在本次搜索内缓存。搜索区分无候选、无完整解、预算耗尽。
- 施法准入/治疗资格/目标分配（Vexallus 火花、Delrissa 控制、Malacrass 控制、Akilzon 起手保持）属于“分配层”，不是站位层；单独小模块，不写移动。

## 五、注册与分发

- 新 boss 不新增 `TickMechanic()` 的 switch 分支；走统一分发（现有 `mechanics::` 分发或注册表）。
- 机制函数统一返回 `ownsPosition / allowsSupport / consumesTick`（或等价 `Result`），语义与现有 `TickMechanic` 保持一致。
- 不在战斗热路径里查 DB/加载 SQL；表在启动或 5 秒级缓存里读（参考 `EncounterAddRange.h` 的缓存写法）。


2026-12-12 06:21 完整同步云端：沿用既有零真人队列，旧二进制已备份，进程/磁盘/候选 strip MD5 均为 `1804619da7545a360cc9a7d7ed403b35`；3724 与 8086 握手正常，队列清空、watchdog 恢复，新启动日志未检出崩溃或 SQL 错误。过载表行 `532/16485/29768 → 29766` 已用 `INSERT IGNORE` 补齐并验证重放幂等；原 299 条 ignore/prio 标记、配置及维护计划校验不变。工作区其余待交付战斗改动随完整源码一起编译，模块已提交 `51e71bd1`；只同步产物，不向云端复制源码或构建树，未 git push。

## 六、迁移顺序（子模块未提交改动释放后执行）

1. 先合公共查询 helper（`PartyPositionCoordinator.h`，干净文件）：有界 `FindEngagedCreature`；
2. `Janalai`：`JanalaiTactics.h` + `JanalaiSlows.h` + `JanalaiBombGrid.h` → `encounters/janalai/{janalai.h,janalai.cpp}`；
3. `Maulgar`：4 个头 → `encounters/maulgar/{maulgar.h,maulgar.cpp}`（删 0KB 文件）；
4. `Delrissa`：2 个头 → 一头一源；
5. `Vexallus` 试点：把“火花分配/施法准入”从 tactics 壳里拆出，公共头只留 `AllowsTarget/AllowsHealing/HoldFeedbackCleanse/Current` 等外部实际调用；
6. 其余单头 boss 等各自需要改动时再顺手拆。

每一步只做搬迁/合并，不改行为；每步做一次语法/编译验证并记录；行为变化必须单独一轮并附测试。

## 七、验收与禁止清单

必须：

- 通用档 boss 无需任何注册即可正常战斗（默认路径不要求 boss 专属代码）；
- 新增/修改 boss 时，先判定档位并写清理由（通用/表/机制/目录）；
- 公共头保持最小；仅改首领 .cpp 时不应触发 `DpsFsm.cpp` 重编。

禁止：

- `GetObjectsStore()` 全图遍历找 Boss/Add；
- 每 boss 强制建文件、空壳文件占位；
- 把多份内部头合并成一个大肥头（仍会被大 TU 整体 include）；
- 在模块里重复实现移动执行器/轨迹/物理；
- 先建模块再找用途；没有实战证据就升级档位。

## 八、迁移进度（2026-12-06）

已完成（纯搬迁，函数体零改动，per-TU `g++ -fsyntax-only` 验证通过）：

| Boss | 目录 | 子模块提交 |
|---|---|---|
| Kaelthas | `encounters/kaelthas/{kaelthas.h,kaelthas.cpp}` | `d457890d` |
| Janalai | `encounters/janalai/{janalai.h,janalai.cpp}`（3 头合一） | `1bf7a47d` |
| Maulgar | `encounters/maulgar/{maulgar.h,maulgar.cpp,state_store.h}`（4 头合一） | `8d6c2b75` |
| Delrissa | `encounters/delrissa/{delrissa.h,delrissa.cpp}` | `f68238ec` |
| Vexallus | `encounters/vexallus/{vexallus.h,vexallus.cpp}` | `c731bb0f` |
| Malacrass | `encounters/malacrass/{malacrass.h,malacrass.cpp}` | `4b629537` |
| Zuljin | `encounters/zuljin/{zuljin.h,zuljin.cpp}` | `f73a2026` |
| Akilzon | `encounters/akilzon/{akilzon.h,akilzon.cpp}` | `142cc260` |

- `CMakeLists.txt` 增加 `playerbot/encounters/*` 的 `GLOB_RECURSE ... CONFIGURE_DEPENDS`；新增目录需重跑一次 cmake configure。
- 其余 `Nalorakk`/`Nightbane` 已是 `*.h + *.cpp` 成对结构，已符合本规范，目录化留到各自下次改动时顺带做。
- **整服构建（2026-12-06 11:47，已通过）**：把 Windows 树 `src/modules/PlayerBots` 同步到 WSL `/root/Nmangos-tbc` 后，在 `/root/nb-build` 执行增量 `make -j8`，`BUILD_RC=0`，`mangosd` 链接成功（仅既有 `libssl.so.1.1` 与 `libssl.so.3` 冲突告警，与本迁移无关）；产物 `mangosd` md5 `d07a66f3c8aa6fafd1545df511c0719c`。构建暴露并修复了 `encounters/janalai/janalai.h` 的相对 include（`PlayerbotAI.h` 等改为 `playerbot/` 前缀，commit `3129fdfe`）——这说明 `-fsyntax-only` 不能替代真实构建。
- 注意：以上只证明“编译 + 链接通过”，**不代表游戏内行为实测通过**；云端部署仍需按发布队列单独授权。

## 六、反例：改写通用决策数据来表达单个 boss 的意图（2026-12-11 事故）

**禁止**在 `DpsFsm.cpp` 这类通用决策流里，用下面两种手段表达“某个 boss 该怎样”：

1. 改写 `Snapshot` 的通用计数（`pack10/pack30/engaged10/engaged30/aoe10/aoe30`）——它们由 `BuildSnapshot()` 按真实半径每 tick 重算，是全职业共用的输入；一旦伪造，日志里看不出来，症状是“某个职业整体不放 AoE”。
2. 加 `s.singleTargetOnly` 这类**全局**开关——它在 `TryRotationAoe()`/`TryAreaRotation()` 首行就 `return false`，等于对该路径所有专精关掉 AoE。

事故经过（均无口径注释、无出处、无测试）：

| 提交 | 日期 | 行为 |
|---|---|---|
| `6443872f` | 2026-11-22 | 目标为 15688（邪蹄）/17248（恶魔之链）时把四个 pack 计数压成 1 |
| `4a70b616` | 2026-11-28 | 无条件 `s.singleTargetOnly = true;`（mode=5 全体专精） |
| 2026-12-11 修复 | — | 两处连同馆长燃烧期的 pack 压制全部删除；馆长燃烧期由 `ai::bossburst::CuratorBurnPhase()` 自身判据（打得着的星火为 0）保证，无需伪造计数 |

**正确做法**：需要“只打单体/只打小怪/不许 AoE”时，写进 boss 策略数据（参数表/`EncounterSpreadPolicy`）或在 `encounters/<boss>/` 里给出有名字的机制函数，并按 §五 的目录化方式落地。

## 十、历史待整合台账（2026-12-11 清点）

2026-12-12 替代说明：以下是迁移前清点，不能再作为当前文件分布。Curator/Prince 爆发、既有目录中的 Kaelthas/Vexallus/Maulgar 爆发、共享焦点/过载、邪蹄命名判据与 `singleTargetOnly` 清理已实施，现行归属见上文。Aran 继续复用参数表与通用机制，没有另建重复目录。其余未涉及的旧机制仍按档位逐项处理，不宣称整个 FSM 已无任何遭遇代码。

`DpsFsm.cpp` 现存 13 个 boss/add entry / 32 行，另有 25 个 boss 前缀 `Tick*/Try*` 函数。同一 boss 散在 ≥3 文件的：邪蹄 15688、馆长 15691、圣女 16457、埃兰 16524、王子 15690、格鲁尔/议会（18831~18836/19044）、夜之魇 17225/17261、凯尔萨斯 24664/24674、阿基尔宗 24858。

迁移顺序（每步先跑对应回归）：① 纯数据落 SQL/规则表（`EncounterMovementLockTest`/`ThreatWaitMovementTest`/`RaidCursePolicyTest`）；② 王子/埃兰/圣女改查表；③ `encounters/illhoof/`；④ `encounters/curator/`；⑤ maulgar/gruul 收进现有目录；⑥ nightbane/akilzon 收尾；⑦ 删死字段 `singleTargetOnly`（`DpsFsm.h:127` + 7 个读点）。

风险：测试按函数签名做**文本抽取**（`TryEncounterAddAoe(` 19 refs、`TryDamageLayers(` 26、`CuratorBurnPhase` 4 等），改名/搬家会直接解析失败；用有界查询替换 `GetObjectsStore()` 时必须保留“最低 GUID/最近者”语义（§三）。

### 走位与读条验收（2026-12-30）

- 跟随移动目标的预警区要区分起步线与撤离终点。静止时进入内圈才触发，启动后沿安全路线走到外圈。不能缩小实际伤害判定。萨拉德见 `the_eye_kaelthas.cpp → early::Evade()`，被凝视者另走固定路线。
- 安全时先读完本条，再重新判断走位。紧急机制立即避让。寻路未获准时保留当前读条，确认移动已启动后才能中断。公共避险在等待规划和执行期间通过 `CombatMovementState.h → EscapePending()` 拦截新的站桩法术，保留瞬发。静止占位和路线拒绝本身不能让全团停手。
- 每次实战按阶段逐人核对起手、同技能成功、伤害、失败码与无伤害时段。退出后查看 `runtime.py → finish_logs()` 生成的 `server_log_receipt.json` 和 `cast_stalls.json`，先查连续失败的角色与法术，再按本次二进制和进程加载地址解析调用栈。区分避险、被控、治疗取消和主动换法术。告警经限频，条数不能当中断次数。缺失或不可读须明确标记，不能按零异常验收。
