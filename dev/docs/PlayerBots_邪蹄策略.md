# PlayerBots 邪蹄（特雷斯坦·邪蹄，532/15688）策略

> 定位：卡拉赞 10 人首领。boss 原生 AI 在 `ScriptDevAI/.../boss_terestian_illhoof.cpp`（`boss_terestianAI`），
> PlayerBots 侧复用参数表 + 通用 add-focus；2026-12-12 将本体、恶魔之链的命名判据归入 `encounters/illhoof/illhoof.h`，不另写撒种选择器。
> 号码：邪蹄本体 **15688**（15687 是莫罗斯）、Kil'rek **17229**、Fiendish Portal **17265**、
> Fiendish Imp **17267**、Demon Chains **17248**。

**2026-12-31 更新**　恶魔之链（17248）改用角色库目标标记，取代 `EncounterCombat.cpp → BypassesThreatControl()` 中的专属免仇恨判断。模块脚本 `20261231_illhoof_chains_threat.sql` 只追加 threat 位 4。本次本地与云端均由 8 变为 12，保留 engage 和优先级 5。拆链选怪逻辑不变，种子爆炸波及的其他怪按各自标记检查。

## 1. 原生机制（可从脚本证实）

| 触发 | 行为 |
|---|---|
| 出生 / 回位 | 召 Kil'rek 17229（30066） |
| Kil'rek 死亡 | 给邪蹄上 Broken Pact 30065（受到伤害 +25%），30s（PRENERF_2_0_3）/45s 后重召 |
| 开战 10s 起 | 召 Fiendish Portal 17265（30171/30179），持续刷 Fiendish Imp 17267 |
| 邪蹄施放 30115 | 触发 30120 召 Demon Chains 17248，绑住一名玩家；链死 → 解除 30115；30115 被驱散 → 链消失 |
| 全程 | 暗影箭 30055 |
| 战斗 10 分钟 | 32965 狂暴 |

## 2. 职责口径（站长 2026-12-11）

1. **术士：只处理小怪。** 对场上所有目标持续释放 **腐蚀之种（27243）**；不做单体 filler，不追 boss 单体循环。
2. **坦克：把怪拉到刷怪点，然后一直放奉献，并拉住 boss。**
   - 到刷怪点（传送门 17265 的出生位置）集中小怪，防骑持续 **奉献 27173**。
   - 熊坦没有奉献，职责边界见 §5 待确认。
3. **链条出现：** 优先拆链救人，拆完回小怪/Boss。
4. 仇恨阈值仍按现有 100% 口径，不因本场改动。

## 3. 现状（代码 / SQL / 云端实测）

| 项 | 现状 |
|---|---|
| 拆链转火 | 已有：`EncounterSpreadPolicy.h → CombatRules()` 的 `{532,15688,priorityAdd=17248,addRadius=100}` + `DpsFsm.cpp → TryEncounterAddFocus()`；云端实测 9 根链全部 6–10 秒拆掉 |
| 术士撒种 | 已在用 27243（云端 `[THREAT-GATE] … spell=27243`），但**没有**"只打小怪 + 对所有目标撒种"的语义，仍按普通单体/通用 AoE 轮转走 |
| 小鬼 17267 | `20261126_illhoof_imp_threat.sql`：priority=0、ignore_mode=5（坦克不主动打、DPS 免仇恨等待）；代码 0 处引用 → 无主动转火 |
| Kil'rek 17229 | **全树零处理**（只有测试搭台 `SimMechanicProbe.h` 引用）；无 SQL 行 → Broken Pact 只能靠顺手打死 |
| 坦克聚怪到刷怪点 | **无实现**：`PositionRules()`/`AbilityRules()` 里没有 15688，`EncounterPositioning` 也没有邪蹄规则 |
| 奉献 | 防骑 Ceevea 在邪蹄战里 **36 次被拒**：`result=36 = SPELL_FAILED_IMMUNE (0x24)` |
| 找 boss | `AbilityRules()` 缺 15688 行 → `TryEncounterAddFocus()` 每 tick 用 `GetObjectsStore()` 全图找 15688（违反"禁止全图遍历"） |
| 骷髅标记 | `TryEncounterAddFocus()` 对 15688 显式屏蔽 RL 骷髅（`boss->GetEntry() != 15688`），与 `dev/docs/27` 的旧写法矛盾 |

## 4. 改动落点（按 `PlayerBots_遭遇模块编写规范.md` 判档）

1. **术士撒种语义** → 共享机制函数（`illhoof::SeedPolicy()`）：候选 = 17267 / 17248 / 17229；对同一簇内每个目标依次挂 27243，只要场上还有小怪就不切单体。不进专属目录，避免只服务一个 boss 的轮转。
2. **坦克聚怪点** → 参数表 + 现有移动原语：中心取传送门 17265 的出生坐标（`EncounterPositioning` 已有"按刷点做锚点"的能力，补 15688 规则即可），坦克在锚点半径内反复 27173；不新写移动执行器。
3. **奉献被 IMMUNE 拦截** → 先定性：是"以链/传送门为目标"被免疫，还是自中心形态判定错误；确认后再改选目标方式（自中心落地，不投给目标）。
4. **17229 / 17267 参数表** → `ai_playerbot_priority_target` 加行（`CombatRule.priorityAdd` 只有一个槽，已被 17248 占，故只能走 SQL 参数表）。
5. **去掉 15688 的两个硬编码特例** → 通用默认：补 `AbilityRules()` 行（消灭全图扫描）、去掉骷髅屏蔽。
6. **坦克仇恨不足** → 先测量再改：看邪蹄战里坦克的威胁技能施放序列与每秒威胁，不做无证据调参。

## 5. 待确认

1. 熊坦（Zangos）与防骑（Ceevea）分工：谁拉 boss、谁聚小怪放奉献？熊没有奉献，若要求"一直奉献"则必须防骑承担小怪。
2. "刷怪点"是否就取传送门 17265 的出生坐标（而不是邪蹄出生点或固定坐标）。
3. 坦克仇恨不足的判据：以"邪蹄战 DPS 能持续打到 100% 而不被压停"为目标，还是另有阈值。

## 6. 云端实测基线（2026-12-11 20:12–20:21，新包 d38a2544）

- 邪蹄 20:21:02 被击杀，全程 8.5 分钟；Kil'rek 死 5 次、链召唤 9 次全部拆掉。
- 输出：大海铭记不朽（真人站长）312 944、Aaraik 155 019、Sildrala 137 987、杂毛小鸡（真人）88 049、Emmari 85 044、Zangos 63 062、Ceevea 25 457。
- 阵容：2 坦 + 3 治疗 bot（Ugdar/Leshesso/Hanogg）+ 3 DPS bot（Aaraik/Sildrala/Emmari）+ 真人。
- 两个 DPS bot 出手频率只有 8.6–9.8 次/分（正常 20–30），被"100% 停手 + PRIO5 抢占每 tick 重入"同时掐住。
