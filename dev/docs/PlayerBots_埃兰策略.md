# PlayerBots 埃兰（Shade of Aran，532/16524）策略

> 定位：卡拉赞 10 人首领。Boss 原生 AI 在 ScriptDevAI（`boss_shade_of_aran`）；PlayerBots 侧没有专属目录，
> 靠参数表（`EncounterSpreadPolicy.h`）+ 通用 `add-focus` + 通用控制层。
> 号码：埃兰本体 **16524**；召唤的水元素 **17167**（`Conjured Elemental`，rank=1 精英，70 级）。

## 1. 站点口径（站长 2026-12-11）

1. **水元素交给术士放逐**：术士用 `banish`（首级 710，实战放 18647）控住召唤出来的水元素。
2. **没有被控的水元素还是要打**：不把水元素从集火里摘掉；控住了由通用 CC 保护挡在伤害列表外，失控就照常杀。
3. 术士自己的正常输出照旧，不额外改轮转。

## 2. 现状（代码 / SQL / 云端实测）

| 项 | 现状 |
|---|---|
| 水元素优先级 | 云端角色库 `ai_playerbot_priority_target`：`17167 = priority 4 / ignore_mode 133`（坦克 1 + 仇恨 4 + AoE 128，**没有 cc 位 256**）。`prio` 只是人工标注：优先级 + 标识符（`IsControlEligible()` 读 3/4 作为可开控资格） |
| add 焦点 | `EncounterSpreadPolicy.h → CombatRules()` 有 `{532,16524, priorityAdd=17167, addRadius=100}`；`AbilityRules()` 里埃兰带 `AB_ADD_FOCUS` + `adds_then_boss_ground_only` ⇒ `DpsFsm.cpp → TryEncounterAddFocus()` 会把水元素点成全队集火焦点 |
| 控制层被旁路 | `TryEncounterAddFocus()` 置 `m->encounterFocus` 后，`TickInner()` 里 `forcedFocus = true`，`TryDamageLayers(encounterFocus=true)` 那一支**不跑 `TickControlLayer()`**；而且 `PossibleAttackTargetsValue::CanStartCrowdControl()` 只要"有队员正以它为目标"就否决开控 —— 两条合起来让 prio4 永远变不成一次放逐 |
| 已做的修补（未部署） | `TickInner()` 在 `TryEncounterAddFocus()` 之前先跑一次 `TickControlLayer(ai,m)`：控上了就由 CC 保护把它移出伤害列表，控不上才落到 add 集火。通用顺序修正，不含 boss 名判断 |
| 云端实测（2026-12-11） | 战斗日志 `combatlog_instances.csv` 里 `Conjured Elemental(17167)` 只有真人术士放过 4 次 `18647`；**bot 一次都没放逐**。`Server.log` 里 `[DPSFSM-CC]` 在这段时间为 0 条，与"控制层被旁路"一致 |

## 3. 待验收

1. 一次埃兰实战，确认出现 `[DPSFSM-CC] ... spell=banish target=Conjured Elemental(17167)`。
2. 放逐生效期间，其它 DPS 的伤害列表里不再出现该水元素（通用 `ProtectBreakableCC()` 生效）。
3. 水元素失控（放逐被打断/结束）后，add 焦点把它重新列为集火目标。

## 4. 性能债（顺带记录）

`EncounterPositioning.h → TickExplosionBand()` 每次调用都用 `bot->GetMap()->GetObjectsStore()` **全图扫怪**找
`16524`/`15690`（埃兰/王子），并在循环里对每只候选调 `partypos::EngagedByParty()`。这违反"禁止全图遍历"，
应按实例存储（`GetSingleCreatureFromStorage`）或已知 GUID 取 boss；王子那条同源，见《PlayerBots_王子策略.md》。
