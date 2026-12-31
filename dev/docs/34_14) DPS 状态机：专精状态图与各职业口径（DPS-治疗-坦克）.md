# 14) DPS 状态机：专精状态图与各职业口径（DPS/治疗/坦克）— 2026-10-31 ~ 2026-11-02

> 合并自 dev/DESIGN_dps_fsm_graphs.md（2026-11-02 并入；按"同一主题只保留一章"的纪律，原文件已删除）。

## 2026-12-28 公共省蓝循环与副本爆发

本节替代旧文中仅按当前蓝量切换输出、只按首领外观或编组身份允许开爆发的口径。保留后文的目标时间轴和各职业深度回蓝分支。首批阈值用于离线验证，尚未根据新版本的实战调优。

### 选择循环

`CombatResourcePolicy.h → Budget::Observe()` 使用每个 Bot 独立的战斗记录。先扣除遭遇预留法力，以剩余可用蓝量占最大蓝量的比例选择循环。每秒最多采样一次，用最近 10～15 秒的净耗蓝估计续航。单次净回蓝达到最大蓝量 10% 时更新余额，该笔回蓝不用于降低耗蓝速度。换目标保留历史，观察到脱战、容量改变或采样中断超过 15 秒时清空。

`DpsFsm.cpp → ManaLimits() / ObserveMana() / SelectManaMode()` 在可用蓝量低于进入值或估计续航不足 45 秒时切省蓝。蓝量达到退出值且无短续航预警才回普通循环。以下为起始参数。

| 专精 | 进入 | 退出 |
|---|---:|---:|
| 奥法 | 45% | 75% |
| 猎人 | 35% | 65% |
| 冰法、火法、惩戒、神圣、戒律、恢复 | 30% | 55% |
| 术士、增强 | 25% | 50% |
| 其他用蓝专精 | 35% | 60% |

2026-12-28 追加职责筛选，替代同日早期仅按阶段与目标强制省蓝的做法。`DpsFsm.cpp → SelectManaMode()` 传递当前专精，`EncounterCombat.cpp → ManaWindow()` 将职责、职业、专精交给遭遇策略。未命中强制规则时返回 `Ordinary`，仍按个人续航自动切换。

- 瓦斯琪 P1 对攻击本体的输出职责强制省蓝。P2 只有在岗且能出手的守区猎人或法师对 27 码外普通水省蓝。临时补位、上台水、毒水与巡逻者使用 `Urgent`。
- 馆长非爆发阶段只对打本体的输出职责强制省蓝。唤醒和清完小球后的奥术灌注窗口依 `curator.cpp → BurnPhase()` 进入 `Burn`。
- `Urgent` 和 `Burn` 暂停省蓝，不清空耗蓝历史，也不授予爆发许可。原有治疗、仇恨、控制、免疫和实际法力检查仍有效。

`CombatResourcePolicy.h → Actor::Matches()` 支持只选职责、再选职业、再选一组专精。`Role::Any` 匹配所有职责。专精与职业一起指定，避免牧师和圣骑士的神圣专精混淆。具体分工由遭遇已有指派决定。以下示例只让某阶段已指派守区的火法和冰法省蓝，实际瓦斯琪规则还包括奥法与猎人。

```cpp
if (phase == 2 && assignedGuard
    && actor.Matches(resources::Role::Damage, CLASS_MAGE,
                     {dpsfsm::Spec::Fire, dpsfsm::Spec::Frost}))
    return resources::Window::Conserve;
```

### 职业执行

- 猎人保留自动射击和宠物，稳固留 50 毫秒余量，多重优先多目标，移动保留奥射。低于 35% 或省蓝且低于 50% 时使用蝰蛇，达到 65% 后恢复，团队自然抗性守护优先。
- 奥法用冰箭等奥冲层数消退，火法低蓝增加灼烧、移动尝试冰枪，冰法保留寒冰箭，缺蓝时可尝试魔杖。术士在省蓝时减少额外多目标铺设和提前分流，分流还须至少 75% 血并满足既有血线限制。暗牧保留吸血鬼之触，优先鞭笞并预留补触费用。
- 元素萨单体以闪电箭为主，增强减少图腾舞。平衡德减少提前补 DoT，猫德暂停耗蓝换形。惩戒减少双圣印与额外填充。
- `DpsFsm.cpp → PalConsecrate()` 按接怪名单检查 `TankSplit.h → SecuredByParty()`，包括还在圈外的接怪候选。全部稳定后只尝试一级，单只也允许。省蓝期间须留足下一次满级奉献的法力。新怪、漏怪和机制要求的提前铺圈沿用接怪逻辑，保留施法安全检查。
- 治疗在普通团补、血量至少 75%、小缺口且无坦克或救急任务时，比较可负担且能补足缺口的技能，保留圣光之优雅刷新。恢复德减少健康非重点坦的额外 HoT 维护。

### 爆发与验收

`CombatCooldowns.cpp → BurstEnemy() / BurstTarget() / AllowCast()` 区分个人、团队和防御用途。副本普通怪及带有 `ignore burst` 标记的目标不自动消耗进攻爆发。个人自施法不能借用队友正在打的首领。已授权的特殊目标只对其自身放行。保留手动命令、回蓝、保命和防御重置。首领级助手可以单独配置 `.bot ignore burst`，标记含义见机器人与副本 AI 总账。

开启现有施法准入跟踪时，可用 `[MANA-MODE]` 对照蓝量、目标和切换原因。复盘同时按阶段记录有效 DPS、自动射击、法力耗尽时长、治疗缺口、爆发使用目标和关键转火结果。旧记录回放只能说明触发时机，不能替代新循环实战。

## 2026-12-12：爆发与消仇恨共用目标时间轴

本节替代本文旧有的“仇恨暂时稳定且 CD 好就开”“固定 120 秒轮转”“术士固定等 20 秒、预留 3000 仇恨”的大技能判断。原生职业循环、保命优先级、机制禁用和非团本长冷却限制仍生效。

实现入口：`CombatCooldownPolicy.h → Predict()/BurstAllowed()/ReliefDue()` 负责纯计算；`CombatCooldowns.cpp → Inspect()/PlanRelief()/AllowCast()` 提供目标独立的实测输入与原生技能状态；`BossBurstControl.h → AllowCast()` 同时约束 FSM、普通引擎和物品施法，避免引擎在 FSM 停手时绕开计划。`DpsFsm.cpp → TickPlannedBurst()` 在普通 DPS 循环前发出获准的爆发，救急与坦克/治疗职责先执行。

每个目标分别保存 HP、自身有效伤害/持续伤害、自身仇恨与同一停手门使用的坦克仇恨，每至少 2 秒更新一次速率。目标 HP 下降得到团队 DPS，自己的真实伤害得到自身 DPS，仇恨差分得到双方 TPS。坦克归属/排名沿用现有 `ThreatValue::GetTankThreat()`；不把任意另一个坦克的高仇恨借来用。HP 回升、仇恨降低时重设采样基线，渐隐生效/失效也重设，避免把恢复的旧仇恨计成新 TPS。停手或冰箱中保留最近正常输出速率；持续伤害继续计入暂停段，不假定停手后伤害、仇恨立刻归零。

令剩余 HP 为 H、团队 DPS 为 D、自身 DPS 为 d、自身/坦克仇恨为 B/V、TPS 为 Q/P、停手比例为 h：

```text
预计剩余时间 τ = H / D
预计自己还打的伤害 = d × τ
当前仇恨余量 M = hV − B
结束时仇恨缺口 = max(0, (Q − hP) × τ − M)
预计到线时间 = M / (Q − hP)    （增长率为正时；已越线取 0）
```

大减仇恨在接近预计到线时比较“普通停手等待”和“暂停施法/消退后减仇恨”两种完成时间。只有确实减少预计损失，且目标不会在动作完成前死亡，才使用。实际追打且低血的保命判断可提前使用。每手动作前重新计算，冷却与消耗只认原生施法成功回执。

爆发的安全判断覆盖**整个实际生效窗口**（通常 15–20 秒，读取原生持续时间；按攻击次数消耗的技能另按其攻击窗口估计）。先加入候选爆发增幅，再检查全段输出的仇恨轨迹；不能因为第一发打得出，就允许开启一个中途必然普通停手的爆发。已就绪的大减仇恨可以作为同一窗口内的一个衔接事件，但要扣除它占用的输出时间，并检查衔接前、衔接后两段均可持续输出。未来消仇恨不能替代起手安全余量。下一发常用法术的伤害/暴击仇恨复用 `AttackAction::AreaDamageThreat()` 的核心预估，读条时间也计入，而非仅预留一个 GCD。

安全通过后，要求至少兑现半个完整技能窗口的预计额外伤害，避免一只快死的小怪消耗整套大冷却。目标提前死亡会截断实际输出时间，计算没有把全部 HP 分配给每一个 bot。普通等待、隐身和冰箱期间扣除本人的主动输出、保留其他成员和残余 DoT，重新计算该方案的结束时间。团队嗜血/英勇按团队收益估计，同时检查施放者自己的仇恨安全。

| 类别 | 技能与预算 | 处理 |
|---|---|---|
| 小消仇恨 | 假死、渐隐 | 保留简单的实际仇恨/危险触发，不走大技能整场预算；渐隐不是永久清零 |
| 大消仇恨 | 灵魂碎裂、隐形术、消失 | 统一计算收益与动作代价；碎裂从原生触发法术读取百分比，本场成功后不再使用 |
| 临时免疫 | 寒冰屏障 | 不清原仇恨；主动追打时可接管安全过渡，已有仇恨足够支持下一段才提前取消 |
| 共享重置 | 急速冷却、准备就绪、伺机待发 | 与核心实际家族/冰系/技能掩码一致；同一次原生重置同时影响进攻和防御技能，不虚构独立次数 |
| 大爆发 | 职业爆发、进攻饰品、种族爆发 | 全窗口安全与实际收益共同准入 |
| 资源/保命 | 唤醒、激活、暗影恶魔、萨满之怒、心灵专注、自然迅捷、盾墙等 | 交原有资源/保命逻辑决定，不因目标快死或爆发余量不足而一并封禁 |

法师可用机会由第一冰箱、一次原生急冷带来的第二冰箱、隐身组成。2026-12-31 替代原“仅仇恨冰箱可提前取消”规则，通用保命冰箱也按下述条件主动解除。急冷同时恢复冰脉等符合条件的冰系冷却，已有水元素存活时不为重复召唤浪费急冷；低温等原生限制不会被重置清除。冰箱秒退不会被当作仇恨清零，第二次冰箱必须实际经过急冷或自然 CD 恢复。

**2026-12-31 通用保命判断**（魔导师平台 585/2，5 次冰箱中 4 次紧跟 46028，另一次紧跟 46042。日志只能确认先后，无法还原每次决策时的血量或被免疫的伤害。）

- DpsFsm.cpp → TryMeleeRescue() 对非坦通用保护祝福、痛苦压制沿用近战失控判断，再由 NeedsRescueCooldown() 检查受救者低血线、近期受击及治疗。保护祝福只计物理攻击和未标记无视免疫的物理伤害技能。未达到条件仍可嘲讽或击晕。RecoverProtection() 仅提前取消登记过的机器人通用救援保护，核对施法者和光环施加时间，战斗中须回到低血线以上、无物理锁定和近期物理伤害，全队脱战也解除。真人、专用机制、解控保护不登记。
- 2026-12-31 后续修订，替代仅看主手计时的判断。DpsFsm.cpp → ChargingAt()、ObserveSwings() 只在怪物当前目标与冲锋朝向一致时预估落地后攻击，按冲锋剩余时间、读条和主副手计时中较晚者起算。每次重新检查目标，已扣血的冲锋不重复计入。EmergencyFsmPolicy.h → Pressure::AddSwings() 按实际攻速和核心双持错峰规则累加未来 1200 ms 内的普攻，与其他敌人、定向读条基础伤害及下一跳持续伤害合计。普攻取普通命中上限，计入伤害修正和物理护甲，不预测暴击、闪避、弹道、未知瞬发技及未来转火。
- Pressure::NeedsImmunity() 在估算致死或已危急且有近期威胁时立即尝试救援。仅有普攻时，低血还须预计掉到危急线才交大技能。有伤害读条或持续伤害时保留原低血判断。非危急且预计不致死时，治疗比首次伤害早超过 150 ms 可等待。
- CombatCooldowns.cpp → TrackBlock()、Recover() 只登记通用施放成功的本人光环并核对施加时间。战斗中回到低血线以上、无敌人锁定且无近期危险时解除，仇恨冰箱还需原有仇恨余量检查。全队脱战解除登记的冰箱。专属机制与解控施放不登记，维持各自规则。
- DpsFsm.cpp → TickSurvivalInstants() 保留坦克承伤预测和指定机制，非坦通用减伤增加近期危险判断。牧师绝望祷言、盗贼保命消失及 PartySupply.h → SelectEmergencyConsumable() 的常规消耗品会为确定在前的治疗让路，危急血线与专用提前吃石头分支除外。仇恨调度、职业控制和副本专属免疫仍独立判断。

覆盖九职业全部专精：法师三系、猎人三系、战士三系、盗贼三系、圣骑三系、萨满三系、德鲁伊三系（猫/熊职责分开）、牧师三系和术士三系。按实际学会的技能筛选，不假定某个天赋必然存在；坦克不套用 DPS 停手预算，治疗先执行治疗职责，其资源与保命技能照常判断。没有独立输出大招的专精仍由公共入口规划进攻饰品和可用种族技能。自动爆发饰品仅选择进攻 on-use，不顺手消耗防御或回蓝饰品。

观测使用 GUID、地图和实例隔离，单 bot 最多保留 24 个近期目标；复用有界敌人列表和队伍成员，不新增全地图遍历。诊断 `[COOLDOWN-PLAN]` 记录成功大技能的目标预测值和主动退箱事件。

模型边界：这是固定速率的滚动预测，按每次真实观测重算，不预知随机机制和未来团队行为。伤害/急速百分比、持续时间、冷却和重置范围使用原生数据；暴击、能量、召唤等非线性收益及部分饰品收益采用显式估计，不代表逐个装备的精确伤害模拟。离线验证执行纯策略、完整运行适配器及实际 FSM 爆发函数，世界/DBC 由明确夹具提供，不能冒充游戏实战数据。

本轮验证：WSL Ubuntu-20.04 `/root/nb-build` 的 `mangosd` 完整目标及最后增量构建通过。ASan/UBSan 纯规划 2242 项、运行适配器/全专精爆发执行 376 项通过；救急策略、实际救急执行、FSM 派发、停手阈值、剩余血量仇恨和公共物品施法入口回归通过。扩大运行的 IgnoreUtilityMask、ManualOpeningAdmission、OffensiveDispelAdmission 三份夹具因缺失其他当前接口无法编译，未计作通过；源头对照未完成有效编译验证。站长反馈卡顿后停止继续扩大跑测，与另一会话协调串行低负载运行。未进行游戏实战，未安装二进制、推送或部署云端。

# DPS 每专精状态图（2026-10-31）

> ⚠️ **2026-11-02 复核**：首段「17 张显式状态图」是 10-31 的口径；本文后面已扩到
> §10（剩余专精）/ §11（治疗）/ §12（本服核心行为）/ §13（萨满）/ §14（坦克）⇒ **以文内章节为准**。
> 落地与实测见 `KNOWN_ISSUES.md` → `[PlayerBots]` 章 **阶段 G / H**。

> 配套 `dev/DESIGN_dps_fsm.md`（分层 / 参数 schema / Optuna）。本文只干一件事：
> **把 9 个手写处理器里的 if 链，画成 17 张显式状态图**，好让 S2/S3 照着实现、让 Optuna 只调阈值。
> 素材来源：`DpsFsm.cpp` 的 `TickMage/TickWarrior/TickRogue/TickHunter/TickWarlock/TickShaman/TickDruid/TickPaladin/TickPriest`
> 逐块抽取（2026-10-31 只读核查），不是凭印象写的循环。

---

### 0. 统一骨架：7 个状态 + 固定转移优先级

现有 9 个处理器的转移链顺序高度一致（资源 → 群 → 斩杀/爆发 → 距离 → 常规），
差别只在**谁先判**和**动作表内容**。所以先定一张骨架图，专精只填三样东西：
**① 哪些状态存在 ② 转移阈值 ③ 每个状态的动作表**。

| # | 状态 | 含义 | 进入（按优先级从上到下，命中即停） |
|---|---|---|---|
| 1 | `Off` | 本专精不接管，整 tick 交回经典引擎 | 专精 ∈ {防护战, 神圣骑, 戒律/神圣牧, 恢复德} |
| 2 | `Idle` | 无目标 | `target == null` |
| 3 | `Prep` | **开怪前准备**（原 3/4/5 合并）：补团队 buff、个人 buff、护甲、形态/姿态、宝石/召唤物，把资源养满 | 脱战 且 任一准备项未满足 |
| 4 | `Flee` | **逃跑/风筝**：血太低或扛不住，后撤拉开距离 | `selfHp < flee_hp` 或 `包夹数 > flee_max && 距离 < flee_range` |
| 5 | `Recover` | 恢复：回蓝/回血（唤醒、分流、绷带、喝水） | `power < recover_enter` 或 `selfHp < recover_hp`（滞回：`> *_exit` 才回） |
| 6 | `Aoe` | 多目标 | `pack(aoe_span) >= aoe_pack` |
| 7 | `Burst` | **爆发**：仇恨稳定后立刻开，早用早 CD（**不再看目标血量**） | `仇恨稳定 && 主要 CD 可用` |
| 8 | `Execute` | 斩杀窗口（可选，多数职业作为 `Maintain` 内的技能替换即可） | `targetHp <= execute_hp` |
| 9 | `Approach` | 够不到 | `dist > range`（近战 6.5 / 远程 30~35） |
| 10 | `Weave` | 猎人专用：等自动射击窗口 | `!canSteady && autoRemain > 0`（见 §3.1） |
| 11 | `Maintain` | 平稳输出期 | 兜底 |

> **2026-10-31 站长口径修订**：原来的 `Form` 与 `Buff` 并进 `Prep`（"补齐 buff 和资源、切好预备的姿态，
> 都是开怪前要做的事，可以放到一起"）；新增 `Flee`（逃跑/风筝）；
> **`Burst` 的进入条件改成"仇恨稳定 + CD 好"，不看目标血量**——理由是"早用早 CD，爆发当资源而不是当斩杀"；
> 血量窗口另立 `Execute`（也可只在 `Maintain` 动作表里换技能，不占状态）。

**固定连招 = 独立的有向图循环（Plan）**：像奥法 3+3（奥冲×3 → 寒冰箭×3 → 卡 0.5 秒读下一发奥冲）这种
"一串有先后、有计数的动作"，不进状态图，而是状态内的一个**子循环**（`planId + planStep`），
本身是一张独立的小有向图。状态负责"走哪条路"，Plan 负责"这条路走到第几步"。

**硬规矩**（从现有代码提炼，必须保留，否则调参没有意义）：

1. **滞回**：`Recover`/`Burst` 进和出用**两个参数**（`recover_enter` / `recover_exit`、`burst_hp` / `burst_exit`），
   单阈值会让状态每 tick 抖动。现在代码里 `lowMana` → `lowMana+20` 就是这个，只是硬编码。
2. **状态只决定"用哪张动作表"，不决定"这一手放哪个技能"**：技能选择留在动作表里按顺序/打分，
   这样 Optuna 调权重时不会牵动状态图。
3. **转移条件只能引用快照字段 + 参数**，不许调用施法、不许查 CD 之外的副作用。
4. **优先级固定为 `Off → Idle → Prep → Flee → Recover → Aoe → Burst → Execute → Approach → Weave → Maintain`**。
5. **"等待"必须是一等公民（2026-10-31 猎人模型逼出来的）**：最优解常常是"这一手什么都不放"。
   但现在的接口是 `Tick*()` 返回 `bool`：`true`=我出手了、`false`=交回引擎——而"交回引擎"会让引擎**立刻放它自己的技能**，
   恰好破坏刚算好的窗口（例如平射锁定期间被塞一发稳固）。
   ⇒ 接口要改成三态：**`Acted`（我放了技能）/ `Hold`（这一 tick 有意空着，引擎也不许动）/ `Decline`（我不处理，交回引擎）**。
   `Hold` 在 sim 里等价于"本 tick 让位"，在线上等价于"抢到这一 GCD 但什么都不做"（依赖 `Ownership` 令牌）。

   现有代码里所有"顺序不一致"都是历史遗留（例如猎人把 `Recover` 放在 `Aoe` 之后），
   统一到这条链，行为差异用阈值表达（`aoe_pack` 调大就等价于"先打单体"）。

---

### 1. 快照字段（现有 `BuildSnapshot` + 需补的 4 个）

已有的：`selfHp` `power` `rage` `energy` `combo` `targetHp` `dist` `moving` `casting` `silenced` `pack10` `pack30`。

需要补（都是现有硬编码逻辑需要、但没进快照的）：

| 字段 | 用途 | 现状 |
|---|---|---|
| `autoRemainMs` | 猎人自动射击剩余时间 | 代码里 `GetAttackTimer(RANGED_ATTACK)` 现算 |
| `formId` | 德/牧形态（猫、熊、旅行、暗影…） | 各处理器各自 `GetShapeshiftForm()` |
| `sealAuraRemain` | 骑：圣印剩余 | 圣印块里 `AuraRemain(<2s)` 现算 |
| `totemSlotEmpty[4]` | 萨：四槽图腾 | `TickShaman` 里 `GetTotemGuid` 现算 |

---

### 2. 17 张状态图

记号：`S={...}` 状态集；转移只写**非默认**边（默认边 = 上一条都不命中时去 `Maintain`）；
参数名列在 §4。**同一行的专精共用一张图，动作表按技能可得性分叉**。

### 2.1 法师（Fire / Frost / Arcane）— 同一张图

```
S = {Idle, Recover, Aoe, Burst, Approach, Maintain}
转移: Idle: 无目标
      Recover: power < recover_enter        (exit: power > recover_exit)
      Aoe:     pack30 >= aoe_pack
      Burst:   targetHp <= burst_hp
      Approach: dist > 30
      Maintain: 兜底
```
| 状态 | 动作表（顺序，截断即停） |
|---|---|
| Recover | 唤醒 → 法力药水(power≤`potion_mana`) → 魔杖/普通攻击 |
| Aoe | 烈焰风暴/暴风雪(地面) → 奥爆/近身 ≤10 |
| Burst | 饰品 → 燃烧/冰冷血脉/奥术强化 → 气定神闲 → 炎爆 → 火冲；寒冰箭/奥冲填充 |
| Maintain | 饰品 → 循环技能（火球/寒冰箭/奥冲）；`clearcasting` 触发时插一发（**不是状态**，是 Maintain 内的最高优先动作） |

> 注意：代码里 `clearcasting` 是**每条转移之前**的前置判断，画图后它就是 Maintain（及各状态）
> 动作表的第一行，不再单独占一个状态。

### 2.2 战士（Arms / Fury）— 同一张图（Protection 是 `Off`）

```
S = {Off, Idle, Recover, Aoe, Burst, Approach, Maintain}
Off: spec == Protection
Recover: rage < core_cost（这是推测项，见 §5 待确认）
Aoe: pack10 >= aoe_pack && dist <= 6.5
Burst: targetHp <= burst_hp
Approach: dist > 6.5
```
| 状态 | 动作表 |
|---|---|
| Aoe | 横扫 → 旋风斩 → 顺劈(怒气≥`cleave_rage`) |
| Burst | 饰品 → 鲁莽/死亡之愿(fury) → 处决(execute 窗口) → 血怒/致死 |
| Maintain | 饰品 → 处决窗口→处决 → 死亡之愿 → 战斗姿态 → 核心技 → 旋风 → 压制 → 猛击 → 英勇打击(`rage_reserve`) |

### 2.3 盗贼（Assassination / Combat / Subtlety）— 一张图（后两者完全等价）

```
S = {Idle, Aoe, Burst, Approach, Maintain}
Aoe: pack10 >= aoe_pack && dist<=6.5
Burst: targetHp <= burst_hp
Approach: dist > 6.5
```
| 状态 | 动作表 |
|---|---|
| Aoe | 饰品 → 冲动/剑刃乱舞 → 落回 Maintain 表 |
| Burst | 饰品 → 冷血(mutilate)/冲动 → 剑刃乱舞 |
| Maintain | 饰品 → 冲动/剑刃乱舞/冷血 → 切割(剩余<`snd_refresh`) → 满星(`fin_cp`)+能量(`fin_energy`)→毒伤/剔骨 → 毁伤/邪恶攻击 |

> 有一条**硬性"停手"边**：`combo >= fin_cp` 且能量不足以放终结技时，代码直接 `break`（等能量，不攒星）。
> 画图后它是 Maintain 内的一个**守卫**（`if combo>=fin_cp && energy<fin_energy: return`），不是状态。

### 2.4 猎人（BM / Survival 等价，MM 多一个瞄准）— 唯一需要 `Weave` 状态

```
S = {Idle, Recover, Aoe, Burst, Approach, Weave, Maintain}
Recover: power < 10 (exit > 30)
Aoe: pack30 >= aoe_pack
Burst: targetHp <= burst_hp
Approach: dist > 35
Weave: autoRemainMs > 0 && !canSteady
```
| 状态 | 动作表 |
|---|---|
| Recover | 蝰蛇守护(self) → 普通射击 |
| Aoe | 乱射(地面) → 多重 → 稳固 |
| Burst | 饰品 → 狂野怒火 → 杀戮命令 → [MM]瞄准 → 稳固 |
| Maintain | 饰品 → 狂野怒火 → 杀戮命令 → 印记 → 毒蛇钉刺 → [MM]瞄准 → 多重 → 稳固 → 奥射（**2026-12-05**：多重提到稳固之前、按 10 秒 CD 在安全区也要放，旧表单体战多重 0~1 发） |
| Weave | 奥射 → 多重（等自动射击窗口） |

**2026-12-05 单一目标循环补上多重（站长口径）**：`DpsFsm.cpp → TickHunterMaintain()` 里**第 2/3/4 档都先试 `multi-shot`**（第 2 档 = 平射 ≤ `autoshot_land` 的瞬发窗口，第 3 档 = 瞬发黄金窗口，第 4 档 = 稳固安全区），之后才是 `arcane shot` / `steady shot`。站长口径：多重的 DPS 高于稳固与奥射，即使 1:1 循环也照样打多重，所以不把它压到"低收益空档"才放。瞬发施法不挂起平射：`Unit::_UpdateSpells()` 先调 `Unit::_UpdateAutoRepeatSpell()`，此时瞬发法术已是 `SPELL_STATE_FINISHED`，`IsNonMeleeSpellCasted()` 为假 ⇒ 不会置 `m_AutoRepeatFirstCast`、不产生 500ms 装填。相关核心机制（上一版此处写成“平射剩余被钳到 500ms 并重置回整段武器速度”，2026-12-05 复核后更正）：`_UpdateAutoRepeatSpell()` 在**施法/移动期间**不发射平射并置 `m_AutoRepeatFirstCast`；这段时间 `Unit::GetAutoRepeatRemainingMs()` **直接返回 500**（不是真实剩余），施法结束后只保证“装填 ≥500ms”，平射冷却本身在施法期间照常走。云端 2026-12-05 23:00–23:10 的 `[DPSFSM-DMG]`：同为兽王的 Gwahwyzyn 多重 0 发、Thornogdes 1 发，而 Aalsia/Boacuh 的二十多发多数来自群架层（`TryRotationAoe` 的 `volley → multi-shot`）——Aalsia 同期也有零星单体多重，说明第 3 档不是完全不可达，只是频率远低于 10 秒 CD。本轮只做了编译验证，还没有单体战实测。

**2026-12-05 链式伤害的控场保护改按“会不会破控”（站长口径）**：`ChainCrowdControl.h → Controlled()` 原来用 `IsCrowdControlled()`（含 `UNIT_FLAG_STUNNED`）+ partycontrol 长控记账 + 定身 aura，把这些都当成“要保护、打了会破”的控场。站长口径：**被控目标只有当打到会破控时才禁止，昏迷不算**。现在改成复用 `PossibleAttackTargetsValue::HasBreakableCC()`（变形/冰冻/闷棍/凿击/束缚亡灵），并保留定身（根须类，伤害有几率打破）这一项；昏迷、恐惧、长控记账不再拦链式伤害。影响所有走 `chaincc::Allows()` 的链式/群伤技能（多重射击、闪电链、剑刃乱舞/横扫的攻击复制等）。触发这次修改的实测：2026-12-05 假人 DPS 里多重射击 0 发，`[MIDBG]` 定位到 `BossBurstControl.h → AllowCast()` 的 `chaincc::Allows()` 全拦——因为训练假人用 `UNIT_FLAG_STUNNED` 实现“不转身”，旧口径把它算成被控。新版离线 `tests/ChainCrowdControlTest` 156 项 / 0 失败（昏迷+恐惧+长控不拦、变形/冰冻/定身/闷棍/凿击/束缚仍拦）；未做游戏内实测。

**自动射击**不是状态：`!moving && 无 CURRENT_AUTOREPEAT_SPELL` 时**先挂自动射击再进任何状态**，
是一条 L0/L6 级不变量（任何施法都会打断它，所以每个动作后都要重挂）。

### 2.5 术士（Affliction / Destruction / Demonology）

```
S = {Idle, Recover, Aoe, Burst, Approach, Maintain}
Recover: power < 12 && selfHp > 55     (exit: power > 40)
Aoe: pack30 >= aoe_pack
Burst: targetHp <= burst_hp
Approach: dist > 30
```
| 状态 | 动作表 |
|---|---|
| Recover | 生命分流（唯一动作） |
| Aoe | 种子(无种子时) → 火雨(地面) → 暗影箭 |
| Burst | 饰品 → 暗影灼烧 → 暗影箭 |
| Maintain | 饰品 → 诅咒位(元素/痛苦) → 腐蚀 → 虹吸/无常(aff) → 献祭/燃烧(dest) → 暗影箭 |

> 现有代码的 DoT 判断是"**有没有**"而不是"**还剩多久**"。进图后应改成 `AuraRemain < refresh_*`，
> 这是把隐式状态显式化最直接的收益（补 DoT 的时机变成参数）。

### 2.6 萨满（Enhancement / Elemental，Restoration 等同 Elemental）

```
S = {Idle, Recover, Aoe, Burst, Approach, Maintain}
Recover: power < 10 (exit > 30)
Aoe: pack10 >= aoe_pack && spec==Enhancement
Burst: targetHp <= burst_hp
Approach: dist > (enhance ? 5 : 25)
```
| 状态 | 动作表 |
|---|---|
| Recover | 法力药水 → 普通攻击 |
| Aoe | 闪电链 → 岩浆图腾 → 水之护盾(self) |
| Burst | 饰品 → 图腾补齐(4 槽) → 嗜血/英勇 → 萨满之怒 → 风暴打击 / 元素掌握 → 闪电链 |
| Maintain | 饰品 → 图腾补齐 → 嗜血 → 萨满之怒 → 风暴打击 → 火震(无) → 大地震击（enh）；元素掌握 → 火震 → 闪电链 → 闪电箭 |

**图腾补齐**是 `Form` 类的**前置守卫**：四槽任一为空且技能可用 → 放一个 → 本 tick 结束。
画图后建议单独列成 `Totems` 状态（优先于所有战斗状态），而不是塞在 Burst/Maintain 里各写一遍。

### 2.7 德鲁伊（Feral / Balance）— 两条几乎无关的子图，建议拆成两个 spec

```
Feral:   S = {Idle, Form, Burst, Approach, Maintain}
         Form: shape != CAT          (动作: 猫形态; 已有 aura 但形态错 ⇒ 保持不动，防刷)
         Burst: targetHp <= burst_hp
         Approach: dist > 6.5
Balance: S = {Idle, Form, Recover, Aoe, Burst, Approach, Maintain}
         Form: !moonkin（推测，见 §5）
         Recover: power < 10 (exit > 30)
         Aoe: pack30 >= aoe_pack
```
| 状态 | Feral 动作表 | Balance 动作表 |
|---|---|---|
| Recover | — | 法力药水 → 普通攻击 |
| Aoe | — | 飓风(地面) → 星火 |
| Burst | 饰品 → 猛虎之怒(能量≥80) → 割裂/凶猛撕咬(满星) → 裂伤 → 撕碎 | 饰品 → 自然之力 → 星火 |
| Maintain | 饰品 → 猛虎之怒 → 割裂(无) → 满星→凶猛撕咬/撕裂 → 裂伤 → 斜掠 → 撕碎 | 饰品 → 自然之力 → 月火(无) → 虫群(无) → 月火/星火 |

### 2.8 圣骑士（Retribution；Holy / Protection 是 `Off`）

```
S = {Off, Idle, Seal, Approach, Burst, Maintain}
Off: spec != Retribution
Seal: sealAuraRemain < 2s 或 无圣印     (动作: 挂圣印 → 本 tick 结束)
Approach: !CanReachWithMeleeAttack
Burst: targetHp <= burst_hp
```
| 状态 | 动作表 |
|---|---|
| Seal | 挂当前阵营/天赋可用的圣印 |
| Burst | 饰品 → 复仇之怒 → 愤怒之锤 → 审判 → 十字军打击 |
| Maintain | 饰品 → 复仇之怒 → 审判 → 十字军打击 → 奉献(power>`consecration_mana`) |

> 圣印从"状态机之外的抢占前置"变成**最高优先状态**，是这次重构对圣骑最大的简化：
> 原来它在转移链之前 `return true`，把一整维从状态图里挖掉了。

### 2.9 牧师（Shadow；Discipline / Holy 是 `Off`）

```
S = {Off, Idle, Form, Recover, Burst, Approach, Maintain}
Off: spec != Shadow
Form: !shadowform
Recover: power < 10
Burst: targetHp <= burst_hp
Approach: dist > 30
```
| 状态 | 动作表 |
|---|---|
| Recover | 普通攻击 |
| Burst | 饰品 → 暗言术：灭 → 心灵震爆 |
| Maintain | 饰品 → 暗影形态 → 痛 → 吸血鬼之触 → 心灵震爆 → 灭 → 精神鞭笞 |

---

### 3. 三个硬骨头：怎么塞进图里

### 3.1 猎人的自动射击时间轴（最难）

它不是状态，是**三个叠加的时钟约束**：
`autoRemain`（本次自动射击还剩多久）+ `weave_margin`（稳固能塞几发）+ 每次施法都会打断自动射击、放完必须重挂。

进图方案：
- 快照加 `autoRemainMs`；
- `Weave` 是一个**短驻留状态**（只做瞬发：奥射/多重），转移条件 `autoRemainMs > 0`；
- **重挂自动射击**降级为 L6 不变量：任何施法成功后立刻重挂（不进图）；
- 硬编码的 1500 / 3000 / 700 全部变成参数：`weave_margin`（已有）、`aimed_window`、`instant_window`。

### 3.2 战士的怒气账本

不是状态，是**转移条件里的联立约束**：`rage - cost >= next_cost_reserve`。
建议：把 `core_cost / ww_cost / hs_cost / slam_cost` 作为**运行时计算量**留在动作表里，
只把"预留多少"暴露成参数 `rage_reserve`（现在硬编码 75）。这样 Optuna 调的是"敢不敢花"，而不是"技能多少钱"。

### 3.3 圣骑士的圣印前置

见 §2.8：提升为最高优先状态 `Seal`。注意两个坑要保留：
- 选哪个圣印取决于**阵营 + 天赋**（候选表取第一个 `SpellId != 0`）——这是数据，不是参数；
- 挂不上时**不能死等**（现有代码是软失败继续往下走），图里表现为 `Seal` 状态的动作失败后**落回 Maintain**，不是卡死。

---

### 4. 参数表（状态图专有，其余见 DESIGN_dps_fsm.md §3）

| 参数 | 含义 | 现在是什么 |
|---|---|---|
| `recover_enter` / `recover_exit` | Recover 进/出 | 代码里 `lowMana` / `lowMana+20` 硬编码（法师 10/8/6 三套） |
| `burst_hp` / `burst_exit` | Burst 进/出 | 已有 `burst_hp`，但德/牧回退写死 `>20.0f` |
| `aoe_pack` + `aoe_span` | 群的目标数与统计半径 | 现在一半用 pack10、一半用 pack30，**不统一** |
| `refresh_dot` / `snd_refresh` / `seal_refresh` | DoT/切割/圣印的续期阈值 | 现在是"有没有"或硬编码 2000/2500ms |
| `range_melee` / `range_caster` | 接近阈值 | 硬编码 6.5 / 30 / 35 |
| `weave_margin` / `aimed_window` / `instant_window` | 猎人窗口 | 只有 `weave_margin` 是参数 |
| `rage_reserve` | 战士预留 | 硬编码 75 |
| `totem_range` | 图腾补铺距离 | 已是参数 |

---

### 5. 待确认（不编造）

1. **战士 Recover 的阈值**：现有代码没有"怒气不足 → Recover"这条边（只是 `break` 等普攻），
   图里我按"资源不足"理解；要不要真的建一个 Recover 状态，还是把"等普攻"当 Maintain 的守卫？
2. **德鲁伊 Balance 的 Form**：代码只对 Feral 判形态，Balance 没有 `!moonkin` 门 —— 是否要加？
3. **合并等价专精**：Combat≡Subtlety、BM≡Survival、Elemental≡Restoration 现在完全同路。
   图上是否合并成一张（省一半维护），还是保留各自的动作表只共享转移？
4. **Off 专精**（防护战/神圣骑/戒律·神圣牧/恢复德）继续"不接管、交回经典引擎"，确认吗？
5. **Aoe 判据统一到 `aoe_span` 之后**，近战（战/贼/萨）从 pack10 改口径会不会改变现有效果 —— 需要实测对比。

---

### 6. 动作表草稿（全部 17 专精）

> **谁写的**：我（agent）按三条来源填的草稿 —— ① 2026-10-31 站长口述（冰法、奥法 3+3、爆发口径、状态合并）；
> ② 现有 9 个处理器里已经过实测的先后顺序；③ TBC 通用循环常识。
> **怎么用**：站长**不用填**，只需指出哪条不对（"冰法 Maintain 先深冬再寒冰箭"这种一句话即可）。
> 标 ⚠ 的是我没有把握、最需要被纠正的条目。

### 6.1 法师

> **2026-10-31 站长提供攻略**（"两系对照速览"，按 2T5 口径）。下表按它重写，**不再从旧代码继承顺序**。
> 关键变化：冰法 AoE 主力是**魔爆术**（仇恨安全），冰锥/烈焰风暴只在**仇恨领先**时用，暴风雪是"减速/安全"选项；
> 奥法的恢复顺序固定为 **宝石 → 大蓝 → 唤醒**，而且**唤醒就是切 3+3 的节点**。
> ⚠ 套装效果（如 2T5）会改变循环 ⇒ 做成参数/装备检测，不能写死。

| 状态 | 冰霜 Frost | 火焰 Fire | 奥术 Arcane（2T5） |
|---|---|---|---|
| `Prep` | `arcane intellect`(团队) → `ice armor`（默认）/`molten armor`(凶险时) | 同左（默认 `molten armor`） | `arcane intellect` → `mage armor`（蓝量驱动，续航优先） |
| `Flee` | `frost nova` → `ice barrier` → `blink` → `ice lance` | `blast wave` → `blink` | `frost nova` → `blink` → `arcane barrage`(移动) |
| `Recover` | 宝石 → 大蓝 → `evocation`（按需，蓝压力小） | 同左 | **宝石 → 大蓝 → `evocation`；唤醒落地即切 3+3**。⚠ **唤醒要卡在冰脉（`icy veins`）尾巴上放**（2026-10-31 站长口径）：冰脉快结束时才开唤醒，让唤醒的引导吃在冰脉窗口里 ⇒ 引导更快、回蓝更早到位；不要在冰脉刚开时唤醒（浪费冰脉的输出时间） |
| `Aoe` | **减速是"一个人负责"的团队角色**（参数 `slow_role`：-1=auto ⇒ 队里没有别的法师就由自己铺；1=强制我铺；0=我不铺）。负责时先 `blizzard`（`aoe_slow_rank=1`）→ 再 `arcane explosion`（魔爆术，仇恨安全，近身）→ `cone of cold`（冰锥，仇恨领先）；**不负责时直接上伤害**：`arcane explosion` → `cone of cold` → 远程才 `blizzard` | `flamestrike`(地面) → `blast wave` → `blizzard`（减速，同样受 `slow_role` 约束） | `arcane explosion`（近身）/ `presence of mind + flamestrike`（远程，气定烈焰风暴） |
| `Burst` | **顺序（站长 2026-10-31 修正）：`summon water elemental` → 饰品 → `icy veins`（冰冷血脉）** → 奥冲/寒冰箭；**`cold snap`(急冷) 冷却好就再打第三轮** | 饰品 → `combustion` → `presence of mind` → `pyroblast` → `fire blast` | **顺序：`arcane power`（奥术强化）→ `icy veins`（冰脉，学会了才放）→ 全程 `arcane blast` 连发**；饰品按可用插入；标准 40/21 顺带点出急冷 ⇒ 同样用 `cold snap` 打第三轮 |
| `Maintain` | **深冬之寒叠层 → `frostbolt` 寒冰箭**；蓝压力小 ⇒ **寒冰箭是唯一填充**，不需要省蓝循环；移动中 `ice lance` | `scorch` 叠到 `scorch_stacks`（火球易伤）→ `fireball` 填充；`fire blast` 只在移动/收尾 | **蓝量驱动**：蓝够 → 无脑 `arcane blast`；蓝见底 → 3+3。在"泄蓝"与"省蓝"之间切换，蓝量即伤害 |
| Plan `3+3` | 不适用 | 不适用 | **卡 debuff 最后 0.5 秒打下一发奥冲**：叠满 3 层 → `frostbolt`×3 塞满 8 秒窗口 → 窗口末尾（剩 ≈0.5s）读下一发奥冲（高速、此时叠层已回落 ⇒ 低费）；**唤醒落地后进入该循环** |


> 奥法 3+3 是**Plan**，不是状态：状态仍是 `Maintain`，里面跑一张小有向图（叠满 3 层 debuff → 转寒冰箭 ×3 → 窗口末尾读奥冲）。

2026-12-19 补充：各等级暴风雪（含满级和一级引导升级）只有在实际落点范围内至少有一只已接战且能吃到强化暴风雪减速的敌人时，才通过减速收益检查。由 `DpsFsm.cpp → FsmAreaCanAffect()` 复用群攻范围扫描和核心免疫判定。

#### 火法细则（2026-11-01 站长给的完整口径）

**平稳期 = 围绕一个 30 秒 debuff（强化灼烧）做轴**：

| 项 | 规则 |
|---|---|
| 起手 | **`scorch` ×5** 叠满"强化灼烧"（每层 +5% 火焰伤害、5 层 = 25%、持续 30s、**全团火法共享**） |
| 填充 | 叠满后 **`fireball` 是唯一填充**，占火法约 95% 总伤害 |
| 维护节奏 | 叠满后**约每 8~9 个火球补一次灼烧**（≈24 秒，留容错余量；不要卡最后 2 秒才补） |
| 抵抗处理 | 补灼烧**被抵抗** ⇒ 立刻再补一次（计时器没刷新），不要等发现断档 |
| 移动 | `fire blast`（瞬发，不破坏维护节奏） |
| 法术连击 | 炎爆变瞬发时**不要打断当前火球读条**，读完再打瞬发炎爆 |

**2026-12-06 层数读数修复（`DpsFsm.cpp → SeedFireIds()` / `IdsHealthTick()`）**：火焰易伤 22959 **不在 bot 法术书里**（由“强化灼烧”天赋 aura 触发），而 `IdsHealthTick()` 的判据是“缓存 id 仍满足 `HasSpell()`”⇒ 对 22959 必然为假，每轮体检都会把这条缓存删掉；`SpellId()` 随后重新解析只能得到 **0** 并缓存 0，而 `SeedFireIds()` 旧写法只在“没有这个 key”时播种 ⇒ 灼烧层数读数被钉在 0，FSM 认为永远没叠满、每个 GCD 都去补灼烧（火球填充消失）。一手证据：2026-11-18 Kara 日志 `[DPSFSM-IDS] Dony reparse fire vulnerability` 的下一行就是 `[DPSFSM-FIRE] Dony state=Burn scorch=0`（同一只 bot 此前已 `scorch=5`）。修法：`SeedFireIds()` 每次调用都**强制**覆盖 22959 并把名字登记进 `BotMem::seededIds`，`IdsHealthTick()` 跳过这些人工播种的 id（它们本来就不该被法术书体检）。编译已过；游戏内复测待跑。

**2026-12-06 随机天赋不再保留：登录/重排策略时按 premade 重刷（站长口径）**：站长明确“我们不保留随机天赋的 bot”。线上核对：264 个 70 级法师里只有 **32 个有 premade `specLink`**，其余是随机点出来的混合天赋（Aaraik：**36 奥 / 0 火 / 25 冰 = 61 点**，和配置里任何一套法师 premade 都对不上），所以火法循环拿不到强化灼烧、整场只放火球。修法：`PlayerbotAI::ResetStrategies()` 在重排策略前先调 `BotSpecialization.cpp → RepairPremadeTalents()`：
- 目标系：有显式专精档（玩家 `.添加` / 固定装备）⇒ 用该专精的 premade；没有 ⇒ 按当前点数最多的天赋页取同系 premade（不改变原本想玩的系）；
- 复用现成的 `TalentSpec` / `SameTalents()` / `SetExactTalents()`，天赋已经等于 premade 时 `SameTalents` 直接返回（零改动）；
- 重刷后 `UpdateTalentSpec()` + `InvalidateSpecialization()` + `SaveToDB()`，日志 `[BOTSPEC] <name>(guid=N) 天赋重刷为 premade：<premade> <a/b/c>`；失败 60 秒节流一条。
因为重刷发生在 `AiFactory` 加专精策略之前，后续策略和 DPS FSM 的 spec 判定都基于正确天赋。编译已过；游戏内复测待跑（本地实例被其它测试占用）。

**2026-12-06 专精误判导致“只打火球、不补灼烧”（线上 Aaraik 案例）**：线上日志里当时唯一的“火法”是 Aaraik（guid 11779）：整场 `state=Burn scorch=0`，首条就是 `[DPSFSM-FIRE] Aaraik 灼烧轴关闭：Improved Scorch=0 … ⇒ 改纯火球填充`，之后每 10 秒一条 `scorch=0`、`sinceFb` 一路涨到 55+。核对结果：
- 线上角色库：Aaraik 是 70 级法师，`character_spell` 里**没有** 11095/12872/12873（强化灼烧），也没有 11129（燃烧）/11113/11119/11124；有 12042（奥术强化）/12472（冰冷血脉）/11958（急速冷却）；
- 按该份记录已识别的天赋法术计算，读到**火 0 点 / 奥 21 点 / 冰 25 点**；这不是对完整分配的独立核验，不据此替代上段 61 点记录，两份读数差异未定。`ai_playerbot_bot_profile.spec_tab=0`（奥）。

⇒ 它**不是火法**。真正的缺陷在 `DpsFsm.cpp → DetectSpec()`：①"只开了一个专精策略就信它"这条路直接放行（当时策略是 fire），而策略集合是 AI 建引擎时按天赋页生成的快照，之后不跟随天赋变化；②天赋标志技能扫描（`DetectSpecByTalents`）也会因缓存/加载时序解析不到；③最后的兜底是**按职业写死的默认专精**（法师默认 Fire）——三条叠在一起，就把一个 0 火天赋的奥/冰法套进了火法循环：火球能放（法师通用），灼烧叠层永远不会发生（没天赋），于是表现为“总是打火球、不补灼烧”。

修法：新增 `SpecFromTalentTabs()`（按 `AiFactory::GetPlayerSpecTabs()` 的实际天赋页判专精，60 秒缓存），作为策略/标志技能都判不出时的兜底；并在**法师**上做“策略专精 ≠ 天赋页时以天赋页为准”的覆盖（法师三系都是 DPS，覆盖安全；日志 `[DPSFSM-SPEC]` 留证）。其它职业的“强制单专精策略”（假人/副本点名）仍按策略走。编译已过，游戏内复测待跑。

**爆发（按战斗时长分三种，这是火法的核心决策）**：

| 战斗时长 | 打法 |
|---|---|
| **≤3 分钟** | 起手叠满 5 层 → 冰冷血脉 + 饰品打一轮 → 血量约 25% 用**急速冷却**重置冰冷血脉 → 进 20% 斩杀（熔岩之怒火球翻倍）再开冰冷血脉 + 燃烧 + 饰品（全场最高窗口） |
| **3~3.5 分钟** | 起手**直接**开冰冷血脉 + 燃烧，再叠灼烧打火球；结尾约 20 秒时第二轮自然转好，再打一轮完整爆发（用"前置燃烧"换整场两次覆盖） |
| **>3.5 分钟** | 起手叠满 → 冰冷血脉 + 饰品 + 燃烧一起开；之后冰冷血脉**单独**按 CD 开（不绑燃烧）；**燃烧留给 20% 斩杀**，配合熔岩之怒 + 急速冷却的第二次冰冷血脉 |

> **预计战斗时长从哪来（2026-11-01 站长口径）：留给 boss 策略（数据），FSM 不自己猜。**
> 即 FSM 读一个外部输入 `fightLengthEst`（来源：boss 策略表 / 已知 boss 血量与团队 DPS 估算），
> 读不到就用默认 `fight_length_default`（默认 180 秒 = 走"≤3 分钟"那套）。
> 这条和仇恨档位、debuff 分配、`slow_role` 一样，属于**团队/副本协调输入**：
> 数据从外面来，FSM 只负责按它选爆发表。

**燃烧机制与对齐**：每次火焰暴击 +10% 燃烧暴击率（最多 3 层），叠满即消耗并进 3 分钟 CD ⇒ 要在"能连续暴击的窗口"开。**优先级：燃烧自己打满 4 次 > 等饰品只覆盖 3 次**。

**AOE**（2026-11-28 替代旧“仅Threat Open放行”：技能使用阶段J §9的公共AOE预算）：
- 静止目标：**`flamestrike` 交替用 7 级和 6 级**——两者的地面火池**互不覆盖**，可以叠两层地面 DoT，且不受 AOE 目标数限制；
- 近身：`blast wave` / `dragon's breath`（伤害更高但仇恨更高，适合收尾）；
- `blizzard`：最后选择，只用于减速/低仇恨。

**恢复**：火法比冰法耗蓝高（火球单价高 + 急速提频）。顺序 `宝石 → 大蓝 → 唤醒`；
**唤醒不改变循环**（与奥法不同：奥法的唤醒是切 3+3 的节点）。外部依赖暗牧/智慧审判。

### 6.2 战士

| 状态 | 武器 Arms | 狂暴 Fury |
|---|---|---|
| `Prep` | `battle shout` → `commanding shout`(需要血上限时) → 战斗姿态 | 同左 |
| `Flee` | ⚠ 无逃生技：`hamstring` + 后撤 | 同左 |
| `Recover` | 怒气 < `recover_enter` → 只平砍等怒气（不施法） | 同左 |
| `Aoe` | `sweeping strikes` → `whirlwind` → `cleave`(怒气 ≥ `cleave_rage`) | 同左 |
| `Burst` | 饰品 → `recklessness` ⚠ → `death wish`? (狂暴专属) → `mortal strike` | 饰品 → `death wish` → `recklessness` → `bloodthirst` |
| `Execute` | 目标血 < 20% → `execute` | 同左 |
| `Maintain` | `mortal strike` → `overpower` → `whirlwind` → `slam` → `heroic strike`(怒气 ≥ `rage_reserve` 时泄怒) | `bloodthirst` → `whirlwind` → `execute`(窗口) → `heroic strike` |

### 6.3 盗贼（战斗 = 敏锐，同一张）

| 状态 | 内容 |
|---|---|
| `Prep` | **主手：`adamantite sharpening stone`（精金磨刀石，物品）**；**副手：`deadly poison`（致命毒药）** —— 站长 2026-10-31 定 |
| `Flee` | `vanish` ⚠ → `sprint` → 跑 |
| `Recover` | 能量 < `recover_enter` → 等能量（不施法，只平砍） |
| `Aoe` | `blade flurry` → `adrenaline rush` → 落回 `Maintain` 表 |
| `Burst` | 饰品 → `cold blood`(刺杀)/`adrenaline rush` → `blade flurry` |
| `Maintain` | `slice and dice`(剩余 < `snd_refresh`) → 满星(`fin_cp`)+能量够 → `envenom`(刺杀)/`eviscerate` → `mutilate`(刺杀)/`sinister strike` |

### 6.4 猎人 —— 按"四个计时器"重写（2026-10-31 站长给的决策模型）

> **核心**：猎人的一切抉择都围绕四个不同步的计时器 ——
> ① 平射隐藏施法 **0.5s（受加速影响）**② 平射独立冷却 **(武器速度 − 0.5)s（受加速影响）**
> ③ GCD **1.5s —— 不受加速影响**（TBC 固定）④ 稳固读条 **1.5s 基础，受加速影响**。
> ⚠ **关键区别（站长 2026-10-31 强调）**：**GCD 不随加速缩短，稳固读条会**。
> 所以"稳固能不能塞进这一发平射之前"的判据必须用**实际读条时间**（`1.5 / (1+急速)`），
> 不能写死 2.0s；而"占掉一个 GCD"永远按 1.5s 算。
> **稳固的读条与平射剩余时间是零和**：读稳固的瞬间，这段读条时间内平射出不去；剩余不足就会被推后（clip）。
> 所以 Maintain 的判断依据**不是攻速分档**，而是"**我按的这个键会不会让下一发平射迟到**"。
> **不做急速挡位表**（站长 2026-10-31）：普通玩家会靠配装把急速压到 11% 这种简单挡位、
> 或者干脆"每发平射后放一个技能"，那是人工简化；算法能算实际读条，就**按实际值算**，不引入挡位常量。
> 急速 0 时模型会自然退化成"每发平射后一个稳固"，与玩家经验一致 —— 不需要特例代码。

**Maintain 动作表（按顺序，命中即停）**：

| # | 守卫条件 | 动作 |
|---|---|---|
| 1 | `kill command` 可用（兽王） | `kill command`（GCD 外，无条件最高优先） |
| 2 | `auto_remain <= autoshot_land`（0.5s，受加速）｜平射已锁定 | **`multi-shot` → `arcane shot`**；都没有就等待（绝不能读稳固）。2026-12-05 起多重在这一档也优先：站长口径“多重的 DPS 比稳固高，即使 1:1 也打多重”；瞬发施法不挂起平射（见下） |
| 3 | `autoshot_land < auto_remain < steady_window`｜瞬发黄金窗口 | `multi-shot` → `arcane shot` → **等待**（不读稳固） |
| 4 | `auto_remain >= steady_window`｜稳固安全区 | **`multi-shot` → `steady shot`**（2026-12-05 起多重在 3/4 两档都参与：慢速武器施法后平射定时会被核心钳回整段武器速度，进不了第 3 档，旧表实测单体战多重整场 0~1 发） |
| 5 | 断档（多重/奥射都 CD、剩余又尴尬） | **安心等待**，不用劣质填充破坏平射轴 |

其中 **`steady_window = 实际稳固读条时间 + autoshot_land`**（读条时间从核心取，受急速影响；
急速 0 时 = 1.5 + 0.5 = 2.0s，急速越高窗口越小）。**GCD 恒 1.5s**，不参与这个加法。

**需要的快照字段**：`autoRemainMs`（到下一发平射的剩余）、`steadyCastMs`（当前急速下的稳固实际读条）、
`multiReady` / `arcaneReady` / `killCommandReady`。
**参数**：`autoshot_land=0.5`、`weave_margin`（现已有）；`steady_window` **不是参数**，每次由 `steadyCastMs + autoshot_land` 算。


| 状态 | 内容 |
|---|---|
| **宠物** | **首选掠食者（Ravager）**：专属技能 **角刺 `Gore`**（几率双倍伤害）是宠物输出技能里期望最高的；刀锋山抓**裂刃剥石者**（entry `22123`）可同时学高级角刺 + 突进。**备选风蛇（Wind Serpent）**：`lightning breath` 是自然伤害，可绕高护甲、对高甲低自然抗的 boss 更强；但基础系数 107% 略低于掠食者 110%，且**会吞掉增强萨的 buff**（团队里有增强萨时慎用）。参数 `hunter_pet_entry`。 |
| **宠物两个已踩的坑** | ① **学了不一定会放**：`Pet::InitPetCreateSpells()` 会把动作条全写 `ACT_DISABLED`、`addSpell()` 也不写条，而 `PetAI` 的自动施法读动作条 ⇒ 程序化创建的宠物**永远不放技能**（只剩平砍）。修法：建宠后遍历家族技能逐个 `ToggleAutocast(id,true)`（真玩家靠 `LoadPetFromDB` 恢复动作条，没这问题）。② **不贴身**：建出来的宠物 60 秒里离目标 17 码，只偶尔够一下（≈25 dps）；查 `CharmInfo` 的 `COMMAND_*` 与 `REACT_*` 是否压住追击。 |
| `Prep` | `aspect of the hawk` → **宠物：无则 `call pet`（失败则假人场景下按 `hunter_pet_entry` 创建）→ 死亡则 `revive pet` → 血量低于 `pet_mend_hp` 则 `mend pet`** → `hunter's mark`(开怪前) |
| `Flee` | `frost trap`(地面) → `concussive shot` → `wing clip`(近身) → `aspect of the cheetah` |
| `Recover` | 蓝 < 10% → `aspect of the viper` → 普通射击（回到 30% 换回鹰守） |
| `Aoe` | `volley` → `multi-shot` → `steady shot` |
| `Burst` | 饰品 → **`rapid fire`（已确认要加）** → `bestial wrath` → `kill command` → （`use_aimed=1` 时）`aimed shot` |
| `Weave` | `arcane shot` → `multi-shot`（等自动射击窗口） |
| `Maintain` | **见上表（计时器守卫）**。原旧表的 `hunter's mark → serpent sting → steady → multi → arcane` 顺序**作废**；`aimed shot` 仅 `use_aimed=1`（boss 策略点名）；任何施法后**立刻重挂自动射击**（这是 L6 不变量，不是状态） |
| **仇恨路线（`feign death`）** | **假死不占 GCD、CD 也短 ⇒ 可以随时放**（2026-11-01 站长口径）。所以猎人和术士一样**贴着仇恨上限跑**：接近 OT 线就假死一次把额度清掉；因为它不吃 GCD，**不需要进"每 GCD 收益"的比较**，直接作为"到线就放"的免费保护 |

### 6.5 术士

| 状态 | 痛苦 | 毁灭 | 恶魔（现走 else 分支） |
|---|---|---|---|
| `Prep` | **`fel armor`（已确认）+ 召唤恶魔卫士 `summon felguard`** | 同左 | 同左（主宠 = 恶魔卫士） |
| `Flee` | `fear` → `curse of exhaustion` → 跑 | 同左 | 同左 |
| `Recover` | `life tap`（血 > 55%）→ 绷带/糖 ⚠ | 同左 | 同左 |
| `Aoe` | **`seed of corruption` 尽量铺满多目标**（2026-11-01 站长口径：术士多目标"更简单"，就是铺种子 + 注意仇恨）→ 铺完再 `rain of fire` / `shadow bolt`；**仇恨用 `EvalThreat` 三档挡着**（`Throttle`/`Wait` 时不再铺新种子） | 同左 | 同左 |
| `Burst` | 饰品 → `shadowburn` → `shadow bolt` | 饰品 → `shadowburn` → `shadow bolt` | 同左 |
| `Maintain` | `curse of elements`(无诅咒位时) → `corruption` → `siphon life` → `unstable affliction` → `shadow bolt`（**2026-12-05 起痛苦填充技是暗影箭，不再用 `drain life`**） | 诅咒 → `immolate` → `conflagrate` → `shadow bolt` | 诅咒 → `corruption` → `shadow bolt` |

> **痛苦术没有"心爆"那种 6 秒锚点（2026-11-01 站长口径）** ⇒ 排程比暗牧**更简单**：
> 不需要 GCD 时间轮去避让"心爆的拍"，只需要 ① DoT 到期续期（剩余 < `refresh_dot` 就补）、
> ② 剩余 GCD 用 `shadow bolt` 填（**2026-12-05 站长口径：填充技是暗影箭，不是 `drain life`**）。多目标同样用**每 GCD 收益判据**
> （见暗牧那条）：DoT 的"剩余跳数×单跳伤害 ÷ 占用 GCD"胜过填充技才铺，否则不铺。
> **三系的复杂度排序（2026-11-01 站长口径）：毁灭最简 < 恶魔 < 痛苦**。
> **毁灭**：主输出只有 `shadow bolt`，其余都是 upkeep（诅咒 + 腐蚀；`immolate → conflagrate` 有就顺手用）；
> **恶魔**：多一层宠物与自身增益维护；
> **痛苦**：DoT 最多（腐蚀/虹吸/无常/诅咒），续期负担最重——但如上面说的，**它不需要时间轮**。

#### 术士的三类特殊动作（2026-11-01 站长口径）

| 动作 | 用法 |
|---|---|
| **腐蚀等 DoT** | **只有"每 GCD 预期收益 > 暗影箭"时才上**（与暗牧同一把尺子）；低于就不上，直接暗影箭 |
| **分流（`life tap`）** | 当作**资源填充**：蓝缺口大且血安全时，用一个 GCD 换蓝，比硬打暗影箭划算（具体阈值 `lifetap_hp` / `lifetap_deficit` 交给 Optuna） |
| **灵魂碎裂（`soul shatter`）** | 当作**消仇恨填充**（⚠ 术士没有"渐隐"，那是牧师的）：**在爆发之前交**，把爆发那段仇恨"腾出来"；**每场战斗只放一次**，不能开局就交 |

#### 术士的仇恨路线（2026-11-01 站长口径，这条决定了他的开局与爆发时机）

```
开场：先等坦克建立仇恨，不要一上来就爆发
  ↓
平稳期：贴着坦克跑（不追求"低仇恨"，追求"刚好不 OT"）
  ↓
爆发前：先交灵魂碎裂，把这一段的仇恨额度腾出来
  ↓
收尾：**理想情况是 boss 倒地那一刻，自己的仇恨刚好接近 OT 线**
```

⇒ 所以术士的仇恨判据**不是"越低越好"，而是"贴着上限跑"**：

- `threat_target_ratio`（默认 0.95）：平稳期就往这个比例贴，不要因为怕 OT 而白白少打；
- 爆发前做**预判**：`当前仇恨 + 这段爆发的预计仇恨 > 危险线` ⇒ 先 `soul shatter` 再爆发；
- 唯一硬红线是**不能真的 OT**（`> 1.0` 或坦克死亡时溢出）。

### 6.6 萨满（元素 = 恢复）

| 状态 | 增强 | 元素 |
|---|---|---|
| `Prep` | 四槽图腾（大地/风/火/水）→ `water shield` ⚠/`lightning shield` | 同左（`water shield` 优先） |
| `Flee` | `frost shock` → `earthbind totem` → 跑 | `frost shock` → `earthbind totem` |
| `Recover` | 蓝 < 10% → `shamanistic rage` ⚠/药水 → 平砍 | 药水 → 等回蓝 |
| `Aoe` | `magma totem` → `chain lightning` → `fire nova totem` ⚠ | `chain lightning` → `magma totem` ⚠ → `lightning bolt` |
| `Burst` | 饰品 → `bloodlust`/`heroism` → `shamanistic rage` → `stormstrike` | 饰品 → `elemental mastery` → `chain lightning` |
| `Maintain` | `stormstrike` → `flame shock`(无) → `earth shock` → 平砍 | `flame shock` → `lightning bolt`（`earth shock` 断条时） |

### 6.7 德鲁伊

| 状态 | 野性 Feral | 平衡 Balance |
|---|---|---|
| `Prep` | `cat form` → `mark of the wild` | **`moonkin form`（已确认需要这个门）** → `mark of the wild` |
| `Flee` | `dash` → `bash`? → 跑 | `entangling roots` ⚠ |
| `Recover` | —（能量自回） | 蓝 < 10% → 药水/激活? |
| `Aoe` | **无多目标策略（已确认）**：继续按 `Maintain` 单点，不切 AoE 状态 | `hurricane` → `starfire` |
| `Burst` | 饰品 → `tiger's fury`(能量 ≥ 80) → `rip`/`ferocious bite` | 饰品 → `force of nature` → `starfire` |
| `Maintain` | `mangle (cat)` → `rip`(无) → 满星 → `ferocious bite` → `shred` → `rake` | `moonfire` → `insect swarm` → `starfire` |

### 6.8 圣骑士（惩戒）

| 状态 | 内容 |
|---|---|
| `Prep` | 圣印（按阵营：`seal of blood`/`seal of command`/`seal of righteousness`）→ 光环 |
| `Flee` | `hammer of justice` → 跑 |
| `Recover` | 蓝 < `recover_enter` → 停手等回蓝（`seal of wisdom` ⚠） |
| `Aoe` | **`consecration`（奉献，已确认可用）** + 保持 `Maintain` 的审判/十字军 |
| `Burst` | 饰品 → `avenging wrath` → `hammer of wrath` → `judgement` → `crusader strike` |
| `Maintain` | 圣印(剩余 < 2s) → `judgement` → `crusader strike` → `consecration`(蓝 > 15%) |

### 6.9 牧师（暗影）

| 状态 | 内容 |
|---|---|
| `Prep` | `shadowform` → `power word: fortitude`(团队) |
| `Flee` | `psychic scream` → `fade` → 跑 |
| `Recover` | 蓝 < 10% → `shadowfiend`? ⚠（TBC 无，用大蓝/暗影魔是 WotLK）→ 魔杖 |
| `Aoe` | **多目标 DoT（已确认）**：给每个目标补 `shadow word: pain` / `vampiric touch`，不切单点。**目标选择与目标数上限按站长 2026-11-01 口径**：① **优先打血量最多的那个**（低血量单位撑不完 DoT，跳不满 = 浪费 GCD）；② **同时挂 DoT 的目标数上限 `multidot_max = 5`**（站长 2026-11-01 定；注意"最舒服的输出环境是 3 目标以内"是**体感结论**，不当作上限），超过 5 个就不再扩、回头集火血量最高的 |
| `Burst` | 饰品 → `shadow word: death` → `mind blast` |
| **多目标的取舍判据** | **按"每 GCD 能产出多少伤害"比（2026-11-01 站长口径）**：给新目标上 DoT 前，先算 `DoT 剩余跳数 × 单跳伤害 ÷ 这次施法占用的 GCD（触是读条 1.5s=1 GCD、痛是瞬发=1 GCD）`，再和"把这些 GCD 用在单体循环上（心爆/鞭/灭）的每 GCD 伤害"比。**DoT 的每 GCD 收益更高才铺**，否则不铺、继续单体。**唯一的例外：所有目标都已经挂上 DoT** ⇒ 不用再比，直接维持（续期优先级按到期时间）。 |
| `Maintain` | **按 GCD 倍数排程（2026-11-01 站长口径）**，不是简单优先级表 —— 详见下 |

#### 暗牧主循环：以 GCD 为单位的时间轮

站长给的模型：**心爆 6 秒 CD = 4 个 GCD**（GCD 1.5s），整个循环应按 **GCD 的倍数**来排：

| 规则 | 内容 |
|---|---|
| 排程粒度 | 一切判断按 **GCD（1.5s）** 对齐；心爆 CD(6s) 正好是 4 个 GCD |
| DoT 续期时机 | **严格等到"结束之后"再续**，不提前覆盖；触有 1.5s 读条 ⇒ 要**提前一个 GCD 起手**，让新触正好落在旧触到期的瞬间 |
| 避让 | 两个 DoT **不要同时到期**；也**不要卡在心爆的节点**（心爆该放的那一 GCD 不能被续 DoT 占掉） |
| 因此 | 需要**错开**触与痛的到期时间：如果发现两者将在同一 GCD 到期，就把其中一个**延后一个 GCD** 续（宁可少一跳，也不要挤掉心爆/挤在一起） |
| 填充 | 剩余拍**先用 `shadow word: death`（灭）填**（2026-11-01 站长补充），CD 没好再用 `mind flay`（引导 3s，按 GCD 计占 2 拍） |
| 灭的守卫 | 灭对**没死的目标会反伤自己** ⇒ 只在"自身血量安全（> `swd_min_self_hp`，默认 50%）"或"目标血量低于灭的单发伤害（能打死）"时才放；否则跳过、交给 `mind flay` |
| **消仇恨填充（`fade` / 渐隐）** | **暗牧同样是仇恨大户（2026-11-01 站长口径）** ⇒ `fade` 也是候选填充动作：仇恨档位到 `Throttle`/`Wait` 时，用一个空 GCD 放 `fade` 比硬打一下更值（按"每 GCD 收益"同一把尺子衡量：省下的仇恨 = 后面能多打的 GCD） |

实现形态：`Maintain` 里维护 `nextMB / vtExpire / swpExpire` 三个时间点（都换算成"距现在多少个 GCD"），
每 tick 先算"这一拍谁到期/谁 CD 好"，再决定本 GCD 的动作；不允许"刚好撞在一起"的拍出现两次以上。

### 6.10 明确标 `Off` 的专精

防护战 / 神圣骑 / 戒律牧 / 神圣牧 / 恢复德 —— 继续交回经典引擎（它们不是 DPS 循环问题，是治疗/坦克职责）。

---

### 7. 站长已确认的口径（2026-10-31）与唯一遗留

| # | 问题 | 结论 |
|---|---|---|
| 1 | 术士 `Prep` 用哪种护甲 / 主宠 | **`fel armor` + 恶魔卫士（`summon felguard`）** |
| 2 | 萨满 `shamanistic rage` 元素能不能用 | **站长也不确定 ⇒ 待实测**（先只在增强里用，元素侧跑 A/B 再定） |
| 3 | 平衡德形态门 / 猫德多目标 | **需要 `moonkin form` 门**；**猫德没有多目标策略**（保持单点，不切 `Aoe`） |
| 4 | 猎人 `rapid fire` | **加** |
| 5 | 盗贼 `Prep` | **主手 `adamantite sharpening stone`（精金磨刀石，物品），副手 `deadly poison`（致命毒药）** |
| 6 | 惩戒骑 `Aoe` | **用 `consecration`（奉献）** |
| 7 | 暗牧多目标 | **多目标 DoT**（每个目标补痛 / 吸血鬼之触） |

### 这些确认暴露出的 3 个代码能力缺口

1. **物品使用**：盗贼的精金磨刀石、法师的法力宝石、术士的糖都是"用物品"，不是施法。
   现有 FSM 只有 `CastSpell` 路线 ⇒ 需要 `UseItemAction` 一类的接口，并在 `Prep` 状态里调用。
2. **多目标遍历**（⚠ 2026-10-31 修正范围）：**范围技能不算这一类** —— 冰法的暴风雪一次覆盖一片，
   直接对怪堆放就行，不需要逐个目标检查（站长纠正）。真正需要逐个目标处理的只有
   **多目标上 DoT**（暗牧的痛/吸血鬼之触、痛苦术的多目标腐蚀）和"看哪只怪还没被标记"这类。
   快照里现在只有单个 `target` + 一个计数 ⇒ 需要补 **`NearbyEnemy` 列表**（2026-11-01 站长确认），
   每项至少包含：`guid`、**剩余血量（绝对值 + 百分比）**、距离、**我对它的仇恨**、**坦克对它的仇恨**、
   以及关键 DoT 的剩余时间（痛 / 触 / 腐蚀 / 献祭 …）。
   **仇恨必须一起读**（站长 2026-11-01）：多目标时"该不该给它上 DoT / 铺种子"要按仇恨判，
   否则会出现"铺得最凶的那只正是我快 OT 的那只"。数据来源同 `EvalThreat`（`ThreatManager` + 队里坦克）。
3. **宠物控制**：术士恶魔卫士、猎人宠物、法师水元素 —— ✅ **2026-10-31 已实现**：
   `PetPresent()` / `CommandPetAttack()`（每 tick 让宠物咬当前目标，掉队/换目标自动重下）/
   `SummonPetIfNeeded()`（没宠物才召，失败打 `[DPSFSM-PET]` 三类原因：`not-learned` / `cast-failed` / `no-pet`），
   另有 10 秒一条 `[DPSFSM-PET] pet=… victim=… dist=…`。冰法实测：水元素**召出来了**（`pet=有`，宠物伤害 9251），
   `mode=5` 从 801 → **903.5 dps**（同机 `mode=3` 基线 944）。

---

### 8. 通用能力：药水（2026-10-31 已实现）

| 能力 | 规则 | 参数 | 用在哪 |
|---|---|---|---|
| **法力药水** | **蓝缺口 > 3000** 就喝（瞬发，不打断输出）；按物品"使用后回蓝（`SPELL_EFFECT_ENERGIZE`）"识别，遍历背包 | `potion_mana_deficit=3000` | 所有有蓝职业的 `Recover` |
| **加速药水** | **没有蓝的职业**（战士/盗贼）把它当**爆发消耗品**，只在 `Burst` 状态喝 | `haste_potion_item`（0 = 按名字 `Haste Potion` 匹配） | 战/贼的 `Burst` |

两条都做了"不重复尝试"节流（3 秒内不重试）和 `IsSpellReady` 判冷却；喝到会打
`[DPSFSM] xxx 喝法力药水 / 喝加速药水` 日志，方便验收。

> 按百分比判断法力药水的旧口径（`potion_mana=35%`）降级成"没有蓝上限信息时的兜底"——
> 因为 35% 对 8000 蓝的号是缺 5200、对 14000 蓝的号是缺 9100，绝对值差太多。

---

### 9. 仇恨管理（跨职业，2026-11-01 站长口径汇总）

**2026-11-28 伤害AOE预计仇恨（本地整服构建通过，鹰道实测未通过）**：一级暴风雪10及其伤害触发42208跳过仇恨门，不将高等级暴风雪整条rank链豁免。其他AOE共用 `AttackAction.cpp → AreaDamageWeight()/AreaDamageShare()/CanFinishWithinTankThreat()`：技能静态完整单怪平均伤害除以施法占用时间；引导用完整引导时长，普通技能用读条／GCD，DoT不拿持续时间作分母，种子含完整DoT加一次脚本爆炸。只计当前确能命中该怪的有效AOE施法／引导及本人仍挂怪的种子，每人一次；同rank链归组，按组平均权重归一化，再除同组人数。候选本人必计，不能确定伤害或锚点的他人不分走HP；不引入实时DPS或意图预约。预计HP份额由核心伤害转仇恨规则换算，保留拯救、天赋与技能系数；这是预计分配，不能保证绝不OT。

`DpsFsm.cpp → FsmAreaCanAffect()/WarlockSeedThreatSafe()` 在全部合法实际覆盖目标中至少50%过门就允许整次AOE，奇数目标须向上取半数；显式仇恨规则和ranked机制上限、目标禁令、CC仍是硬门。普通ST停火与宠物停手保留，但可尝试通过预算的AOE；仅仇恨停火允许保留已准入的AOE施法／引导，地板、机制、目标失效与救急中断仍生效。FSM、普通动作乘数、机制施法入口及命中端共享新口径，普通波及怪不能被命中端再次逐只吞伤害。离线ASan/UBSan：剩余HP／分摊150、动作门26、FSM／Seed／命中32、加亚莱161执行与42静态检查通过；本地WSL完整依赖构建通过，运行件MD5 `620d1b388890cf60d64289496194c367`。新隔离原生鹰道一次起手，观察到种子成功6次／6宿主、爆炸伤害26行、HP预算实际放行3样本，runner停止点击杀21只、完整CSV含关服尾部22只原生敌人；术士发生一次首死，未接战风暴使者，按180秒无前进终止，故未通过完整清场。首死之前已在非战斗状态发生核心下坠，不能将此次死亡直接归因于新AOE预算；同样不能据此证明新预算已降低OT。其后只修近地坠落、保持全部PB源码和初始输入不变进行第二轮：零角色死亡、停止点原生击杀60、种子18成功／18宿主，完整CSV含尾部51条爆炸伤害、81773伤害；回奉献已有实际可达和入圈样本，但仍因180秒无前进终止，未接战风暴使者。不能宣称完整清场或量化OT减少。两轮测试服均正常关闭，原现役服务未变，本轮没有部署云端。

**2026-11-28 后续精英例外（替代上面“一级暴风雪无条件放行／50%适用于所有普通精英”的初版口径）**：站长新要求所有AOE不能令精英OT。普通非精英保留一级暴风雪放行和剩余HP分摊50%门；原生 `Creature::IsElite()` 的目标逐只硬门，不能用多数普通怪稀释，也不能靠HP尾窗、保护祝福、配置ignore threat绕过。`AttackAction.cpp → AreaDamageThreat()/WaitingForTankThreat()` 用当前自身仇恨加本次完整伤害的预计仇恨，保留原有百分比／坦克领先量／机制上限；伤害预览复用核心系数且不消耗spellmod。原生随机／无仇恨机制沿既有机制口径。一级暴风雪对精英同样受此门，未知伤害效果不当成零伤害放行。FSM、种子范围及共享命中入口执行一致规则。这是技能施放时的保守预计，不能保证其它玩家后续行为、原生仇恨重置或多技能并发后永不OT；离线／构建与原生鹰道验收各自记实，不以公式替代实测。

**总原则**：仇恨**不是越低越好，而是贴着上限跑** —— 理想状态是 boss 倒地那一刻自己刚好接近 OT。
差别只在"腾额度的成本"：成本越低，就越敢贴着跑。

| 职业 | 技能 | 是否占 GCD | CD | 额外收益 | 用法 |
|---|---|---|---|---|---|
| **猎人** | `feign death` 假死 | **不占** | 短 | — | **到线就放**，不用犹豫（成本≈0） |
| **盗贼** | `vanish` 消失 | 占 | 长 | **可接 `garrote` 锁喉**（潜行起手技能 ⇒ 消失本身也变成一段输出） | 快到线时放，**顺手补一发锁喉**；等于"消仇恨 + 打伤害"二合一 |
| **术士** | `soul shatter` 灵魂碎裂 | 占 | 长（每场一次） | — | **压在爆发之前**，把这段的额度腾出来 |
| **暗牧** | `fade` 渐隐 | 占 | 短 | — | 进"每 GCD 收益"比较，到线就放 |
| **法师** | `invisibility` 隐身 | 占（**有读条**） | 中 | — | 成本最高：只在"仇恨已高且接下来能安全读完条"时用；不是紧急手段 |

**推论**：
- 猎人的 `threat_target_ratio` 可以开到最高（0.98+），盗贼次之（消失还倒赚一发锁喉），
  术士要用"预判爆发仇恨"的方式提前交，法师要留出读条时间窗口。
- 所有"消仇恨"都要**释放后校验仇恨真的降了**（假死会失败、消失可能被打断），
  否则会出现"以为清了额度、结果继续超量输出"的二次 OT。






---

### 10. 2026-11-01 讨论定稿（一次写入；与前文冲突时以本节为准）

### 10.1 三条通用修正

**2026-11-11 战斗反馈后续（本地已编译，云端未部署）**：`DpsFsm.cpp → BuildSnapshot()` 只把属于当前目标的连击点交给盗贼/猫德，避免换怪后拿上一目标五星进入终结技失败与等待。`TickRogueMaintain()` 用实际终结技能量成本（剔骨35）替代默认45点囤能；目标≤25%且至少2星时先泄星、不续切割，长战保留五星与切割维护。`TickInner()` 的公共GCD门对坦克保留扫描/切目标/非GCD接怪机会，每项技能仍接受核心冷却校验，读条中不强插技能。`AttackAction.cpp → WaitingForTankThreat()` 固定500/1000/1500领先只作为开场准入；持续仇恨门统一`DpsFsmPolicy.h → TankThreatHolds()`，即DPS达到坦克仇恨的配置百分比才停火，零坦克仇恨仍等待。旧代码同时全程要求固定差值、且百分比方向相反，可能导致精英小怪长时间停火。保留普通prio5、特殊豁免与无坦克/治疗职责规则。

验证：WSL完整构建exit0，MD5 `9cc0002e5b0f727ade098cf0f2a52b63`；生产函数抽取测试通过（短目标2/4星剔骨、35点可放/34点等待、常规攒星及英勇各保护条件），既有policy回归54项通过。本地Hothkick29单目标45秒实际剔骨26865×2、切割×2、邪恶攻击×17、白字67次；该轮目标实际100%血，不能称为低血木桩验收。独立防战Rararni54三怪+竞争者35秒：FSM嘲讽1次、三怪回主坦、死亡0。三坦并发样本共用场地，已排除横向比较；防骑旧角色仍在战斗导致事务拒绝，不能计通过。副本557五人样本未正常起战，不能宣称精英仇恨门已实地全部验收；尚需现场复测实际停火恢复和各坦克响应延迟。英勇实测见§10.4。

1. **火法灼烧的维护阈值按"3 次施法的容错"算**：`scorch_refresh_ms ≈ 3 × 灼烧读条 ≈ 4500~5000ms`（30 秒轴，剩 5 秒开始补）。
   理由是它**是 debuff 不是 DoT**：提前覆盖不吃最后一跳，而一次抵抗就要从 0 重叠 5 层 ⇒ 宁可早补；连续三次全抵抗概率可忽略。
2. **预计战斗时长来自 boss 策略**（数据），FSM 不猜；读不到用 `fight_length_default=180s`。整场只在开场确定一次，仅当实际时长超过估计 1.2 倍时才允许切换到长战斗档。
3. **装备**：四档（100~115 / 115~125 / 125~138 / 138~151）+ 补 slot 14 + 套装按**占比×提升**折分 + 站长取舍表作为否决/兜底。

### 10.2 猫德（Feral）：围绕"能量 tick 相位"的排程
**核心状态不是能量值，而是"距离下一跳回能还有多久"**（能量 2 秒一跳、20 点、受天赋影响）。
```
循环 = 变身（Furor 给 40 能量）→ 在回能第一秒把技能打出去 → 下一跳回能前完成下一次变身
```
| 情况 | 处理 |
|---|---|
| **撕碎（42 能量）** | 差 2 点也要等**两跳**才够 ⇒ **不值得等，直接变身**（变身立刻给 40） |
| **割裂（30 能量）** | 能量接近 30 ⇒ **可以多等一跳**把它打出去（比变身省一次蓝） |
| **节能施法（免费技能）** | 多打这一发会与 2 秒相位**错开** ⇒ **多等一跳对齐**（不是白赚） |
| **裂伤** | 队里有熊坦 ⇒ 熊坦的裂伤已在，**自己不补**；没有 ⇒ 自己补 |
| **变身蓝耗** | 只要"还够一次变身"就继续变；不够就靠法力药水回蓝（`powershift_min_mana` 只作可行性判断） |
| 都不行 | `Hold` 等 tick（记得 `SetFacingToObject`，否则白字 BAD_FACING） |

### 10.3 惩戒骑（Retribution）：**平砍计时驱动**，不是 6 秒周期
**圣印舞是最高优先，高于十字军打击。**
| 项 | 规则 |
|---|---|
| 机制 | 挂**命令**时切**鲜血**（联盟=正义），命令会多留 **0.3~0.4 秒**；平砍若落在窗口内 ⇒ **一刀双印**（约 +10%） |
| 等级 | **命令用 1 级**（平砍触发与等级无关，只影响审判；舞不用它审判 ⇒ 省蓝）；**鲜血用满级** |
| 节奏 | **2 刀 1 舞**（`twist_every_swings=2`）；急速越高舞越密 |
| 优先级 | 圣印舞 > 十字军打击 > 审判 > 奉献/驱邪 |
| 审判禁区 | **绝不在平砍前审判**（会吃掉当前圣印让这刀落空）；放在两次平砍之间，放完立刻补下一轮圣印 |
| 填充 | 奉献：单体 1 级、**翅膀期间满级**；驱邪仅对亡灵/恶魔；蓝紧时最先舍弃它们 |
| 爆发 | 复仇之怒 + 饰品 + 加速药水同步；**≤2 分钟**等嗜血后半段再开，**>2 分钟**开场就开（要第二次） |
| AOE | 3 目标以上奉献优先，但蓝会抽干 ⇒ 蓝紧退回 1 级甚至放弃；神圣愤怒仅亡灵/恶魔 |
| 回蓝 | 智慧审判/祝福、大蓝/黑暗符文、**碰瓷**（吃可预测伤害→被治疗→灵魂协调回蓝）；最后才用智慧圣印替换鲜血 |
| ⚠ 风险 | **触发型急速会打乱平砍计时**（龙脊类）⇒ 舞窗口错位；配装优先固定急速，或触发时把 `twist_every_swings` +1 |
| 定位 | **公认垫底**：做到"舞能触发、十字军/审判不断、奉献按蓝降级"即达标，不投入极限调参 |

### 10.4 萨满：图腾是**给队伍配的**

**2026-11-12 根基专项（本地，未部署）**：艾吉斯556/18473的能力行原 `has_spell=0`，抑制既有根基选择；本地改为1后实战出现8177。38245/43309是可重定向魔法，未设置核心 `Unit.cpp → SelectMagnetTarget()` 排除的能力/禁止重定向/无视免疫标志，恢复萨52实际已学8177。`DpsFsm.cpp → ShDesiredTotem()` 将根基选择扩至准备阶段；`ShTickGroundingProtection()`在即时逃生之后、普通机制动作之前，服从真实15秒类别冷却、已有空气槽、技能tick预算及资源，不打断进行中的治疗。`ShUpdateTotemThreat()`补入40码同实例已知交战victim/队友攻击者，不因Boss暂时不可攻击就丢掉施法能力；不改变攻击资格，不加入未参战怪。`TickSurvivalInstants()`在读条/地板避险持有移动权时允许根基瞬发，保持FSM来源及原生施法路径，不调用停步/追击动作。

原生普通艾吉斯只读快照：0.953秒实际空气槽entry5925、创建法术8177、队友8178光环；9.684秒对法师47变羊结束时图腾死亡，随后光环消失、法师未变羊；54.594秒对恢复萨52同样过程。日志有根基自身消耗法术45317，状态链支持正常吸收，不宣称每次施法都有覆盖。c07样本58.750秒在38197读条仍持续时补出根基，前后spline均101、位置保持安全，未重新发送移动路径；这是安全停下期间的瞬发，不冒称已采到持续跑动中的同帧施法。真实保护函数、已知敌人准入、法术源/终点回归及对应负对照通过；普通最终五人魔爆免伤样本见躲地板章，英雄根基对象/光环有证据，英雄魔爆未覆盖。

静态数据仅更新独立包 `contrib/playerbot-data/tbc` 的避险表（保留原两条火焰新星、加音爆/魔爆四条与break_los）及控制能力表目标行；manifest全65表完整性检查通过，独立临时库两表新建/重复导入、旧结构拒绝、先查列再迁移和再导入均通过。已有避险表缺列才执行该包migrations下的显式ALTER；不得把本地整包角色运行数据复制生产。云端未执行本轮结构或行更新，后续发布必须核对配套数据。


**2026-11-12 英勇/嗜血改为手动请求（取代下段自动触发口径）**：`PlayerbotAI.cpp → HandleCommand()/UpdateAIInternal()`识别同组真人在小队/团队/团长/团队警告频道发出的中文英勇或嗜血字面命令，只排队一次请求，由后续AI更新尝试；耳语、说话、系统及addon语言不接收，分号分隔的普通聊天仍可经既有递归接受，不应描述为整条消息必须唯一字面量。`DpsFsm.cpp` 的原 `ShTickPartyHaste()`及旧萨满轮转、`BurstStrategy.cpp → InitCombatTriggers()`、`ShamanStrategy.cpp → ShamanBoostStrategy::InitCombatTriggers()`中的自动触发入口已撤除；未请求的50次夹具更新无施法尝试。请求服从真实施法入口的拒绝/重试、急救优先、正在施法和技能预算，地图/实例改变、脱战、到期、死亡、离组、请求者离开或已有加速会取消；可在脱战请求并施放，重复有效请求可刷新墙钟期限，更新之间未观察到的离组重进/脱战再进不作独立生命周期识别。

验证证据：`_agent_tmp/manual_haste_20261112/tests/RESULT.md`记录真实生产代码块抽取的**125 checks通过、0失败，4个独立变异全部检出**（不是额外500项功能测试）；覆盖语言递归保持、有效请求、取消、拒绝重试、紧急治疗预测与阈值。组员/法术API、时钟、资源与患者集合为mock，不等于完整模块构建或游戏/SIM实测；真实核心冷却/GCD/控制、LOS/射程、聊天传输及伤害采样仍需原生验收。原始生成夹具、提取hash、运行日志和变异记录保留原位。

**2026-11-11 英勇/嗜血历史验证（自动触发已被上段2026-11-12手动请求取代）**：云端新旧萨满实际都已学2825或32182，问题不在训练。旧`TickShaman()`有两次调用，而当前`TickShamanFsm()`与恢复治疗派发没有对应动作。新增`ShTickPartyHaste()`给元素/增强和恢复共用：已组队、已战斗、非读条且本体没有2825/32182时尝试自己实际学会的阵营技能，遵守原版小队范围/核心GCD与冷却，不新增WLK疲劳机制。恢复萨仍先急救及开场预读，再释放加速，优于普通图腾和维护。生产函数抽取行为测试覆盖两阵营、已有任意加速、未组队、脱战、读条、未学、非萨满及关闭参数。真实恢复萨Kirioa52两人组队、稳定100HP/s承伤35秒样本已记录`[DPSFSM-SH-HASTE] Kirioa cast=heroism`，只1次；该样本不等于元素/增强和部落实地全部验收。当前最新构建信息见§10.1，下文MD5与213断言是前轮图腾验证基线。

**当前实现（2026-11-11）**：`DpsFsm.cpp → ShSyncTotemSlot()` 优先按核心实际图腾对象、`GetCreatedBySpellId()` 与剩余时间修正账本；已观察对象死亡/消失则清账。历史 §10.53 的空槽样本不能推广为“槽位必空”：DBC 中土=1、火=0，元素/战栗都走 `DoSummonTotem()` 登记槽位。未观察到对象时仍保留施法成功账本，兼容旧样本，不能凭一次空槽反复重插。

- 战栗旧代码仍在 `PlayerbotAI.cpp`，但与 FSM 双写土槽；旧代码把任意土图腾当战栗，扫描只含自身攻击者/当前目标，多萨满还共用线程级节流。现删除 raw `CastSpell` 循环，三系统一走 `ShUpdateTotemThreat()` / `ShDesiredTotem()` / `ShTickFearProtection()`。扫描40码交战敌人，保留 `ai_playerbot_cc_creature.has_fear/has_spell`；脱战只允许准备窗口已选目标提供恐惧情报。每bot独立250ms节流，情报每图60秒缓存。
- 战栗提前铺、覆盖普通土图腾与土元素，恐惧读条允许按原指令1秒节流重插，但服从真实GCD/资源/施法检查；只允许中断输出读条，不打断正在进行的治疗。核心不允许恐惧中施放8143，已删除“自身被恐惧/困惑才插”的死分支。战栗实际30码、每3秒解魅惑/恐惧/睡眠，不解困惑/惊骇。`ShTotemNeed()` 对战栗按30码判断走远重铺。
- 土元素：已交战普通怪正在攻击本小队非坦克、其血量≤50%时救场；不拿Boss试嘲讽，不覆盖战栗。火元素：已交战Boss或至少3只交战怪、目标血量>20%、坦克仇恨准入后使用。三系共用，恢复萨常规元素施放仍处在治疗非急救维护阶段。两者只在战斗部署，遵守核心20分钟自身CD和2分钟共享类别CD；未学/冷却时回普通图腾。
- 已在场元素优先保留，不因普通增益维护、准备阶段、走远或临近到期把长CD图腾反复重插/覆盖；战栗需求是土元素保护的例外。根基出现法系威胁时优先空气槽，图腾舞暂退并归零相位。
- 数据来源：`ObjectMgr.cpp → LoadCreatureTemplateSpells()`会从旧表`creature_template_spells`构造默认列表。本地已有5913→8145、15430→33663、15439→32982，后两张法术effect3召15352/15438，召唤链完整；仅查新表`creature_spell_list`为空不能判定缺数据。本次无持久数据库变更、不交付数据SQL。
- 验证：最终集中WSL构建exit0，二进制MD5 `8847a068d7bd910f3e80de9834049fd3`；两份目标源码Windows/WSL逐份SHA256一致，diff --check通过。规划/真实槽位同步151断言+威胁检测62断言（合计213，生产函数抽取、依赖stub、ASan/UBSan）通过，4个变异自检全部检出。最终本地运行：Kirioa52三假人45秒，2894火元素1次，实际Greater Fire Elemental接战；临时已知恐惧情报样本45秒，8143战栗1次且4槽维护稳定，无常驻条件下反复重插。临时情报已撤回；没验证真实恐惧落地后的解除时刻、土元素副本救场或三系全副本实战。云端未改。

| 专精 | 大地 | 火焰 | 水 | 空气 |
|---|---|---|---|---|
| **增强** | 大地之力 | **熔岩**（常规/多目标）/ **灼热**（单体/移动）/ 火元素（Boss 爆发，长 CD） | 法力之泉（特定毒/疾病才净化） | **风怒**；队里已有多名增强时改**空气之怒**；进阶**图腾舞**（风怒 10 秒 → 立刻换风之优雅，两种增益并存） |
| **元素** | 石肤/战栗/地缚（功能性优先，进攻性最低） | **天怒图腾**（3% 命中 + 3% 法爆，法系核心）/ 火元素（极限爆发） | 法力之泉 | **空气之怒**（法术强度）；自保/打断时换**根基** |
| **恢复** | 按队伍需要 | 按队伍需要 | 治疗之泉/法力之泉 | 按队伍需要 |

### 10.5 痛苦术
- **没有"心爆"式 6 秒锚点** ⇒ 不需要时间轮：`DoT 到期续期` + `剩余 GCD 用 暗影箭 填`（**2026-12-05 站长口径：填充技是暗影箭，不是吸取生命**）。
- DoT 上不上，用**每 GCD 收益**判据（剩余跳数 × 单跳 ÷ 占用 GCD > 填充技）。
- 多目标：**优先血多的目标**，同时挂 DoT 的目标数上限 **5**；超过就不再扩、回头集火血最多的。
- 特殊动作：`life tap` = 资源填充；`soul shatter` = 每场一次的消仇恨（爆发前预判着交）；**仇恨贴着上限跑**（`threat_target_ratio≈0.95`，理想是 boss 倒地时刚好接近 OT）。

### 10.6 恶魔术
- 复杂度介于毁灭与痛苦之间：**宠物 + 自身增益维护**是额外负担。
- `Prep`：`fel armor` + 召唤恶魔卫士（未学会则退到小鬼）。
- 循环同毁灭（诅咒/腐蚀 upkeep + 暗影箭），差别在宠物与增益；`kill command` 类只有在宠物体系里有意义（猎人的那套不能直接套）。

### 10.7 暗牧（时间轮，最复杂）
- 沿用前文"GCD 时间轮"：`nextMB / vtExpire / swpExpire`，**心爆 6s = 4 GCD**；DoT **严格到期后再续**，触因有 1.5s 读条要**提前一个 GCD 起手**；两个 DoT 不许同时到期、也不许卡心爆的拍。
- 填充：**灭**（有守卫：自身血量 > `swd_min_self_hp` 或目标能被打死）→ **精神鞭笞**。
- **渐隐（fade）是暗牧的消仇恨填充**（短 CD、占 GCD，进"每 GCD 收益"比较）；暗牧是仇恨大户。
- 多目标：目标数上限 **5**、优先血多；用**每 GCD 收益**判据决定铺不铺。

**2026-11-29 加亚莱输出职责与首次实测中断**：`DpsFsm.cpp → TryEncounterAddFocus()/TickEncounterAddPriority()` 让非幼龙群怪DPS在危险处理后、普通站位及读条/反应等待前转火；近战先选中再追击，远程保留真实射程/LOS。有幼龙时法师/术士先群怪，保留原生放蛋keep和种子；`TryJanalaiHatcherControl()` 在输出距离内经原生准入尝试击晕/减速，控制拒绝不吞掉输出机会。57c7ad14首次单次实战观察37.269秒即SIGSEGV，末次Boss90.676%、十人存活、仅3只幼龙出生、尚无炸弹，不能视为全场通过。原生记录确认奶萨844团刷、奶骑1078优先熊坦185、戒律牧1036优先防骑2138；元素萨对首个非keep孵化者使用frost shock，首左击杀，右侧仍keep，尚无首右释放后击杀耗时样本。

此次崩溃已定位并修复：kernel IP0x1e4efca位于 `TryJanalaiHatcherControl()`，空victim传入 `JanalaiTactics.h → IsHatcher()` 触发读取0x48；控制入口及同批 `TickBossStrategy()` 新门补充目标非空检查。新增空victim与正常仇恨等待夹具在旧实现由ASan/UBSan复现同一空指针，修复后90项生产函数与6项调用顺序检查通过，WSL完整构建MD5 `4529caa83d620282aba706207e8fe401`，本地8086已恢复该版本，十人复活脱战停在副本外。attempt8轮遵守一次开战，修复后当轮未再次开战；该时点尚无修复版完整实战，后续attempt9见下段。证据在 `_agent_tmp/janalai_continue_20261129/attempt8/`、`audit8/`、`fix18/`；崩溃版二进制另存本地backups。

**2026-11-29 attempt9完整实战补充与更正**：同版4529caa8仅开战一次，72.746秒团灭，末次Boss87.534%，未再次崩溃。第一对先杀24504已在左右0/0孵化时完成；累计20只时左右计数10/10、keep仍为23818，直到累计40只、两侧20/20才解除，解除至死亡8.403–9.514秒，撤回“首20后已经解除、仅击杀太慢才放出后20”的解释。全场只出现第一对孵化者，40幼龙生7死33剩，不能把tracker前20/后20当作两轮。单体输出已有仇恨豁免：PossibleAttackTargetsValue.cpp → NoThreatWait()、AttackAction.cpp → ShouldControlThreat()、DpsFsm.cpp → EvalThreat()；本地两个entry无显式仇恨覆盖规则，keep禁杀独立生效；两种孵化者模板Rank均0，精英AOE额外门不适用，普通范围伤害同样豁免仇恨等待。2026-11-29后续蛋源核查已补足原因：先杀者在首只幼龙出生前死亡，第三次孵化施法却同批命中南侧1蛋、北侧2蛋；40个蛋GUID均与数据库坐标对应，左右10/10是真实跨侧孵化，计数未算错。存活孵化者实测停在Y1132，当前42471半径99码覆盖两侧40蛋，原脚本只按蛋entry选取、没有路线侧过滤。已修 boss_janalai.cpp → npc_amanishi_hatcherAI::MovementInform()/CanHatchEgg()/HatchEggs::OnCheckTarget()：在清除移动发生器前保存本趟路线，在随机数量裁剪前仅保留本侧蛋；切侧到达后更新路线，保留原数量递增、施法间隔、计数及单侧20只解除条件。生产AI/法术类夹具在旧代码复现跨侧，修复后ASan/UBSan回归通过，本地WSL完整构建7c52b92eefa866983c2f7f8a115b6be1、同步回读changed0；fix19实现轮0次开战，彼时运行件仍4529caa8；后续attempt10已切到7c52b92e单次复测，见下段。侧过滤修复未处理提前停在非数据库终点的移动链路。详见 _agent_tmp/janalai_continue_20261129/fix19/RESULT.md。10名玩家共11次死亡（吐息3、幼龙近战7、幼龙43299一次）；844实际为奶萨/rsham，旧称奶德更正，21169自我复活及其后20%血量存活采样确认第二次死亡，不能去重。术士在首只幼龙出生前即被吐息点名击杀。炸弹42630直接致死0、逃生失败/路径拒绝0，仅为本场记录，不称全场通过。终态封存后独立清理，十人存活脱战场外，PID419/8086及运行MD5保持。本轮未改生产逻辑、未编译/重启或再次开战；证据入口 _agent_tmp/janalai_continue_20261129/attempt9/RESULT.md 与 audit9/。

**2026-11-29 attempt10及后续移动核查**：7c52b92e仅一次开战，55.998秒团灭，Boss86.764%，只出现第一对孵化者，40幼龙生3死37剩。应先杀的24504/9000369在召唤后首条采样至团灭前最后采样（35.612–79.842秒）的850条逐团员记录中，均停在(-76.907,1156.127,5.267)，LOS均0、HP6986未降；首次采样距召唤约0.49秒。未观测首条采样前，不能据此断言召唤后每一刻都不可见。24504的召唤记录约2.8秒后出现左侧首只幼龙记录，施法孵化者按本场版本的选蛋逻辑推断为24504，见12月14日复核。23818正常到右侧数据库终点，解除keep后获得转火但团灭仍2324血。十人十死，CSV漏最后奶萨死亡，原生补齐；首死前37幼龙中19打牧师、仅2打防骑，最高级奉献虽命中37只仍未接稳。本场无炸弹生成，不能验收炸弹逃生；终态后独立清理，十人存活脱战场外，PID1455/8086、运行MD5保持。后续问题核查0次开战、未改生产代码：历史attempt5/7能到平台，attempt9停Y1132、attempt10一只停场外；fix17全树构建已带入同期通用身体碰撞改动，不能把源码提交未包含该改动等同运行件未包含。第10场运行件的MovementCollision.h → IsServerDrivenMover()/ChecksMovementCollision()/MovementSegmentClear()覆盖服务器控制bot和NPC，排除真人及飞行等不适用状态；仅bot清除CAN_FLY的改动不能代表整个身体碰撞检查只影响bot。真实VMAP/Detour离线用本场坐标、DB路点与DB/DBC模型尺寸复现：15条过滤组合路径均有完整走廊，attempt9停点下一段旧射线通过、新身体检查fraction0.930460155阻挡，左侧第二路点段对应0.728226244；出生点附近64方向旧新均通过，未证明原地身体重叠。WaypointMovementGenerator.cpp → Update()/OnArrived()把Finalized当作到达，而碰撞中断同样设置Finalized；孵化者MovementInform()据末路点回调开始孵蛋，存在失败/中断误报到达的明确通路。离线未完整执行owner-based PathFinder，也没有当场NPC精确样条/Launch拒绝日志，不冒充实战根因逐段确证；该轮曾要求修复不做地图/NPC豁免；2026-11-29 后续站长明确取消普通NPC身体碰撞检查，此口径已由下述fix20替代，bot仍保留身体检查。完整报告及原始证据在 _agent_tmp/janalai_continue_20261129/attempt10/RESULT.md、audit10/。

**2026-11-29 fix20 / attempt11 / fix21（通用奉献优先）**：按站长明确指令，MovementCollision.h → ChecksMovementCollision()仅对服务器bot玩家启用身体碰撞检查，普通NPC地面/游泳移动跳过该检查，IsServerDrivenMover()及其他寻路语义未改，无地图白名单。生产门回归开启PB为28用例1158断言、核心无PB为20用例1115断言，旧门负对照失败；WSL完整构建d64e68a7后只跑一次attempt11，179.056秒团灭、Boss65.379%。两对孵化者均回到平台并全部死亡，无第三对；首对先杀一只发生在孵化前，保留者右20左0后解除，解除至死6.694–7.799秒；第二对保留者解除至死8.449–9.577秒，仍不能称“到射程立即击杀”验收通过。40幼龙首批20全死、次批死8余12。冰法首死时4只幼龙对冰法仇恨1372、防骑548–961，曾被防骑持有后丢失，属于实质OT；奶萨首死时末4只幼龙满血，骑163/萨361、骑未造成伤害且未曾正仇恨持有，属于接怪尚未建立足够仇恨。防骑随后在剩余15只均攻击自己时阵亡，不能等同未接住。两波满级奉献分别250/319次伤害、覆盖各20只，覆盖过不等于持续拉稳；WL保护实际触发。十人十死；炸弹直接致死0，但仍有3次movepath-no-spline及44次bot路径身体碰撞拒绝，不验收逃生100%。封存终态后独立清理十人存活脱战场外，PID2317/8086/d64e保持。后续按站长“第一只入圈就奉献、优先于其他技能”的通用口径，DpsFsm.cpp → PalConsecrationWorth()把旁侧交战怪门槛2改1；提取PalConsecrate()供PalMaintain()和TickSurvivalInstants()共用，在地板危险移动之后、保护/救场/嘲讽/Boss维护之前争取第一可用施法机会，保留原生GCD/CD/消耗/完整AOE准入，保留既有幼龙两波蓝量策略及收集坦不打Boss普通循环。生产函数离线74动态+5静态通过，恢复两怪门槛及移除提前调用的负对照分别失败3/1项；地板优先27断言及负对照通过；WSL完整构建82d77b2bd4828f46eebe17ce83529d68通过，14个相关C++源前后未变。fix21仅离线及编译，本轮实战额度已用，不再追加开战，新优先级尚未游戏验收。详报 _agent_tmp/janalai_continue_20261129/attempt11/RESULT.md、audit11/、fix21/RESULT.md。

**2026-11-29 attempt12 / fix22（累计10只入圈、按血量选AOE中心）**：fix21运行件82d77b2b只开战一次，175.063秒团灭，Boss剩69.332%。两对孵化者全部死亡，无第三对；保留者解除至死第一波6.780–7.832秒、第二波5.796–6.805秒，立即击杀目标仍未通过。40幼龙首波20全死、次波死5余15。第一波术士首死前7只打术士，其中4只曾由防骑正仇恨持有后丢失，3只尚未建立持有；不能把7只全部称为实质OT。第二波防骑在剩余18只均打自己时死亡，属于持有状态阵亡。奶萨释放复生后再死，原生合计10人11死；炸弹直接致死0，但奶骑仍有3次no-candidate，不能验收逃生100%。终态先封存后清理，10人存活脱战场外，PID3658/8086/82d77b2b保持。两颗种子实际中心9000377、9000375，未观察到覆盖旧种子；二者开始均早于累计第10只中心距离≤8码的保守快照时刻，不能把该快照时间当作完整原生命中范围。按站长最新口径，DpsFsm.cpp → JanalaiAoeReady()/ResetJanalaiAoeEntries()以收集坦共享内存按原生IsWithinDistInMap及pal_cons_radius（默认8码）累计不同幼龙GUID，默认第10只才允许伤害AOE；同波死亡/离圈不回关，下波、换实例或脱战重置。PalConsecrate()持续观察入圈且坦克不受该门槛限制，仍从第一只入圈争取奉献；FsmAreaCanAffect()/WarlockSeedThreatSafe()/JanalaiSeedTarget()/TryEncounterAddAoe()接同一门禁。JanalaiSeedPreferred()既有剩余血量优先及自身种子排除保留；TryThreatAllowedAoe()通用候选先按当前剩余血量、再按覆盖数排序，不按地图限制，不新增掉血速度或弹道寿命推算。离线与编译证据见 _agent_tmp/janalai_continue_20261129/fix22/health_only/；该阶段仅编译，2026-11-29 已由下述attempt13实测结果更新。attempt12原始及审计在attempt12/、audit12/。

**2026-11-29 attempt13（fix22原生全场）**：使用17683b65000d0a36e44d5b3a0dd11ec7，原本地8086正常重启后仅一次原生开战，390.108秒击杀Boss，结束8人存活。两波各20只全部原生死亡，首波清完0人死亡，第二波清完已有冰法1死；术士、防骑均存活。两波第10只入圈原生ms分别117061/196965，首波第一颗种子117890，门槛后才出现伤害AOE；坦克奉献不等10只。两对4名孵化者全部死亡，无第三对；保留者解除至死第一波6.751–7.818秒、第二波7.537–8.674秒，立即击杀口径尚未通过。2次玩家死亡与CSV/原生一致：冰法先承受幼龙近战、末状态14.8%血后Boss43140致命，末幼龙快照19只中16看防骑、2看冰法、1看奶骑；该2只曾由防骑持有，但末帧防骑575.691仍高于冰法490.470，不据单帧差值判定整段OT。奶骑后期在(-33.22,1180.32)死于43114火墙，死前危险/unsafe均0。炸弹42630直接致死0，仍有元素萨6次no-candidate，安全终点判定全部失败且未进入寻路，不称逃生通过。种子27243共14起手、8完成、7个完成宿主；27285实际伤害64行73425。原生连续同中心起手5对；本地现行spell_template确认27243弹速28，JanalaiSeedTarget()/WarlockSeedThreatSafe()只排除已生效的自身种子，飞行期尚无光环时可再次选同中心；本场无光环应用/移除轨迹，不能把重复起手等同已证覆盖，也不能验收防覆盖完成。314871行原生证据先封存后清理，10人存活脱战场外，PID5521/8086/17683b65保持；无第二次开战或生产代码改动。详报 _agent_tmp/janalai_continue_20261129/attempt13/RESULT.md、audit13/final_analysis.json。

**2026-12-14 复核第10场孵化者移动与首杀。** 850行来自85次实时服务器对象采样，每次覆盖10名团员。35.612–79.842秒各采样点中，24504/9000369坐标均为(-76.907,1156.127,5.267)，血量6986，团员对它的LOS均为0。首条采样距召唤记录0.491秒。37.929秒原生流记录龙鹰蛋以42493生成首只幼龙9000370，随后实例左侧孵化数为1、右侧为0。2.808秒取两条召唤日志的采集时间差。24504的侧别和该运行件的选蛋逻辑指向它触发首孵，日志直接记录到的生成者是龙鹰蛋。

旧版 `WaypointMovementGenerator.cpp → SendNextWayPointPath()` 拼接多个路点后 `MoveSplineInit.cpp → Launch()` 校验整段路线，后方路段受阻即可拒绝起步。离线重建的左侧第二路点段触发身体碰撞。旧版 `Stop()` 把样条设为结束，`WaypointMovementGenerator.cpp → Update()` 可把结束误当到达并推进节点。`boss_janalai.cpp → npc_amanishi_hatcherAI::MovementInform()` 收到末路点回调后启动1秒孵化计时。该链路可以解释原地停留同时出现左侧幼龙。原日志缺24504的样条、路点回调和施法命中回执，无法确认当场拒绝的是哪段样条。

当前源码已包含 `83f6cf1e`，普通NPC正常移动跳过PlayerBot的身体扫掠，导航校验仍生效。`TargetedMovementGenerator.cpp → FollowMovementGenerator::IsUnstuckAllowed()` 限定主人跟随脱困，脱困重定位另做身体扫掠。`a2fe1bff4` 让通用路点按样条结束原因处理，阻挡和中断均不触发到达，路径前缀只报告实际跨过的节点。第11场使用fix20运行件，孵化者到达平台，首对24504在第一只幼龙出现前被击杀。第11、13场首样本同为LOS=0，分别约3.18秒、2.12秒后采到LOS=1，随后转火并在首孵前击杀。`DpsFsm.cpp → TryEncounterAddFocus()` 有开局遮挡后重新取得首杀优先级的夹具。11月30日公共移动离线夹具81项通过，本轮核对当前代码并重新提取夹具，未重新编译执行或开战。原始采样见 `_agent_tmp/janalai_continue_20261129/` 的 `audit10`、`audit11`、`audit13`，原生行复核见 `_agent_tmp/zulaman_rally_20261214/attempt10_native_audit.md`。

**2026-12-05 加亚莱卡住与全图查询修正：** `JanalaiBombGrid.h → Tick()` 在非炸弹阶段原来每 tick 释放 BossMechanic，误停共享所有者的普通带位；改为只释放实际参与炸弹格点且 spline 仍匹配的成员，一次释放后删除记录，保留后来替换的路线。`JanalaiTactics.h → ArenaCreatures()` 用舞台中心60码已加载Cell查询替代 Firewalls/Hatchlings/WarlockWork/CollectorRecovering 四处全图怪物遍历；`DpsFsm.cpp → TryEncounterAddFocus()` 的加亚莱分支复用该查询，保留每 tick 当前目标重评分。术士AOE默认15来自2026-12-01的620c1338，本轮未改，其他职业默认10。控制器585、AOE305及静态51、阵型1204、战术87、孵化者90及接线6离线检查通过；旧控制器负对照检出误停。FixedPack旧/新同样3项失败，LooseRecovery旧/新同样提取签名漂移，未冒称全绿。最终WSL整服编译成功、同步零差异，完整MD5 `f8c9cbc17976d8af1a8f3dee4059067b`；无本轮原生Boss战斗或CPU基准，不能据离线检查宣称游戏卡顿已消失。证据位于工作区 `_agent_tmp/stuck_audit_20261205/`；格鲁尔后续修改单独暂存，未进入该产物。

**2026-12-05 增量炸弹与固定火墙缓存：** `JanalaiBombGrid.h → Update()` 原来已有炸弹GUID去重，本次进一步跳过已排除格点；每波开始缓存实际爆炸半径加团队最大角色体积及1码阈值，旧炸弹不重复读坐标或排格。固定火墙首次观测后缓存边界/火墙圆的格点掩码，跨炸弹波复用；角色体积阈值变大时重建，已验证不可达点跨波保持排除。仅查询舞台60码已加载格子，不扫描全地图。生产控制器1270项离线检查通过，覆盖稳定tick不重读旧炸弹/火墙、新炸弹单调排除、跨波固定边界及不可达点保持；世界、法术和导航是显式替身，未新增加亚莱实战或CPU基准。包含这项改动及格鲁尔恢复的最新整服MD5为 `0a30ed751d8585077b65b317c947309b`，先前独立加亚莱发布队列产物不变。

**2026-12-05 公共开怪职责补齐战前查询：** 云端20:29只读快照仍为PID61504、MD5 `3a759e0b6d23eb5fb48ae859337774e0`，此前修复尚在零真人队列，6真人在线未临时重启。instance5日志中20:26:35防骑Astalmar对23578发起飞盾开怪，20:26:37成功，熊Elyndria在20:26:43才收到另一条开怪请求。`TankPullOrders.h → Assign()` 原先先要求 `HasAssignedOwner()` 才读取公共职责，而后者通常只认可已建立的战斗运行态，战前就位分配被跳过，退回最近坦克。现统一在战前直接查询 `EncounterGroupRuntime.cpp → PlannedOwner()`，所有Boss的pull/push复用这条公共分配路径，已有职责优先于距离及旧订单；加亚莱未覆盖时复用原有 `JanalaiTactics.h → AssignTanks()`，不另写一套职业排序。同一聊天ID去重、授权、距离与控制条件保留。

272项生产分配/命令回归及10个负对照通过；还原旧战斗运行态前置门时，新用例明确出现4项抢错坦克失败。覆盖战前无运行态、广播两种送达顺序、近处防骑队长与远处熊、同命令只起手一次，世界/就位快照和施法执行仍是显式替身。该云端战斗在20:27:39和20:28:09实际进入炸弹格点分支，首波有4名bot路径blocked、两人死于42630，不能说全部战斗策略从未运行。站长报告熊开怪后仍不就位，与旧版非炸弹tick误释放公共BossMechanic所有权的已确认缺陷吻合；本场缺移动所有权轨迹，尚不能断言这是全部原因。前述成员/spline匹配后才释放的修复保留，线上改善待修复产物生效后核验，不用离线回归冒称已就位。

**2026-12-05 双坦分流回归修正：** 站长指出此前双坦分工改动可能导致Boss战走位退化。追溯 `0661699d` 后，`TankSplit.h → PullOwner()` 将手动开怪登记作为持续目标归属；`Decide()/AllowsPullAttack()` 先处理这个独占归属，再处理战斗职责，只有格鲁尔写了专门提前分支。明确后果是战斗已指定另一坦克或共同坦克时，仍可能被旧开怪归属拒绝；`DpsFsm.cpp → TankApproach()/TickTankFsm()` 会因此拒绝靠近或清空目标。现把既有 `HasAssignedOwner()/Owner()` 提到公共优先级，去掉格鲁尔专用判断；未分配战斗职责的普通怪继续遵守单坦开怪归属，未移除分流或另写走位器。276项生产函数离线检查与12个负对照通过；撤回职责优先和撤回追击准入分别触发4、5项失败，覆盖共同坦克、换坦后旧开怪者停手及新坦克保留目标。该冲突有源码和回归证据，但本场云端日志未记录完整职责/移动轨迹，不据此宣称它单独解释全部加亚莱不就位或坦克重合现象；也未新增加亚莱实战。

**2026-12-18 加亚莱炸弹阶段常规治疗、格点锁与孵化者集火调度：** `DpsFsm.cpp → TickSurvival()` 的 `janalai::bombgrid::Tick()` 接管分支在 `TickSurvivalInstants()` 后调用内部 `TickStationaryEncounterHealingOwned(ai, true)`；该 helper 让已持有安全点且站定的治疗者继续走普通 HealCore，移动、失效控制、已出技能仍拒绝；原有一参公共 `TickStationaryEncounterHealing(PlayerbotAI*)` 符号保留并仍只走 Gruul `OwnsPosition()` 门槛。`janalai.cpp → bombgrid::Tick()/Update()` 把全局 `states` 单锁改为按实例 `Holder`（`std::shared_ptr` + 每实例 `std::mutex`），registry 锁只覆盖短暂查找/周期清理；`Update()` 格点校验与 `Tick()` 每 bot 两候选路线的 `PathFinder` 均移到 `lock.unlock()` 后执行、回锁后提交。`EncounterPositioning.h → MechanicFixedBossPoint()` 的主坦炸弹检测由 `GetObjectsStore()` 全图遍历改为 `janalai::ArenaCreatures()` 60码已加载 Cell 查询。孵化者方面，`PlayerbotAI.cpp → dpsfsm::Update()` 在 `TickBossStrategy()` 与 ZA `TickSurvival()` 之前调用新增的 `DpsFsm.cpp → TickEncounterAddFocus()`，`BotMem::encounterFocusChecked` 每更新重置；`TickEncounterAddPriority()` 仍在生存之后走控制施法。源码控制流确认旧顺序的抢占来源：未瞄准孵化者时 `PositionActive()` 维持普通站位，`MoveToPartySlotAction` 在向槽位移动时返回 `HoldRotation`（`positionSlotConsumed` → `consumesTick`），`TickBossStrategy()` 因此可提前返回；炸弹格点也每 tick 让 `TickSurvival()` 返回。焦点选择此前在这些情况下被跳过；未用副本实战测量。验证：从生产函数抽取的孵化者优先级夹具 ASan/UBSan 609 项、炸弹阶段常规治疗夹具 15 项、源码调度/锁范围检查 27 项通过；世界、施法、寻路为显式替身。Windows x64 Release mangosd 构建退出 0，MD5 `26CB4E64D17C4CDC93EFDE54D2C2D12D`；WSL Ubuntu-20.04 `/root/nb-build` 构建退出 0，MD5 `5a96f81937e36d4977f5cc0028ad59fd`；源码镜像复核 changed=0。本轮未执行副本实战、未做 CPU 基准，未部署云端，不能宣称实战卡顿或击杀结果已改变。证据在 `_agent_tmp/janalai_dispatch_20261218/`。

**2026-12-24 加亚莱（替代 12 月 18 日及以前的冲突口径）：** `janalai.cpp → HatcherDuty()/ReleasedHatcher()` 保留放蛋者，另一只由全团协助击杀。法师和术士有幼龙时优先处理幼龙；坦克、治疗不为协助而离岗。`DpsFsm.cpp → TickJanalaiWarlockRecovery()` 在还有后续孵化的空档按安全血线分流补满，不占满蓝输出帧。收怪防骑在 `PalProtSeal()/PalMaintain()/TickCollectorManaRecovery()` 统一智慧圣印；无幼龙时暂停奉献和常规神盾维护，智慧审判后补印平砍。一级暴风雪减速不等伤害群攻的 10/15 只入圈门槛；伤害群攻另逐只核对当前持有与仇恨，不再仅凭曾有正仇恨放行。

`PlayerbotAI.cpp → UpdateAI()` 的加亚莱生存处理提前到普通站位前；`janalai.cpp → bombgrid::Tick()/Update()` 观察投掷与炸弹光环，在投掷期间即可移动，新炸弹覆盖原点时重新选位，成员未到位不结束全团预警。不使用 Boss AI 内部倒计时。离线策略及网格夹具通过；世界、法术和路径为替身，未实战验证。

**2026-12-06 公共意外开怪职责与500ms寻路节拍：** `EncounterGroupRuntime.cpp → EnsureCombatReady()` 在确认为队内实际接战的Boss后临时建立职责，复用格鲁尔、议会及通用队伍规划；有效正式计划继续复用，战斗中冻结、脱战失效，不在战斗中换装或重启倒数。每队250ms探测，查询仅用已知GUID、队友交战对象及局部120码Cell，不做全图怪物遍历。生产函数54场景228断言通过，世界与导航为显式替身。

同进程12秒CPU采样561条、无丢失，298条经过公共站位路径检查；含其他地图，不能全部归给格鲁尔。`MovementPlanningTick.h → Cadence::Begin()` 给每个bot独立500ms规划帧，`PlayerbotAI.cpp → UpdateAI()`接入，公共站位/主动移动/危险区逃离及格鲁尔规划延期到下一帧；技能、治疗、仇恨和已接受样条继续原调度，熊坦击飞回冲即时放行。没有在核心PathFinder统一拒绝所有调用，也没有限制单轮候选数，仍可能发生单轮长帧。

实际生产站位函数100次10ms请求仅2次路径计算；危险路径270、格鲁尔路线53、回冲31、近战施法仲裁24项通过。完整旧Nearby夹具仍在原有unknown-patrol断言失败，旧MeleeTargetEscape抽取签名漂移，未宣称全套通过。最终WSL整服构建成功，3027输入稳定且最终二进制包含新增节拍符号，full MD5 `5ca1b3a66a4cd283bbe95f332c7cc919`。构建目录曾被旧程序覆盖，已强制重新链接后保存固定产物；make退出0和较新mtime不能单独代替产物身份验收。未新增加亚莱/格鲁尔实战，不能宣称卡顿或死亡问题已消失。原始数据见工作区 `_agent_tmp/gruul_emergency_plan_20261205/`。

**2026-12-06 门努危险源与目标SQL：** 站长明确授权本次门努目标优先级更改。三种可击杀图腾18176/18177/20208设prio5/ignore29，原生免死的新星18179设prio0/ignore3；只覆盖这4项的两字段，保留已有source/reason和所有其他目标。配套危险源表用既有注册、半径与角色位接口，不新增躲避执行器。两份SQL在本地实际应用及复跑幂等，真实危险源缓存头文件10项离线检查通过。云端已先备份，再执行静态秒级写入，原274条中只有18176的ignore由0变29，新增18177/20208；18179原0/3保持，其他既有目标逐字段未变。缓存按5秒/300秒自行刷新，无reload；没有门努原生实战验收。

**2026-12-12 门努云端实战复核。** 奴隶围栏实例 12 在 16:07:45 发生新星命中。治疗 bot 爆炸前在同一坐标写出 85 条 `bm_dodge`。在该战运行版本中，`DungeonActions.cpp → MoveAwayFromHazard::Execute()` 在距图腾约 18 码的单圈找落点。`BotMovementPrimitives.h → MoveAlongPath()` 调用 `PullbackSafety.cpp → PathAllowed()` 时，未进入战斗的 72 级图腾仍被纳入 70 级 bot 的引怪检查。图腾的基础侦测距离 18 码，加 2 码等级差和 1 码余量，得到 21 码障碍，覆盖逃生落点。

战斗包显示图腾命中后进入战斗并在原地保持约 1.4 秒，治疗、坦克、法师分别在命中后 195、197、702 毫秒开始向外移动。用云端六块导航网格离线回放，三个站位在约 18 码处各有 24 个连通落点，启用生产 `PullbackSafety.h → Clear()` 后全部因 18179 的 `idle-endpoint` 拒绝。云端逐阶段日志未启用，此门槛由上线源码、包时序和离线回放定位。地缚光环提前约 4 秒从坦克和法师身上消失，治疗未受到该光环影响。本次仅做排查。

**2026-12-12 修复门努新星逃生准入。** `PullbackSafety.cpp → NeedsAggroClearance()` 识别原生被动图腾及其被动 AI，将这类未接战图腾的移动约束交给既有法术危险圈。31991 召唤的 18179 符合这两个条件，33132 的危险圈继续由 `AoeValues.cpp → RegisterHostileAoeHazards()` 登记。回归复现了旧版对 18 码落点的拒绝，并覆盖修复后的被动图腾、主动图腾、普通敌人和既有目标标记。用云端网格和实战三个站位离线回放，18 码处每个站位的 24 个落点均通过引怪检查。本地 WSL 用构建树参数编译通过 `PullbackSafety.cpp`，验证范围为单文件编译及离线回归。

### 10.8 实现顺序（2026-11-01 定）
1. **火法**（无新能力，复用 FillCand/rank/时间轴）
2. **惩戒骑**（新能力：平砍计时 + 圣印舞窗口）
3. **萨满三系**（新能力：图腾自记账 + 图腾舞）
4. **痛苦术 / 恶魔术**（复用毁灭术 + 每 GCD 收益）
5. **暗牧**（时间轮，最复杂，最后）
低优先：惩戒骑不做极限调参（见 10.3 定位）。
---

### 11. 治疗 FSM（2026-11-01 站长确认三项：预读 ✓ 降级 ✓ 职责分配 ✓）

> 目标**不是更高 HPS**，而是 **更低的溢出 + 更省蓝 + 更稳的驱散 + 更少死亡**。
> 经典引擎的"给血最少的加血"HPS 不差，差在：溢出高、不挑等级、驱散被淹没。

### 11.1 状态
```
Idle → Prep(自身 buff/油)
  → Emergency(坦克 < 50% 先于其他队员 < 50%；自然迅捷仅限坦克)
  → Dispel   (普通驱散让位于当前救急)
  → Tank     (主坦维护：预读 / HoT / 续盾)
  → Raid     (团队补血，选血最少的)
  → Recover  (蓝 < recover_mana，只放最省的)
```

### 11.2 三个已确认的核心能力
| 能力 | 做法 |
|---|---|
| **预读（pre-cast）** | 用目标**最近 N 秒的受伤速率**外推：`预计落地时血量 = hp - rate × castTime`；若落地时会低于阈值 ⇒ **现在起手**，让它正好在伤害到达时落地。速率用滑动窗口（`heal_rate_window_ms` 默认 3000）估算，读不到就退化为"掉血才加" |
| **治疗术降级（rank）** | 按缺口选等级：从**最小的能覆盖缺口的等级**开始往上试（超大缺口才用顶级）；用 `SpellIdAtRank` + 每等级的实际治疗量（`spell_template` 的 EffectBasePoints × 系数）。参数 `rank_safety`（默认 1.0，留多少余量） |
| **职责分配** | 2026-12-07 替代原三治疗分工口径：消费现有 `heal_role`（0自动、1坦克、2团队、3驱散）和场景显式分配；同战斗组至少两名可用机器人治疗时，自动留一名看团，其余固定主刷分配的存活坦克；低蓝主刷按现有 `recover_mana` 阈值交接。显式患者名单与驱散职责不参与自动交接。旧 `ai_playerbot_heal_assignment` 表不作为实现依据。 |

2026-11-29 加亚莱续测后的治疗分工（通用默认设置，十人三治疗夹具42项通过）：`DpsFsm.cpp → HealDutyFor()/HealCollectTargets()/HealPrioritizeTanks()` 把实际职责用于目标排序、开场照看对象、HoT 和直疗分支。当前十人队由奶萨844主看大团、奶骑1078优先看熊坦185、戒律牧1036优先看防骑2138；保留急救互补、射程/LOS、原血线和蓝量规则，不按地图限制。`ReactionEngine.cpp → CancelReaction()` 只清理名为 `use bandage` 的动作，`PlayerbotAI.cpp → dpsfsm::Update()` 在满血绷带取消后同时释放八秒动作等待，保留无关反应/事件。相关源码夹具检查通过，attempt8短窗已记录三项治疗分工及多目标治疗；该场服务器空目标崩溃中断，满血绷带与全场存活仍未验收；上一场7383ef0b清完40只幼龙前已有4人阵亡，不能称全员通过。完整证据保留 `_agent_tmp/janalai_continue_20261129/RESULT.md`。

**2026-12-07 通用治疗优先级与低蓝交接（替代上段的急救互补及原血线口径）**：`DpsFsm.cpp → HealAssignedDutyFor()/HealDutyFor()` 按当前战斗组分配职责；主刷仅治疗自己负责的坦克。看团治疗的顺序统一为：**坦克救急（血量严格低于50%）→其他队员救急（严格低于50%）→坦克常规治疗→其他常规治疗**；同档按当前血量选择，宠物不占玩家救急档。`HealCollectTargets()/HealPrioritizeTanks()/HealLowestCurrent()/DiscMostLethal()/HealRescueOther()/HealInstantMayPreempt()` 使用同一顺序，HoT 与直疗只消费当前最高档患者；驱散和正在读条的覆盖判断保留原始患者集合。夜之魇地面副坦继续按普通队员处理，由既有阶段分类决定，不再另加地面专属救急优先级。

主刷蓝量**低于其自身 `recover_mana`**（默认20%）时，交给同一战斗组内蓝量达到自身恢复阈值的治疗：优先蓝量最高、同蓝量按GUID稳定选择；负责另一坦克的主刷不能被挪用，原主刷转看团。没有合格接替者时不虚构交接；原主刷恢复到阈值后回归原分工。`HealEmergencyCooldown()` 限制奶萨/奶德自然迅捷只为坦克启用和兑现；`HealPrioritizeTanks()` 在增益存续时仍只选坦克，阻止下一tick改刷队员或宠物消耗迅捷。自然迅捷原有20%启用血线、真实冷却、蓝耗、形态和施法准入继续生效；50%救急不表示立即交所有大技能。

**2026-12-21 团本本体坦克与急救（替代上文先留一名团刷的自动分工和自然迅捷 20% 线）**

- `DpsFsm.cpp → HealAssignedDutyFor() / HealDutyFor()` 排除 GM 观察者。团本自动分工按实际承受首领攻击的坦克分配，每人优先两名独立主刷。海度斯把准备阶段锁定的冰熊、自然熊都计入，六治疗时双熊各二、防骑一、团刷一。人手不足优先当前接怪者。既有固定分工、显式团刷和驱散保留。低蓝交接不能把同一坦克的另一名主刷算成替补。
- 2026-12-31 替代原先只按坦克血线尝试压制和圣疗的规则。DpsFsm.cpp → HealEmergencyCooldown() 保留痛苦压制 50% 与圣疗 loh_save_hp（默认 25%）门槛，另按受救者未来 1200 ms 的危险和队友治疗到达时间决定是否使用。自然迅捷、普通直接治疗与防骑专用坦克生存流程沿用原条件。仍受技能可用性、公共冷却、读条保护及清仇恨停疗约束。
- `BossBurstControl.h → CheckCast()` 将海度斯防骑回蓝窗口内的审判按辅助技能检查。智慧圣印和已有审判仍由 `DpsFsm.cpp → AllowsCollectorRecoverySpell()` 检查，保留控场、主坦仇恨及换相限制。
- 改前 128 档实战中，观察者占两名主刷，自然熊只有一名。112.5 秒自然熊先死，第一波小怪已清完。同日复测确认双熊各两名主刷，防骑和团刷各一名。第 13.26 秒冰熊收到压制，两名萨满同时使用自然迅捷。第四波首次减员，本体最后剩 30.18%。本体 15 次审判没有触发智慧审判。
- 同日补正审判放行范围。`Paladin.cpp → spell_judgement` 消耗圣印后另施放 27164，仍经施法入口检查。`BossBurstControl.h → CheckCast()` 在同一回蓝窗口放行 20271 和 27164。双端编译及离线条件检查通过，随后海度斯实测本体智慧审判生效 4 次，全场含小怪共观测到 509 次玩家智慧审判回蓝。防骑按整波存活小怪判断是否续奉献，每只均由同组坦克持有且领先至少 1000 时停手，全部清完才转入本体回蓝。

**2026-12-27 团队自动治疗与心控救援**

本节替代 11 月 29 日、12 月 7 日和 12 月 21 日关于团本默认分配固定看坦人数的规则。特定首领的治疗任务和手动指定的患者名单继续生效。

- `DpsFsm.cpp → HealAssignedDutyFor() / HealDutyFor()` 按副本容量判断团本规模，观察者人数不影响分工。10 人团和普通 25 人团的治疗共同照看全团。25 人团只有首领机制明确要求的分组、专人看护或换坦任务保留专门分配。
- `DpsFsm.cpp → BalanceRaidHealing() / HealPrioritizeTanks()` 在射程、视线和分组允许的患者中选人。自动治疗可以让出已有其他机器人单体直疗将在 1.5 秒内补足的普通缺口。每次决策重新检查，保留危急患者。血量低于 50% 的队员优先于日常坦克维护，同时濒危时优先抢救坦克。其他人濒危时，开着圣盾术的低血量队员暂时让位。
- `DpsFsm.cpp → ExecuteHealing() / TickHealHot()` 在普通首领战中将自动团刷的起治线提高到 90%。直疗按补至满血的实际缺口选择等级。山鹰阶段沿用反伤专门策略。
- `DpsFsm.cpp → TryDispelCharmedMember() / TryCharmedMemberControl()` 让有能力的队员在技能可用、目标合法时尝试驱散魔法心控。若心控仍在，保留无伤控制。牧师驱散魔法和恶魔猎犬吞噬魔法可用于敌对目标，萨满净化术要求敌对，圣骑士清洁术要求友方。所有专精都按可用技能判断，安全时优先于常规驱散和输出，治疗先救急。敌对心控只放行能解除当前魅惑的技能。奥术射击从 6 级开始有魔法驱散效果，优先用已学会的最低可驱散等级。带伤害的奥术射击、盾牌猛击只在目标血量高于 50%、没有易破控制且无人正在对目标读长控时放行。法术偷取不能解除负面魅惑，宁神射击只解激怒。敌对驱散也可能移除队友增益，验收须看实际移除的光环。
- `DpsFsm.cpp → TryFriendlyControlDispel() / TryPartyDispel()` 按友方当前实际生效的控制光环匹配魔法、疾病、毒药、诅咒等类别。优先解除恐惧、昏迷、沉默、定身、减速、变形等控制，沿用禁驱散规则和祖尔金群体驱散预留。治疗有急救任务时先救急。

**2026-12-21 公共接怪和在途仇恨（替代只按开怪目标和换坦身份判定的口径）**

- **2026-12-29 更新**。旧的“首领及其直接召唤物都可能触发全团等接怪”已由 `EncounterCombat.cpp → RaidPickupTarget()` 白名单替代。`DpsFsm.cpp → WaitingForEncounterThreat() / NeedsEncounterPickup()` 按地图更新和队伍复用检查，只有盲眼者、海度斯、鱼斯拉已分路的守卫、玛瑟里顿本体以及祖尔金指定清仇恨窗口能触发。保留开怪归属、误导、无仇恨技能、读条治疗落地检查与单怪仇恨限制。海加尔新一波来怪不冻结全团治疗。
- 海加尔人族基地由 `hyjal.cpp → Defend()` 组织防骑先在门口路中间放奉献，确认地面效果后去接怪点。法系波退门侧掩体，其他人先在后面集结，近战接战后靠近。一级暴风雪减速与防骑预铺不授权其他伤害技能打未接怪的目标。
- **2026-12-29 再校准**。撤销海加尔整波伤害放行。种子使用 `DpsFsm.cpp → WarlockSeedThreatSafe()` 检查预计爆炸范围内的每只怪，保留未接战、控场和普通范围伤害规则。
- `EncounterCombat.cpp → waves::ClearHealth()` 统计有效输出，减速法师除外。`EncounterCombat.h → waves::ClearCapacity()` 按术士每人 5000、法师每人 1200 估计清场上限。`waves::ClearThreshold()` 给出基础线和上限。踏潮者、加亚莱在 `waves::ObservePickup()` 保留原有的接怪记录、整额清场线和确认转火后的收尾规则。
- `EncounterCombat.cpp → waves::ReadyToClear()` 按地图、队伍和当前更新周期复用队伍估算，重新核算每个输出者对每只怪的血量门槛。海加尔从试行的 50% 调到 40%。满血、坦克仇恨未达开怪门槛或超过上限时，没有清场豁免。处于基础线和上限之间时，`AttackAction.cpp → HasTankThreatRoom()` 要求坦克当前仇恨上限扣除本人已有仇恨和在途法术预计仇恨后，严格大于超出基础线的血量。每点仇恨余量暂按一点血量计，转火本身不放行。
- `AttackAction.cpp → InFlightThreat()` 从施法者事件队列读取已发射、该目标尚未结算的命中，按既有预测算法计入单体和范围技能余量。海度斯旧版中术士的烧尽和燃烧仅隔约 2 毫秒先后发射，术士仇恨 5423，冰熊 3920，导致连续换相。双端编译和模拟回放通过，公共修正后尚未实战。

#### 清场参数离线回放

从主仓根目录运行。需要 Python 3.8 及以上和 C++17 编译器。Windows 使用 WSL Ubuntu-20.04。请避开双端构建窗口，以免临时编译进程与共编检查冲突。工具在临时目录编译公共头里的实际阈值函数，读取已有战斗资料，无需登录游戏。

```sh
python dev/analyzers/wave_clear.py --encounter hyjal --train RUN_A --validate RUN_B --out clear.json
```

- `RUN_A` 和 `RUN_B` 分别指向不同战斗的目录。每场需要 `fight_samples.jsonl`，角色职责从采样或 `roster.json`、`tide_roster.json` 读取。支持 `hyjal`、`morogrim`、`janalai`。优先使用单场 `combat.csv` 或 `instance_only.csv`，也可用 `result.json` 的实例号筛选 `combatlog_instances.csv`。缺少战斗日志时只能按采样死亡时间估计，报告中 `melee_log` 为假。
- 只取曾以本队坦克为目标的主力小怪，每只怪每秒至多一个掉血样本。角色存活和专精近似实际可输出人数，`--slow` 默认为预留一个减速法师。无法观察到结局的样本单列。一次成功窗口默认要求怪物在 3 秒内死亡，且后续整秒内未对非坦克造成近战伤害。可用 `--horizon 2` 或 `--horizon 4` 检查时间窗口敏感性。
- 默认比较 10% 至 100%，步长 5 个百分点。可用 `--percent 35 40 45 50 --warlock 4000 5000 --mage 800 1200` 指定候选组合。训练场按场均 F0.5 排序，优先减少过早放行。另看验证场的 `early`、`missed` 和 `windows_with_non_tank_swing`。检查过验证结果后调整的参数仍需新战斗验证。
- 可选的 `seed.log` 须保留北京时间及 `[SEED-HOLD]` 的施法者、怪物、已有及在途仇恨、坦克仇恨。按施法者、目标、秒去重并匹配同秒血量。`--lead` 默认 500，按实际开怪仇恨门槛调整。`credit_sensitivity` 比较 0.5、1、1.5 三种折算倍率只会额外放开的单目标样本。它们不能当作整次施法数或实际爆心数。
- 2026-12-29 海加尔两场共有 10495 个可判定样本。基础线 50% 降至 40% 后，过早放行从 170、4 降至 123、1，漏掉的清场机会从 55、50 增至 78、53。40% 和 45% 两档均提高两场 F0.5，选择过早放行较少的 40% 作为下一轮试验值。统计基于原有战斗时间线，不能据此推断新版实际通关率。只在首场有可用的仇恨拦截记录，暂不调整折算倍率。

#### 技能伤害与清场能力

- `runs[].skills.spells` 按专精和技能记录起读、成功、直接伤害和周期伤害。施法记录统计该实例的队员，伤害仅统计对应主力怪。`covered_decisions` 是后续窗口内被该技能命中的怪物秒数，同一目标同一次判断只算一次。多个技能覆盖会重叠。缺少战斗日志时无技能数据。
- 种子施放 27243、爆炸触发 27285、爆炸命中分别计数。同一怪可多次引爆，不能用唯一目标数替代爆炸次数。两场海加尔原始记录分别为 245/197/899 和 67/63/495，单次爆炸命中一只主力怪的伤害中位数为 1612 和 1386。每次触发平均记录 4.56 和 7.86 笔主力怪伤害，不能把整群伤害当作每只怪的清场能力。
- `active_damage_grid` 先按施法者、目标从首次命中起算不重叠的时间窗。术士统计种子爆炸，法师统计烈焰风暴 27086/10216、魔爆术 27082 和暴风雪 42198，排除一级减速。训练场按职业取活跃窗口累计伤害的中位数，多场再取中位数，缺少任一职业则不推算。首场测得 1650 和 572，按 40% 直接替换固定权重后第二场漏放从 53 增至 77。活跃窗口仅描述实际打出的伤害，未包含没有命中的情况。
- `runs[].relative` 以训练场同专精、技能及伤害类型的命中中位数为基准。对每个角色先聚合同一秒同一技能的多目标伤害，再按秒取伤害倍率中位数，只使用该次判断前最近五个有样本的整秒。缺少记录按原权重。用存活者的职业平均倍率修正原单人权重，人数仍扣除减速名额。海加尔按 40% 对比，其他两个遭遇按 100% 对比，仅比较基础线。两场海加尔 F0.5 从 0.542、0.764 降至 0.532、0.756。两种伤害估计均只供离线比较，实际策略保留职业权重。其他技能如乱射、闪电链只做统计。

#### 海加尔单轮清场模拟

```sh
python dev/analyzers/wave_clear.py --train RUN_A --validate RUN_B --out sim.json --simulate 7000 8400 9700 --percent 30 35 40 45 50 60 --tank-growth 250 --background 500 --delay 2 --seed-scale 1 --trials 2000 --seed 79
```

- `--simulate` 后逐个填写已掉血小怪的剩余血量。默认采用训练样本中最常见的存活输出人数，要求训练目录含种子拦截和伤害日志。初始仇恨余量取达到接怪门槛的拦截记录中位数，可用 `--room` 指定。拦截样本偏向仇恨紧张的情况。所有怪都已接住，且每只怪对每个输出者初始余量相同。
- 每秒先结算每只怪来自其他来源的伤害 `--background` 和已到期的攻击，再对全部存活怪检查仇恨。每个输出最多发动一轮。按每只怪当前余量逐一判断，普通仇恨足够或符合清场豁免才通过。当前余量按 `--tank-growth` 每秒增加，施法时不提前计算未来仇恨。这里固定术士 5000、法师 1200，`--percent` 控制基础线，`--warlock` 与 `--mage` 只用于历史回放。
- 所有人覆盖全部目标，每名术士各引爆一次，伤害从训练场爆炸命中抽样，仇恨预估采用日志中单次爆炸预计值的中位数。`--seed-scale` 同步缩放种子伤害和预计仇恨。每名法师在一个时间窗内的有效范围伤害合成一笔，从活跃窗口抽样，按该分布中位数估算仇恨。所有攻击延迟 `--delay` 秒结算。同一参数组各档比例使用相同的潜在伤害和出手顺序。各目标独立抽样。未模拟走位、漏炸、完整读条、仇恨修正及后续多轮循环。
- `simulation.results` 输出截止时的清完比例、清完场次用时中位数、平均残怪数及总残血。每点已落地伤害按一点仇恨估算。`ceiling_crossed_while_alive` 表示本轮曾有怪在受击后仍存活且该输出达到仇恨上限的比例，`exposed_after_tick` 还要求该怪在当秒所有攻击结算后仍存活。这两项是压力指标，无法等同于实际转火或死亡概率。
- 2026-12-29 首场训练数据取 5 术士、1 输出法师，初始余量 1319.9，单次种子预计仇恨 1951.7。以上示例在 40% 基础线下，种子伤害倍率为 0.8、1、1.2 时三秒清完比例分别为 9.8%、78.95%、99.65%。保持原伤害，坦克每秒新增仇恨从 0 到 250、500 时，单秒结束仍有越线存活怪的试验占比从 41.55% 降至 13.45%、6.45%。换成 9000、11000、12500 血，原伤害、每秒新增 250 仇恨，40% 和 50% 均仅 0.85% 能一轮清完。放宽门槛无法弥补实际伤害差距。

#### 以首次 OT 后的清场时间验收

2026-12-29 增加多轮离线试验。对已被坦克接住的固定怪群，主要看首次从坦克转向输出到整群死亡的时间，以及怪是否在死亡前追到后排。原单轮模拟的越线指标仅作诊断。实际策略和仇恨门未随本试验修改。

```sh
python dev/analyzers/wave_clear.py --train RUN_A --validate RUN_B --out ot.json --simulate 19000 22500 26000 --seed-interval 2 --ot-window 1 2 3 4 5 8 --percent 40 60 80 90 100 --tank-growth 250 --background 500 --trials 2000 --seed 79
```

- `--ot-window` 指定首次 OT 后可接受的秒数，可同时给出多档。训练场提供低血种子拦截中的坦克和施法者仇恨对、爆炸伤害、法师活跃窗口伤害。每只怪独立抽一对，该怪上的术士及输出法师均以这一投影值起步。估计值包含在途仇恨。验算场只用于回放，模拟未据此拟合。未发生 OT 的场次不参与条件成功率。
- 每半秒模拟一次。防骑在 8 码内持续建立仇恨，默认每只每秒仇恨 250、伤害 87。一名法师持续全覆盖减速，每只每秒伤害 25。5 名术士错开起手，每 2 秒尝试一次种子，另有 `--damage-mages` 名输出法师，默认 1 名，每个活跃窗口一次。默认 8 名其他输出均分每只每秒 500 伤害。每人同时至多一笔待落地攻击。以最密集目标为中心按 8 码结算，假定种子均能引爆。
- 所有怪开始时均已接战、掉血、达到基础仇恨门槛。施法前逐只检查。每点实际伤害按一点仇恨，防骑直接用指定的每秒仇恨。`ThreatManager.cpp → ThreatContainer::selectNextVictim()` 的普通仇恨条件简化为远程严格超过当前目标的 130%、近战超过 110%。同一半秒内的伤害合并后才切目标，致死伤害不触发追击。首次转火后计时，即使坦克拉回也不重置。近战怪按一维直线追击，默认 `--gap 15` 码到达后排近战范围，减速后 `--speed 2.1` 码每秒。抵达和死亡同刻按抵达处理。没有模拟嘲讽、施法怪远程攻击、减速断档、控制和人员死亡。
- `ot_simulation.results` 比较相同抽样下的两条路径。`gated` 持续执行原放行判断，`continue` 在首次 OT 后只对本组已接住的小怪持续输出，不纳入新怪。`ot` 为转火试验数，`cleared_in` 和 `rates` 按首次 OT 后各时限统计整群清完数和比例，`reached_group` 表示至少一只追到后排的试验数。无 OT 时比例为空。默认观察 30 秒，首次转火后至少观察到最长期限。超时未清计失败，百分位不足时留空。全程耗时中位数只取清完场次。
- 示例使用海加尔首场的 85 条符合条件的仇恨记录，100% 指使用完整估算上限 26200，仍检查是否接怪。40% 与 100% 的整群清完中位耗时分别为 11 和 6.5 秒。后者 374/2000 次 OT，其中 296 次在 2 秒内、374 次在 3 秒内清完。改为 5 码时有 15 次追到后排。基准场景保留检查与转火后持续放行的结果一致，收益来自首次放行时间提前。以上为理想持续减速和固定怪群的敏感性试验，不足以直接改动线上参数。

#### 按专精计算 OT 后可用的伤害窗口

2026-12-29 补充离线方案。上节的固定百分比只用作对照。新方案直接以每名输出对单只怪的累计有效范围伤害为参数，单位为血量。以下设置与结果只属于分析工具，游戏端仍执行原规则。

```sh
python dev/analyzers/wave_clear.py --train RUN_A --validate RUN_B --out roles.json --simulate 19000 22500 26000 --seed-interval 2 --ot-window 1 2 3 4 5 8 --percent 40 95 --trials 2000 --seed 79 --role-roster 毁灭术 毁灭术 毁灭术 毁灭术 毁灭术 奥法 兽王猎 兽王猎 兽王猎 兽王猎 元素萨 元素萨 狂暴战 战斗贼 --gap 10 --margin 1 --slow-left 1.5 --reslow-after 1.5 --role-values cadence.json
```

- 名单只列输出，每人一次。防骑和专职减速法师另算。示例假定火法持续减速，奥法输出。沿用上节五术士模拟，其他输出仍由 `--background` 合并结算。职业参数影响放行判断，所有对照使用相同伤害抽样。
- `wave_clear.py → role_damage()` 按专精输出 1 至 5 秒的累计伤害数组。起读窗口 `opening` 以同人同秒起读或瞬发为锚点，对当秒已接战掉血的至少两只怪取平均，未命中计零。命中窗口 `landing` 从有实际伤害的该人该怪该秒开始，含该秒，属于乐观对照。两者均取左闭右开整秒窗口，重叠窗口不能当作独立试验。每场训练记录等权，验证场只展示。缺样本专精列入 `unestimated`，不借用验证场数据。
- `--gap` 是进近战范围前尚需移动的距离。按减速剩余秒数 `--slow-left`、失速后速度 `--free-speed` 和补减速实际生效时刻 `--reslow-after` 分段计算到达时间。两处时刻均从首次 OT 算起。都省略代表持续覆盖，只指定剩余时间代表过期后不补。到达时间减 `--margin` 后限制在 0 至 5 秒，向下取整查表，少于 1 秒无清场额度，仍可按普通仇恨放行。逐怪用各人贡献之和作基础，5 秒合计作仇恨差抵扣上限。既有及在途仇恨已在种子记录内。
- `cadence.json` 示例为 `{"毁灭术":[1612,1612,3224,3224,4836]}`。这里假设 OT 时第一轮已能落地，之后每两秒每只再中一次训练场中位伤害的种子。未覆盖的专精沿用起读窗口。这个假设依赖实际引爆、施法间隔和覆盖，不能用于刚起读、被打断或脱离范围的术士。`--seed-scale` 同步缩放术士估值、抽样伤害及预计仇恨。
- `two_phase` 以命中窗口为基础，`custom_two_phase` 使用自定窗口。两者额外试算 OT 前能否先落一轮。只在各未落地者对每只怪的预计仇恨都不超过防骑的 130% 时，允许这些人按基础加首轮伤害预估尝试首发，每人只计一次，落地即扣除。此途径不再叠加坦克仇恨差。该轮和 OT 后第一轮必须是不同攻击，模拟无法保证随机暴击时的实际转火顺序。首次 OT 后仅对已接的固定组继续输出。`within_budget` 只计发生 OT、按时清完且未接触后排的场次，`missed_budget` 包括超时和接触，不将无 OT 场次混入分母。
- 人族基地首场训练、第二场留出。10 码有效距离、持续减速、留 1 秒时，3 秒职业预算为 17253，5 秒上限为 25796。每组 2000 次，40% 对照中位 11 秒，95% 对照 6.5 秒，自定双阶段 7 秒，75 次 OT 均在 3 秒内清完。减速剩 1.5 秒，补慢 0.5 秒和 1 秒时可用时间从 3.76 秒降至 2.60 和 1.48 秒，自定双阶段改用 2 秒和 1 秒数组，中位 11 和 11.5 秒，均无 OT。95% 对照分别有 13 和 130 次超过预算，后一组 5 次追到后排。应优先在追击路径提前续减速，只把已确认的覆盖计入可用时间。仍需实测验证种子连续命中和减速覆盖。

#### 术士每 1.5 秒一轮种子的对照

2026-12-29 更新。多轮 OT 模拟默认改为每名术士每 1.5 秒一轮种子，替代前两节的 2 秒默认值。上面两条命令已显式保留旧参数以便复现。游戏技能读条、仇恨规则和实际清场阈值未改。

```sh
python dev/analyzers/wave_clear.py --train RUN_A --validate RUN_B --out seed15.json --simulate 19000 22500 26000 --ot-window 1 2 3 4 5 8 --percent 40 95 --trials 2000 --seed 79 --role-roster 毁灭术 毁灭术 毁灭术 毁灭术 毁灭术 奥法 兽王猎 兽王猎 兽王猎 兽王猎 元素萨 元素萨 狂暴战 战斗贼 --gap 10 --margin 1 --seed-interval 1.5
```

- `wave_clear.py → ot_trial()` 每半秒推进一次。术士错开起手，获准后 3 个时间步结算一次，结算当步可再申请。仇恨检查仍可能延迟下一轮。`--seed-interval` 可按半秒调节种子的首次落地和循环间隔。`--delay` 继续控制单轮模拟和多轮模式下的输出法师。OT 后清场时限、法师减速持续时间各自独立。
- `wave_clear.py → seed_cadence()` 对照组 `cadence` 假定 OT 时恰有种子即将落地。按训练场单次中位伤害和左闭右开窗口计算每名术士可落地的轮数。1 至 5 秒分别估计 1、2、2、3、4 轮。3.76 秒可计入第 0、1.5、3 秒三次，单人每只 4836。其余输出按起读表取整秒值，专职减速法师不参与。总基础为 25313，5 秒上限 33856。`cadence_two_phase` 另估 OT 前首轮，和旧 `custom` 的手填数组独立。少于 1 秒无清场额度。
- 10 码缓冲，持续减速，两阶段各模拟 2000 次。2 秒版中位 7 秒，75 次 OT。1.5 秒版中位 5 秒，854 次 OT，其中 823 次在 2 秒内清完，854 次在 3 秒内清完，无接触。去掉 OT 前首轮额度后中位仍为 5 秒，792 次 OT。减速在 OT 后只剩 1.5 秒且不再补时，1.5 秒版两阶段中位 10.5 秒，无 OT。
- 两场旧战斗中 5 名术士的 359 条种子起读包标注施法时间都是 1862 毫秒。1.5 秒是指定的理想模拟值。额外将预算按 1.5 秒估算、实际按 2 秒结算时，6.64 码拐角两阶段出现 69 次 OT，6 次超出留足 1 秒余量的时限，无接触。实际使用前需核对每人的命中时间和覆盖，不能仅凭施法起手认定已经引爆。

#### 全员半秒估算与腐蚀之种的正常读条

2026-12-29 更新，替代前文按整秒选窗、固定 40% 放行和种子每 1.5 秒立即结算的口径。原固定间隔只供离线复现。公共清场入口仍逐怪判断，不按整波放开仇恨。

- `EncounterCombat.cpp → waves::PackThreat()` 接海加尔既有入侵怪、加亚莱幼龙鹰、踏潮鱼人、海度斯允许转火的优先元素和大星术师密探。大星术师祭司、王子武器和首领本体不在新增范围内。保留原先加亚莱和踏潮确认接怪后发生 OT 的处理。
- `EncounterCombat.cpp → ReadyToClear()` 只考虑已受伤、同组坦克正在接且仇恨领先的目标。用当前施法者到近战接触的剩余距离计算追击时间。只计已生效减速剩余时长，余程按恢复速度计算。扣掉 1 秒余量后向下取整到 0.5 秒，最多 5 秒。每次战斗判断使用同一时间尺度，不改变施法、公共冷却和伤害跳数。
- `EncounterCombat.h → waves::ClearRoster::Window()` 按每只怪汇总当前可贡献伤害。窗口内伤害为基础值，5 秒伤害为上限。剩余血量高出基础值的部分，必须有本人的可用坦克仇恨差覆盖。保留原本逐怪安全施法路径。坦克实际建立的仇恨只算一次，尚未发生的延迟和下一轮奉献均不提前兑现。
- `EncounterCombat.cpp → DamageRoster()` 按术士本人的种子施法时间计算，急速由核心处理。当前目标上已存在的同施法者 27243 光环另算一次，无需再读一遍条。已种和新读分别按 245 次成功和 273 次起读作为分母，用 197 次同施法者同目标的 27285 爆炸时间估计窗口内贡献。未配对不补伤害。首场五人的读条均为 1,862 毫秒，成功至爆炸中位 1,887 毫秒。另一场 86 次起读、67 次成功、63 次配对，中位 2,281 毫秒。延迟包含飞行和触发等待。游戏端以已挂光环为准，现有估算不读取每颗光环的剩余触发伤害。
- 火法、奥法、兽王猎、狂暴战使用训练样本的累计伤害，整秒日志的中间点线性插值。缺样本的专精不虚增放行额度，也不阻止它们按原有规则输出。旧加亚莱和踏潮样本的读条均为 1,917 毫秒。加亚莱两场仅配对 4 和 7 次，跨副本沿用海加尔引爆曲线有偏差风险。
- `EncounterCombat.cpp → TryChaseSlow()` 在海加尔、加亚莱和踏潮现有减速分工内处理追治疗或远程的敌人。对即将失去减速的追兵，尝试在其追击路线上补一级暴风雪。尚未命中的减速不计入实战窗口。

离线分析使用 `dev/analyzers/wave_clear.py`。训练场要有本场的 `packets.jsonl`，验证场与训练场分开。以下命令在主仓根目录使用，替换两处场次目录即可。

```text
python -B -X utf8 dev/analyzers/wave_clear.py --train 首场目录 --validate 大门场目录 --simulate 19000 22500 26000 --percent 40 95 --ot-window 1 2 3 4 5 8 --tank-growth 250 --background 500 --trials 2000 --role-roster 毁灭术 毁灭术 毁灭术 毁灭术 毁灭术 奥法 兽王猎 兽王猎 兽王猎 兽王猎 元素萨 元素萨 狂暴战 战斗贼 --gap 10 --planted-seeds 5 --out gate.json
```

`role_plan.plans.cadence` 以训练场各术士读条中位数和实测成功至引爆的分布回放，未观测到爆炸的样本零伤害。各专精可用 `--role-values` 给出 10 个半秒累计值，旧 5 个整秒值会插值到半秒。自定义表单列为 `custom`。假设三怪剩余 19,000、22,500、26,000 血，追击距离 10 码、持续减速至 2.1 码每秒，安全窗为 3.5 秒。未预挂种子时基础值 3,424，上限 7,551。按相同实测读条与引爆分布，半秒策略和旧 40% 对照各 2,000 次均未出现 OT，中位清场分别 16 秒、14.5 秒。零 OT 样本不能证明 OT 后必定清得掉。

`timing.trigger_test` 单独模拟伤害触发，用 `--planted-seeds 0..5` 设置第一只怪已有几名不同术士的种子，`--seed-progress` 设置每颗已累计的触发伤害，范围 0 至 1,043。依据本地 Spell.dbc 27243 的基础触发值 1,044、飞行速度 28 码每秒和 `Warlock.cpp → SeedOfCorruption::OnProc()`、`OnApply()` 的受伤及死亡判定，引爆前先移除种子，允许范围内的其他种子连爆。此对照使用飞行加承伤机制，避免再叠加实测延迟。它简化了弹道距离、伤害结算顺序、仇恨修正和走位，模拟数据不代表实战结果。

- `tracked` 与 `untracked` 使用同样的触发机制，只改变是否把已有种子计入当前目标的清场能力。预期伤害不计入已发生的仇恨。
- `stress` 与 `stress_instant` 固定使用传入的最高比例，分别采用累计承伤后爆炸和附着即爆炸。两组保留读条、命中抽样和飞行时间。比较首爆前第一只怪的坦克仇恨增量，以及双方都发生 OT 时首次 OT 的时间差。另列 OT 次数、碰到人群的次数和首次 OT 后限时清完的次数。固定 95% 仅用来放大风险，未配置为游戏策略。
- 同一套随机数、每项 2,000 对，初始 5 颗新种子的 95% 压力组首爆前坦克多建立的仇恨中位数为 500，OT 次数从即爆的 960 降至 56，两边都 OT 的 54 对首次 OT 中位推迟 2.75 秒。清场中位数从 5.5 秒增至 7 秒。已有 800 点进度时，额外仇恨中位数只有 125，延迟组 OT 410 次。不能把延迟当作固定的额外仇恨。
- 换成 `--simulate 8800 3200 2700 --planted-seeds 3`，计入已有种子比忽略它们快的有 351 对、慢的 0 对，双方中位数仍为 5 秒。相同尾波下固定 95% 的累计触发组有 9 次 OT，即爆组 0 次。存在连爆与追击时，延迟并非总有利。上述数字均为离线条件对照，未进行新增副本实战。

### 11.3 判据与参数
- 玩家救急固定50%；`emergency_hp`（默认35%）保留为宠物等其他患者的回退血线；常规治疗为 `heal_tank_target`（默认85%）、`heal_target`（默认80%）
- `recover_mana`（默认 20%）
- `rank_safety`、`heal_rate_window_ms`、`precast_lead_ms`（起手提前量）
- 驱散：普通防御驱散在当前救急后处理；`dispel_delay_ms`（默认 500ms）保留为调度目标，不作为超过救急的硬时限保证。

### 11.4 验收指标（与 dps 那套对应）
| 指标 | 目标 |
|---|---|
| HPS | 基线参考，不作唯一目标 |
| **overheal%** | 越低越好（需新增：有效治疗 / 总治疗） |
| **HPM**（每点蓝治疗量） | 越高越好 |
| 驱散延迟 | 从"可驱散"到"实际驱散"的时间 |
| **团队死亡数** | 硬指标 |

> 要算 overheal% 必须记录每次治疗的**实际治疗量 vs 有效治疗量**（与给 dps 加 `[DPSFSM-DMG]` 同类工作），
> 日志 `[DPSFSM-HEAL] <bot> spell=<id> heal=<n> eff=<n> over=<n>`。

2026-11-10续航复查（已完成本地短回归并部署，Boss长测未完成）：`DpsFsm.cpp → HealOpeningResolve()/HealOpeningPrecast()`原先按pull阶段和坦克目标重置预读，导致满血最高级大治疗重复起手；本轮改为同次接战只消费一次预读，取消后等待真实缺血。`HealCancelRedundantCast()`在读条早退前复查，单体直疗最后500ms、目标至少95%且预计有效量不足25%、无即将来伤时取消；群疗和HoT不按单目标取消，12个独立规则边界测试通过。`Unit.cpp → DealHeal()`新增核心raw治疗累计，`HealLogHps()`按实际raw/effective计算HPS和过疗；原theory估算保留为单独诊断字段。`TickHealTest()`模拟扣血同步damageTakenTotal，确保承伤预测可见。验收关闭health/mana自动回填，保留免材料便利；不能用此前100%过疗估算日志直接判定真实比例。首轮暴露对敌读条/饮水清空全部移动生成器后的断言，已改保留默认idle。补齐`SpellAuras.cpp → Aura::PeriodicTick()`绕过DealHeal的周期统计；`TickHealHot()`预测计入已有HoT恢复量，奶德稳定过疗由63–70%降至约45–48%，三花维持仍有浪费，不能声称完全消除。60秒独立战士靶350点/秒承伤，四治疗HPS分别为奶骑350、神牧384、奶萨335、奶德367，全部跑满未空蓝；靶坦25%保护地板使该通道不能证明Boss生存。饮水guid77实测坐下有24355光环，法力521/10428→7154/10428。60秒毁灭术实际46635伤害、元素萨58372；完整工作区最终25秒复验六臂均结束，有真实伤害但元素短窗仅3248，不能宣称输出已达正常水平。坦克朝向/近战背面规则与安全推点复检已包含，但543副本180秒只4/78波、未到Boss，顺劈实战验收待后续。站长要求尽快结束并一并部署其他会话未提交改动后，完整工作区零差异同步编译并启动短复验，19:20左右云端上线MD5 `5e80329eed3e842b26f54413ed921f88`，8086/3724正常。


**2026-11-11 长窗治疗复核与夹具隔离修正**：`_agent_tmp/bot_release_20261110/continuation_round2.md`将短窗结论收窄：约505秒的有效独立样本中，圣骑结束法力约46%、神牧约28%、恢复德约100%，各患者承受的有效治疗需求约349 DPS；恢复萨患者丢失导致有效治疗约136 DPS，不能与前三者横向比较或作为长窗通过。神牧过量治疗约50–60%，仍是优化缺口。上一轮恢复萨82–94秒换目标与地图532五人、无路线的SIM属于场景污染，不算团队Boss验收。`SimScenario.cpp → TickHealTest()`随后区分患者暂不可见与真正丢失，后者中止而非偷偷替换；SIM启动排除既有治疗木桩、治疗患者和坦克对手GUID，防止互相抢占。报告记录该隔离修正已完成本地构建，但不能把修正后的原生复测、治疗续航或无保护生存验收一并算完成；同批最终600秒静态治疗靶记录中，奶骑有效治疗207232（HPS345）、神牧207178（HPS345）、奶德207597（HPS345）；恢复萨因患者丢失仍属无效样本。该终态补足了中途505秒观察，但仍不是移动Boss战或无保护生存验收。保留原始长窗记录和失效样本说明。

### 11.5 实现顺序
1. **神圣牧**（最通用：直接治疗 + 驱散 + 大 CD）→ 2. **恢复德**（HoT 为主，预读逻辑不同）→ 3. **神圣骑**（主坦）→ 4. **恢复萨**（链式/图腾）。
### 11.6 架构结论：**一个治疗内核 + 四套"辅助功能"配置**（2026-11-01 站长口径）

> 各治疗的**加血本身几乎没区别**，差别在辅助功能；**只有奶德是另一种模型**（HoT 滚动）。

```
HealCore（共用，只写一次）
  ├─ 状态机：Idle / Prep / Dispel / Emergency / Tank / Raid / Recover
  ├─ 目标选择：按血量百分比 + 预读速率
  ├─ 等级选择：按缺口 downrank
  └─ 蓝量管理：recover_mana / 省蓝等级

每专精只写一张"配置表"（不是代码分支）：
  ├─ heal 技能表（技能名 / 读条 / 各等级治疗量）
  ├─ 可驱散类型 + 驱散技能
  ├─ 外部技能（盾/保护/自由/牺牲/圣疗/自然迅捷/激活/守护之魂…）
  ├─ 群体治疗（祷言 / 链疗 / 宁静）
  └─ 前置维护（祝福 / 光环 / 图腾 / 野性印记）
```

| 专精 | 差异点（插件内容） |
|---|---|
| **神圣/戒律牧** | 驱散（魔法/疾病）、真言术：盾、祷言、守护之魂/痛苦压制、希望印记 |
| **神圣骑** | 祝福/光环、保护/自由/牺牲之手、圣疗、清洁（魔法/毒/病）、圣光术/圣光闪现 |
| **恢复萨** | 图腾维护（治疗之泉/法力之泉/空气之怒）、链疗、大地之盾、净化 |
| **恢复德** | **单独模型**：HoT 滚动（回春/生命绽放/愈合）+ 迅捷治愈 + 激活 + 战复；**不做预读**，按 HoT 剩余与预计受伤补 |

⇒ 实现顺序改为：**神圣牧（做内核）→ 恢复萨 / 神圣骑（只填配置表）→ 恢复德（单独 HoT 模型）**。
### 11.7 恢复德（HoT 模型，2026-11-01 站长给的完整手法）

> **前提**：奶德不是"看到掉血再反应"，而是**以预铺 HoT 为核心的伤害缓冲系统**；
> 蓝效建立在"伤害到来之前治疗已经在那"上。等血线掉了才起手，奶德既没有牧师的瞬发爆发、
> 也没有骑士的持续坦克定向治疗，会陷入被动。

**两个流派**：常规树德（生命绽放维持 + HoT 覆盖，开荒/分散站位/坦克治疗）、
暴击愈合流（低等级 `regrowth` 为主，爆发高但费蓝，需装备基础）。下面以常规树德为主线。

#### 坦克治疗：**"三花"是绝对轴心**
| 项 | 规则 |
|---|---|
| 三花 | 同目标连放 3 次 `lifebloom`，始终保持 **3 层** |
| 为什么强 | 生命绽放**每秒跳一次**（多数 HoT 3 秒一跳）；三层叠满 bloom 时还有一次小爆发 ⇒ 给坦克一个高频可预期的治疗脉冲 |
| 节奏 | 持续 7 秒、每次刷新一个 GCD ⇒ 三层挂满后，**每次补花之间只有 4.5~5.5 秒自由 GCD**（碎片化决策） |
| 优先级 | **三层不断档 > 回春 > 愈合 HoT**；GCD 冲突时**先保花** |
| 树形态 | 树形态不能放 `healing touch` ⇒ 中等伤害用**低等级 `regrowth`** 填充；低等级愈合的 HoT **不覆盖**满级愈合的 HoT，可共存 |

#### 团队治疗：预铺，不是反应
- 可预见 AOE：**伤害来之前**给多人挂回春/生命绽放，让 HoT 在落地瞬间就在跳；之后再用瞬发手段处理最危险的目标。
- 不可预测的分散掉血：不求一次抬满，给 **2~4 个核心目标**铺满 HoT，用低等级愈合/治疗之触补漏。
- ⚠ **本库没有作为德鲁伊技能的"野性成长"**（只有 id `34161`、SpellLevel 1 的同名条目，不是那个 WotLK 团队 HoT）
  ⇒ TBC 的多目标手段就是**回春/生命绽放铺 + 迅捷治愈**，不要照 WotLK 的循环写。

#### 救急（只有两张快牌）
| 手段 | 规则 |
|---|---|
| **迅捷治愈**（小迅捷） | **消耗目标身上的回春/愈合 HoT** 换取瞬抬 ⇒ 不是随时可用的瞬发，而是"对已有 HoT 的兑现"；**留给血线正在快速下降的目标**；HoT 将自然结束时用它"兑现"最划算 |
| **自然迅捷 + 治疗之触**（大迅捷） | 2026-12-07起仅为坦克使用；必须**切出树形态**才能放治疗之触，放完切回；沿用 `hot_ns_hp` 默认20%的启用线及真实准入 |
| **宁静** | 唯一引导式团队爆发，CD 长；**在可预见的持续团队伤害窗口内提前引导**，不要等全团残血 |

#### 续航
- 压力来自**生命绽放频繁刷新**与 HoT 广铺，不是某次大读条 ⇒ 不是"省着不刷"，而是**让激活时机与蓝量曲线对齐**。
- **激活一般给自己**；智力会被放大（激活回的是自身法力，一个激活周期内每点智力≈多一截蓝）⇒ 智力既提上限也提激活质量。
- **不要等见底才激活**：约 **15%** 就开，让回蓝尽快投入 HoT 循环。
- 外部：法力药水、智慧审判、暗牧（有暗牧时 HoT 可以铺得更积极）。

#### 映射到 FSM：以"生命绽放计时器"为节拍器的三层结构
| 层 | 内容 |
|---|---|
| **第一层：生命绽放守卫**（最高优先） | 每个 GCD 结束检查"坦克的三层花是否将过期/不足三层" ⇒ 补花；**只关心花的计时器**，不管团队是否掉血 |
| **第二层：救急守卫** | 有目标低于危险线且有可消耗 HoT ⇒ **迅捷治愈**；濒死 ⇒ **自然迅捷 + 治疗之触**（含形态切换）；执行后回第一层 |
| **第三层：填充** | 两次补花之间：坦克回春/愈合续期 → 可预见团队伤害预铺 → 多目标缺口补 → 低等级愈合/治疗之触补漏 |
| `Burst`/`Aoe` | 宁静、可预见团队伤害窗口 |

> 难点不是技能数量，而是**在碎片化 GCD 里同时管理 7 秒的生命绽放计时器、若干 HoT 剩余、以及不可预测的救急**。
### 11.8 另外三个治疗的手法哲学（2026-11-01 站长给的完整口径）

| 职业 | 核心哲学 | 标志性技能/机制 | 主要短板 |
|---|---|---|---|
| **奶德** | 预铺 HoT，持续治疗缓冲伤害 | 生命绽放（三层维持） | 缺乏瞬发救急 |
| **神牧** | **反应式工具箱**，按情况选法术 | 治疗之环、降级强效治疗术、5 秒规则 | 蓝耗极高 |
| **奶萨** | **智能串连**，以治疗链为核心 | 治疗链、治疗之道、水盾/大地之盾 | 单体治疗相对薄弱 |
| **奶骑** | **预读与控制**，维持 Buff 打地鼠 | 光之优雅、圣光闪现/术、预读打断 | 几乎无范围治疗 |

#### 神牧（反应型，最耗蓝）
- 坦克：`renew` 常驻背景治疗 → **低等级 `greater heal`**（如 2 级）过量刷维持血线 → 预判尖刺用 **7 级强效** → 濒死/移动用 `power word: shield` → `flash heal` 只在紧急抬血；`prayer of mending` 可挂坦克（弹跳 + 少量仇恨）。
- 团队：**治疗之环**（尽量覆盖 ≥3 人）→ `prayer of healing`（小队集中掉血）→ 可预见 AOE 前**预铺恢复与愈合祷言** → `binding heal` 用于自己与另一名队友同时告急。
- 续航：**技能栏保留多个等级的强效治疗术**，按缺口与蓝量选；用**5 秒规则**——不需要治疗时**取消读条**制造回蓝窗口。

#### 奶萨（治疗链为核心）
- 主技能 `chain heal`（对坦克读可同时覆盖附近小队成员）。
- 链子不好用时：**次级治疗波（1.5s）**抢大缺口；**治疗波（2.5s）**集中刷坦克；**8 级治疗波**在"治疗之道"天赋下治疗量刚好超过满级链子第一跳，是常用高效等级。
- **治疗之道**：开怪前/高压期用低等级治疗波（1/3/7 级）**快速叠满 3 层**，显著提升后续治疗波。
- 图腾与盾：**水盾全程保持在自己身上**（主要回蓝）；**大地之盾给坦克**；按小队类型插增益图腾（法系队空气之怒、近战/坦克队风之优雅）。
- 续航：混用低级/满级法术、卡 CD 喝大蓝、**潮汐图腾**回蓝。

#### 奶骑（光之优雅为轴的预读单刷）
- **光之优雅**使 `holy light` 施法从 2.5s → **2.0s**；整套手法建立在**维持这个增益不断档**上。
- 平稳期：缺口小时用**低等级 `holy light`（4/5 级）刷新光之优雅**（低级法术惩罚下 4 级光可能吃不满治疗加成，也可"闪现铺垫 + 光术续时"）；常规填充用 **6/7 级 `flash of light`**（蓝耗极低）。
- 大缺口：借助已有的光之优雅**预读高级圣光术**，让治疗正好在伤害落地时到位。
- 救急/移动：**神圣震击**（唯一瞬发直接治疗）。
- **高阶技巧：预读并打断**——坦克无风险时开始读圣光术、读条完成前打断：需要时能立刻补完，不需要时不浪费蓝，还能利用不施法间隙回蓝。
- 限制：**几乎没有有效群疗**，团刷必须由神牧/奶萨承担。

> 定位互补：奶德/奶骑 ⇒ 坦克与持续伤害的平滑处理；神牧/奶萨 ⇒ 可预见或不可预见的团队范围伤害。

---

### 12. 本服核心行为确认（写死，勿按"原版 TBC"去改）

| 机制 | 位置 | 结论 / 对 FSM 的影响 |
|---|---|---|
| **低等级 HoT 不覆盖高等级** | `Unit::AddSpellAuraHolder()`：`IsSpellAnotherRankOfSpell && IsSpellHigherRankOfSpell(existing, new) ⇒ return false` | 奶德**低等级愈合 HoT 与满级愈合 HoT 可共存**，可放心用它做填充 |
| **被吸收的物理伤害仍给怒气**（本服自定义，与原版相反） | `Unit::DealDamage()`：`if (!damage)` 分支按 `cleanDamage->damage` 调 `Player::RewardRage()` | 牧师**给战士坦克套盾不会断怒气** ⇒ 盾可以进常规动作 |
| **圣印切换保留 300ms 窗口**（本服自定义） | `Unit::AddSpellAuraHolder()` 的 `[SEALTWIST]` 分支 | 惩戒骑**只需控时机**（平砍前 `twist_window_ms` 切圣印），窗口机制由核心提供，不用自己维护影子圣印 |
### 12.1 火法的天赋现实：**没有冰冷血脉，也没有急冷**（2026-11-01 实测确认）

`[DPSFSM-FIRE] Zhenzi 没有 cold snap（11958 未学）` —— 本服 premade 的火法天赋里，
**急冷（`cold snap`，冰系 11 点）与冰冷血脉（`icy veins`，冰系 40 点）都不存在**，
爆发期日志的 `top=` 也只有 `fireball` + `combustion`。

⇒ 火法的爆发资源只能来自：**燃烧 + 主动饰品 + 加速药水**（以及 20% 斩杀期的熔岩之怒）。
之前按"冰冷血脉 + 急冷重置"写的三套爆发表**对本服不成立**，正确形态是：

| 战斗时长 | 火法实际能打出的爆发 |
|---|---|
| **≤2 分钟** | 燃烧 + 饰品 + 药水，**等嗜血后半段**再开（只开一次，挑最高收益窗口） |
| **>2 分钟** | 开场就开（要第二次），燃烧的第二次留给 20% 斩杀期（熔岩之怒翻倍放大） |

代码层面：`FireColdSnap()` / `icy veins` 的调用都是**"学会了才放"**的守卫式写法，
所以在本服是空操作、不影响行为；但**文档与调参不能把它们当成既定收益**。
### 12.2 圣印的阵营差异（2026-11-01 站长提醒，必须按阵营取）

**联盟与部落的圣印不一样**，惩戒骑的"舞"所涉及的第二枚圣印要按阵营选：

| 阵营 | 舞的起手印 | 舞的目标印 | 说明 |
|---|---|---|---|
| **部落**（血精灵） | `seal of command`（**1 级**） | **`seal of blood`（满级）** | 鲜血圣印是血精灵专属 |
| **联盟** | `seal of command`（**1 级**） | **`seal of righteousness`（正义圣印）** | 联盟的舞是"命令 → **正义**"（站长原话；我曾误改成复仇圣印，已改回） |

⇒ 实现必须**读 `bot->GetTeam()` 决定第二枚圣印**，不要把 `seal of blood` 写死；
参数用 `seal_twist_to_horde` / `seal_twist_to_alliance` 覆盖默认值（本服若有自定义，可改参数不改代码）。
#### 联盟惩戒骑的完整节奏（站长 2026-11-01 补充，含操作序列）

```
十字军圣印 → 审判 → 1级命令圣印 → 正义圣印 → 审判 → 1级命令圣印 …（其间卡 CD 打十字军打击）
```

| 项 | 规则 |
|---|---|
| 舞的操作区间 | **平砍阶段**：挂 1 级命令，**平砍计时器临近时**切到**正义圣印**，追求双印同时生效的窗口 |
| 舞的频率 | **不是每刀都舞**——以**审判 CD 为一个周期**，每个周期安排**一次**舞（代价是蓝耗明显上升） |
| 审判的用法 | 审判既是循环节点、也是"舞的开关"：`审判` 消耗当前圣印后立刻补 `1 级命令`，等下一次平砍前再切成正义 |
| 十字军打击 | 全程**卡 CD** 打，但与舞窗口冲突时让位 |

⇒ 参数修正：`twist_every_swings` 不是主控，真正的节拍是 **`twist_per_judgement`（默认 1 次/审判）**；
`twist_every_swings` 只作为"审判未就绪时的兜底上限"。
---

### 13. 萨满细则（元素 / 增强，2026-11-01 站长口径；**修正前文两处过复杂化**）

### 13.1 元素萨：不是"围绕大招的优先级"，而是**蓝量约束下 闪电链 vs 闪电箭 的取舍**
TBC 元素**没有熔岩爆裂**，核心决策只有一条：当前蓝量下打链还是打箭。

| 情形 | 循环 |
|---|---|
| 蓝量不成问题 | **`chain lightning`（1.5s）优先** → `lightning bolt`（2s）填充 → 移动时 `flame shock` |
| 蓝量吃紧 / 长战斗 | **无脑 `lightning bolt`**（续航稳定）；"3 箭 + 1 震" dps 更高但约 1.5 分钟见底 |

- **震击不是常规填充**：`flame shock` 主要用于**移动时维持输出**；`earth shock` 与**闪电盾层数**绑定（约 ≥7 层时震出去换伤害），并注意与烈焰震击刷新的窗口冲突（宁可 5~6 层提前震，也别溢出）。
- **元素掌握**绑给 `chain lightning`（蓝够时），否则给 `lightning bolt`，不要随手交。
- **AOE**：`fire nova totem` → `chain lightning` → `magma totem`（火新星冷却期间）→ `lightning bolt` 填充。
  两个图腾半径约 **10 码 / 8 码**，放在**身前 5~8 码**即可，不必贴脸。

### 13.2 增强萨：风暴打击为轴 + 震击按 Debuff 选
| 条件 | 动作 |
|---|---|
| 默认 | **`stormstrike` 卡 CD** |
| 风暴打击 debuff 在身上 | **`earth shock`**（吃 debuff 加成） |
| debuff 不在 | **`flame shock`**（维持 DoT） |
| 风怒武器 3 秒 ICD | 主副手**共享**；进阶是"ICD 快好时轻微延迟风暴打击对齐"，**没有监控条件就卡 CD 打**（不做也算合格） |

- **`shamanistic rage` = 空蓝时的回蓝手段**（开完接火新星/熔岩把蓝拉回高位）。
  ⚠ **修正前文**：之前写的"双重触发条件的守卫 / 减伤窗口"是过度复杂化，TBC 语境下它只是回蓝。
- **图腾舞**：**近战组里基本必选**，**小队或非近战组可选**（2026-11-01 站长修正）。它**必定降低自己的 DPS**，所以判据是"我在的队伍是不是近战收益组"：
  - 参数 `totem_twist_enable`：`-1`=自动（**队伍里有近战 DPS / 我在近战组 ⇒ 开**；否则关）、`0`=强制关、`1`=强制开；
  - 自动判据用"本小队里近战职业（战/贼/增强/猫德/惩戒）数量 ≥ `twist_melee_min`（默认 2）"近似，读不到队伍信息时按关处理。
  ⚠ **修正前文**：把它写成"增强萨的底层配置"偏重了。
- **AOE 起手**：`fire nova totem` → 工程炸药（可选）→ `stormstrike` → `magma totem` → 常规循环。

### 13.3 三系图腾（与 §10.4 一致，这里只补"按队伍配"的默认值）
| 专精 | 大地 | 火焰 | 水 | 空气 |
|---|---|---|---|---|
| 元素 | 石肤/战栗（功能优先） | **天怒图腾**（3% 命中 + 3% 法爆） | 法力之泉 | **空气之怒**（法强） |
| 增强 | 大地之力 | **熔岩**（群）/ **灼热**（单/移动） | 法力之泉 | **风怒**（多增强时让一个改空气之怒） |
| 恢复 | 按队伍 | 按队伍 | 治疗之泉/法力之泉 | 按队伍 |
---

### 14. 坦克（T）口径（2026-11-01 站长确认）

**总原则**：坦克和 DPS 用**同一份威胁数据**，但目标相反 —— DPS 贴着上限打，坦克**尽量多打仇恨**；
"领先够用就行"，不追求精确的倍数。

```
仇恨：不压着打，能打多少打多少（threat_lead_target 只是"别被反超"的下限，不是目标）
多目标：**每个怪都要有仇恨余量**（AoE 仇恨优先于单怪堆叠）
```

| 状态 | 判据 | 动作 |
|---|---|---|
| `Maintain` | 其余 | 仇恨循环：战士 盾猛/复仇/破甲 + 顺劈群拉；熊 割伤/裂伤 + 横扫；骑 正义之怒 + 奉献 + 神圣之盾 |
| `Survival` | **按"预期受到伤害"触发**（用受伤速率外推"下一段窗口会掉多少"），**不是**当前血量阈值 | 战士 盾墙/破釜/治疗石；熊 狂暴回复/生存本能；骑 圣佑/神圣之盾；**不要默认交树皮** |
| `Taunt` | **目标确实在打别人**（丢了仇恨）时才嘲讽 | 嘲讽；**对已经在自己身上的目标无效**（所以"预防性嘲讽"是浪费 CD） |
| `Pickup` | 附近有新怪、且不在我身上 | 嘲讽/远程拉（飞盾、投掷、月火） |
| `Move` | —— | **不做**：由上层策略负责（见下） |

### 14.1 三条硬约束
1. **树皮术会变回人形** ⇒ 熊形态坦克**不能默认开**（会丢熊形态的护甲/生命与仇恨），除非策略明确要求。
2. **嘲讽只对"被别人拉着"的目标有效** ⇒ 不做预防性嘲讽；只在检测到"目标 victim 不是我"时才用。
3. **走位不归 FSM**：经典引擎已有一整套按 encounter 的走位动作
   （`ActionContext.h` 的 `move away from hazard / void zone / magmadar / shade of aran / big bad wolf / netherspite infernal / prince malchezaar / raging flames` 等）。
   坦克 FSM 只负责**仇恨循环 + 生存 + 嘲讽/拉怪**，位置与躲地面的活交给上层 —— 否则两套逻辑会互相打架。

### 14.2 验收指标
| 指标 | 目标 |
|---|---|
| 仇恨领先 | 全程不被反超（`threat_lead_target` 之下不算达标） |
| 加怪接管 | 新怪出现到"仇恨稳定在我身上"的秒数 |
| 每怪余量 | 多目标时**每只怪**都有余量（不是只有主目标） |
| 生存 | 不出现"治疗被抽干"；预期伤害触发 CD 而不是见血才交 |
| 死亡 | 0（团灭场景除外） |
### 14.3 坦克的三层分工（2026-11-01 站长确认；**FSM 只消费、不重造**）

| 层 | 内容 | 现在在哪 | 归属 |
|---|---|---|---|
| **1. 仇恨/生存/嘲讽** | 仇恨循环、保命、丢仇恨时嘲讽、加怪接管 | 尚未实现 | **新 FSM**（本节 14） |
| **2. 副本拉怪路线/波次** | 走哪条路、先拉哪几波、顺序与时机 | `ai_playerbot_dungeon_route` / `pull_order` / `pull_timing` + `DungeonRouteStrategy` + `InstancePullRecorder`（`dev/182~188`、`route_v2`、`pull_cost_offline`） | **数据 + 现有策略** |
| **3. Boss 特定走位** | 躲地面、带位、换嘲 | `ActionContext.h` 的 `move away from …` 系列 + boss 策略表 | **现有策略** |

**实现原则**：
1. 坦克 FSM 只做第 1 层；**读取**第 2 层给出的"当前该拉哪波/哪个目标"，不自己决定去哪；
2. 第 3 层通过**接口**下发指令（"该换嘲了 / 该带位了"），FSM 执行、不自判；
3. 先做**单坦稳定**（拉一波、不掉仇恨、不被 AOE 打死），再谈多坦换嘲；
4. ⚠ 第 2 层已能跑，**不要重写**拉怪逻辑（会与现有策略冲突）。

**已知真难点（不是写循环）**：进本时"路线系统 vs 仇恨 FSM 谁先动"的时序；换嘲/换位的规则只能来自 boss 数据；拉崩时的退场决策目前没有统一归属。
### 14.4 防护骑：`righteous defense` 直接对**敌人**释放（2026-11-01 站长口径）

前面把防骑留到后面，理由之一是"`righteous defense` 要先选队友再转过他身上的 3 只怪"。
**站长更正：直接对敌人释放即可，核心会自己处理重定向。**
⇒ 防骑可以按和战/熊同一套坦克状态机实现，`Taunt` 状态的动作换成：
- 优先 `righteous defense`（对目标直接放）；
- 没有/失败时用 `hand of reckoning`（若学会）；
- 远程接怪用 `avenger's shield`（弹射属于法术本身行为，不需要我们选落点）。

2026-12-31 站长要求回滚 12-26 的飞盘弹射保护。防骑手动 pullback 选中复仇者之盾后，PullStrategy.cpp → RefreshManualPullOpener() 不再为弹射改用审判。DpsFsm.cpp → CanStartDamageArea() 与 TargetCastAdmission.cpp → Allows() 保留起手主目标检查，弹射按原生法术选取，可能命中邻组或被控怪。驱邪术优先条件、专属单体起手、其他连锁技能和奉献规则不变。

其余照 §14：`Prep`（`righteous fury` + `holy shield` + 虔诚光环）→ `Maintain`（奉献/神圣之盾/审判/复仇者之盾）→ `Survival`（圣佑/神盾）→ `Pickup`/`Taunt`。

**2026-11-13 防骑 Boss 审判与低蓝圣印（站长需求）**：

- 原自研 FSM 的 `DpsFsm.cpp → PalMaintain()` 固定补正义圣印并直接打审判，没有维持 Boss 十字军/智慧审判及低蓝智慧圣印分支。现在 `PalProtSeal()` 与 `TickPrepCore()` 共用圣印选择：法力低于 `prot_mana_low`（默认 25%）时切智慧；Boss（当前有效目标命中 `sObjectMgr.IsEncounter()`）缺十字军审判时，在审判就绪后先挂十字军圣印，再使用审判；其余正常蓝量使用正义。未学智慧时仍选正义，不会低蓝卡在十字军。
- `PalProtJudgementUp()` 检查 TBC 十字军/智慧审判的全部等级（包括队友施加的同类效果）。Boss 正常蓝量补十字军、低蓝补智慧；低蓝时智慧审判存在便保留智慧圣印回蓝，避免反复消耗。切印和所需辅助审判优先于奉献。准备/维护会保留等待公共冷却的十字军圣印，并主动把其他圣印切成所需智慧圣印。
- 核心 `Paladin.cpp → spell_judgement::OnEffectExecute()` 消费当前圣印并触发对应效果；`Unit.cpp → Unit::DealMeleeDamage()` 用本人的近战伤害刷新自己的辅助审判。正义的直接伤害审判不会移除已有辅助审判，因此正常蓝量仍保留正义伤害审判。
- 当前源码真实函数及 `TickPrepCore()` 圣印前缀提取后以 C++17 编译运行，39 项离线检查全部通过；去掉智慧选择、忽略已有审判、准备阶段接受任意圣印三组变异均被检出。覆盖 Boss/普通目标、审判各等级、25%边界、跨 tick 切印/审判/补印、GCD暂存、准备阶段主动切印与未学技能回退。世界状态、施法及光环应用为桩，不代表原生服务实测。
- 本地 `Ubuntu-20.04` Release 增量构建通过，最终输入 SHA256 `d52ef66fe4b6952983b0db223d5fb6a0687fcdd0d358fbd7d25c0799492391bd`，产物 MD5 `0b5099ddeac72cd018b466317bc60521`；共享锁内仅同步本次目标源码。游戏内/客户端包效果尚未验收；没有云端、服务或数据库操作。

---

### 15. 2026-11-23 站长实测 13 项行为诊断与修复（控制/打断/引导 / AOE 口径 / 点名转火 / 寻路对齐）

**来源**：站长在云端实测列出 13 条机器人行为问题，逐条对照本地代码与最近 commit 定案。诊断结论（未修项逐条给根因）见下表，本轮只动被点名且根因明确的条目。

| # | 现象 | 根因（符号为准） | 本轮处置 |
|---|---|---|---|
| 1 | 坦克打醒控制 | `PossibleAttackTargetsValue::ProtectStar()` 只保护**星星**标记；`AllowsTarget()` 没有"可被伤害打破的控制"判据，正在打的目标不走候选层 | `AllowsTarget()` 增加 breakable-CC 过滤（豁免 `HasIgnoreCCRti` / `IsManualPullTarget`） |
| 2 | 治疗脱战不喝不救 | `HasCheat(BotCheatMask::item)` 早已对全部 bot 恒真（11-18 口径），真正的坑是 `DrinkAction` 用 `CastSpell(24355)` 上饮水光环 ⇒ 核心施法先站起、光环被"站起即取消"打断；`EatAction` 还把 `addUnitState(UNIT_STAND_STATE_SIT)` 当成坐下；德鲁伊 `revive` 不在 FSM 的还位职业表里 | 饮水/进食改 `ai->AddAura()` + `SetStandState()`；`DpsFsm` 复活职业表补 `revive` |
| 3 | 远程仇恨门后乱跑 | 门只 `SuspendOffense()` 停手，没有"原地待命"；引擎侧 `WaitForAttackKeepSafeDistanceAction::GetBestPoint()` 用 `urand/frand` 每 tick 换点，与 `MoveTowardTankAction` 互相拉扯 | 待命点按 bot 记忆 5 秒、站在 2 码内就站住 |
| 4 | 近战发呆 | 门 hold + 技能权重×0 + `CloseToMelee()` 全静默早退 + `ReachMeleeAction` range=0 | `CloseToMelee()` 每条早退打 `[DPSFSM-MELEE-CLOSE]`（5 秒节流），先让下一轮能指认 |
| 5 | 控制时有时无、读一半停 | 战斗中唯一 CC 入口是 `MaintainStar`（星星）；引擎 CC 动作被 `m_fsmCastLock` 关死 | 新增 `dpsfsm::TickCrowdControl()`：消费引擎已有 `cc target`，只补"还没被控"的目标 |
| 6 | pull 后治疗立刻加一口血 | `DpsFsm.cpp → HealOpeningPrecast()` 的**开场预读**：95–99% 无条件、满血但"敌军下一击落在读条内"也起手；`HealTargetFullHealthTrigger` 又用 `OwnsCurrentHealCast()` 放行**全部** FSM 治疗 ⇒ 满血也不打断 | 取消开场预读（函数空转保留可回滚）；触发器改只放行 `IsOpeningHealCast()` |
| 7 | 法/萨不打断 | `PlayerbotAI::UpdateAIInternal()` 在引擎 tick 合上 `m_fsmCastLock`，`PlayerbotAI::CastSpell()` 直接拒；`DpsFsm` 全文无打断切片 | 新增 `dpsfsm::TickInterrupt()`：TBC 全职业打断表（拳击/盾击/脚踢/法术反制/大地震击/制裁之锤/重击/冲锋），消费 `enemy casting interruptible target` |
| 8/9 | >5 只不 AOE；口径错 | `AoeCount10/30()` 读 `pack/engaged`：以 **bot** 为圆心固定 10/30 码；落点技（暴风雪/烈焰风暴/种子/飓风/乱射）从未按落点算 | `BuildSnapshot()` 一次 60 码扫描算 `aoe10/aoe30`：圆心=落点技的当前目标、半径=`spellradius.dbc`；`AoeCount10/30` 改读新字段 |
| 10 | push 过不了非战斗限制 | `CombatPrepActive()` 要求 bot / 驱动者 / 目标**三者都不在战斗**，`CanExecutePreparedPull()` 直接 `execute-no-active-prep` | 手动 push（`HasPendingManualPull()`）豁免准备窗口 |
| 11 | 引导应每秒重判 | `Snapshot.casting` 含引导，各职业 Tick `if (s.casting) return`；`UpdateAIInternal` 只给普通读条加延迟 | 新增 `dpsfsm::TickChannelReeval()`：1 秒一次，目标没了/站伤害区/有急病/撞仇恨门就打断 |
| 12 | 开了的门还挡 bot | mmap 生成器把 GO 碰撞烘成静态墙（`MapBuilder::loadGameObjects()`，无门状态），`PathFinder` 不认 GO；bot 侧 `MoveSplineInit::MoveTo()` 与 `WorldPosition::getPathStepFrom()` 按等值/白名单拒路，而 NPC 的 `PointMovement` 根本不看 path type | **2026-11-23 站长定案：不做**。曾试放行 `NOPATH/SHORTCUT/NOT_USING_PATH`（同层 + vmap 视线），站长判定"那本质上等于允许 bot 穿门"——本服 GO 碰撞烘在 mmap、门的 vmap 几何不存在 ⇒ 放行后连**关着的门**都能穿。已恢复原闸门；不烘 DOOR/BUTTON 的数据层方案同理不做。**现状保持：bot 仍会被门挡**，接受 |
| 13 | 治疗 OT → 坦克丢开怪目标 → 近战跟着 OT | 链条（站长 2026-11-23 当场确认）：`BossHealingThreat::Allows()` 只对 `IsBoss()` 限治疗仇恨 ⇒ 小怪战治疗**任何一口**都会 OT；上一版救场策略只要"这只怪在打队友"就置 `rescue`（`TickTankFsm()`）⇒ **远程怪 OT 治疗一下就触发救场**，坦克丢开开怪目标跑过去；坦克一走，挂在他身上的近战怪立刻转去打最近的近战 DPS（"T 走远后近战又 OT"） | 救场收窄：只有 ① 这只怪是**近战**攻击者（`PossibleAttackTargetsValue::IsMeleeAttacker()`）或 ② 被打队友血量 ≤ `tank_rescue_hp`（默认 40%）才算 `rescue`；远程/法系怪在打治疗不再触发，坦克保持当前焦点。加 `[TANK-RESCUE]` 诊断（5 秒一条，含 `melee=`/`dist=`）。**站长追加：近距离（≤ `tank_rescue_range`，默认 8 码）的救援目标不受上面两条限制**——接手只是原地转目标/一拍，不存在"走远导致近战 OT"。治疗仇恨预算本身未动，待复测 |
| 14 | 骷髅/prio5 不能转火被动怪 | `PossibleTargetsValue::IsValid()` 的 `partypos::EngagedByParty()` 首行 `!IsInCombat()` 就把未接战目标判掉；`RtiTargetValue` 要求骷髅已在候选内；prio5 越权已在 `82c2fecb`（11-20）拆掉 | 新增 `PossibleAttackTargetsValue::IsOrderedFocus()`（真人骷髅/prio5），候选豁免；`WaitingForTankThreat()` 只对"完全没人接战"的点名目标放行 |

**2026-11-23 追加（云端实测）：熊 T `.bot pull` 卡住，战士 T（zst）正常**

- 证据（云端 `Server.log`，只读取样）：熊=叶绿（`Elyndria`，feral）的 `[PULLCHAIN]` 里 `action=faerie fire (feral)`、`range=-1.00` 是日志占位、`castlock=0`；同一时段 `[FSM-CASTLOCK]` 的"引擎施法被拒"是各职业常态（fear ward/cleave 等），**不是**本因。
- 原归因（**2026-11-23 20:40 已撤回，不能作为现行根因**）：熊的起手技能是 **debuff 型**，走 `CastAuraSpellAction::isUseful()` = `CastSpellAction::isUseful() && !ai->HasAura(spell, target)`。当时怀疑目标身上已有 `faerie fire (feral)` 导致动作无用，但日志没有证明该条件命中。
- ~~修复：`ai->HasAura(actionName, target)` 为真 ⇒ 按"已起手"处理~~ —— **2026-11-23 20:40 更正：该归因不成立（站长判定），已撤销。** 依据：`[PULLCHAIN]` 里熊的 13 次 `started` 说明 FFF 起手确实是能发出的；`CastAuraSpellAction::isUseful()` 的 `isOwner=true` 只拒"自己挂过"的那一种，日志样本无法证明这个条件命中过。
- 现只保留**诊断**（`PullActions.cpp → PullAction::Execute()`）：主起手失败时写 `[PULLWHY] bot opener=<技能> id=<法术> 失败 target/dist/hasAura/castlock/moving/form/mana`（2 秒节流）；`PullRequestAction::CommandReply` 把**发给玩家的回复原话**落 `[PULLREPLY] bot=.. -> player: <text>`。下次线上再卡，这两条即可定位（是命令层拒绝、准备窗口、还是起手失败）。
- **2026-11-24 进一步更正**：`[PULLCHAIN] phase=started` 仅表示 `SpellStart()` 返回成功后更新了拉怪状态，不能证明技能已发出或已接战；核心仍可能在实际发出前的 `CheckBotTargets()` 取消施法。下述门禁修正替代此前用 `started` 推断技能正常的结论。
- **2026-11-23 追加（站长口径）**：开怪距离**整体压低 2 码**（`PullActions.cpp` 的 `kPullRangeShorten = 2.0f`）。`NeedsPullPosition()` 的阈值改成 `maxRange - 2`，`ReachPullAction` 的落点上限同步提前 2 码；同时把显式起手分支从"中心距平方 vs DBC maxRange"改成与核心一致的"战斗接触间隙"，消除"核心允许施法、预检却要再走近"的 1.5~3 码带子（熊的 FFF 上限贴着 30 码，卡在这条带子里就会原地重试直到 45 秒超时）。常量可调（1.0/3.0）。
**2026-11-24 复审修正**

- 正式环境无锚点路线使用实际目标距离和视线决定何时停步。怪群数量权重只参与候选排序，公式为实际距离除以（1 + 每只权重 × 附近同类怪数量）。`PullActions.cpp → NeedsPullPosition()/ReachPullAction::Execute()` 按核心射程比较中心距。最大射程内收 2 码，并保留最小施法距离。
- 真人拉怪指令被机器人坦克接受后，其他机器人距接令坦克超过 25 码才使用原生跟随。进入范围时停止移动；没有机器人坦克、队伍接战、指令结束或后发 `follow` 时退出这一轮临时流程，脱战后恢复普通 `follow`，旧开怪预约不能重新接管。下一次新开怪命令仍可启用 25 码规则。骷髅标记只在战斗中影响机器人选靶。
- **2026-11-24 后发 `follow` 的取消修正**：站长补充普通 bot 通常在开怪命令之后出现“不动或掉队”。旧 `FollowChatShortcutAction` 只调用 `ClearManualPull()`，仍留下拉怪目标、pending 与起手移动；普通 `FollowAction` 又拒绝带拉怪目标的角色。与此同时，其他 bot 的 25 码跟坦克流程没有显式 `follow` 退出入口，即使已在 25 码内等候，也会继续拦截普通跟随。该代码链路可离线复现；现有线上片段没有完整记录此次 `follow`，不能据此断言现场只有这一原因。
- `ChatShortcutActions.cpp → FollowChatShortcutAction::Execute()` 现在先在 Opening 所有权下执行 `PullEndAction`，恢复保存的宠物状态、移除临时拉怪位置、清除目标/pending/计时与自身起手移动，再清理手动权限。`PlayerbotAI.cpp → UpdatePlayerPullFollow()` 为该接令 bot 取消当前这一次跟坦克流程，并在接战时记住已结束的开怪命令，防止快速脱战后被旧预约重新接管；真人坦克不作为此流程的坦克候选。`PullStrategy.cpp → AllowManualPull()` 为新开怪命令递增序号，使新命令仍可启用原有 25 码规则。机制移动及施法移动门继续优先。
- 本轮提取实际生产取消入口、拉怪结束/清理及跟坦克更新函数，并使用核心 `MovementOwnership` 做离线验证：旧版失败 17/42，第一版取消修复在追加生命周期要求后失败 3/42，最终修正版 42/42；既有开怪回拉 37/37 仍通过。测试包含起手前/已起手回拉取消、第一帧前收到 `follow`、范围内等候、无机器人坦克、个人/队伍脱战不重入旧预约、新开怪重入、宠物状态恢复及机制优先级；环境依赖使用替身，尚无游戏内验收。详细证据留在 `_agent_tmp/follow_regression_20261124/`。
- 本轮最终整合源码在本地 WSL `Ubuntu-20.04`、`/root/nb-build` 完成 `mangosd` 编译及链接，退出码 0、编译错误 0；构建后全树同步核对 `changed=0 new=0`，二进制 MD5 为 `92f1e5bca4f20f32b11034708f98107f`。尚未部署，不能将本地编译和离线结果视为游戏实测。
- `DpsFsm.cpp → TickTankFsm()` 用实际近战挥击状态及可攻击距离判断小怪对队友的近战压力。远程普通接管检查坦克手上各怪是否领先至少 1000 点仇恨。2026-11-24 站长撤销防露背限制，坦克追击、回拉、冲锋和拦截恢复原有准入。
- 熊坦和防战的群嘲要求技能范围内至少 4 只符合条件的 OT 怪。防骑圣疗可救自己及同队坦克。当地 WSL 编译和链接通过，群嘲、圣疗、移动朝向及开怪流程待游戏内验证。

**2026-11-24 手动 pull / push 准备循环与起手被拦截（本地修正）**

- 现场：Zangos（263）反复收到“正在移动/准备起手”，45 秒后超时；站长确认所有坦克能正常停下，战士远处走近射击正常。排除“停不下来”为本次归因。`follow` 会主动清除手动拉怪，不能把紧随其后的恢复跟随算成异常取消。
- `Spell.cpp → CheckBotTargets()` 在实际发出前调用 `TargetCastAdmission.h → Allows()`；旧代码对直接起手目标无条件调用 `DpsFsm.cpp → WaitingForPreparation()`。手动 ranged pull 没有准备预约时被 `waiting-no-active-prep` 拦下；准备完成时又被 `waiting-prepared-pull-reservation` 拦下，形成“等待坦克起手，却把坦克起手也拦住”的循环。现在仅坦克本人的确切拉怪目标、确切起手法术使用 `IsReservedOpening()`；pending 时仍需通过 `CanExecutePreparedPull()`，已起手的读条技能可在 pending 清除后正常发出。其他技能、目标、宠物以及队友继续走原门禁，控场/禁打/仇恨/机制检查保留。
- 骑士飞盾的弹跳预检另被 `DpsFsm.cpp → FsmAreaCanAffect()` 要求“已有至少两只接战敌人”拦住。指定链式起手现在允许第一只未接战目标，仍完整检查覆盖区域内的控场、禁打、仇恨和免疫；普通群攻保留接战数量要求。
- 线上另有连续 `dire bear form / form=0 / res=60`：核心 `Spell.cpp → CheckCast()` 的 `SPELL_FAILED_NOT_MOUNTED` 在此表示骑乘状态不允许施法。`PullActions.cpp → PullRequestAction::Execute()` 的手动坦克开怪入口补齐原生 `AttackAction` 已有的下马步骤，避免变熊/圣印准备一直重试。
- 离线验证使用实际生产 `TargetCastAdmission` 与 `FsmAreaCanAffect` 函数，替换环境依赖后编译运行：旧代码分别失败 4/13、2/9；修正后 22 项全部通过，包括错误技能/目标/宠物/职业、准备未完成、命令过期/取消、读条发出、控场/禁打/免疫及普通群攻限制。该验证不等于游戏实测。
- 本轮最终 `Ubuntu-20.04` / `/root/nb-build` / `-j12` 编译和链接通过，`error:` 0，三个修改文件与 D 盘源码校验一致；未剥离产物 MD5 `3c91f7b297d30968e43eddeccacfe440`。详细证据留在本会话 `_agent_tmp/pull_regression_20261124/`，未安装、未部署、未重启云端。
- **2026-11-24 按站长新口径替代旧行为**：裸 `pullback` 原来要求真实 `IsInCombat()`，脱战会直接忽略；现在 `PlayerbotAI.cpp → HandleCommand()/HandleCommands()` 将命令排入坦克所属线程，`PositionAction.cpp → PositionAction::Execute()` 保存下令者当时的位置，脱战时通过现有 `pull my target` 请求起手，只有拉怪预约成功才附加回拉流程。战斗中的裸命令仍直接回拉，`position pullback set/go/cancel` 保留。
- `PullStrategy.cpp → OnPullStarted()` 在起手后启动原有 30 秒回拉期限；读条未结束时不以回拉移动打断。`Unit.cpp → _UpdateAutoRepeatSpell()` 在注册射击后还有首发预热，组合回拉遇到自动射击槽且尚未接战时继续等待，避免回拉取消战士第一枪。`DpsFsm.cpp` 的普通远程等待和 `PullTriggers.cpp → PullEndTrigger::IsActive()` 的普通结束条件不再提前结束组合流程，`PullMultiplier::GetValue()` 禁止旧施法点覆盖此次保存的下令位置。回到选定区域后等怪；途中或等候时，任一正在攻击队员的敌人进入坦克实际近战范围且视线可达，即停止回拉并调用 `PullActions.cpp → ExecuteTankCombatPickup()` 接怪。救援、危险区域与既有移动优先级保留；新手动命令、follow、取消、目标失效、跨实例及超时清理组合状态，不无限重发 pull。
- 组合流程的离线验证提取实际生产入口、状态转换、回拉执行、接怪、结束触发和倍率函数，并替换环境依赖：旧版失败 14/37，新版 37/37 通过；同时原起手门禁 13 项和链式起手 9 项仍通过。该验证不等于客户端或游戏实测，远距寻路、技能实际发出及回拉接怪仍待游戏验收。构建证据留在本会话 `_agent_tmp/pullback_bare_20261124/`。
- 对方并行修改完成后，使用当前合并工作区在 `Ubuntu-20.04` / `/root/nb-build` 最终编译和链接通过，`error:` 0，七个修改源码同步校验一致；产物 MD5 `6a59de6f09235191302f5f6d5b284a32`。本次未安装、未部署、未重启云端。
- 站长随后要求整理、提交并同步到云。代码提交固定为核心 `7b3ce80f1`、PlayerBots `43af94b4`，剥离上传副本 MD5 `65c630a5f36fc12f00592c0cfbfbfd1b`；完整符号版仍在本地。候选二进制、核心 SQL 262/263 与清单已上传独立目录，两侧哈希、云端依赖及 `--version` 加载检查通过；SQL 仍随候选保存，未执行或放入自动应用目录。同步时有 2 名真人在线，本次未创建自动切换指针、未停服或安装；线上仍为原版本。同步回执留在 `_agent_tmp/pullback_bare_20261124/release/`，候选就绪不代表已经上线或完成游戏验收。

**验证**：`Ubuntu-20.04` / `-j16` 增量构建 `mangosd` 退出 0，`error:` 0；产物 MD5 `173cfc9b6a2d67d785c0a59b7c0069f9`；离线回归 `BossPullGeometryTest`（31579 检查）/`ExplosionMovementPolicyTest`（4920）/`EncounterMovementLockTest.py`（22）全过；二进制内含 `[DPSFSM-KICK]/[DPSFSM-CC]/[DPSFSM-CHANNEL]/[DPSFSM-MELEE-CLOSE]/execute-manual-push` 五个新标记。**未安装、未重启、未部署、未做游戏内验收**；#3/#4/#8/#9 的行为收益需要真机日志（`[THREAT-GATE]`、`[DPSFSM-MELEE-CLOSE]`、`[DPSFSM-HB]`）复核。


#### 2026-12-18：控制正在追打队友的怪物

- 公共救急从怪物当前受害者或攻击目标确认队友受袭。牧师可用心灵尖啸，圣骑士可对威胁低血量队友的怪物用制裁之锤，术士可对可恐惧的目标用死亡缠绕。非坦克队友血量不高于 50%，且追击者在萨满 15 码内时，萨满可放土元素图腾，土元素对追击者使用原生攻击和嘲讽。继续检查技能冷却、距离、控制免疫、已有控制及读条预约。
- 马瑟里顿的深渊火魔实际攻击队友时，目标准入放行上述救急控制和土元素护主动作。群体技能继续按各受影响目标做原生准入。参考 `PartyControl.h → PartyAttackVictim()`、`DpsFsm.cpp → ShTickEarthRescue()` 和 `TargetCastAdmission.h → Allows()`。
- Windows x64 Release、WSL Ubuntu-20.04 Release 及 18 项离线策略断言通过。尚无改动后的技能命中或护主实战记录。

#### 2026-12-02：救急恐惧、长控准入与瞬发失败回传（本地完成，未上线）

- 术士控制失败的线上取证见本会话临时报告：死亡缠绕79次起手全部以`SPELL_FAILED_NOT_READY`结束，没有`SPELL_GO`，同时反复抢断正常输出。不能把FSM软归因伤害或“请求已受理”当作技能实际发出。
- `TargetCastAdmission.h → IsEmergencyFear()/Allows()` 区分死亡缠绕、恐惧嚎叫、心灵尖啸、破胆怒吼与排队长控：救急恐惧可以作用于已接战的当前击杀目标；普通恐惧、放逐等仍走原长控选人规则。已通过目标准入的纯长控不再落入输出仇恨门；禁打、禁打断、既有控制保护、首领职责和未接战怪保护仍保留，未修改任何ignore/prio。
- `DpsFsm.cpp → EmergencySpellReady()/EmergencyFearSafe()/FsmCast()` 在取消原读条前检查完整主目标准入及打断技能预约；群恐逐个复核候选敌人的最终门禁，实际施放时继续保留原生复核。
- `Spell.cpp → SpellStart()/Prepare()` 返回瞬发技能在`cast()`中的实际结果，避免最终拒绝仍记为成功行动；有读条、下一次近战及自动射击的排队语义保留。`UseItemAction.cpp → BotUseItemSpell::ForceSpellStart()` 同步传递该返回值。
- 本地`Ubuntu-20.04`完整构建通过，未剥离产物MD5 `bcf32e59304cbca3c9bdc1d20c08dd96`。ASan/UBSan离线验证：控制策略225项、原生施法入口170项、物品入口3048项均通过，救急执行和原生控制执行状态回归通过；恢复旧代码/旧准入的三组负对照均被检出。夹具使用显式世界/DBC/实际施法结果接口，不是游戏内命中或导航验收。
- 本轮副本测试0次，未部署、未重启云端。OT接怪圈与普通射程走位的协调缺口仍单列，不能用本次控制修复冒称移动问题已验收。完整构建、源文件校验及负对照证据保留在`_agent_tmp/control_fix_20261202/`，不提交原始日志或敏感交接。

---

### 武器临时附魔按专精选择（2026-12-12）

替代 2026-12-10 通用“先石后油、按武器子类猜油”的规则。`WeaponEnchantPolicy.h → ForSpec()` 为九职业三个天赋树分别声明选择；`PlayerbotFactory.cpp → AddConsumables()` 与 `DpsFsm.cpp → TickPrepCore()` 共用声明，执行器复用既有物品施放流程。

| 职业 | 第一系 | 第二系 | 第三系 |
|---|---|---|---|
| 战士 | 武器：石 | 狂暴：石 | 防护：石 |
| 圣骑士 | 神圣：回蓝油 | 防护：法伤油 | 惩戒：石 |
| 猎人 | 野兽：石 | 射击：石 | 生存：石 |
| 盗贼 | 刺杀：职业毒药 | 战斗：职业毒药 | 敏锐：职业毒药 |
| 牧师 | 戒律：回蓝油 | 神圣：回蓝油 | 暗影：法伤油 |
| 萨满 | 元素：法伤油 | 增强：风怒，未学退石化 | 恢复：回蓝油 |
| 法师 | 奥术：法伤油 | 火焰：法伤油 | 冰霜：法伤油 |
| 术士 | 痛苦：法伤油 | 恶魔：法伤油 | 毁灭：法伤油 |
| 德鲁伊 | 平衡：法伤油 | 野性：石（仍需武器适用） | 恢复：回蓝油 |

70 级法伤油补给超级巫师之油（22522），回蓝油补给超级法力之油（22521）。选油高阶优先，同类降级，不跨类型兜底。石仍按剑斧/锤选适用物品，小队有风怒图腾不抹石。`PlayerbotAI.cpp → FindStoneFor()/FindOilFor()` 同样按专精声明约束旧策略入口。准备时比对所选油法术的临时附魔身份，有正确油即可替换旧石/错误油，限脱战日常准备窗口。

盗贼与增强沿用职业分支，本轮不扩展副手流程。上文 2026-10-31 盗贼主石副毒是历史设计；当前生产 FSM 实际为主手毒药，本次按现有职业分支保留。

验证：本地 WSL Ubuntu-20.04 完整构建 mangosd 成功，编译错误 0；生产规则表 44 项与抽取生产选油函数 9 项离线检查通过。未做游戏实测，未部署云端。

### 16. 2026-11-25 拉怪回执/队列一致性与起手位接近（站长实测）

**现象**：向坦克发 `pull` 后回执"已接收拉怪指令，正在向起手距离移动，到位后自动起手"，45 秒后又收到"已取消开怪：等待移动或起手超时"；熊坦最容易复现。站长定位：生产拉怪逻辑在视线/可达检查不过时，只"移动找位置"并返回**已处理**，但 `PullStrategy::RequestPull()` 从未执行 ⇒ 队列里没有这次拉怪，上层/夹具把回执当成已提交，之后一直等开战。

| 项 | 根因（符号为准） | 修复 |
|---|---|---|
| 回执≠队列 | `PullActions.cpp → PullRequestAction::Execute()`：`!manualTank && (!CanReachTarget || !CanDoPullAction)` 分支 `findPullSpot()` 后 `return true`，未 `RequestPull` | 先判"起手技能是否存在"（`PullStrategy::GetSpellName()` + 远程武器/近战分支）：存在但此刻够不到 ⇒ **先 `RequestPull()` 入队再移动**，回执改为"已进入拉怪队列：正在移动到有视线的起手位置，到位后自动起手"；根本没有起手技能 ⇒ 不入队、返回 false。熊坦的 `faerie fire (feral)` 是短距起手，最容易落进这一支 |
| 移动包"鬼畜" | `PullActions.cpp → ReachPullAction::Execute()`：每 tick 重新 `FindNearestCombatPosition()` + `MoveTo()`（自动 pending 没有 `IsManualPullMoving()` 那道闸） | 参考生物追击：直接 `MotionMaster::MoveChase(target, gap, angle)`，追击生成器自己持续跟住目标；已经在追同一只（`GetCurrentMovementGeneratorType()==CHASE_MOTION_TYPE && GetChaseTarget()==target`）直接返回，不重发。`gap = 起手距离 - target->GetCombatReach()`（核心 offset 是"触及+offset"） |

**验证**：本地 `Ubuntu-20.04` / `-j16` 增量构建 `mangosd` 退出 0、`error:` 0，产物 MD5 `e56f081760acd333d4971847ac0a935b`；模块提交 `f5d98556`。**未安装、未重启、未部署、未做游戏内验收。**
**遗留**：起手位接近不再走 `FindNearestCombatPosition` 的安全点求解（按站长口径"MoveChase 就够"）；若实测发现接近途中会踩地板危险/未参战怪仇恨圈，再补一次"接近前安全检查"。

### 2026-12-12 pull 误清战斗状态与暴风雪引导重评

站长反馈：`pull` 导致自己脱战；两怪一级暴风雪补减速可以保留，但怪离开落点应打断，仇恨足够后应打断一级改放最高已学等级。

- `PullActions.cpp → PullRequestAction::Execute()` 与 `PullStrategy.cpp → RequestPull()` 原先调用 `PullStrategy.h → ClearStalePartyCombat()`：仅凭没有近战 victim/attackers，就对本人和同图组员（含真人）直接 `ClearInCombat()`，前者甚至在目标过远或无效拒绝之前执行。治疗/远程可以只有敌对引用或战斗计时，核心 `CombatManager.cpp → Update()` 才拥有这些脱战条件。现移除清理函数与两处调用，保留 `HasCombatEnemy()` 的接怪分流职责，脱战归核心处理。
- `DpsFsm.cpp → TickChannelReeval()` 原先只接受 `SPELL_STATE_CASTING`，漏掉核心实际引导状态 `SPELL_STATE_CHANNELING`；`PlayerbotAI.cpp → ai::dpsfsm::Update()` 的提前观察入口又只覆盖暗牧，法师会被整段施法等待挡住。现 `CheckChannelCast()` 在施法等待前覆盖法师与暗牧，每秒通过 `AdmittedAreaCast()` 检查原地面落点；足迹不再有效、控场或仇恨门不通过时取消引导并释放等待。
- `DpsFsm.cpp → UpgradeBlizzardChannel()` 对一级暴风雪按实际落点复用群攻目标数（`aoe_pack` 默认 3）、免疫/控场/接战与共享仇恨门禁，再通过最高已学等级的冷却、GCD 及原生 `CanCastSpell()` 法力/射程/视线等检查。替代法术可发才打断一级，经 `CastIdAt()` 发出并记账。`FsmAreaCanAffect()` 新增可选目标数入参供同一空间查询复用，原调用默认仍为 2；两怪一级减速选择不变。

离线回归：`TankPullOrdersTest.py` 完整命令 327 项通过，恢复旧强制清战斗实现有 8 项失败；`ManualPullProgressTest.py` 78 项通过；`TankCombatPickupTest.py` 20 场景/40 项通过。`GlobalAreaThreatFsmTest.py` 使用核心原生状态枚举、生产观察/重评/足迹与施法包装函数，107 项通过，旧读条状态、旧暗牧入口与无升级三种负对照均被拒绝；`FsmDispatchTest.py` 100 项通过，急救/宁静回归通过。世界、逐怪仇恨答案与原生施法结果为显式替身，不代表游戏实测。WSL `Ubuntu-20.04` / `/root/nb-build` 完整构建 `mangosd` RC0、编译错误 0，产物 MD5 `87417a008a2598287f14d3ba2a9f2e99`；本轮六个生产文件构建前后散列不变。`ShadowDotTimingTest.py` 44 项有 3 项既有失败：旧夹具用生产已不存在的 `singleTargetOnly` 隔离单目标，连带两个填充断言失败；修改前后完整运行失败集合一致，相关暗牧生产函数未改。遵守站长明确命令，未运行本地副本测试，未安装、未重启、未部署云端。

### 16. 2026-12-12 群战 prio5 点杀与控制读条保护

站长实测：bot 读控制读一半又被转火打断去读输出，输出又没有落到 prio5；群战仍应先点杀 prio5。

- `DpsFsm.cpp → InterruptForRetarget()` 只打断敌对伤害读条，经 `IsNonDamagingControl()`/`IsPositiveSpell()` 保留控制、治疗和正面法术；`TryPriorityPreempt()` 与 `TryEncounterAddFocus()` 改用它，不再用无差别 `InterruptNonMeleeSpells(false)` 掐断刚起手的控制。
- `DpsFsm.cpp → PrioritySingleTarget()` 在 `m->priorityFocus` 缺失时从已接战 `attackers` 重扫骷髅/prio5；`TryDamageLayers()` 在遭遇焦点/群战分支先于 `TryThreatAllowedAoe()` 点杀该目标。
- `SelectSingleDamageLayer()` 增加显式目标参数并透传给 `SelectSingleDamageTarget()`：“prio5 单点”现在真的钉在 prio5 上，不再回落到 `bot->GetVictim()` 或 AoE；目标不通过仇恨/伤害准入时整 tick 停手，不铺 AoE。
- 普通战斗顺序保持 控制 → prio/骷髅 → AoE → 多目标 → 单目标；控制层仍先于点杀，控制读条期间其它转火不再打断它。

离线：`CombatDecisionLayersTest.py` 101 项行为检查 + 20 项源码 wiring（焦点分支先 prio5、控制先于 prio、`InterruptForRetarget` 不含无差别打断）通过。世界、施法和仇恨为显式替身，不代表游戏实测。WSL `Ubuntu-20.04` 整服增量构建链接 RC0、`error:` 0，产物 MD5 **`bae1d481303975bf0fe25957559890fc`**；未安装、未重启、未部署云端。


### 2026-12-13 多目标单种预铺与同套毁灭天赋按团队选择火暗

本节替代上文旧多目标“铺完整 DoT 表、运行时比较各 DoT 价值”的描述，以及毁灭术固定暗影箭/由已有牺牲增益倒推填充的描述。站长明确：常规战斗先控制、再 AoE、再多目标、最后单目标；保留既有骷髅/prio5 点杀优先规则。每个专精只需一种预铺 DoT，前五只已接战目标足够；技能由开发时比较后写入策略。

`DpsFsm.cpp → BuildNearbyEnemies()/MultiDotSpread()` 复用原有范围候选和按绝对血量排序的快照，补上已接战过滤，检查前 `multidot_max`（默认 5）只。当前目标同样参与，每只单独过仇恨、自己光环和原生施法检查；已有自己 DoT 不提前覆盖，某只被拒继续检查下一只。每拍最多一发，下拍重新从控制/AoE 判断；能群攻即转群攻，目标不足或已铺完则进入单点。移除旧团队 DPS 速率估计和运行时多技能价值排序；暗牧当前目标的触续期不再阻塞多目标预铺。

`DpsProfiles.h → DotProfileOf()` 固定选择：暗牧痛、痛苦/恶魔术腐蚀、标准毁灭献祭、鸟德月火。元素萨和火法保持不预铺；当前目标完整 DoT/诅咒维护仍归各自单目标循环。毁灭火暗使用同一套标准天赋；只读从库核对杂毛小鸡已学灾祸 5、强化献祭 5、琥珀风暴 5，没有强化腐蚀，不能把暗毁当成另一套缺火系天赋的专精。

离线比较使用本服 70 级已学等级模板与系数：腐蚀全程约 `900 + 0.936 × 法伤`，无常 `1050 + 1.2 × 法伤`；标准毁灭献祭含直伤约 `[(327 + 0.2 × 法伤) × 1.25 + 615 + 0.65 × 法伤] × 1.1`，占用 1.5 秒，未强化腐蚀占用 2 秒。以 火、暗法伤均为 1000、不计暴击/目标易伤、分别计相应 15% 牺牲增益为例，火方向献祭/腐蚀全程约 2434/1836，暗方向约 2116/2111；按占用时间仍是献祭优先。高法伤时不能据此宣称献祭全程总伤在所有条件下最高，本次取的是预铺的施法占用收益和起手直伤。痛苦在增效腐蚀 3/传染 5/暗影掌握 5 下，1000 法伤腐蚀约 2525、无常 2475，腐蚀又是瞬发；恶魔保留强化腐蚀。厄运首次伤害需 60 秒，留在既有诅咒策略，不作为预铺。

`WarlockAuraPolicy.h → TeamPrefersFire()` 按同图、存活且在世界内的组员已学天赋判断团队支持，`DpsFsm.cpp → WarlockDestructionUsesFire()/WarlockPetForTeam()/PrepareWarlockPet()` 共用方向：

| 团队配置 | 填充 | 准备牺牲宠物 |
|---|---|---|
| 有织影牧师（含同时有灼烧） | 暗影箭 | 魅魔：暗影之触 |
| 没有织影，有强化灼烧法师 | 烧尽 | 小鬼：燃烧之愿 |
| 两者都无，有其他强化暗影箭术士 | 暗影箭 | 魅魔：暗影之触 |
| 两者都无，也无其他提供者 | 烧尽 | 小鬼：燃烧之愿 |

未学烧尽时填充和宠物都取暗影方向。正确牺牲增益在身不重复召唤；团队方向改变只在脱战准备更换错误宠物/增益，复用原生召唤与既有 8 秒宠物等待，战斗中不为换增益重召。恶魔术继续恶魔守卫、不牺牲。本表是根据团队天赋支持写入的策略，不预测易伤实际覆盖率，也不声称所有装备、抗性和战斗时长下数学最优。

离线 ASan/UBSan：`CombatDecisionLayersTest.py` 147 项行为检查及 20 项源码接线检查、`ShadowDotTimingTest.py` 44 项及 5 个负对照、`WarlockTeamPolicyTest.py` 495 项及旧光环驱动负对照全部通过；复用输出层夹具的邪蹄群攻 26 项、禁打 AoE 31 项通过。暗牧夹具已把旧的、生产不存在的 `singleTargetOnly` 换为真实已接战目标数条件，上节记录的 3 项夹具失败在本轮消除。世界对象和原生结果仍为显式替身。

本地 WSL `Ubuntu-20.04` / `/root/nb-build` 整服构建与链接 RC0、编译错误 0，产物 MD5 `57904d919c130e0f3e0ad4fdf0d346cb`；本轮四个策略源文件构建前后散列不变，连同补齐公共类型声明的 `EncounterPositioning.h` 共五个生产文件与实际构建副本逐一一致。编译先暴露该头文件缺少 `BotHazardEscape.h`，本轮仅补 include，未改变其移动逻辑。构建使用当时整合工作区，期间另会话有 10 个后续源码差异，本次结果不涵盖那些后续版本。本轮没有启动服务器或运行副本测试，没有部署。完整数据比较、散列与构建日志留在本会话 `_agent_tmp/multidot_20261213/`，不提交角色原始数据。

### 2026-12-13 战斗优先级、固定回蓝与指令合怪

`PlayerbotAI.cpp → dpsfsm::Update()` 在常规读条等待前先尝试控制，再检查打断。AoE、多目标预铺 DoT、单目标随后由 `DpsFsm.cpp → TryDamageLayers()` 处理，紧急治疗和危险规避优先。治疗有已学技能且有合适机会时也参与控制和打断。

`UseItemAction.h → DrinkAction::Execute()` 使用魔法点心的原生固定回蓝光环 46755，基础速率每 5 秒 1200 法力，持续 30 秒。`DpsFsm.cpp → ManaNeedsRecovery()` 在低于 80% 法力时进入恢复，已开始喝水且仍可安全坐下的机器人会续喝到满蓝。

2026-12-14：`Refreshment.h` 的食物光环改为魔法点心（物品 34062、触发法术 44166）的 33725，按原生进食周期每 5 秒恢复 1250 生命。吃喝动作按资源需要应用对应光环。

`TankPullOrders.h → Assign()/AcceptGather()` 在普通队伍的 `pull`（远程起手）和 `push`（近战进场）中登记同一批有资格的坦克。指定坦克起手，空闲副坦先到接应位置，已接战的坦克带自己手上的怪会合。`DpsFsm.cpp → TickTankGather()` 使用队伍非坦克的位置决定怪的远侧，安全路线可达时引导坦克到同一个点，让怪转身背对队友。遭遇指派、危险规避和显式后续命令按各自的站位规则处理。

本地 WSL `Ubuntu-20.04` 整服构建通过，mangosd MD5 `248c58bda97bb6fe50c7685764cf7805`。指令 399 项、12 个负对照及新增 11 项合怪移动检查通过。旧移动夹具的 3 项失败在改前基线重现。本轮未做副本实战。


### 2026-12-21　公共回蓝、个人爆发和六分钟单体木桩

本节替代旧版按剩余蓝量统一延后回蓝、唤醒依赖冰冷血脉尾段、元素萨固定补闪电盾的描述。

- CombatCooldowns.cpp → AllowCast() 对个人爆发和主动饰品检查 DpsFsm.cpp → HasPersonalBurstMana() 的 15 秒用蓝估算。这个估算不能保证后续一定能站桩 15 秒。爆发候选同步检查长冷却使用限制。
- DpsFsm.cpp → ShouldEvocate() 独立判断唤醒。优先使用可吃满的法力宝石、蓝药。缺蓝达到 60% 时考虑唤醒，个人爆发期间付得起下一发则继续输出。生命分流保留生命高于 55% 的安全条件。激活、暗影魔、萨满之怒、法力之潮按预计回复量判断缺口。
- DpsFsm.cpp → HunterRecovering() 按 10% 进、30% 出维护蝰蛇守护。回蓝中保留宠物、自动射击和有余量的稳固射击。萨满的输出与公共维护共用 ShamanShieldPolicy.h，已学水盾时优先水盾。
- 公共近战在 60 码内无候选时可重新接近队伍正在交战的已知远处当前目标，保留选怪限制。木桩不验证副本走位和换目标表现。

固定七个角色，各打一只 500 万生命木桩。服务器计时 360 秒，含起手和归属宠物，保留资源消耗和冷却。地图 1 沿用非团本长冷却限制，无团队增益或外部治疗。每个专精仅一份最终样本，前后半按约 10 秒累计伤害插值，不能当作满增益理论极限。

| 专精 | 装等 | 全程 DPS | 前 180 秒 | 后 180 秒 |
|---|---:|---:|---:|---:|
| 元素萨 | 110 | 806.2 | 956 | 656 |
| 奥法 | 113 | 639.6 | 834 | 445 |
| 火法 | 109 | 593.2 | 783 | 404 |
| 毁灭术 | 108 | 545.7 | 880 | 211 |
| 战斗贼 | 108 | 462.8 | 449 | 477 |
| 狂暴战 | 109 | 445.9 | 469 | 423 |
| 兽王猎 | 111 | 414.9 | 452 | 377 |


### 2026-12-21　25 人六分钟木桩与同专精实战对照

替代 12 月 5 日只凭射击窗口调整就认为多重可以在单体施放的结论。DpsFsm.cpp → FsmAreaCanAffect() 原有的范围伤害至少两个目标要求也会拦住多重射击、旋风斩。两技能普通门槛改成一个有效目标，保留仇恨、控场、误拉和忽略检查。奥术射击仍用于调整平射窗口。PlayerbotFactory.cpp → InitPet()、HunterActions.cpp → FeedPetAction::Execute() 和模拟建宠入口将快乐补至上限，避免首次衰减就跌出快乐档。

本地标准 25 人单体木桩两轮，首个伤害包起各 360 秒，开场耐力、野性、智力、王者各覆盖 25 人。修复前后四名兽王猎多重分别为 0/0/0/0 和 31/30/29/27，狂暴战旋风斩 0 → 37。两轮四名萨满各 180 次采样均有水盾，复测六名毁灭术有外部治疗，分流 34～36 次。两轮猎人平均 631.5 → 507.7 DPS，人员不同且智慧审判触发合计 501 → 0，不能归因于多重。复测防骑开场 4725/5373 蓝，约 50 秒只剩 193，审判 0 次。四只猎宠仅见白字与杀戮命令伤害，需继续核对家族技能。后续比较应固定人员、装备、猎宠和团队回蓝，并记录实际覆盖。

海度斯历史回放按同场同专精首人死亡前比较其他成员中位数，另列含死亡的整场值。需拆开野性守护职责、低蓝时间、宠物伤害、水之墓与肮脏淤泥（38246，伤害和治疗降低 50%）。本轮未修改遭遇策略，未重新开副本。


### 2026-12-21　公共猎人风蛇与团队回蓝实测

公共机器人猎人统一使用风蛇，替代随机建宠和模拟默认掠食者的旧口径。PlayerbotFactory.cpp → WindSerpentEntry() 隔离真人和非公共账号。Pet.cpp → LoadPetFromDB() 在公用机器人猎宠载入时沿用宠物编号，采用风蛇模板。PlayerbotFactory.cpp → PrepareWindSerpent() 保留被动和已学技能，将主动自动施法限定为等级对应的闪电吐息，70 级为 25012。海度斯自然相的自然伤害免疫仍会影响吐息。

本地 0 档标准 25 人六分钟木桩，防骑先接到攻击命令，约一秒后全团跟进。伤害 6060820 与木桩扣血相符，团队 16835.6 DPS。四名猎人平均 665.1，宠物平均 189.0，闪电吐息伤害事件各 122～139 次。防骑 38 次审判，四猎各获智慧审判回蓝 9028～9842。同一元素萨 Sadzioh 与无智慧审判场相比，后半程 541 → 748 DPS。人员与坦克接战不同，无法分离风蛇、团队回蓝及其他差异的独立贡献。术士 Keeith 在 180 次采样中有 97 次生命不高于 55%，分流仅 21 次，需核查治疗分配。历史六场海度斯的同专精对比还应区分抗性职责、早死和减伤害的肮脏淤泥。


### 2026-12-21　128 档团队木桩复测

海度斯使用 128 档（phase 1）。公开装备栏 25 人 413 件逐槽符合固定表。73 级木桩 360 秒，第一笔伤害起计，含宠物，实际扣血与窗口伤害一致。首轮防骑未普攻、双熊未接战，团队 16504 DPS。复测木桩进战后向防骑和双熊发攻击指令，再向全团下令，三坦均有白字，防骑 41 次审判，玩家角色合计触发智慧审判回蓝 2346 次。团队 6944160 伤害，19289 DPS，前后半 19722 / 18857。16 名输出合计由 16495 到 18048，四兽王平均 763.5，其中宠物平均 214.5。两次重新招募，不能把差额全部归给智慧审判。

木桩 190014 的本地 ignore_mode=4 只免仇恨。AttackAction.cpp → AttackOrdered() 的普通攻击指令没有建立手动拉怪授权，PossibleAttackTargetsValue.cpp → AllowsTargetWithoutControl() 会拦尚未进战的免仇恨目标。另一路无数据库配置的被动怪在没有受害者时经 IgnoreModeOf() 默认忽略坦克。复测只改变测试下令时机，未修改公共准入、数据库或海度斯策略。后续同类木桩先核实三坦的攻击目标和实际审判覆盖。海度斯历史样本前四分钟四波、前五分钟五波，每波四只各 43086 血。按本体 3414600 血和清完全部小怪估算，四分钟需要 17100 有效 DPS，五分钟需要 14254。木桩不覆盖抗装、转火、免疫和控场损失。

### 2026-12-23 主坦预读按当前治疗职责执行

- 踏潮者七治疗实战中，按施法开始包与前一帧血量配对，主坦至少 99% 血时有 220 次圣光闪现起读，其中 64 次队里有低于 50% 血的存活成员。采样不能判定这些伤员都在该治疗的职责、视野和射程内。14 时 21 分至 26 分的六个完整分钟，171 次圣光闪现过量取消的预计有效量都为零。
- HealingStrategy.cpp → For() 把预读资格与维持持续治疗分开。踏潮者使用当时两名主坦专职治疗，随水之坟墓和恢复换班。玛瑟里顿沿用首领治疗分配。DpsFsm.cpp → ExecuteHealing() 仅允许当前负责该坦克的奶骑、牧师从已分配的治疗名单预读，替代从未分配的驱散名单抢先读条的旧路径。其他治疗仍按职责救治伤员。
- 满血预读排在实际治疗之后。TankMeleeDue() 在起读和末段取消时复用同一主副手判断，前者检查本次读条内的近战攻击，后者检查剩余读条时间。原错开施法和过量取消阈值保留。

### 2026-12-24 祖阿曼妖术领主马拉卡斯
- malacrass.cpp → Current() 通过通用实例存储查首领和助手，核对召唤来源，其他召唤物只查首领周围 65 码的已加载区域。观察施法与光环，不读取首领 AI 的内部计时。按变形、休眠、放逐和束缚亡灵的实际可用性匹配。玩家施放的控制同样受保护，真人不会被自动当作机器人控制者。
- ControlAttempt → Observe() 在开战后给新指派预留 8 秒开始施法。未见执行则排除该助手当前失败的控制者，换人或集火。已有读条或光环不计入该等待。8 秒为初始策略值，未实战标定。真人骷髅不新分配控制，已生效的控制继续保护。无控助手优先集火，合法骷髅和五级优先目标保留优先权。
- malacrass.cpp → TankTargets() 有可用副坦时，已接住首领的主坦保持首领目标，单坦仍可接漏怪。EncounterPositioning.cpp 复用公共带离控制逻辑，只有实际落控才触发带位，忽略坦克职责的施法助手不参与平移。PullStrategy.cpp → GetPullActionName() 在需要保控时防骑改用单体审判起手，10 码内有受保护助手时停用奉献。
- PullActions.cpp → PullRequestAction::Execute() 保留原准入顺序，按失败环节说明原因。Windows x64 和 Ubuntu-20.04 Release 通过。离线覆盖 16 种职业组合、8 种助手、主副坦、控制、起手和奉献分支，纳洛拉克、埃基尔松、加亚莱回归及 EncounterCombatTest 通过。未实战或发布。
