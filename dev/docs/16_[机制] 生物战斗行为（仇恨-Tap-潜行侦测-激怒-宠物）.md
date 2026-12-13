# [机制] 生物战斗行为（仇恨/Tap/潜行侦测/激怒/宠物）— 2026-09-16 ~ 2026-10-07（本章合并自 10 章：[战术] 拜龙教徒 NPC 21382 停在远程距离却不攻击 — 2026-09-16 已修（本地，待推云）、[机制] Tap 规则补齐：NPC 伤害 >50% 抢走拾取权 —— 2026-09-22（源码改动，本地编译通过）、[机制] 34700「过敏反应」只应对玩家控制单位生效（上游 46d9a78d7）—— 2026-09-22（源码改动 + `dev/107`）、[上游bug] 2026-10-01 旧希尔斯布莱德「萨尔进战斗下马后不再上马」——`IsMounted()` 对脚本坐骑恒为 false（`e379374d8`）、[上游bug] 2026-10-01 宠物技能「尖啸」(Screech) **开着自动释放也不自动释放 ＝ AoE 分支传空目标被 `SPELL_FAILED_BAD_TARGETS` 拒掉**（已修，站长实测通过）、[机制] 2026-10-01 玩家"太远就能看到潜行 NPC"＝**唯一杠杆是那个 45 码上限**（cmangos 值；Trinity 用 30），外加 cmangos 独有的"粘住"缺陷、[机制] 2026-10-01 「怪物一进入隐身就发现旁边潜行的我」＝**隐身/潜行状态切换会额外排一次全场仇恨扫描**（`Unit.cpp`（原 :8917，行号可能已漂移，请按上下文符号名 grep 定位））、[自研bug] 2026-10-01 定案：「怪一进隐身就无视潜行抓我」＝**相位隐身法术挂的 SD2 脚本每秒扫一圈就 `AttackStart`**（`spell_detect_through_invisibility_mob`）、[机制] 2026-10-02 云端 guid 5300482「Unleashed Hellion」死后仍在近战+放技能 —— **已定案（四条链）并修复，2026-10-03**、[机制] 泥沼巨人「HP 0–30% 激怒 + 喊话」在英雄难度不触发 ＝ `event_flags` 只写了 `EFLAG_NORMAL`（`dev/166` 对齐官方清单）—— 2026-10-07）

> **合章说明（2026-10-16）**：本章由 10 个旧章合并；旧结论一律保留，被后续推翻/取代的已就地标注。

### ⚠️ 已被取代的旧结论（先看这里）
- ⚠️ `7467`（`Unit.cpp`（原 :8917，行号可能已漂移，请按上下文符号名 grep 定位）「隐身/潜行状态切换会额外排一次全场仇恨扫描」）⇒ **被 `7545` 降级为“次要放大器”**：同症状的真正主因定案在 **SD2 脚本 `spell_detect_through_invisibility_mob`**（相位隐身 32943 挂的 AuraScript 每秒扫一圈就 `AttackStart`，不看潜行/距离）。`7467` 的修改（`UpdateVisibilityAndViewNoAINotify`）**保留**，但**归因已迁移** ⇒ **以 `7545` 为准**。
- `7284`（宠物尖啸）⇒ **章内自纠**：最初“尖啸伤害恒为 0”的诊断**已作废**（提交 `a75a0fc93` 已整体撤销，站长实测尖啸有伤害）；真因＝AoE 分支把目标传成 `nullptr` 被 `SPELL_FAILED_BAD_TARGETS` 拒绝，已修、站长实测通过。
- `8860`（泥沼巨人难度位）⇒ **章内自纠 + 判定不换**：上一轮“Underbog Lord 没有喊话”是误判（只查了 `action1` 列），该行本来就有第 2 个动作（TEXT 2384）；站长判定**保持 2384 不动**，原准备的 `dev/168` 已撤下。
- 症状同名 / 根因不同（必须分节、各留证据）：`7370`（玩家侦测潜行 NPC，唯一杠杆＝45 → 30 码上限，`MAX_PLAYER_STEALTH_DETECT_RANGE`）／`7467` + `7545`（怪进隐身抓潜行，SD2 `spell_scripts` 16380 / 32811 / 32943）／`7754`（死后仍在近战 + 放技能，四条链已定案并修复）。
- `4249`（核心判定：`SPELL_AURA` 只对玩家控制单位生效）与 T14 的 `9937`（EventAI 数据）**分列**。

> 🧩 **分节提示**：本组内三种“潜行/隐身/死后仍在动手”症状**同名不同根因**，已按 `7370` / `7467`+`7545` / `7754` 分节保留各自证据，勿互套。

> 📎 **引用约定**：本文件的 `文件:行号` 与 `:行号` 引用已按 2026-10-16 约定就地改写为「`文件` → 符号名（原 :行号，行号可能已漂移）」。原文中少量**裸行号**（例如 `CreatureEventAI.cpp` 的 `1178`、`UnitAI.cpp` 的 `1269`、`SpawnGroup.cpp` 的 `175`/`326`/`357`）未逐一改写，**其行号同样可能已漂移**，请按上下文符号名 grep 定位。

---

### [战术] 拜龙教徒 NPC 21382 停在远程距离却不攻击 — 2026-09-16 已修（本地，待推云）

- **现象**：Wyrmcult Zealot(21382) 战斗中停在 35 码处站桩，不出手（玩家反馈"没有远程攻击却停在远程攻击范围"）。
- **根因**：`creature_ai_scripts` **2138201**（aggro 事件）action1 = **57 `ACTION_T_SET_RANGED_MODE`**，param1=**2**（`RangeModeType TYPE_PROXIMITY`，见 `UnitAI.h`（原 :100，行号可能已漂移，请按上下文符号名 grep 定位））、param2=**35** → `SetRangedMode(true, 35, TYPE_PROXIMITY)`（`UnitAI.cpp`（原 :986，行号可能已漂移，请按上下文符号名 grep 定位））→ 追击停在 35 码。
  该模式还依赖「main spell」，而 `AddMainSpell` **只取第一个**法术（`UnitAI.cpp`（原 :972，行号可能已漂移，请按上下文符号名 grep 定位） "only for first"）：21382 法术表(`creature_template_spells` setId=0) 首位是近战技 **32009 Cutdown**，真正远程的 Fireball(20714 / EventAI 用的 9053) 只在 EventAI 的 range 事件（event 9，0~40 码）里 → 站位正确但输出为 0。
- **旁证（运行日志）**：2026-09-16 16:11:30 `Server.log` / `DBErrors.log`：
  `ERROR:EventAI: Creature entry 21492 has ranged mode action but no main spell.`（`CreatureEventAI.cpp`（原 :1336，行号可能已漂移，请按上下文符号名 grep 定位） 的守卫：没有 main spell 时该 action **只写日志、什么都不做**；21492 = Wyrmcult Blessed，同营地同类）。
- **修复（站长定案 A：按近战怪处理）**：`dev/067_NPC21382改为近战模式.sql`，把 `action1_param1` 由 2 改为 **0**（TYPE_NONE＝近战模式；参照 2163703 注释里的 "Enable Melee Mode"）。21492 的可选同改留在该 SQL 注释中备用。

---

### [机制] Tap 规则补齐：NPC 伤害 >50% 抢走拾取权 —— 2026-09-22（源码改动，本地编译通过）

> ✅ **站长本地验收通过（2026-09-22）**：NPC 伤害 >50% 抢走拾取权的场景实测符合预期。

#### 现状核查（改前）

| 零售 Tap 规则 | 本端实现 |
|---|---|
| 首击归属 | ✅ `Unit.cpp` 伤害路径：`!HasLootRecipient()` 时 `SetLootRecipient(dealer)`；`Creature::SetLootRecipient` 用 `GetBeneficiaryPlayer()` ⇒ 宠物算主人、**纯 NPC 不设归属** |
| 副本内按组共享 | ✅ `m_lootGroupRecipientId` + `IsTappedBy`（代码里留着 cmangos 的 TODO "group situation need more work"） |
| 无 Tap（世界 boss） | ✅ `CreatureStaticFlags3::CAN_BE_MULTITAPPED` 直接跳过归属 |
| **NPC >50% 抢拾取权** | ❌ **未实现**：`m_damageByOthers` 只喂给 `Unit::GetModifierXpBasedOnDamageReceived`（**削经验**，≥100% 归零），**与拾取权无关** |

#### 改动（4 文件，已编译通过）

- `Unit.h`：加 `uint32 m_damageByNpcs = 0` / `bool m_tapStolenByNpc = false` + `GetDamageDoneByNpcs()` / `IsTapStolenByNpc()` / `SetTapStolenByNpc()`（头文件改动是必要的，否则无法区分"NPC 伤害"与"他人玩家伤害"）。
- `Unit.cpp` 伤害路径：**非玩家单位**（`TYPEID_UNIT` 且无受益玩家 ⇒ 守卫/友方 NPC 及其宠物）伤害累加，**> 目标最大生命 50%** ⇒ `SetTapStolenByNpc()` + `SetLootRecipient(nullptr)`；
  首击赋值处加 `!IsTapStolenByNpc()` 判断。
- `Creature.cpp::SetLootRecipient`：`IsTapStolenByNpc()` 时直接 return ⇒ **被 NPC 抢走后玩家再也抢不回来**（`SetLootRecipient(nullptr)` 仍可用）。
- 宠物/图腾有受益玩家 ⇒ 算玩家侧、不计入。⚠️ **副本内同样生效**（零售如此）：副本里友方护送 NPC 打掉 >50% 时本队会失去该怪拾取权。
- **生效与验收**：本地 Release 编译通过；4 个文件已同步云端源码树（md5 一致、原件备份 `/root/_srcbak_tap_manaforge_20260922/`），
  随 **04:06 nightly** 编译上线（同步时线上 3 人，未人工重启）。
  验收：① 让友方卫兵/护送 NPC 打掉某怪 >50% ⇒ 你和其他玩家都**不能再拾取**（该怪拾取权作废）；
  ② 宠物独自打 >50% 不影响归属（宠物算玩家侧）；③ 普通抢怪（玩家先手）行为不变。

---

### [机制] 34700「过敏反应」只应对玩家控制单位生效（上游 46d9a78d7）—— 2026-09-22（源码改动 + `dev/107`）

#### 现象/根因
- 植物园 **Laj（17980）**给自己叠 `34697 Allergic Reaction`（自身 buff），再由 34697 触发 **`34700`** 传染给附近单位。
- 我们库里 `34700`（`spell_template`：`AttributesEx = 2048`、`EffectApplyAuraName1 = 14`、`EffectApplyAuraName2 = 3`）**没有挂任何 SpellScript**：`spell_scripts` 查不到 `34700` 这一行 ⇒ 传染目标不做过滤，连**非玩家控制单位**（Laj 自己的召唤物等）也能吃到，官服只对玩家侧生效。

#### 修复（两半，必须一起上线）
1. 代码：`src/game/AI/ScriptDevAI/scripts/outland/tempest_keep/botanica/boss_laj.cpp` 新增
   ```cpp
   // 34700 - Allergic Reaction
   struct AllergicReaction : public SpellScript
   {
       bool OnCheckTarget(const Spell* spell, Unit* target, SpellEffectIndex /*eff*/) const override
       { return target->IsPlayerControlled(); }   // 玩家控制单位才允许被传染
   };
   ```
   并在 `AddSC_boss_laj()` 里 `RegisterSpellScript<AllergicReaction>("spell_allergic_reaction");`
2. 数据：`dev/107_34700过敏反应只作用于玩家单位.sql`
   ```sql
   DELETE FROM `spell_scripts` WHERE `Id` = 34700;
   INSERT INTO `spell_scripts` (`Id`, `ScriptName`) VALUES (34700, 'spell_allergic_reaction');
   ```
   ⚠ 顺序：**代码先于数据**，否则启动日志会报 `Spell 34700 has script spell_allergic_reaction in spell_scripts but script does not exist. Skipping.`（不致命，该行会被跳过）。两者同一夜间窗口上线即可。

#### 验证
- 本地 Release 编译通过、启动无 "script does not exist" 报错（对照：库里另一条老问题 `53719 spell_seal_of_martyr_self_damage` 仍在报缺脚本，属既有问题，不在本次范围）。
- 待站长验收：植物园打 Laj，34700 只应压在玩家/玩家宠物身上，不应传到 Laj 的召唤物。

> ℹ️ 2026-10-16 合章标注（状态）：本章＝源码改动 + `dev/107`，**待站长验收**；⚠️ 代码必须先于数据上线，否则启动日志会报 `script does not exist`。

---

### [上游bug] 2026-10-01 旧希尔斯布莱德「萨尔进战斗下马后不再上马」——`IsMounted()` 对脚本坐骑恒为 false（`e379374d8`）

**2026-12-14 时序修正**。萨尔在骑马段进战斗时记录待上马状态。护送重新开始沿路线移动时，`WaypointMovementGenerator.cpp` → `SendNextWayPointPath()` 经 `npc_escortAI::MovementInform()` 调用 `npc_thrall_old_hillsbradAI::WaypointStart()`，在新路段启动、抵达下一个路点之前上马。第 40 点首次上马，第 68 点抵达谷仓后下马。本轮尝试过的 `JustReachedHome()` 会早于路线移动，已由 `WaypointStart()` 取代。下文的 `Reset()` 链路与部署状态是历史记录。

- 现象（站长）：旧希尔斯布莱德（map 560）护送事件里，**NPC 17876 萨尔（Thrall，`npc_thrall_old_hillsbrad`）**
  一进战斗就下马，**打完架再也不上马**，后面那段路一直步行。
- 设计链路：
  - 上马点＝护送路径点 **40**（`Mount(MODEL_SKARLOC_MOUNT)`，"骑到谷仓"段 waypoint 41–67）；
    下马点＝路径点 **68**（到达谷仓：`Unmount(); m_bHadMount = false;`）。
  - 进战斗 `Aggro()` 里下马；闪避结束时 `CreatureAI::EnterEvadeMode()` 会调 `Reset()`，
    而 `Reset()` 的第一句就是 `if (m_bHadMount) m_creature->Mount(MODEL_SKARLOC_MOUNT);` ⇒ 本该自动重新上马。
- 根因（**上游 bug**，本 fork 同源）：`Aggro()` 写的是
  `if (m_creature->IsMounted()) { m_creature->Unmount(); m_bHadMount = true; }`，
  而 `Unit::IsMounted()`（`Unit.h` → `Unit::IsMounted()`（原 :1487，行号可能已漂移））判的是 **`UNIT_FLAG_MOUNT`** —— 注释自己都写着
  *"not used with creature non-aura mounts"*；这个 flag **只有光环坐骑**（`Mount(displayid, aura)`）才置位。
  脚本用的是 `Creature::Mount(displayid)`（`Unit.cpp`（原 :8294-8314，行号可能已漂移，请按上下文符号名 grep 定位），无 aura）（2026-10-16 更正：原写 `Creature::Mount(displayid)`（`Unit.cpp`（原 :8294-8314，行号可能已漂移，请按上下文符号名 grep 定位）），实为 `Unit::Mount`（`Unit.cpp` 约 8344；`Unit::Unmount` 约 8367）；证据：`Unit.cpp` → `Unit::Mount()`）⇒ 只写 `UNIT_FIELD_MOUNTDISPLAYID`
  ⇒ `IsMounted()` 恒为 **false** ⇒ `m_bHadMount` 永远不会变 true ⇒ `Reset()` 的再上马被跳过。
  补一刀：`m_dismountOnAggro`（`CreatureAI.cpp`（原 :33，行号可能已漂移，请按上下文符号名 grep 定位）：无 `ALLOW_MOUNTED_COMBAT` 标志即为 true）让
  `UnitAI::HandleMovementOnAttackStart()`（`UnitAI.cpp` → `UnitAI::HandleMovementOnAttackStart()`（原 :353，行号可能已漂移））在进入战斗时已经先把他拽下马了，
  所以 `Aggro()` 里那次 `Unmount()` 本来就是多余的 —— 「下马」看得见、「上马」没人做，正是站长看到的现象。
  （顺带排除：Thrall 的 `creature_addon.mount` 是 NULL ⇒ `HomeMovementGenerator::Finalize → LoadCreatureAddon(true)`
  既不上马也不下马，不是本因。）
- 修复（**只改脚本 2 处，不动核心**）：
  1. 路径点 40 上马后补 `m_bHadMount = true;`（骑乘状态由**护送阶段**决定，不再靠 `IsMounted()` 猜）；
  2. `Aggro()` 改成 `if (m_bHadMount) m_creature->Unmount();`。
- 全树同型排查：脚本里另一处 `IsMounted()`（`isle_of_queldanas.cpp`（原 :391，行号可能已漂移，请按上下文符号名 grep 定位） 血骑士 Joust）用的是**光环坐骑**，
  语义正确；核心里的 `IsMounted()` 调用点都是玩家/出租车路径，同样不受影响 ⇒ 无需扩大改动。
- 状态：本地已编译部署（`mangosd.exe` md5 `A7E3C6B18B76DF7B0B3165B2AE22E62A`，`World initialized` 00:01）；
  云端源码已同步（md5 一致）待 nightly 编译。
- 待游戏内验证：骑马段被小怪打断后，萨尔打完架自动重新上马，直到抵达谷仓才永久下马。

> ℹ️ 2026-10-16 合章标注（状态）：本章＝上游 bug 的本 fork 修复（`e379374d8`），本地已编译部署、**待游戏内验证**；章内含 2026-10-16 的 `Unit::Mount` 更正，按“旧结论保留 + 就地更正”原样保留。

---

### [上游bug] 2026-10-01 宠物技能「尖啸」(Screech) **开着自动释放也不自动释放 ＝ AoE 分支传空目标被 `SPELL_FAILED_BAD_TARGETS` 拒掉**（已修，站长实测通过）

> ⚠️ **2026-10-01 晚 更正（重要）**：本章最初把问题判成"**尖啸伤害恒为 0**（`PetAI` 把 AoE 法术的
> 目标传成 `nullptr`）"，并据此改了 `PetAI.cpp`（提交 `a75a0fc93`）。**站长游戏内实测：尖啸是有伤害的**
> ⇒ 那个诊断**是错的**，该提交**已整体撤销**（`git revert a75a0fc93`，`PetAI.cpp` 回到上游原样）。
> **现在要查的是真正的问题：把尖啸设为自动施放（宠物法术书里点亮），它仍然不会自动放。**
> 下面保留原调查中**仍然有效**的材料（法术链、GCD/优先级机制、验证手法），把已证伪的结论标出来。

>
> ⚠️ 2026-10-16 合章标注（章内自纠，已保留）：本章最初判成“尖啸伤害恒为 0”并提交 `a75a0fc93`，**该结论已作废、提交已整体撤销**；真因＝AoE 分支传空目标被 `SPELL_FAILED_BAD_TARGETS` 拒绝（日志 `result=11`），已修、站长实测通过。

#### 一、站长报告（原始 + 更正后）
- 原始："宠物技能尖啸，不能自动释放，需要检查。"
- 更正（2026-10-01 晚）："**尖啸目前是有伤害的**，之前的 commit 有问题；**并且尖啸开启自动释放也不会
  自动释放**，这才是问题。"
  ⇒ 症状 = **自动施放不触发**（不是伤害、不是命中、不是数据）。

#### 二、法术与等级链（仍然有效，供后续排查用）
宠物用共 5 级：**24423**(R1,lvl8)、**24577**(R2,lvl24)、**24578**(R3,lvl48)、**24579**(R4,lvl56)、**27051**(R5,lvl64)；
教宠法术（`LEARN_SPELL`）24424 / 24580 / 24581 / 24582 / 27349。五级结构完全一致：
`Effect1=2(SCHOOL_DAMAGE)` + `EffectImplicitTargetA1=6 (TARGET_UNIT_ENEMY)`、
`Effect2=6(APPLY_AURA aura99=MOD_ATTACK_POWER)` + `TargetA2=22 / TargetB2=15`（8 码敌方 AoE 减攻强）、
`Attributes=0x04050010`、`AttributesEx=0`、**`RecoveryTime=CategoryRecoveryTime=0`**、`RangeIndex=2`（与撕咬/爪击相同）。
（`31273 Screech` 是 NPC 专用版，走 `creature_template_spells` 17195/21042/23132，与宠物无关。）

#### 三、❗已证伪的旧结论（留档，避免重走）
- 旧说法："尖啸被判成 AoE ⇒ `PetAI` 的 AoE 分支把目标传 `nullptr` ⇒ 单体伤害效果被 `Spell::SetTargetMap`
  静默丢弃 ⇒ 伤害恒 0"。
- **证伪**：站长游戏内实测**尖啸有伤害** ⇒ 这条路要么不是实际执行路径（宠物施法时目标来自别处），
  要么 `nullptr` 并不导致该效果丢失。**结论作废**，`PetAI.cpp` 的相关改动已撤销。
- 教训：`nullptr` 目标 → `SetTargetMap` 静默 `break` 这一推断**只是读代码得到的**，没有被日志或实测证实，
  当时就应标为"待验证假设"而不是"根因"。

#### 四、真正要查的方向：自动施放为什么不触发
代码路径（`src/game/AI/BaseAI/PetAI.cpp`，供下一步逐点排查）：
1. `m_autospells` 的填充：`Pet::ToggleAutocast` 按 `pet_spell.active == 193`（`ACT_ENABLED`）写入；
   而 `pet_spell` 行的读取顺序由**主键（法术 id）**决定 ⇒ 顺序不受玩家点亮顺序控制。
2. `PetAI::PickSpellWithTarget()` 的候选筛选条件（是否 ready / 是否满足目标 / 距离 / 姿态）；
   `PetAI::CheckPetCast()` 的返回码会决定"这个技能这 tick 是否被跳过"。
3. **最可疑的机制（仍未实证）**：`PetAI::UpdateAI` 每 tick 收齐 ready 技能后**依次施放**，
   而 `TRIGGERED_NORMAL_COMBAT_CAST` **不含** `TRIGGERED_IGNORE_GCD` ⇒ `Prepare()` 真的加
   **1.5 秒 GCD**（`StartRecoveryCategory = 133`，**所有宠物技能共用**）⇒ 后续技能被 `CheckCast`
   以 `NOT_READY` 挡掉 ⇒ **宠物每 1.5 秒只能放一个技能**。尖啸自身**无冷却**，只要有一个同样无冷却的
   技能（如爪击 16827）在 `m_autospells` 里排在它前面，尖啸就会被长期"饿死"。
4. ✅ **站长一步可测（关键区分实验）**：把该宠物**其它自动技能全部关掉、只留尖啸**，再拉怪近战——
   - 若这样就会自动放 ⇒ 主因是第 3 条的 GCD/优先级（修法属**影响所有宠物**的全局改动：例如自动施放改用
     `TRIGGERED_IGNORE_GCD`，或每 tick 只放一个并按优先级/轮转选），**动手前需站长定口径**；
   - 若仍然不放 ⇒ 另有原因（下一步在 `PickSpellWithTarget` / `CheckPetCast` 上加日志逐点定位）。
5. 另一条要一起看的：`pet_spell.active` 的三种值（**193 = ACT_ENABLED** 自动施放 / 129 = ACT_DISABLED）
   与服务端 `ToggleAutocast` 的写入是否一致；站长的客户端点亮动作是否真的落库。
   （历史操作记录：本地曾为测试把 17367 的 `active` 从 129 改成 193 又改回，**不是**当前问题的来源。）

#### 五、定案（日志实证 → 修法 → 站长实测通过）
**日志实证**（`[PETCAST-DBG]` 临时日志，站长本机复现；宠物 `entry 7456 Winterspring Screecher`，
`autoSize=1 list=[24579]` = 尖啸 R4）：
```
push spell=24579 as AoE with target=none                          ×15
cast spell=24579 target=none result=11(SPELL_FAILED_BAD_TARGETS)  ×468
skip spell=24579 reason=gate ...(不在战斗)                        ×14   ← 正常
skip spell=24579 reason=aoe-needs-melee                           ×1
```
⇒ 尖啸**在自动列表里、被选中、也确实去施放了**，但每次都因"**没有单位目标**"被 Spell 侧直接拒绝。
**不是**列表缺失、**不是** GCD/优先级、**不是**伤害问题 —— 与本章第三节的证伪一致。

**根因**：尖啸 `EffectImplicitTargetA1=6 (TARGET_UNIT_ENEMY)`（单体敌方直接伤害）而 `B2=15`（8 码敌方 AoE）
⇒ 整条法术被 `IsAreaOfEffectSpell()` 判成 AoE ⇒ `PetAI::PickSpellWithTarget()` 的 AoE 分支按
"宠物 AoE 不需要目标"传 `nullptr`（`PetAI.cpp`（原 :373，行号可能已漂移，请按上下文符号名 grep 定位））⇒ `Spell::SpellStart` 以
`SPELL_FAILED_BAD_TARGETS` 拒绝整次施法（与 `PetAI::CheckPetCast` 的判据同源，`PetAI.cpp`（原 :503-518，行号可能已漂移，请按上下文符号名 grep 定位））。

**修法**（`src/game/AI/BaseAI/PetAI.cpp`，最小改动）：AoE 分支新增文件内静态判据
`PetSpellNeedsExplicitUnitTarget()`（遍历 `EffectImplicitTargetA/B`，按 `SpellTargetInfoTable[...].type
== TARGET_TYPE_UNIT / TARGET_TYPE_PLAYER` 判定），**只有含单体目标型效果的 AoE 才把宠物当前目标传下去**：
```cpp
nonblockingSpells.emplace_back(spellInfo,
    PetSpellNeedsExplicitUnitTarget(spellInfo) ? victim : nullptr, false);
```
- ✅ **回归（站长实测）**：雷霆践踏（野猪）、火焰吐息照常自动释放 —— 纯区域型 AoE 判据为 false，
  走原路径、行为逐字未变。这一条也是**不能一刀切给所有 AoE 补目标**的依据（站长先自查过这两个技能正常）。
- ❗**已被证伪并撤销的旧结论（留档）**：本任务最初判成"尖啸**伤害恒为 0**"并据此提交 `a75a0fc93`；
  站长实测"尖啸是有伤害的" ⇒ 诊断错误、提交已整体撤销。教训：**读代码得到的推断不能当根因**，
  必须先有日志/实测证据（本题最终就靠一行 `result=11` 定案）。

**状态**：本地已编译（0 error）+ 部署（17:29 `World initialized`），临时日志已删除；站长实测通过；
云端随本轮源码同步 + 夜间窗口编译生效。
交付物留档：`_agent_tmp\delegation\pet_screech\{REPORT.md, VERIFY.sql, …}`（其中"伤害为 0"的结论按本章作废）。

---

### [机制] 2026-10-01 玩家"太远就能看到潜行 NPC"＝**唯一杠杆是那个 45 码上限**（cmangos 值；Trinity 用 30），外加 cmangos 独有的"粘住"缺陷

#### 一、站长报告
"玩家侦测 NPC 的潜行状态有点太远了。"

#### 二、判定路径与公式（一句话）
唯一入口 `Player::HandleStealthedUnitsDetection`（每 2000ms 一次，战场/竞技场 500ms）→
`Unit::IsVisibleForOrDetect`（`Unit.cpp`，潜行分支）→ `VisibilityData::GetStealthVisibilityDistance`（`ObjectVisibility.cpp`）：

```
可见距离 = max( 近战触及, min( 0.3 × (30 + 5×(观察者等级-1) + 侦测强度 - 潜行强度),
                              MAX_PLAYER_STEALTH_DETECT_RANGE ) )
```
- `MAX_PLAYER_STEALTH_DETECT_RANGE = 45.0f`（`Unit.h`），**只对"观察者是玩家"封顶**；它同时是
  "上限 / 搜索半径 / 正面判定半径"三处共用的唯一旋钮；
- 还需潜行单位在**正面** + 过 LoS；带 `SPELL_AURA_DETECT_STEALTH`（只有 34709）则直接可见。

#### 三、量化：全库 298 个潜行刷怪点里 **269 个（90%）恰好等于 45.0 码**
潜行强度来自 `creature_template_addon.auras` 的平值法术（44 个模板 / 298 个刷怪点，绝大多数是
`22766 Sneak`，数值 **0~5**），而公式的等级项是"观察者等级 ×5" ⇒ 35 级以上玩家的原始值已达 **90~112 码**，
全被 45 码截断。典型样本（70 级玩家、无侦测加成）：
`Rohh the Silent`(947, map0 guid 28480) / `Mad Magglish`(3655, map1 guid 14055) /
`Jaguero Stalker`(2522, map0 guid 631) 三者**都是 45.0 码**；对照 `Nethervine Trickster`
（法术每级 +5，S=346）只有 **8.7 码**。
⇒ **数据层改不动这个现象**（把 S 按等级补齐也只能影响少数怪），唯一杠杆就是这个上限。

#### 四、不是我们改坏的
三个函数（`HandleStealthedUnitsDetection` / `Unit::IsVisibleForOrDetect` / `GetStealthVisibilityDistance`）
与 pristine 上游 cmangos **逐字相同**；`ObjectVisibility.cpp` 我们从未改动；我们唯一的潜行相关改动是
`Unit::GetSpellRank` 的 `[RANK-FIX]`，它反而**让 29 个怪从 45 码收紧到 7~9 码**（回退它会更糟）。
潜行法术数据与 `tbcmangos_orig` **0 差异**。

#### 五、修法（已实现）
1. `Unit.h`：上限 **45.0f → 30.0f**（对齐 TrinityCore 的同一常量），并把公式与"想更紧就改这一个数"写进注释；
2. `Player.cpp`：新增**第二遍清理**（遍历 `m_clientGUIDs`，把 `VISIBILITY_GROUP_STEALTH` 且
   `IsVisibleForOrDetect(..., detect=true) == false` 的单位 `DestroyForPlayer + RemoveAtClient`）——
   修掉 **cmangos 独有**的缺陷：潜行单位一旦发过一次就被 `Unit::IsVisibleForOrDetect` 的
   "NOW ONLY STEALTH CASE" 分支粘在客户端，直到离开相机可见距离（大陆 100 码 / 战场 533 码），
   所以"看见一次就能一路远远看着它"；Trinity 在移除路径会重算，没有这个问题。
- 影响面：潜行 NPC 45 → 30 码；**同级 PVP 基本不变**（盗贼 S=300 → 22.5 码、S=315 → 18 码，都在 30 以下），
  只有叠满侦测 buff 的极端值 31.5/37.5 → 30；副本里 7~9 码那批不变。
- 若只想要上限收紧、保留"看见就一直跟着"的手感，**只回退 `Player.cpp` 那个 hunk** 即可（两个改动互相独立）。

#### 六、站长验证方法
选中潜伏怪执行 `.dist`：**`T -> P Visible distance` 就是"玩家多远能看见这个潜行怪"**
（修前 45.00 / 修后 30.00）。样本：Mad Magglish(3655, map1 guid 14055)、Rohh the Silent(947, map0 guid 28480)、
Jaguero Stalker(2522, map0 guid 631)、Witchwing Ambusher(3279, map1 guid 20686)。
实测两点：走近记录**弹出**距离、看见后跑远记录**消失**距离（修后应当一致 ≈30）。
日志取证：`LogFilter_VisibilityChanges=1`（已开），`Player.cpp` 的 `detected in stealth ... Distance = %f`。

#### 七、存疑与顺带发现
1. **"正确的上限值"本身是政策选择**：30 = TrinityCore，45 = cmangos，想更贴正式服手感可试 20/15
   —— 站长给一个数即可，改一行；本次先上 **30**。
2. 第一遍扫描每 2s（战场 500ms），修后仍可能"多留 ≤2s"；
3. 客户端是否还有自己的潜行判定无法离线验证（但服务端才是发不发包的权威，`.dist` 可交叉验证）；
4. **未修的小问题（记录）**：GO 陷阱的潜行值写在 `STEALTH_TRAP` 槽，而公式只减 `STEALTH_UNIT`
   （`ObjectVisibility.cpp`）⇒ 陷阱的潜行被忽略；
5. **高危数据陷阱（记录）**：`creature_addon` 一旦有行就会**整体覆盖**模板 addon —— 以后给潜行怪加
   mount/emote 行会**静默丢掉潜行**。

#### 八、状态
- 本地：Debug 已编译（0 error）。云端：随 04:06 nightly 一起上（源码已同步校验一致）。
- 交付物：`_agent_tmp\delegation\stealth_range\{REPORT.md, q1_schema.py … q10_upstream_same.py, quant.txt}`。

#### 九、**2026-10-01 追加（站长在正式服实测后定案）：补上"潜行强度 = max(法术值, 5×等级)"**
- 站长结论：**正式服里 NPC 潜行的"等级感"是对的**（同级难发现、等级差越大越容易发现），"按这个来"。
- **为什么原公式没有等级感**（数据没错、公式缺项）：
  - 玩家/宠物的潜行法术自带每级 +5（`EffectRealPointsPerLevel = 5`，盗贼 1784/1787 ⇒ 60 级 300、70 级 350），
    所以它们的法术值**本来就等于 5×等级**；
  - NPC 的潜行法术（`22766 Sneak` / `6408 Faded` / `5916`）`rpl = 0`、**恒定只有 1**
    （原版 Spell.dbc 就是这样，`tbcmangos_orig` / `classicmangos_ref` 逐字段一致 ⇒ 数据不用动、也动不得）；
  - 于是公式里潜行方**完全没有等级项**：70 级观察者原始值 = 30 + 345 − 1 = 374 ⇒ ×0.3 = 112 码 ⇒
    全部被上限截断 ⇒ 全库 298 个潜行刷怪点里 269/298 个可见距离一模一样（2026-10-16 更正：原写 299/269，实为 269/298；原 299 系笔误，与同章「全库 298 个潜行刷怪点里 269 个（90%）恰好等于 45.0 码」节一致）。
- **改法**（`VisibilityData::GetStealthVisibilityDistance`，`ObjectVisibility.cpp`）：
  ```cpp
  int32 stealthStrength = GetStealthStrength(STEALTH_UNIT);
  if (m_owner->isType(TYPEMASK_UNIT))
      stealthStrength = std::max(stealthStrength, 5 * int32(static_cast<Unit const*>(m_owner)->GetLevel()));
  detectionValue -= stealthStrength;
  ```
  取 `max()` 而不是相加 ⇒ 盗贼/潜行宠物（法术值已是 5×等级）**不会被重复叠加**，
  而带额外加成的（如 Master of Deception +15）仍按更高值算；只对 Unit 生效（GO 陷阱走 `STEALTH_TRAP`，另有已知缺口）。
- **预期效果**（观察者 = 70 级玩家，上限仍 30）：

  | 潜行方等级 | 潜行强度 | 可见距离（改后） | 改前 |
  |---|---|---|---|
  | 70（同级） | 350 | **7.5 码** | 30（触顶） |
  | 68（Warp Chaser） | 340 | **10.5 码** | 30（触顶） |
  | 60 | 300 | **22.5 码** | 30（触顶） |
  | 50 | 250 | 37.5 → 上限 30 | 30 |
  | 40 | 200 | 52.5 → 上限 30 | 30 |
- 另需注意：潜行判定还要求**目标在观察者正面**（`Unit::IsVisibleForOrDetect` 的 `isInFrontInMap`）——
  这就是"从背后接近不会被发现"的机制；观察者是生物时不套用玩家上限，但被"正面 + 自身仇恨距离"限制住。
- 状态：本地已实现并编译；随 nightly 上云后请站长按上表在游戏里抽查（同级潜行怪应明显更近才现身）。

>
> ℹ️ 2026-10-16 合章标注（分节提示）：本章＝**玩家侦测潜行 NPC 的距离**（上限 45 → 30 码 + `max(法术值, 5×等级)`）；同组「怪进隐身抓潜行」（7467 + 7545）**根因完全不同**（SD2 脚本每秒扫一圈就 `AttackStart`），勿互套。

---

### [机制] 2026-10-01 「怪物一进入隐身就发现旁边潜行的我」＝**隐身/潜行状态切换会额外排一次全场仇恨扫描**（`Unit.cpp`（原 :8917，行号可能已漂移，请按上下文符号名 grep 定位））

> ⚠️ **2026-10-01 16:49 更正（重要）**：本章结论**只是次要放大器**。同症状的真正主因随后定案在
> **SD2 脚本 `spell_detect_through_invisibility_mob`**（相位隐身 32943 挂的 AuraScript 每秒扫一圈就
> `AttackStart`，不看潜行/距离）—— 见文末章节 **「怪一进隐身就无视潜行抓我」= 相位隐身法术挂的 SD2 脚本**。
> 本章的修改（`UpdateVisibilityAndViewNoAINotify`）**保留**，但别再把这条症状归到 `Unit.cpp`（原 :8917，行号可能已漂移，请按上下文符号名 grep 定位）。

>
> ⚠️ 2026-10-16 合章标注（结论已降级）：本章「隐身状态切换会额外排一次全场仇恨扫描」**只是次要放大器**；同症状的真正主因由同组「怪一进隐身就无视潜行抓我」（7545）定案在 SD2 脚本 `spell_detect_through_invisibility_mob`。本章的修改**保留**，但归因已迁移，以 7545 为准。

#### 一、站长现象与定位过程
> "我潜行在一个会隐身的怪物旁边，它**进入隐身的瞬间**就开始攻击我；而它**没隐身的时候看不到我**。"（怪 = `18884 Warp Chaser`，虚空风暴；同类 `18464 Warp Stalker` / `18465 Warp Hunter` / `23219 Blackwind Warp Chaser` / `22255`）

排查中先后**排除了两个错误猜测**（都写在报告里，避免后人重走）：
1. ❌ "取目标时用了 `detect = false` 跳过潜行判定" —— **不成立**：仇恨唯一入口 `UnitAI::IsVisible`（`UnitAI.cpp` → `UnitAI::IsVisible`（原 :680，行号可能已漂移））传的是 **`detect = true`**，潜行判定（正面 + 距离 + 视线）**每次都全查**；而 `detect=false` 的那几处对生物观察者反而**恒 return false**（`Unit.cpp`（原 :8851-8852，行号可能已漂移，请按上下文符号名 grep 定位） 的 "NOW ONLY STEALTH CASE"）。
2. ❌ "`GetViewPoint().Call_UpdateVisibilityForOwner()` 把潜行玩家塞进了仇恨列表" —— **不成立**：`Camera` 是**玩家专属**的客户端接收器（`Camera.h`（原 :31-45，行号可能已漂移，请按上下文符号名 grep 定位）），生物身上没有相机 ⇒ 该行**直接返回**；即使有相机也只做"发/删模型"（`Player::UpdateVisibilityOf` 里 0 处 `SelectHostileTarget`/`AttackStart`/`AddThreat`）。

#### 二、真正的根点（一行）
```
Unit::UpdateVisibilityAndView()   (Unit.cpp → Unit::UpdateVisibilityAndView()（原 :8890-8919，行号可能已漂移）)
  8915  GetViewPoint().Call_UpdateVisibilityForOwner();   // 生物上是空操作
  8916  UpdateObjectVisibility();                          // 只更新客户端模型（必须保留）
  8917  ScheduleAINotify(0);                               // ★排一次全场仇恨扫描 —— 就是它
```
- **关键旁证**：基类 `WorldObject::UpdateVisibilityAndView()`（`Object.cpp` → `WorldObject::UpdateVisibilityAndView()`（原 :2566-2571，行号可能已漂移））**没有 8917 这一行** ⇒ 这是 `Unit` 覆写额外加的。
- `ScheduleAINotify(0)` → `UnitVisitObjectsInRangeNotifyEvent::Execute`（`Unit.cpp` → `UnitVisitObjectsInRangeNotifyEvent::Execute`（原 :11705-11728，行号可能已漂移）：`SetCanAggro(true)` + 全场访问）→ `GridNotifiersImpl.h` 的 worker → `UnitAI::IsVisible(detect=true)` → `MoveInLineOfSight` → `AttackStart`。

#### 三、为什么"只有隐身那一刻"才会发现你（三条量化证据）
1. **感知入口只被"扫描"驱动**：`MoveInLineOfSight()` 全工程只有 7 个调用点，全部挂在 AINotify worker 上。排扫描只有 5 种时机：自己挪窝（节流 `AIRelocationNotifyDelay=1000ms`）、玩家挪窝、刷新/复活、**心跳（要求 `Detection > 45`）**、**可见性变化（8917）**。
   `18884` 的 `Detection = 18` ⇒ **它连心跳扫描都没有** ⇒ 两边站桩时，前四种都不发生，**只剩"相位那一刻"**。
2. **它的侦测能力和隐身完全无关**：`18884` 的 addon 只有 `32942`（无 aura17/19/228）⇒ 侦测强度 0 ⇒ 对 70 级、潜行强度 350 的玩家可见距离恒为 **3.00 码**（警觉态 4.74），**相位前/中/后一模一样**。
3. **隐身时长 8 秒、周期 30 秒**（`32943` 的 `DurationIndex=31` = `SpellDuration.dbc` 的 **8000ms**；`32942` 是永久 aura23 每 30000ms 触发一次）⇒ 每轮相位都必然经历"进入(30s)"与"到期(38s)"**两次**可见性切换，**两个方向都会排扫描**。
   ⇒ 结论：**"隐身"是触发器，不是"提高侦测"**；"边隐身边打"是因为隐身光环带 `AURA_INTERRUPT_FLAG_ATTACKING`，出手同拍就破隐。

#### 四、修法（已实现、已本地编译）
- `src/game/Spells/SpellAuras.cpp`：`HandleInvisibility` 尾部改为 `target->UpdateVisibilityAndViewNoAINotify()`（**进/出两个方向都改**，因为 8s < 30s，只压"进入"会让症状推迟 8 秒复现）；`HandleModStealth` 的两处 `SetVisibility(..., false)`。
- `src/game/Entities/Unit.{h,cpp}`：新增 `UpdateVisibilityAndViewNoAINotify()` + `UpdateVisibilityAndViewInternal(bool forceAINotify)`；`SetVisibility(UnitVisibility, bool forceAINotify = true)`（默认参数，40 处调用零改动）；**故意不动虚函数 `UpdateVisibilityAndView()` 的签名**（避免丢掉对 `WorldObject` 的 override）。
- **两个"不能做"**（已排除的方案）：① 不能砍掉 `UpdateObjectVisibility()`（客户端模型发/删会坏）；② 不能把取目标判成 `detect=false`（那会让生物对潜行单位**恒不可见**，潜行变绝对隐身，还会废掉呼救/协助/选目标）。
- 可选的一行（站长未定）：`Creature.cpp`（原 :3357，行号可能已漂移，请按上下文符号名 grep 定位） 去掉 `GetDetectionRange() > 45` ⇒ **所有怪每 ~5 秒扫一次**（更接近正式服"距离即检测"，但全局削弱潜行）。

#### 五、修后手感（重要，验收口径）
- 站桩的普通怪（`Detection ≤ 45`、不游走、不改变可见性）**永远不会主动检查** ⇒ 你站在它**正面 1 码**潜行也安全 —— 比正式服"宽松"（严格按公式 3 码内本该被发现）。
- **你一动 / 它一动 / 它刷新** ⇒ 检查立刻来（与正式服一致）。
- **验收口径 = 时机**：修前攻击与相位**严格同步**（每 30 秒那一拍必咬）；修后不再同步。注意 `Warp Chaser` 会小幅游走（`spawndist=5.0`、`MovementType=1`），它**自己走进**你 3 码内仍会发现你（属正常）。
- 测试：`.go creature id 18884`（虚空风暴），正面 3 码内潜行站定。

#### 六、状态
- 本地 Debug 已编译（**0 error**）；**未同步云端**（等站长定"今晚随 nightly 还是下一晚"）。
- 交付物：`_agent_tmp\delegation\invis_aggro\{REPORT.md(§九/§十 定点复核), git_diff.txt, q13~q16*.py, q16_viewpoint_trace.md, verify.sql}`。

---

### [自研bug] 2026-10-01 定案：「怪一进隐身就无视潜行抓我」＝**相位隐身法术挂的 SD2 脚本每秒扫一圈就 `AttackStart`**（`spell_detect_through_invisibility_mob`）

> 站长原话："所有怪每 ~5 秒扫一次，是对的，但是目前的问题是怪物进入隐身的时候会检查我并且无视潜行。"
> 上一章（`Unit.cpp`（原 :8917，行号可能已漂移，请按上下文符号名 grep 定位） 隐身状态切换额外排一次全场仇恨扫描）只修掉了**次要放大器**；
> 本条的真因在 **SD2 脚本**里，与 AI 取目标 / 仇恨 / 呼救 / 连线 / 冲锋**全部无关**。

>
> ⚠️ 2026-10-16 合章标注（权威口径）：本章＝**主因定案**；上一章（7467，`Unit.cpp`（原 :8917，行号可能已漂移，请按上下文符号名 grep 定位））的结论已被降级为**次要放大器**，两者并列保留、以本章为准。

#### 一、结论（一句话）

Warp Chaser 这类怪的"相位隐身"（`creature_template_addon` 里 18884 的 **32942**，每 30 秒触发 **32943 Invisibility**）
在 DB 里被绑定到脚本 `spell_detect_through_invisibility_mob`（`spell_scripts` 表：**16380 / 32811 / 32943**）。
这个 `AuraScript`：

1. `OnApply` 里 `aura->ForcePeriodicity(1 * IN_MILLISECONDS)` —— **每秒 tick 一次**；
2. `OnPeriodicTickEnd` 里以 `GetDetectionRange()`（18884 = **18**）为半径搜一圈单位，
   只要 `CanAttackOnSight` + 视线通，就 `invisible->AI()->AttackStart(nearby)` ——
   **既不看潜行/隐身可见性，也不看攻击距离**。

#### 二、证据链（每一步都可复现）

| 现象 | 说明 |
|---|---|
| 攻击发生在 `dist=17.33 / 18.55`，而 `attackRadius=15.00 / 16.00` | 用的不是攻击距离，而是 `GetDetectionRange()` = **18** |
| `threats=0 / myVictim=none / myInCombat=0 / victimAttackers=0` | 不是仇恨/呼救/连线拉进来的，是"脚本直接设目标" |
| 潜行判定侧 `STEALTH-PASS` **0 次**，且那只怪一条 `[STEALTH-DBG]` 都没有 | 攻击它的怪**从头到尾没跑过** `IsVisibleForOrDetect` |
| 引擎侧所有 `AttackStart` 调用点都打了标记，仍只落到兑底 `src=CreatureAI::AttackStart` | 调用者在 **SD2 脚本**里，压根不走那些调用点 |
| 运行时 `callerRva=0xe29fbf` 经 `mangosd.map` 反查 = `OnPeriodicTickEnd@DetectThroughInvisibilityMob` [game:spell_scripts.obj] | 直接点名到函数 |
| 与"相位节奏严格同步"（每 30 秒那一拍必咬） | `ForcePeriodicity` 每秒 tick + 相位隐身 8 秒窗口 |

#### 三、修法（两处，均已本地编译 **0 error**）

- `src/game/AI/ScriptDevAI/scripts/world/spell_scripts.cpp`（**本条主修**）：
  `DetectThroughInvisibilityMob::OnPeriodicTickEnd` 的判定补上
  `nearby->IsVisibleForOrDetect(invisible, invisible, true)`：看不见（潜行距离 + 正面 + 视线）就不进战斗；
  同类隐身互见、本来就看得见的情况行为完全不变。
- `src/game/MotionGenerators/WrapperMovementGenerator.cpp`（顺带修掉的**另一个真实旁路**）：
  `AbstractWrapperMovementGenerator::Initialize` 在位移"面朝某单位"时会 `owner.Attack(target)` 直接进战斗，
  并且只查阵营（`CanAttackInCombat`）。全工程只有 `MoveCharge(Unit&)`（= `SPELL_EFFECT_CHARGE`）会设置朝向目标，
  即"**冲锋把潜行玩家拖进战斗**"；同样补上可见性判定后才代为攻击。

#### 四、验收（站长实测 2026-10-01 16:46–16:49）

- 步骤：潜行 → `.go creature id 18884`（虚空风暴）→ 10 码外等 30 秒。
- 修前：`[STEALTH-DBG-ATTACK] ... dist=17.33 stealthAura=1 visGroup=2 threats=0`（**必被拉进战斗**）。
- 修后：`ATTACK 0 行`、冲锋拦截 `0 行`，同一时间窗内却有 **35 条**潜行检查（REJECT）
  ⇒ 怪在正常判定，只是正确地判成"看不见"。

#### 五、更正与保留

- 本主题前几章的结论**部分作废**：`45→30` 上限、`stealthStrength = max(法术值, 5×等级)`、
  "隐身/潜行状态切换不再排全场扫描" 都是**独立成立**的修正（保留），但它们**不是**这条症状的原因；
  原因只有一个 —— 上面那个每秒 tick 的脚本。
- 排查手段留档：**`mangosd.map` + 运行时 `callerRva` 反查**（工具 `_agent_tmp/resolve_map_addr.py`）。
  以后遇到"所有调用点都排除干净、现象却仍在"的情况，直接抓返回地址比继续读代码快得多。
  ⚠️ 注意两个坑：① `CreatureAI::AttackStart` **覆盖**了 `UnitAI::AttackStart` 且不调基类，
  所以给基类打标记对怪无效；② 全局标记会被"提前 return 的 Attack 调用"残留成**陈旧值**。

#### 六、状态

- 所有 `[STEALTH-DBG*]` 临时诊断**已从源码删除**（`git revert 00186a9e8` + 撤销另外 10 个文件的临时改动），
  本地 Debug 已重编并重启（16:49:02 `World initialized`），运行的是干净二进制。
- 待办：随夜间窗口上云端（源码同步后由 `6 4 * * *` nightly 编译安装）。

---

### [机制] 2026-10-02 云端 guid 5300482「Unleashed Hellion」死后仍在近战+放技能 —— **已定案（四条链）并修复，2026-10-03**

#### 一、站长报告（云端实测）
- 目标：`guid 5300482`（云端库只读副本 3307 可查）= **entry 25002 Unleashed Hellion**，
  map 530、坐标 `12588.40 / -6923.11 / 4.61`（奎尔丹纳斯岛），**静态刷点**、刷新 **300 秒**、
  `AIName = EventAI`、`ExtraFlags = 0`（**不是 ACTIVE 标记怪**，与网格锁那件事无关）。
- 现象：① 打死后它**继续普通攻击（近战）**、② **继续放技能**（和活着时一样）、
  ③ `.npc info` 显示"复活时间还剩 2 分钟多"、④ 玩家**无法攻击它**、⑤ 跑开再回来它"看起来复活了"。
- 战斗记录里那一下写的是 **「被释放的恶鬼 的 普通攻击」**（近战）。

#### 二、代码侧事实（证明"真死怪不该能动手"）
| 行为 | 守卫 | 位置 |
|---|---|---|
| 近战挥砍 | `!victim \|\| !IsAlive() \|\| GetHealth() == 0 \|\| IsNonMeleeSpellCasted(false)` → 直接 return（`m_extraAttacks` 也在其后） | `Unit.cpp`（原 :743，行号可能已漂移，请按上下文符号名 grep 定位） |
| 施法 / EventAI 行为 | `if (!m_unit->IsAlive() \|\| m_unit->GetHealth() == 0) return;` 位于 `UpdateTimers/SelectHostileTarget/UpdateEventTimers` **之前** | `UnitAI.cpp`（原 :1105，行号可能已漂移，请按上下文符号名 grep 定位） |
| EventAI 能否绕过 | **不能**：`CreatureEventAI` 全类**没有覆写 `UpdateAI`**（.cpp/.h 均 0 命中），其每 tick 逻辑走 `UpdateEventTimers/UpdateTimers`，都在守卫之后 | — |
| 唯一真正造成近战伤害的函数 | `Unit::AttackerStateUpdate`（调用点：`UpdateMeleeAttackingState`、`DoExtraAttacks`、SD2 `mob_generic_creature.cpp`（原 :119，行号可能已漂移，请按上下文符号名 grep 定位）） | `Unit.cpp`（原 :2870，行号可能已漂移，请按上下文符号名 grep 定位） |
| 该怪的全部技能 | EventAI 2500201/2500202（`event_type 0`＝战斗中，17~24 s 循环）：**20754 Rain of Fire**（`Effect1=27` 持续区域效果，施法者死后地面火仍烧完自己那段时长）、**11876 War Stomp** | — |

#### 三、关键转折（站长 2026-10-02 追加）：**问题不在守卫，而在"它算不算真死亡单位"**

站长补充的两条把方向纠正了：
1. 他确认是**同一只**（排除"误认成旁边同类"）；
2. 现象是：**它确实变成了尸体**（点它显示"无效的目标"，与其他尸体一样），**但仍在正常行动/放技能**。

⇒ 我们的两道守卫判的是 `IsAlive()`（`m_deathState == ALIVE`）与 `GetHealth() == 0`，
**只要服务端认为它"活着"（哪怕客户端画的是尸体），守卫就全部放行**，它自然"和活着时候一样"。
所以真正要回答的是：**它的服务端真实状态是什么**。代码里"真死亡"的定义：
| 概念 | 定义 |
|---|---|
| `IsAlive()` | `m_deathState == ALIVE` |
| `IsDespawned()` | `GetDeathState() == DEAD`（**注意不是 CORPSE**，`Creature.h`（原 :642，行号可能已漂移，请按上下文符号名 grep 定位）） |
| 守卫真正拦的条件 | `!IsAlive() \|\| GetHealth() == 0`（`Unit.cpp`（原 :743，行号可能已漂移，请按上下文符号名 grep 定位）、`UnitAI.cpp`（原 :1105，行号可能已漂移，请按上下文符号名 grep 定位）） |

**最自洽的一条链（待日志证实）**：
1. 怪被打死 ⇒ 服务端 `CORPSE`、`m_respawnTime = 死亡时刻 + 300 s`、客户端收到死亡（显示尸体）；
2. **某个脚本/机制调用 `Creature::Respawn()`**（全仓 **70 处调用**：SD2 副本/事件脚本、`CreatureLinkingMgr`、GM 命令、`GridNotifiers` …）
   —— 这正好解释"随机、每次都在不同地方"；
3. 而 `Respawn()`（`Creature.cpp`（原 :2129-2153，行号可能已漂移，请按上下文符号名 grep 定位））的行为可疑：
```cpp
    if (IsUsingNewSpawningSystem()) { map->GetSpawnManager().RespawnCreature(...); return; }  // 直接委托并返回
    RemoveCorpse();                       // CORPSE -> DEAD（并"强制客户端删掉尸体"）
    if (!IsInWorld()) return;
    if (IsDespawned())                    // ← 只有 deathState==DEAD 才清！
    { SaveCreatureRespawnTime(..., 0); m_respawnTime = time(nullptr); }
```
   ⇒ **存在"它已经开始活动，但 `m_respawnTime` 还是死亡时那个未来值"的路径** —— 这**恰好**解释
   `.npc info` 里"重生还剩 2 分钟多"；
4. 常规复活路径（`Creature::Update` 的 `DEAD` 分支，`Creature.cpp`（原 :780-826，行号可能已漂移，请按上下文符号名 grep 定位））是干净的：`m_respawnTime = 0;` →
   `SetDeathState(JUST_ALIVED)` → 血量由 `ResetEntry(true)`→`SelectLevel()`→`SetHealth(GetMaxHealth())`
   （`Creature.cpp`（原 :1623，行号可能已漂移，请按上下文符号名 grep 定位））恢复 ⇒ **ALIVE + 血>0**，守卫全放行；
5. **客户端的"尸体"**：`Creature::SetDeathState(JUST_ALIVED)`（`Creature.cpp`（原 :2093-2127，行号可能已漂移，请按上下文符号名 grep 定位））里**没有任何可见性/血量刷新调用**
   （只有 `RemoveCorpse()` 那条路径才做"强制客户端重建"的可见性技巧）⇒ 客户端那份副本可能仍是尸体
   ⇒ 点它"无效的目标"，与"和其他尸体一样"完全吻合。

**⇒ 修正本文档上一版的结论**："真死怪不可能挥砍"只在 `deathState != ALIVE` **或** 血量 0 时成立；
本次现象更可能是"**服务端活着 + 重生时钟未清 + 客户端旧尸体副本**"三者叠加，而不是守卫被绕过。

#### 四、已布诊断（随 2026-10-03 04:06 夜间窗口上云）

**(1) `[DEADHIT]`（回答"动手那一刻它在服务端是什么状态"）**
`Unit::GetNonActingStateReason()`（`Unit.cpp`）+ `Map::ReportDeadAction()`（`Map.cpp`，**每单位每次运行只报一行**），
在三个位置调用：`Unit::AttackerStateUpdate`（唯一真正打出近战伤害的函数）、
`Unit::UpdateMeleeAttackingState`（被守卫拦下时也报）、`Spell::Prepare`（`m_caster` 是生物时）。
`what=` 取值：
| what | 含义 |
|---|---|
| `not-alive` | 死亡状态还在动手 |
| `zero-health` | 血 0 还在动手 |
| **`respawn-pending`** | **活着（血>0、deathState=ALIVE）却在动手，同时重生时钟还在走** ← 站长的那个矛盾 |
行内字段：`map / guid / entry / type / alive / health/max / deathState / flags / dynFlags / respawnIn / victim / victimHealth / pos`

**(2) `[REVIVE]`（回答"它是被谁、在什么状态下复活的；时钟有没有清"）** —— 2026-10-02 追加，站长确认
`Map::ReportRevive()`（`Map.cpp`，**每单位每次运行只报一行**），三个调用点：
| what | 位置 | 用途 |
|---|---|---|
| `Respawn` / `Respawn-dynguid` | `Creature::Respawn()` 入口 | 抓到"脚本/机制复活"，并看当时 `deathState/health/respawnIn/inWorld/despawned` |
| `SetDeathState-JUST_ALIVED` | `Creature::SetDeathState()` 的 `JUST_ALIVED` 分支 | 常规复活路径（`Creature::Update` DEAD 分支） |
| **`alive-with-pending-respawn`** | `Creature::Update()` 的 **ALIVE 分支**（`m_respawnTime && m_respawnTime > now`） | **不依赖它动手**就能抓到那个不一致态（活着却挂着未来重生时间）——直接判据 |
行内字段：`map / guid / entry / deathState / alive / health/max / respawnIn / inWorld / despawned / viewers / pos`
（`viewers=0` 说明复活时它周围没人看着 ⇒ 客户端那份"尸体"很可能只是**离开视野后残留的旧副本**）

**判据**：
- `[DEADHIT] ... respawn-pending` 或 `[REVIVE] ... alive-with-pending-respawn` ⇒ **情况成立**（服务端活着+时钟未清），
  再顺着 `[REVIVE] what=Respawn*` 看是**谁**把它复活的；
- 只有 `[DEADHIT] ... not-alive/zero-health` ⇒ 才是守卫被绕过（真 bug，按 flags/调用点继续查）；
- 云端**一条都不出现**而玩家仍看到"尸体打人" ⇒ 服务端状态是干净的 ALIVE（那就是**客户端旧副本**问题，
  要查可见性/死亡-复活更新的下发），修法方向完全不同。

(3) **`[DOOR]` + `[CENSUS]`（2026-10-02 当天追加，"没法稳定复现"的兜底）**
- `Map::ReportCorpseDriver()`（`Map.cpp`，每 (guid,原因) 一次）：`Unit::Attack` 里"死单位被拉进战斗"
  （`attack-while-dead`）、`UnitAI::EnterEvadeMode` 里"死单位被叫去闪避"（`evade-while-dead`）、
  `MotionMaster::UpdateMotion` 里"死单位挂着非 idle 生成器"（`move-while-dead`）；
- `Map::CensusAnomalies()`（`Map.cpp`，**每 5 分钟在本图线程内**扫全部生物，只在发现异常时写日志）：
  扫 `CORPSE 但 health>0` / `ALIVE 但重生时钟还在走` / `非存活却在战斗` / `非存活却挂着移动生成器`，
  输出一行汇总 + 最多 8 条 offender。这是"抓不到现场"的兜底：**状态一旦出现，5 分钟内必被记录**。
- `[REVIVE]` 增加 **`diedAgo`**（用 `m_respawnTime - m_respawnDelay` 反推死亡时刻），
  并加了**噪声过滤**：只在"重生时钟还在走"（＝按逻辑它此刻不该已经活着）时才写。
  ⚠️ 实测依据：不过滤时本地 0 玩家 6 分钟写了 **298 行**（全是天灾入侵 active 怪 25027/25028/25030 的
  收起/重生 churn），过滤后 **0 行** —— 云端必须保持安静，否则真正那一行会被淹掉。

#### 四之二、**第一个实证：尸体挂着随机移动生成器（`move-while-dead`）**

本地实测（2026-10-02 23:37，1 人在线）：
```
[DOOR] what=move-while-dead map=530 guid=5300655 entry=25028 deathState=2 alive=0 health=0/6761
       respawnIn=18s flags=0x00000000 incombat=0 movegen=1 victim=- pos=(11732.2,-7073.3,25.2)
[DOOR] what=move-while-dead map=530 guid=5300658 entry=25028 deathState=2 alive=0 health=0/6761
       respawnIn=13s ...
```
**含义**：`movegen=1` = `RANDOM_MOTION_TYPE`（`MotionMaster.h`（原 :52，行号可能已漂移，请按上下文符号名 grep 定位））、`deathState=2` = CORPSE
⇒ **一具正常死亡、正在等重生的尸体，身上挂着随机游走生成器**（会在尸体状态下继续走动）。

**为什么这不正常**：死亡路径明确把它设成 idle —— `Unit::SetDeathState(JUST_DIED)`（`Unit.cpp`（原 :9231-9234，行号可能已漂移，请按上下文符号名 grep 定位））：
`StopMoving(); i_motionMaster.Clear(false, true); MoveIdle();`。⇒ **死亡之后有人把"默认移动"重新装了回去**。

**装默认移动的唯一入口**是 `MotionMaster::Initialize()`（`MotionMaster.cpp` → `MotionMaster::Initialize()`（原 :58-100，行号可能已漂移），按 `spawndist` 选随机游走）。已排除两条：
- "生成器列表变空后自动 `Initialize()`"：`IdleMovementGenerator::Update` 恒返回 `true`（`IdleMovementGenerator.cpp`（原 :25-28，行号可能已漂移，请按上下文符号名 grep 定位）），
  idle 不会过期、列表不会变空；
- 队形/刷怪组路径（`SpawnGroup.cpp`（原 :903/1029/1361，行号可能已漂移，请按上下文符号名 grep 定位））：25027/25028/25030 **不在任何 `spawn_group` 里**（云端库查证 0 行）。
⇒ 剩下 `Creature::AIM_Initialize()`（`Creature.cpp` → `Creature::AIM_Initialize()`（原 :980，行号可能已漂移），被 `UpdateEntry`/`LoadFromDB`/召唤/图腾/临时召唤调用）、
`SetDeathState(JUST_ALIVED)`（`Creature.cpp`（原 :2142，行号可能已漂移，请按上下文符号名 grep 定位））、脚本/GM 命令路径 —— **具体哪一个还没点名**。

**与站长那个 bug 的关系**：同族 —— "死亡后仍被驱动"。本命中的只表现为**移动**；
站长遇到的那只还**攻击 + 施法**（需重新驱动 AI/施法，比移动更进一步），很可能是同一条路径的不同后果。
**点名办法**：在 `MotionMaster::Initialize()`（及 `MoveRandom*` 等入口）里，若 owner 非存活 ⇒
打一行带**调用者返回地址**的日志（MSVC `_ReturnAddress()` / GCC `__builtin_return_address(0)`），
云端用 `mangosd.map` 反查函数名（工具 `_agent_tmp/resolve_map_addr.py`，即抓潜行那次的方法）。**已于 2026-10-03 实施，见 §四之三。**

一条都没有 ⇒ 说明"动手"那侧确实没有被死怪绕过（那问题就落在"我为什么点不动它"，需要另配客户端侧证据）。

#### 四之三、2026-10-03 本机复现 + **"点名驱动者"诊断已实施**（本地已部署）

**A. 本机复现（站长本机登录 + 实测，00:39:57–00:40:07，全部为日志原文）**

| 时间 | 证据 | 含义 |
| --- | --- | --- |
| 00:39:26–32 | `[AUTH] new world session created: account='NYMPH' … from 127.0.0.1`，Char.log `Login Character:[Asggd]` | 站长在本机登录 |
| 00:39:57–59 | **75 条 `[REVIVE] what=Respawn`**，全在 map 530 奎尔丹纳斯岛（entry 24960/24966/24972/24976/24978/24979），状态清一色 `deathState=2(CORPSE) alive=0 health=0 respawnIn=300s diedAgo=0 viewers=0 inWorld=1` | **驱动者＝GM 命令 `.respawn` 的批量分支**（`Chat/Level3.cpp`（原 :5695-5718，行号可能已漂移，请按上下文符号名 grep 定位）：未选中目标时用 `MaNGOS::RespawnDo` 扫玩家视野内**所有** grid object，再 `RespawnSpawnGroupsInVicinity`）⇒ **这是站长自己的操作**，不是脚本自发；判读时务必区分 |
| 00:40:00 | **3 条 `[DEADHIT] site=spell-prepare reason=not-alive`**：5300325→法术 **45104 Shadow Channelling**（目标自己）、5300326→45104（自己）、5300322→**30944 Red Beam (Drops)**（目标＝**活着的** creature 23033，血 42） | 尸体会施法；`Effect1=6`（APPLY_AURA）+ `DurationIndex=21` ⇒ 这俩是**引导型光束光环**（脚本/事件用），不是攻击法术 |
| 00:40:07 | 服务器崩溃（见 `[崩溃] 2026-10-03` 章的新增小节） | 与本节 bug 可能相关，需继续查 |

**机制（代码层，已确认）**：`Creature::Update()` 的 **CORPSE 分支**（`Creature.cpp`（原 :829-855，行号可能已漂移，请按上下文符号名 grep 定位））会调用 `Unit::Update(diff)`，
而 `Unit::Update` 里 **`m_events.Update(diff)`（`Unit.cpp`（原 :504，行号可能已漂移，请按上下文符号名 grep 定位））与 `MotionMaster::UpdateMotion`（`:590`（原行号，可能已漂移，请按上下文符号名 grep 定位））都不判 `IsAlive()`**
（只有"AI 决策/主动施法"那层才有守卫：`UnitAI.cpp`（原 :1105，行号可能已漂移，请按上下文符号名 grep 定位））⇒ **尸体每 tick 仍在跑事件队列与移动生成器**：
死亡前排入/延迟的 `SpellEvent` 会在死后照常走到 `Spell::Prepare`（＝上面抓到的三条），移动生成器也会继续驱动它。
⇒ **"尸体会施法/会走"至少有一条不需要"守卫被绕过"就能解释**；剩下要回答的是"**谁排的那个事件 / 谁把随机移动装回尸体**"。

**B. 已实施的点名诊断（2026-10-03）**

| 项 | 内容 |
| --- | --- |
| 新头文件 | `src/shared/Util/CallerAddress.h`：`MANGOS_CALLER_ADDR()`（MSVC `_ReturnAddress()` / GCC `__builtin_return_address(0)`）与 `MANGOS_IMAGE_BASE()`（MSVC 用链接器符号 `__ImageBase`；ELF 非 PIE ⇒ 0）。**必须是宏**：内联函数拿到的是"函数的调用者"而不是我们要的那一层 |
| 新增钩子 | `MotionMaster::Initialize()`（**全代码唯一安装默认移动生成器的入口** ⇒ 尸体挂 RANDOM 的必经点）→ `[DOOR] what=mm-initialize`；`Creature::AIM_Initialize()`（重建 AI/脚本/EventAI 定时器）→ `[DOOR] what=aim-initialize` |
| 现有钩子加 caller | `[DEADHIT]`（melee-swing / melee-blocked / spell-prepare）、`[REVIVE]`（Respawn / SetDeathState-JUST_ALIVED / corpse-with-health / alive-with-pending-respawn）、`[DOOR]`（move-while-dead / attack-while-dead / evade-while-dead）行内统一追加 `caller=0x… base=0x…` |
| 解析办法 | MSVC：`RVA = caller - base` → `python _agent_tmp/resolve_map_addr.py build1\bin\x64_Release\mangosd.map --rva <RVA>`（map 与 exe 同一次链接，`/MAP` 已在本地 CMake 缓存里）；Linux：二进制非 PIE ⇒ **raw 地址直接** `addr2line -f -C -e /opt/mangos/bin/mangosd <caller>` |
| 宏语义实证 | 独立自检程序 `_agent_tmp/caller_addr_selftest.cpp`：MSVC `caller=0x7FF776061009 / fnStart=0x7FF776061000`（**delta=9**，落在调用者函数体内 ✓）、`imageBase == GetModuleHandle(NULL)` ✓；GCC `delta=25` ✓、`imageBase=0`（非 PIE 约定）✓ ⇒ 两个分支都能用 |
| 验证状态 | 本地 MSVC Release `mangosd`/`realmd` **0 error**；WSL GCC 15.2（含 PCH）**rc=0**；本地已部署（`mangosd.exe`+`mangosd.map` 01:00:03 同一次链接，已拷到 `x64_Debug`），起服正常、**诊断标签保持安静**（`SOCKDIAG`=0 行） |

**下一步判读**：下次再出现 `[DOOR] what=mm-initialize` / `aim-initialize` / `[DEADHIT] site=spell-prepare`，
直接拿 `caller` 反查函数名 ⇒ 就能回答"谁把随机移动装回尸体、谁给尸体排了那个法术事件"。**目前仍是未定案。**

#### 四之四、2026-10-03 01:03–01:17 点名的第一批实测：**caller 已能反查，单层不够 → 已升级为整条栈**

**日志实测（本机，01:02–01:06 那一轮，站长在线打怪 + 敲了两次 `.respawn`）**

| 标签 | 条数 | 反查到的驱动者 |
| --- | --- | --- |
| `[DEADHIT] site=spell-prepare reason=not-alive` | **12**（entry 24978 十一只 + 25001 两只） | 全部同一个 caller = **`Spell::SpellStart`**（`Spell.obj`，`+0x214`）⇒ 只是"Prepare 的上一跳"，**信息不足** |
| `[REVIVE] what=Respawn` | 83（01:03:13 / 01:04:57 两批） | caller = **`MaNGOS::RespawnDo::operator()(Creature*)`**（`GridNotifiers.obj`）⇒ **＝站长自己敲的 `.respawn`**（`Chat/Level3.cpp`（原 :5714，行号可能已漂移，请按上下文符号名 grep 定位）），坐实上一节的判断 |
| `[DOOR] what=evade-while-dead` | 2（entry 12922，两只） | caller = **`GuardianAI::EnterEvadeMode`** ⇒ 死掉的守护被自己的 AI 覆写叫去闪避 |
| `[DOOR] what=move-while-dead` | 1（entry 25063 guid 5300854） | caller = **`Unit::Update`**（正常每 tick 移动更新）；**`movegen=18 = FALL_MOTION_TYPE`**（空中被击杀的坠落） |
| `[SOCKDIAG]` | **0** | 本轮没有"带着在途写关连接/销毁 socket" |
| 崩溃 | 无 | 该轮跑完没崩；01:12 我换新版重启 |

**顺手拿到的机制证据（开服加载时，我新钩子第一次跑就抓到，整条栈已用 map 解析）**：

```
Map::ReportCorpseDriver  <-  MotionMaster::Initialize  <-  Creature::AIM_Initialize
  <-  Creature::LoadFromDB  <-  ObjectGridLoader::LoadHelper<Creature>
  <-  ObjectGridLoader::Visit / LoadN  <-  Map::EnsureGridLoaded
  <-  Camera::VisibleNotifier::VisitCircle / VisitAllObjects
```

⇒ **`Creature::LoadFromDB` 对"重生时间还没到"的生物把 `m_deathState` 设成 `DEAD`（`Creature.cpp`（原 :1884，行号可能已漂移，请按上下文符号名 grep 定位）），随后照样调 `AIM_Initialize()`**
⇒ **这些"待复活"的生物在加载时就被装上了 AI + 默认移动生成器（随机游走/路径）**。这也顺手解释了我们更早看到的"尸体挂着 RANDOM 生成器"（`[DOOR] move-while-dead movegen=1`）：生成器**本来就是加载时装的**，死亡路径（`Unit::SetDeathState(JUST_DIED)` → `MoveIdle`）只对"加载后才死"的怪生效。

而"**尸体施法**"这一半，机制是**事件队列没被清**：
`Creature::Update` 的 **CORPSE 分支会调 `Unit::Update`**（`Creature.cpp`（原 :829-855，行号可能已漂移，请按上下文符号名 grep 定位）），其中 **`m_events.Update(diff)`（`Unit.cpp`（原 :504，行号可能已漂移，请按上下文符号名 grep 定位））不看死活**；
而 `Unit::SetDeathState(JUST_DIED)` 只做 `RemoveAllAurasOnDeath / StopMoving / 清移动 / CombatStop / 打断施法` —— **不清 `m_events`**。
⇒ 死亡前排队/延迟的 `SpellEvent`（EventAI 的延迟施法、光环触发等）会在尸体状态下继续执行到 `Spell::Prepare`
（实测那 12 条里 `spellTrigger=45227`，即"被法术触发"的链也照跑）。
**注意：这是上游行为，不是我们改出来的。**

**本轮诊断升级（已编译部署）**

| 变化 | 说明 |
| --- | --- |
| **整条栈** | 所有 `[DEADHIT]/[REVIVE]/[DOOR]` 增加 `stack=0x…,0x…`（跳过前两帧＝helper+Report 本体，第一条即钩子点）。实现了 `MaNGOS::CaptureStack`（Windows `CaptureStackBackTrace` / Linux `backtrace()`），MSVC 与 GCC 均已实测可用 |
| **新漏斗钩子** | `MotionMaster::Mutate()` → `[DOOR] what=mm-mutate` + 新字段 `newgen=`（**`Mutate(new …)` 是安装生成器的唯一漏斗：21 处，`push(new` 0 处**）⇒ 下次"尸体突然有了移动生成器"能直接点出是哪个 `Move*` 调用 |
| **噪声过滤（重要）** | `mm-initialize` / `aim-initialize` **只在 `!IsDespawned()`（＝CORPSE，客户端看得见的尸体）时上报**：待复活的 DEAD 生物被刻意装 AI+移动是上游正常行为，不过滤会"每次加载网格刷一行"（这正是新钩子第一次跑就喷出来的东西）。实测：**过滤后开服 0 行** ✓ |

**验证**：MSVC Release `mangosd` 0 error；WSL GCC 15.2 rc=0；本地已部署（01:12 / 01:17 两次，`map` 与 `exe` 同一次链接）；启动与首轮在线均安静。
**仍待**：下一次 `[DEADHIT] site=spell-prepare` 出现时看 `stack=` ⇒ 直接把"谁排的那个法术事件"点出来（预计能看到 `Spell::SpellStart ← Spell::prepare ← SpellEvent::Execute / Unit::CastSpell …`）。

#### 四之五、**定案（2026-10-03 01:18–01:24）：三条链全部点名成功 + 三处修复已实施**

同一轮 `stack=` 数据（本机，反查用 `x64_Debug\mangosd.map`），三条驱动链**完全查明**：

**① 尸体施法（CORPSE，entry 24978 ×8）＝ DB 脚本队列驱动**
```
Spell::Prepare ← Spell::SpellStart ← Unit::CastSpell
  ← ScriptAction::ExecuteDbscriptCommand(WorldObject*, uint32, Object*, bool)   [ScriptMgr.obj]
    ← ScriptAction::HandleScriptStep()  ← Map::ScriptsProcess()  ← Map::Update()  ← MapUpdater::WorkerThread
```
⇒ `dbscripts_on_*` 脚本在被杀的**尸体**上执行 `SCRIPT_COMMAND_CAST_SPELL`，命令里**没有施法者死活判定**。
法术 45104 Shadow Channelling / 30944 Red Beam 正是 Sunwell 岛 Dawnblade 区域的**引导光束脚本效果**。

**② "待复活"生物施法（DEAD，entry 25001 ×2）＝ `AIM_Initialize` 直接跑 EventAI 的 spawn 事件**
```
Spell::Prepare ← Spell::SpellStart ← Unit::CastSpell(Unit*, SpellEntry*, …)
  ← UnitAI::DoCastSpellIfCan  ← CreatureEventAI::ProcessAction ← ProcessEvent ← ProcessEvents(Unit*)
    ← Creature::AIM_Initialize()  ← Creature::LoadFromDB()
```
⇒ `Creature::LoadFromDB` → `AIM_Initialize` → `CreatureEventAI::JustRespawned()`（注释已写明"也会被 AI 构造函数调用"）
会**把所有事件置 enabled，并立刻处理 SPAWNED 事件**，于是**还没复活的生物**就执行了 `DoCastSpellIfCan`
—— 这条路径**不经过 `UnitAI::UpdateAI`**，所以 `UnitAI.cpp`（原 :1105，行号可能已漂移，请按上下文符号名 grep 定位） 那道死活守卫**根本拦不到**（原先"守卫被绕过"的判断方向对、位置错）。

**③ 尸体挂随机移动（CORPSE + `movegen=1`）＝ 上游 `CreatureRespawnRelocation` 无条件重装移动**
```
MotionMaster::Initialize  ← Map::CreatureRespawnRelocation(Creature*)   [Map.cpp（原 :1501，行号可能已漂移，请按上下文符号名 grep 定位），:1518 无条件 Initialize]
  ← ObjectGridUnloader::MoveToRespawnN()  ← Map::UnloadGrid()  ← RemovalState::Update()
    ← MapManager::UpdateGridState()  ← Map::Update()  ← MapUpdater::WorkerThread
```
⇒ **网格卸载时把生物搬回刷新点、顺带给它装上默认随机/路径生成器；对尸体也照装**，随后
`Creature::Update` 的 CORPSE 分支 → `Unit::Update` → `UpdateMotion` 就**真的驱动尸体走动**
（同一只怪 5300656 在 01:24:20 一秒内先 `mm-initialize`、再 `move-while-dead movegen=1`，两条栈都抓到）。
⚠️ **我们的 A+ 懒卸载是放大器**（没人时更频繁卸载网格 ⇒ 更容易踩到这条上游 bug）。

**三处修复（2026-10-03 实施，均已编译 + 本地部署）**

| # | 文件 | 改动 |
| --- | --- | --- |
| ③ | `Maps/Map.cpp` `CreatureRespawnRelocation` | `if (c->IsAlive()) Initialize(); else MoveIdle();` —— 死单位只保留干净 idle 栈，不再被装随机/路径生成器 |
| ② | `AI/EventAI/CreatureEventAI.cpp` | ① `JustRespawned()`：`if (!m_creature->IsAlive()) return;`（放在 `InitAI()`/状态初始化之后、事件置位与 `ProcessEvents` 之前）—— 真正复活时该函数会被再调一次，不丢任何东西；② `CheckEvent()` 兜底：非存活生物一律不处理事件，**只放行 `EVENT_T_DEATH`**（`JustDied` 在生物已死时跑它） |
| ① | `DBScripts/ScriptMgr.cpp` | `SCRIPT_COMMAND_CAST_SPELL`(15) 与 `SCRIPT_COMMAND_CAST_CUSTOM_SPELL`(46)：**施法者是生物且非存活 ⇒ 跳过**（目标侧不动，脚本仍可对被尸体生效的对象做事） |
| 诊断 | `Maps/Map.cpp` `CensusAnomalies` | "deadMoving" 判据加 `!IsDespawned()`（只看客户端可见的尸体）—— 上一轮 39 条 anomaly **全是 DEAD**（待复活生物被刻意装 AI+移动，且 DEAD 不跑 `Unit::Update`，根本不会动）＝假阳性 |

**验证**：MSVC Release `mangosd` 0 error；WSL GCC 15.2（含 PCH）rc=0；本地已部署（`mangosd.exe`+`map` 01:35:59 同一次链接），**开服与首轮运行诊断全 0 行**（`[DOOR]/[DEADHIT]/[CENSUS]/[SOCKDIAG]/[REVIVE]`）。
**运行期验证待做**：需游戏内复现旧场景（打死 Dawnblade 一带的怪、`.respawn`、走开再回来、被围打掉线重连）——
判据＝同样的操作下 `[DEADHIT] spell-prepare` / `[DOOR] mm-initialize`(CORPSE) / `move-while-dead` **不再出现**。

**两条判据再收敛（2026-10-03 01:38–01:44，都是为了"日志保持安静"）**

| 现象 | 定论 | 处理 |
| --- | --- | --- |
| `[DOOR] move-while-dead` on guid 5300854（entry 25063，**CORPSE**，`movegen=18`，z=52.1 悬空） | 栈＝`Creature::Update`(CORPSE 分支) → `Unit::Update` → `MotionMaster::UpdateMotion`；而那个 18 号生成器是**死亡路径自己装的**：`Unit::SetDeathState` → `MoveFall()`（上游设计：空中被击杀要让尸体落到地面），`[DOOR] mm-mutate newgen=18` 那条就是它 | **正常路径** ⇒ `move-while-dead` 与 CENSUS 的 `deadMoving` 都**白名单掉 `FALL_MOTION_TYPE`**（只留"尸体不该有的"生成器：随机/路径/追击…） |
| `[REVIVE] what=Respawn` 一次 `.respawn` 刷 40–83 行 | 驱动者已查明＝`MaNGOS::RespawnDo`（GM 命令） | 新增 `Map::GmRespawnScope`（**thread_local** 作用域）：`.respawn`、`.npc move`、`.npc set movetype`、`.npc spawndist`、`.wp modify` 执行期间**抑制 `[REVIVE]`**——站长自己的操作不算证据；脚本/机制触发的复活照报 |

> 结论口径：**只有"客户端看得见的尸体"且"生成器不是 IDLE/FALL"** 才值得一行日志；GM 主动操作一律静默。
> 实测（01:46 起）：开服与首轮 `[DOOR]/[DEADHIT]/[CENSUS]/[SOCKDIAG]/[REVIVE]` **全 0 行**。

#### 四之六、第四条链（2026-10-03 01:48 抓到）：**法术打中尸体 ⇒ 尸体的 AI 试图反击** → 已修（④）

`[DOOR] what=attack-while-dead`（guid 5300323 entry 24978，CORPSE，`respawnIn=300s`，`incombat=0`，`movegen=0`＝**我们的 ③ 修复生效中，移动是干净的 idle**）整条栈：

```
Map::ReportCorpseDriver ← Unit::Attack                      ← 守卫拦下（没真打）
  ← CreatureAI::AttackStart(+0x22e)
    ← Unit::SetInCombatState ← Unit::EngageInCombatWith      ← ★ 尸体已经被推进战斗状态
      ← CreatureAI::AttackStart(+0x241)
        ← UnitAI::AttackedBy  ← Unit::AttackedBy
          ← Unit::CasterHitTargetWithSpell ← Spell::DoSpellHitOnUnit
```
⇒ **有法术命中这具尸体**，`Unit::AttackedBy` → 它的 AI `AttackedBy` → `CreatureAI::AttackStart` → `EngageInCombatWith`/`SetInCombatState`
（**此时尸体已被置入战斗状态**）→ 再 `AttackStart` → `Unit::Attack` 被守卫拦下并打日志。
即"尸体打人"的最后一道伤害确实没打出来（守卫有效），但**尸体被拉进战斗状态**这一步是真的发生了（客户端可能表现为"它在跟我打"）。

**修复（④，2026-10-03 实施）**：
| 文件 | 改动 |
| --- | --- |
| `AI/BaseAI/UnitAI.cpp` `AttackedBy` | 开头 `if (!m_unit->IsAlive()) return;` —— 非存活单位不因被攻击而反击 |
| `AI/BaseAI/CreatureAI.cpp` `AttackStart` | 开头 `if (!m_creature->IsAlive()) return;` —— 死单位绝不进入攻击/战斗状态（连 `COMBAT_PING` 也不发） |

> `CreatureEventAI` 没有覆写 `AttackStart`（只在动作里调用它），所以基类这道守卫覆盖 EventAI 生物 ✓。

**验证**：MSVC 0 error；WSL GCC rc=0；本地已部署（01:50），开服与首轮诊断全 0 行。
**待游戏内复现验证**：对尸体放范围/单体法术，判据＝不再出现 `[DOOR] attack-while-dead`，且尸体的 `incombat` 保持 0。

#### 四之七、收尾：修复清单 + 本地验证结果（2026-10-03 01:50）

**四条链与对应修复（全部已实施、已编译、已部署本地、已同步云端）**

| # | 现象 | 驱动者（栈反查结论） | 修复 | commit |
| --- | --- | --- | --- | --- |
| ① | **尸体施法**（CORPSE，Dawnblade 24978，法术 45104/30944） | `Map::ScriptsProcess`（`dbscripts_on_*` 队列）→ `ScriptAction::ExecuteDbscriptCommand` → `Unit::CastSpell`，命令里没有施法者死活判定 | `SCRIPT_COMMAND_CAST_SPELL`(15) / `CAST_CUSTOM_SPELL`(46) 加"施法者是生物且非存活 ⇒ 跳过" | `4ab217ead` |
| ② | **"待复活"生物施法**（DEAD，25001，法术 45227） | `Creature::LoadFromDB` → `AIM_Initialize` → `CreatureEventAI::JustRespawned`（把所有事件置位并处理 SPAWNED 事件）→ `DoCastSpellIfCan`；**不经过 `UpdateAI`，绕过那道 IsAlive 守卫** | `JustRespawned()` 非存活直接 return + `CheckEvent()` 兜底只放行 `EVENT_T_DEATH` | `4ab217ead` |
| ③ | **尸体挂随机移动**（CORPSE + `movegen=1`，25028） | `Map::UnloadGrid` → `ObjectGridUnloader::MoveToRespawnN` → `Map::CreatureRespawnRelocation` → **无条件** `MotionMaster::Initialize()`（上游代码；我们的 A+ 懒卸载是放大器） | 只有 `IsAlive()` 才 `Initialize()`，死单位 `MoveIdle()` | `4ab217ead` |
| ④ | **尸体被拉进战斗状态/试反击**（法术命中尸体，24978） | `Spell::DoSpellHitOnUnit` → `Unit::CasterHitTargetWithSpell` → `Unit::AttackedBy` → `UnitAI::AttackedBy` → `CreatureAI::AttackStart` → `EngageInCombatWith`/`SetInCombatState` → `AttackStart` → `Unit::Attack`（被拦下，但战斗状态已置） | `UnitAI::AttackedBy` + `CreatureAI::AttackStart` 各加 `!IsAlive() ⇒ return` | `6cf195b67` |

**诊断口径的最终收敛**（保证云端日志安静，只在"真可疑"时出字）

| 钩子 | 口径 |
| --- | --- |
| `[DEADHIT]`（melee-swing / melee-blocked / spell-prepare） | 每 (guid, 调用点) 一次；行内含 `caller=` + **`stack=`**（整条栈，可直接反查函数名） |
| `[DOOR]` mm-initialize / aim-initialize / mm-mutate / move-while-dead / attack-while-dead / evade-while-dead | **只报客户端可见的尸体（`!IsDespawned()`）**；`move-while-dead` 额外**白名单掉 `FALL_MOTION_TYPE`**（死亡自带的下落）；`mm-mutate` 带 `newgen=` |
| `[REVIVE]` | 只在"重生时钟还在走"时报（过滤天灾入侵 churn），且**GM 主动复活静默**（`Map::GmRespawnScope`：`.respawn`/`.npc move`/`.npc set movetype`/`.npc spawndist`/`.wp modify`） |
| `[CENSUS]` | 5 分钟扫一遍，只看 CORPSE 的异常（`deadMoving` 同样白名单掉 IDLE/FALL） |
| `[SOCKDIAG]` | `Close()`/析构时若还有在途写 ⇒ 每 socket 一行（对应 `[崩溃] 2026-10-03` 章的调查） |

**本地验证结果（真实登录 + 打怪）**

- 01:36–01:50（①②③ 生效期间，共约 **14 分钟**，站长 4 次登录并在打怪）：
  `[DEADHIT]` **0 行**、`[DOOR] mm-initialize`/`move-while-dead`(非 FALL) **0 行** ⇒ 尸体不再施法、不再被装随机移动。
- 01:50 起（④ 生效，3 分钟）：`[DOOR] attack-while-dead` **0 行**；站长现场确认"**没这方面日志了**"。
- 全程 `[SOCKDIAG]` **0 行**、无崩溃。
- 说明：④ 的观察窗口偏短（3 分钟），**云端 04:06 nightly 上线后**这几条诊断仍挂着 —— 若再出现任何一条，`stack=` 会直接指出新驱动者。

**状态**：**尸体打人/尸体放技能这一项＝已修复（本地验证通过）**；本机 mangosd 全程未崩。
**云端已上线**：2026-10-03 **02:40** 手动提前跑了夜间脚本（当时 0 人在线、无待应用 dev SQL，marker=152）——
`[100%] Built target mangosd` → 安装 → 起服；`/opt/mangos/bin/mangosd` mtime **02:40:34**、md5 `ddb67a5eb5839b7a54b88cef86486ff5`（与构建树一致），
世界初始化 02:41:10，8086/3724 在听，起服后 `DEADHIT/DOOR/SOCKDIAG/CENSUS` **全 0 行**；
旧二进制留在 `/opt/mangos/bin/mangosd.bak_nightly` 可回滚。跑完 `make -n` = 0 条 ⇒ **04:06 的 cron 那一跑不会再停一次服**。

#### 五、状态
- 本地：MSVC Release 编译 0 error；WSL GCC 预检 `ninja rc=0`；**未在本地重启验证**（现象随机、本地难触发）。
- 云端：源码已同步，等 2026-10-03 04:06 夜间窗口编译上线；下次现场 grep `[DEADHIT]` / `[REVIVE]` 即可定案：
  `[REVIVE] what=Respawn*` 能指出**是脚本/机制把尸体复活了**，`alive-with-pending-respawn` 与
  `[DEADHIT] respawn-pending` 则坐实"活着 + 重生时钟未清"这个核心矛盾。

>
> ⚠️ 2026-10-16 合章标注（状态）：本章最终**已定案（四条链）并修复**（提交 `4ab217ead` / `6cf195b67`，云端 2026-10-03 02:40 已上线）；注意章内 `### 五、状态` 一节写于定案之前（“未在本地重启验证 / 等 nightly”），**以 §四之五、§四之七 的收尾结论为准**。

---

### [机制] 泥沼巨人「HP 0–30% 激怒 + 喊话」在英雄难度不触发 ＝ `event_flags` 只写了 `EFLAG_NORMAL`（`dev/166` 对齐官方清单）—— 2026-10-07

#### 现象（站长）
幽暗沼泽（The Underbog，map 546）泥沼巨人（Bog Giant 17723 / 英雄模板 `HeroicEntry` 20164）现在没有"HP 0–30% 激怒 + 喊话（泥沼巨人变得愤怒了！）"。

#### 先排除的两件事（都不是数据被删）
- 事件行 **1772301 一直在**，且**本地 = 云端 = 上游 `tbcmangos_orig` 逐字段一致**：
  `event_type=2`、`event_param1/2 = 30/0`、`event_param3/4 = 120000/120000`、
  `action1 = 11/8599/0/0`（cast Enrage、target self）、`action2 = 1/2384`（TEXT）；
- 文本也齐：`broadcast_text 2384` = `%s becomes enraged!`，其 `broadcast_text_locale.zhCN` = "**%s变得愤怒了！**"
  ⇒ 游戏内显示"泥沼巨人变得愤怒了！"。

#### 根因（代码级）
`event_flags = 1027 = 0x403` 的位含义（`AI/EventAI/CreatureEventAI.h`（原 :202-212，行号可能已漂移，请按上下文符号名 grep 定位））：
| 位 | 名称 | 含义 |
|---|---|---|
| 0x001 | `EFLAG_REPEATABLE` | 事件可重复 |
| 0x002 | `EFLAG_NORMAL` | **仅普通难度** |
| 0x400 | `EFLAG_COMBAT_ACTION` | 第一个动作必须先成功（= 你贴的 "After Event #3 才喊话" 的 EventAI 等价物） |

而 `CreatureEventAI.cpp`（原 :123-134，行号可能已漂移，请按上下文符号名 grep 定位） 只要带了 `NORMAL|HEROIC` 任一位就按难度过滤：
`(1 << (GetSpawnMode() + 1)) & event_flags`
- 普通：spawnMode 0 ⇒ 需要 `0x02` ⇒ **命中** ✓（激怒 + 喊话正常）
- 英雄：spawnMode 1 ⇒ 需要 **`0x04`**；`0x403` 里没有 ⇒ **整条事件被跳过** ✗（既不激怒、也不喊话）

#### 修复（`dev/166_幽暗沼泽泥沼巨人_激怒事件按官方清单对齐.sql`，静态/幂等）
- `event_flags` 1027 → **1030**（`0x406 = EFLAG_NORMAL | EFLAG_HEROIC | EFLAG_COMBAT_ACTION`）：加英雄难度、去掉可重复位；
  - 去掉 `EFLAG_REPEATABLE` 的语义有代码依据：`CreatureEventAI.cpp`（原 :628-629，行号可能已漂移，请按上下文符号名 grep 定位） —— HP 属可重复事件类型，缺该位即 `holder.enabled = false` ⇒ **每场战斗只激怒一次**（"No Repeat"）；
- `action1_param3` 0 → **32**（`CAST_INTERRUPT_PREVIOUS`：激怒时打断当前施法）；
- 同步更新 `comment`；保留 `30/0` 与 `120000/120000`（后者在不可重复下不再参与判定，留档代表原 2 分钟间隔）；
- **往返自检**：应用（1030/32）→ 回滚（1027/0 + 原注释）→ 再应用（1030/32）✓✓；回滚件 `dev/rollback/166_回滚_泥沼巨人激怒对齐.sql`。

#### 对照 AzerothCore（口径一致）
`acore_world.smart_scripts` 里 17723：`id3 = HP 0–30% Cast Enrage`（`event_flags=3` = No Repeat + 普通）、`id4 = event 61「After Event #3」Say Line 0`；另有 in-combat 的 Fungal Decay 32065 / Growth 40318(英雄) / Trample 15550。本改动与之一致，并额外把英雄难度也纳入。

#### 澄清（避免误判为"英雄侧丢了 EventAI/法术"）
- **英雄侧照样吃 EventAI**：`Creature::UpdateEntry`（`Creature.cpp` → `Creature::UpdateEntry`（原 :405-406，行号可能已漂移））写的是 `SetEntry(Entry)` = **永远普通 entry**，只把模板换成 `HeroicEntry`；`CreatureEventAI.cpp`（原 :186，行号可能已漂移，请按上下文符号名 grep 定位） 用 `GetEntry()` 取脚本 ⇒ 挂在 17723 的行普通+英雄都生效，**不需要给 20164 另建行**（20164 的 `AIName` 本来就是空的，上游如此）；
- 英雄侧"生长"由我们的 EventAI 行 `1772302`（≤50% 一次，`flags=6`=普通+英雄）覆盖 ✓；`dev/153` 删掉英雄法术列表 `2016401` 里那行循环生长是**有意**的（原行为是进战斗 10 秒就放、之后每 10 秒反复），不是丢功能。

#### 状态
- 本地库已应用（`1772301`：`event_flags=1030`、`action1_param3=32`）；
- `creature_ai_scripts` 启动时载入 ⇒ 需重启生效；**云端未同步**（等站长指令，随下一次夜间重启生效）；
- 游戏内验收口径：**普通与英雄**两种难度下，泥沼巨人血量到 30% 以下时**激怒一次并喊"泥沼巨人变得愤怒了！"**，且激怒会打断它当前的施法。

#### 追加（2026-10-07）：全库普查「难度位」同类问题 + `dev/167` 第二批修正

**普查口径**：`creature_ai_scripts` 里带难度位（`EFLAG_NORMAL|EFLAG_HEROIC`）**且该生物有刷点**的行，共 **193 行**；按"该生物有没有那一种难度的刷点（`creature.spawnMask` 位 1=普通 / 位 2=英雄）"分类。

| 类别 | 行数 | 说明 |
|---|---|---|
| **故意分难度** | **124** | 同一能力在另一难度有**同族行**（同名法术、不同 id），注释里明写 `(Normal)` / `(Heroic)`（例：Coilfang Leper 普通 9613/13339/11642 ↔ 英雄 12739/14145/15586；Sunblade 系列、Negaton Screamer 同样）⇒ **不动** |
| **英雄侧缺失** | 3 | 普通 only、但英雄也刷、且**没有英雄同族行** ⇒ 英雄难度完全没有该事件（泥沼巨人同款） |
| **彻底死行** | 2 | 只带 HEROIC 而该生物没有英雄刷点 / 或带 `EFLAG_DEBUG_ONLY(0x80)`（release 直接跳过，`CreatureEventAI.cpp`（原 :120-121，行号可能已漂移，请按上下文符号名 grep 定位）） |
| 其余 | 64 | 只有单一难度刷点的"英雄 only / 普通 only"，与刷点一致 ⇒ 正常 |

**关键机制（判据根基）**：英雄模板（`HeroicEntry`，如 20164/20187）上 **0 行 EventAI** —— `Creature::UpdateEntry` 里 `SetEntry(Entry)` 永远写普通 entry（`Creature.cpp`（原 :405-406，行号可能已漂移，请按上下文符号名 grep 定位）），`CreatureEventAI.cpp`（原 :186，行号可能已漂移，请按上下文符号名 grep 定位） 按 `GetEntry()` 取脚本 ⇒ **英雄难度完全依赖普通 entry 的行**；所以"普通 only 且无英雄同族"的能力，在英雄难度就是没有。

**`dev/167_EventAI难度位修正_第二批.sql`（6 处，静态/幂等）**
| 生物 | 行 | 改前 | 改后 | 依据 |
|---|---|---|---|---|
| 10899 Goraluk Anvilcrack（黑石塔） | 1089903 Strike | flags `1205`（含 `DEBUG_ONLY`+`HEROIC` ⇒ 双重死行）、5-8s/6-10s | flags `1025`、5-7s/4-6s | wowhead SmartAI 三事件均 "Normal Dungeon"（Strike 5-7s→4-6s、Head Crack 5-10s/20s、Backhand 10s/10s）；AC 同值 |
| 10899 Goraluk Anvilcrack | 1089901 Backhand | 5-8s 首放 | 10s/10s | 同上 |
| 3338 Sergra Darkthorn（贫瘠之地，世界 NPC） | 333802 Whirlwind | flags `1029`（只带 HEROIC ⇒ `CreatureEventAI.cpp`（原 :88-92，行号可能已漂移，请按上下文符号名 grep 定位） 世界图不成立 ⇒ 永远不放） | flags `1025`（与其另两行一致） | 同生物 333801/333803 都是 1025 |
| 17734 Underbog Lord（幽暗沼泽） | 1773403 Enrage | flags `1027`（普通 only） | flags `1030`（普通+英雄、去可重复位 ⇒ 每场一次） | 与泥沼巨人同款；AC 亦写 "No Repeat"；其"生长"不缺（英雄法术列表 2018701 有 40318，本库=上游） |
| 17976 Commander Sarannis（生态船） | 1797606 Summon Reinforcement | flags `1026`（普通 only） | flags `1030` | 英雄也会刷（spawnMask 3）；**英雄是否召唤待 wowhead 复核** |
| 17400 Felguard Annihilator（血熔炉） | 1740001 Reset Threat | flags `1027`（普通 only） | flags `1031` | AC 对应行 flags=0（无难度限制） |

- **往返自检**：应用 → 回滚（1205/1029/1027/1026/1027 + 原定时）→ 再应用 ✓✓；回滚件 `dev/rollback/167_回滚_EventAI难度位修正.sql`。
- ⚠️ **AC 不是权威**：站长指出本次泥沼巨人一类问题上 AC 写错了（它也只写 "Normal Dungeon"），因此 AC 仅作提示，最终以 wowhead 为准。
- **遗留（站长 2026-10-07 已逐条确认，均处理完）**：
  - ① `1797606` 英雄难度**应该**召唤增援 ⇒ `dev/167` 已加 `EFLAG_HEROIC`（flags `1026` → `1030`）✓；
  - ② `1773403`（Underbog Lord）的喊话 —— ⚠️ **更正 + 判定不换**：该行**本来就有**第 2 个动作（TEXT `2384` "%s becomes enraged!"／"%s变得愤怒了！"，与泥沼巨人同款、中文正常显示），我上一轮只查 `action1` 列才误判成"没有喊话"。客户端/AC 数据显示该 NPC 的专属台词是 `38630`（"%s goes into a frenzy!"／"%s进入狂暴状态！"，来自 `acore_world.creature_text.BroadcastTextId`，本库 `broadcast_text` 里该 id 确实存在）—— 但这只是**保真度**差异、功能上没有缺失，**站长判定"如果不需要就不用换"⇒ 保持 `2384` 不动**；原先准备的 `dev/168` 已撤下（文件从仓库删除、本地库改回 2384）。机制备注：文本动作走 `ACTION_T_TEXT=1` 正 id ⇒ `broadcast_text`（本库已有 3294 行同款用法），且该行含 `EFLAG_COMBAT_ACTION` ⇒ **激怒成功后才喊**（与泥沼巨人一致）；
  - ③ 无刷点生物（召唤/组刷点）另有 180 行带难度位，其难度由召唤者地图决定，本次未纳入判定（留作后续）。

> ⚠️ 2026-10-16 合章标注（章内自纠，已保留）：本章上一轮“Underbog Lord 没有喊话”的判定**是误判**（只查了 `action1` 列）；该行本来就有第 2 个动作（TEXT 2384），站长判定**保持 2384 不动**，原准备的 `dev/168` 已撤下（文件删除、本地库改回）。
- **状态**：本地已应用（166/167）；`creature_ai_scripts` 启动时载入 ⇒ 需重启；`dev/166`+`dev/167` **云端均未同步**（等站长指令）。

### [机制] 怪物攻击存储、痛击、乱舞与冲锋双刀核查 — 2026-11-14

#### 判定口径与结论

- **必须是同一地图/实例、同一怪物 GUID、同一次冲锋，且两次攻击的目标 GUID 都等于该次冲锋目标。** 打原坦克、切换目标、同名不同怪物的记录排除；同秒双刀与不同时刻双刀分开统计，`SWING_DAMAGE` 与 `SPELL_DAMAGE` 分开识别。
- **确有同一冲锋目标在不同时刻受到两次普攻的历史记录。** 部分样本与正常攻速周期兼容；不能仅凭冲锋之后出现两刀，就认定重复结算，也不能统一用痛击/攻击储存解释。
- 当前源码未发现通用“起步和落地各强制打一刀”、同一目标缓存技能伤害投递两遍，或落地/技能命中清零主手计时的路径。**已确认普通攻击与冲锋技能命中使用独立时序，且普通近战不必等待实际冲锋位移结束。** 这是实现事实，不等于所有个案均已验收正常。

#### 当前实现与伤害来源

- [SpellEffects.cpp](../src/game/Spells/SpellEffects.cpp) → `Spell::EffectCharge()` 启动位移；[WrapperMovementGenerator.cpp](../src/game/MotionGenerators/WrapperMovementGenerator.cpp) → `AbstractWrapperMovementGenerator::Initialize()` 在**起步**时可调用 `Attack()` 切到冲锋目标。源码此处旧注释写“收尾”，不能据注释误判执行时机。[Unit.cpp](../src/game/Entities/Unit.cpp) → `Unit::Attack()/MeleeAttackStart()` 只维护攻击对象/自动攻击状态，不直接结算普攻、不重置主手；新目标可能设置副手半周期。位移 `Finalize()/Inform()` 通用逻辑没有再补一刀，具体 NPC 回调仍须按对象检查。
- [Spell.cpp](../src/game/Spells/Spell.cpp) → `Spell::HandleImmediateEffectExecution()` 在施放阶段启动冲锋并计算、缓存伤害；`Spell::AddUnitTarget()` 按**初始中心直线距离（最低5码）/法术速度**计算延时，`SpellEvent::Execute()/Spell::handle_delayed()` 到期投递。它不等待实际样条完成；[MotionMaster.cpp](../src/game/MotionGenerators/MotionMaster.cpp) → `MotionMaster::MoveCharge(Unit&)` 则使用 navmesh 路径与目标体积附近落点，路径时长没有反馈给该技能延时。绕路、目标移动或位移中断时，两者可能错开。
- [UnitAI.cpp](../src/game/AI/BaseAI/UnitAI.cpp) → `UnitAI::DoMeleeAttackIfReady()` 不经 `CanExecuteCombatAction()`，没有 `PROPELLED` 闸；`Unit::IsNonMeleeSpellCasted(false)` 不把 `TRAVELING` 算作阻止普攻的施法状态。因此满足距离、朝向、计时等条件后，可以先出普攻，稍后再结算冲锋技能伤害；普通攻击成功后仍重置该手计时。抽查 `22120/22911/29320/30751/35062/38059/39197` 本地法术均 `speed=27、InterruptFlags=0`，不触发施法阶段的普通主手计时重置条件。
- 一般非玩家控制效果位移在样条结束后，还会在 `AbstractWrapperMovementGenerator::Update()` 保留约1000ms（`30751/43153` 等例外）；期间普通近战仍可运行。这可能让短攻速怪在切回其他目标前再打到点的一刀，**该等待本身不制造伤害、不清零攻击计时**。
- [SpellEffects.cpp](../src/game/Spells/SpellEffects.cpp) → `Spell::EffectWeaponDmg()` 合并武器效果，只在最后一个武器伤害效果计算一次；物理技能由 `Spell::DoAllEffectOnTarget()` 统一处理护甲等结算，并以 `processed/effectMaskProcessed` 防重复。不能把冲锋技能内的一次武器伤害直接统计为第二条普攻。

| 本地法术 | 基础效果（未计护甲、暴击和其他增减伤） |
|---|---|
| `22120` 邪兽人新兵冲锋 | `DmgClass=2`：当前武器伤害＋75 |
| `38059 / 39197` 乌鸦卫士音速冲锋 | 当前武器伤害＋150 / ＋300 |
| `22911 / 29320` 冲锋 | `DmgClass=0`：固定75 / 150物理伤害，不加入整次武器基伤 |
| `35062` 疯狂冲锋 | 纯位移；机械师另有近战和爆炸事件 |

#### 同怪、同冲锋目标的原始证据

来源为本机保存的[历史战斗日志](../../_agent_tmp/pullback_expert_20261111/combatlog_instances.csv)，并非本次新开战斗，也不是当前云端现值证明。

**乌鸦卫士 `19429`，map556/inst5，怪物GUID `9010088`，冲锋与以下全部伤害的目标均为GUID `17`：**

| 服务端整秒时间戳 | 相对施放 | 事件 | 法术 | 伤害 |
|---|---|---|---|---:|
| `1794061024` | 0 | `SPELL_CAST_SUCCESS` | `38059` | 0 |
| `1794061025` | ＋1秒 | `SWING_DAMAGE` | 0 | 946 |
| `1794061026` | ＋2秒 | `SPELL_DAMAGE` | `38059` | 1125 |
| `1794061027` | ＋3秒 | `SWING_DAMAGE` | 0 | 2450 |

本地普通模板基础攻速2000ms，两条普攻相隔2个整秒，**只能说明第一刀之后的攻击周期与配置兼容，不能据此证明第一刀的起始时机正常**。站长2026-11-14明确要求按“窗口内先出现一次提前普攻，随后按正常攻速出现第二次普攻，至少一次攻击时机不正常”的问题继续核查；本例重点为＋1秒的第一刀，不能以第二刀间隔正常替整个窗口结案。

当前源码提供了需要验证的路径：冲锋起步即建立自动攻击目标、沿用主手计时，`PROPELLED/TRAVELING` 期间普通近战仍可能放行。**第一刀是否实际打在冲锋位移完成之前、是否因此让同一目标多承受一刀，尚缺毫秒级样条/攻击计时证据**；技能伤害时间并不等于实际落地时间，不能仅用＋2秒技能伤害倒推落地。2450是否暴击/碾压也缺少 `HitInfo`，未作判定。后续须在同一次冲锋、同怪同目标条件下，核对第一刀、样条完成、技能命中与第二刀的顺序，不能以痛击、存储攻击或普通攻速作未经验证的归因。

**仍未定因的同目标同秒样本：** 邪兽人新兵 `17429`、map542/inst12、GUID `9010159`，`1794382571` 对目标GUID `214` 施放 `22120`；`1794382572` 依次记录对该目标普攻302、冲锋技能339、普攻290。两条真 `SWING_DAMAGE` 独立于技能存在。当前本地模板基础攻速1300ms、无已查到的模板双重攻击或副手，允许招架加速；但历史日志不记招架/未命中、主副手、额外攻击或毫秒，**既未确认由招架加速造成，也未证实为冲锋重复普攻缺陷**。不能用前一正常兼容样本替代此个案的验收。

#### 攻击存储、痛击与乱舞的专项核查（2026-11-14）

**结论：本端存在技能额外攻击队列，但没有全怪通用的“每过一个攻速周期就存一刀”。没有痛击的怪也可能通过双重攻击、风怒等其他额外攻击技能进入同一个队列；如果确实没有任何额外攻击来源，则追击/施法期间最多让每只手进入一次“攻击已就绪”状态，不能凭时间累积多次普攻。乱舞须按法术ID区分：常见乱舞是攻速增益，同名物品触发技能也有真正的额外攻击。**

##### 1. 普通攻击计时：到零停住，每只手没有次数队列

[Unit.cpp](../src/game/Entities/Unit.cpp) → `Unit::Update()` 将主手和副手计时分别更新为 `max(0, 原计时−diff)`；[Unit.h](../src/game/Entities/Unit.h) → `Unit::isAttackReady()` 只判断计时是否为0。没有负数欠账，也没有根据超时量计算应补几刀。

[Unit.cpp](../src/game/Entities/Unit.cpp) → `Unit::UpdateMeleeAttackingState()` 在普通近战成功进入挥击分支后，分别调用 `AttackerStateUpdate()` 与 `resetAttackTimer()`；后者按当前攻击周期重置该手。超距、朝向等正常攻击错误把两手改为100ms后重试，100ms是检查间隔，不是挥击攻速。单纯跑动不自动禁止近战，距离与朝向等条件满足就可能攻击。

**举例（由源码推演，非实测）：** 单持、无额外攻击、基础周期2秒的怪被风筝10秒，计时只能变为0或在超距检查中反复设为100ms。重新贴身后，在下一次满足条件的近战检查打一刀，再进入新的攻击周期；没有“10÷2＝5刀”补偿。双持可有两只手各自就绪，但它们仍各只有一个计时器。

施法期间普通近战入口会返回，`Unit::Update()` 的计时仍照常递减；施法完成后是否立即出刀还要看法术是否重置攻击周期。[Spell.cpp](../src/game/Spells/Spell.cpp) → `Spell::_handle_immediate_phase()` 对满足 `IsMeleeAttackResetSpell()` 且没有 `SPELL_ATTR_EX2_DO_NOT_RESET_COMBAT_TIMERS` 的法术重置普通攻击计时；[Spell.h](../src/game/Spells/Spell.h) → `Spell::IsMeleeAttackResetSpell()` 要求非触发施法且带 `SPELL_INTERRUPT_FLAG_COMBAT`。因此不能把所有施法后的第一刀都叫储存攻击，也不能假定所有法术都重置普攻。

##### 2. 真正的额外攻击队列：如何添加、保留与释放

| 环节 | 当前实现 | 对观察结果的意义 |
|---|---|---|
| 添加 | [SpellEffects.cpp](../src/game/Spells/SpellEffects.cpp) → `Spell::EffectAddExtraAttacks()` 将本次计算出的数量加入 `m_extraAttacks`，超过5截为5；同时记录接受效果者当时的victim GUID | **5是尚未消费的额外攻击队列上限**，不是所有怪的普通攻击存储上限；也不是一段战斗的额外攻击总数上限 |
| 进入消费 | [Unit.cpp](../src/game/Entities/Unit.cpp) → `Unit::UpdateMeleeAttackingState()` 先检查自身存活、施法状态、攻击能力等，再在普通攻击计时检查之前调用 `DoExtraAttacks()` | 额外攻击不要求普通主手先到点；AI未调用近战入口、正在施法等期间可延后消费 |
| 找目标 | `Unit::DoExtraAttacks()` 优先找保存的GUID，要求存活、在近战距离、可攻击；不满足则尝试当前victim；都没有就直接返回 | 超距时保留队列；**队列属于攻击者，不是每个目标各存一份**，可以回退到当前目标 |
| 连续释放 | 有合法目标后设置 `m_extraAttacksExecuting=true`，循环调用 `AttackerStateUpdate(target, BASE_ATTACK, true)` 并逐次减计数；最后清保存GUID与执行标志 | 额外攻击全部使用主手路径；循环内没有正常主副手的200ms互延迟，也不重置普通主手计时 |
| 和普通攻击合流 | 消费后继续执行原有普通主副手检查 | 如果普通主手也就绪，可出现“若干额外主手＋一次普通主手”；5个额外攻击不能被解释成最多只会看到5条伤害 |
| 防止无限自触发 | [UnitAuraProcHandler.cpp](../src/game/Spells/UnitAuraProcHandler.cpp) → `Unit::HandleProcTriggerSpellAuraProc()` 在额外攻击执行期间拒绝再次触发含 `SPELL_EFFECT_ADD_EXTRA_ATTACKS` 的法术 | 常规该类proc不能依靠额外攻击无限递归；不能据此泛称所有脚本和所有proc处理器都绝对不可能再触发 |

这里的“5次”是攻击尝试，不保证5条成功伤害。`AttackerStateUpdate()` 仍可能因不能反应、安抚、目标已死等返回，队列循环仍逐次减计数；每刀也独立进行命中/招架等伤害判定。目标只在循环开始前选取，循环中被杀死不会自动把剩余刀转给另一个目标。额外攻击的选目标路径没有复制普通攻击的朝向检查，不能把两条路径的检查条件视为完全相同。

`Unit::AttackStop()/MeleeAttackStop()` 本身不清这个计数，也不重置主手计时。因此“停止自动攻击/换目标”和“清空额外攻击队列”不是同一动作；本次没有把这条局部事实扩大为跨死亡、复活或重建对象的持久化保证。

##### 3. 痛击：被动触发与定时直接施放必须分开

本次重新只读查询本地开发库，并与本机DBC的效果、光环、基础点和触发法术字段对照。以下字段在被比较的两份数据中一致；概率与内置冷却以本地服务端表为准。

| 法术ID | 本地机制 | 基础次数/概率 | 本地proc内置冷却 |
|---|---|---|---|
| `3417` 痛击 | Aura42触发 `3391` | 符合条件的事件10%概率，添加2次额外主手 | 4000ms |
| `8876` 痛击 | Aura42触发 `3391` | 15%，添加2次 | 4000ms |
| `12787` 痛击 | Aura42触发 `3391` | 35%，添加2次 | 4000ms |
| `3391` 痛击 | 直接Effect19 | 基础点1按该法术数据规则计算为2次额外攻击 | 不经过上述被动光环的4秒proc冷却；实际施放频率由施法来源决定 |
| `21919` 痛击 | 直接Effect19 | 基础点0计算为1次额外攻击 | 同上，须检查施放来源 |

三种被动痛击的 `ProcFlags=20（0x14）` 订阅攻击者的普攻事件与近战武器技能事件，并不订阅“每过一个攻速周期”这种计时事件。完整触发还受命中结果、法术属性、proc条件和冷却约束；不能把 `0x10` 简化成每次任意技能都能触发。**只在远处追人且没有合格攻击事件时，被动痛击不会凭空每几秒roll一次。** 但已触发而尚未消费的队列可以留下来；若期间还有其他合格攻击事件或显式技能施放，也可能继续添加，直到上限。

另有明确的**定时直接施放**来源：[boss_prince_malchezaar.cpp](../src/game/AI/ScriptDevAI/scripts/eastern_kingdoms/karazhan/boss_prince_malchezaar.cpp) → `boss_malchezaarAI::ExecuteAction()` 在二阶段启用 `MALCHEZAAR_THRASH`，成功施放 `3391` 后重排6～8秒，三阶段禁用该动作。它不是挂着 `3417/8876/12787` 等待普攻随机触发；源码中把 `3391` 写成“Passive proc chance”的注释不足以代表实际机制。是否在某一次追击中成功持续添加，仍须核对该次施法成功记录、施法目标规则和AI状态，不能仅由计时动作存在就宣布实测攒满。

**能存与能持续产生是两件事。** 额外攻击队列证明前者；具体怪物的光环、法术列表、EventAI和副本脚本决定后者。只查出生光环为空，不能排除脚本运行后直接添加痛击。

##### 4. 没有痛击的怪：哪些会真存，哪些只是连续出刀

| 来源 | 是否进入额外攻击队列 | 说明 |
|---|---|---|
| Double Attack双重攻击 | 是 | `19817/19818/18943/19194` → `18941`，分别10%/25%/50%/100%，每次添加1次；本地内置冷却均3000ms |
| 其他Effect19技能 | 是 | 本地表还存在风怒 `32910/38229`、三重攻击 `25175`、乱舞之斧触发 `18797` 等；只有确认怪物实际获得并施放/触发它们后，才能归因给具体怪物 |
| 双持副手 | 否 | 每只手独立计时；正常近战主副手互设200ms显示延迟。副手外观是盾牌不等于能打副手；应核对真实武器class及强制双持标记 |
| 怪物招架玩家攻击后加速 | 否 | 缩短怪物下一刀剩余计时，见下文；是**怪物招架了攻击**，不是玩家招架怪物就让怪物加速 |
| 乱舞、狂暴、急速等攻速增益 | 单纯加速效果不进入 | 周期缩短，并可能立即缩短当前剩余计时；同秒多条普攻不等于存刀 |
| 普攻与武器伤害技能接近结算 | 否，除非该技能另含Effect19 | `SWING_DAMAGE` 与 `SPELL_DAMAGE` 可紧邻出现，技能使用武器伤害不自动等于另一条白字 |
| 地图帧更新较慢、日志只有整秒 | 不会因此生成额外次数 | 普通计时超时只归零；但不同事件被记录到同一秒，会放大“瞬间多刀”的观感 |

具体配置例：此前本地查询确认幽灵战马 `15547` 有 `19817`，卡加斯 `16808` 有 `19818`，且卡加斯普通/英雄模板含 `0x00800000` 强制双持。它们不依赖名为“痛击”的光环，也有明确的额外攻击或副手来源。**没有痛击不能推出没有存储；排除所有额外攻击来源后，才能判断只剩普通计时。** 这些例子是本地配置证据，不是线上每次双刀的归因。

##### 5. 乱舞：按法术ID区分攻速、顺劈复制和真额外攻击

| 名称/对象 | 本地效果与源码依据 | 是否存额外攻击 |
|---|---|---|
| 战士乱舞 `12966～12970` | Aura138，5%～25%近战攻速，3次光环充能；由对应天赋被动触发，满级被动为 `12974` → `12970` | 否，3次是加速光环充能，不是3次排队伤害 |
| 萨满乱舞 `16257/16277～16280` | Aura138，10%～30%近战攻速，3次充能；满级被动 `16284` → `16280` | 否 |
| 安格弗将军乱舞 `15088` → `17687` | [boss_general_angerforge.cpp](../src/game/AI/ScriptDevAI/scripts/eastern_kingdoms/blackrock_depths/boss_general_angerforge.cpp) → `boss_general_angerforgeAI::Aggro()` 挂 `15088`；本地proc条件要求暴击，触发 `17687`，后者为30%近战攻速、3次充能 | 否；与玩家乱舞不能只凭同名假定所有充能细节完全相同 |
| 莫加尔乱舞 `33232` | [boss_high_king_maulgar.cpp](../src/game/AI/ScriptDevAI/scripts/outland/gruuls_lair/boss_high_king_maulgar.cpp) → `boss_high_king_maulgarAI::ExecuteAction()` 在生命低于50%时施放；Aura138基础值为+200%攻速，另有其他效果 | 单纯这个加速效果不添加队列；不把+200%攻速误写成周期乘0.8 |
| 剑刃乱舞 `13877/33735` | Aura138加速20%；[UnitAuraProcHandler.cpp](../src/game/Spells/UnitAuraProcHandler.cpp) → `Unit::HandleHasteAuraProc()` 找另一敌对目标，用 `22482` 复制本次伤害 | 不进入此队列；复制伤害要与本体白字、同目标额外攻击分开 |
| 乱舞之斧触发 `18797`（Flurry Axe） | Effect19，基础添加1次额外攻击 | **是**；这是同名相关技能中真实的反例，不能笼统断言“所有乱舞都不存刀” |
| 飞斧乱舞 `24018/24071`、奥术乱舞 `34821/34826` 等 | 周期触发、武器伤害等组合效果；本地所列对应效果不是Effect19 | 不能由“乱舞”字样判作存刀；具体连击按周期技能/脚本另外审计 |

上述Aura138近战攻速增益进入 [SpellAuras.cpp](../src/game/Spells/SpellAuras.cpp) → `Aura::HandleModMeleeSpeedPct()`，再到 [Unit.cpp](../src/game/Entities/Unit.cpp) → `Unit::ApplyAttackTimePercentMod()`。正值攻速增益将攻击周期按 `原周期 / (1+增益/100)` 缩短；当前剩余计时按新旧周期差调整，最小为0，**此处不是按剩余进度同比例缩放**。例如原周期2000ms、剩余300ms，加入30%攻速后周期约1538ms，剩余计时可直接降为0；它仍只让下一次普通攻击就绪，不添加攻击次数。示例为公式推演，不是本次实测。

充能消耗见 [UnitAuraProcHandler.cpp](../src/game/Spells/UnitAuraProcHandler.cpp) → `Unit::ProcDamageAndSpellFor()/HandleHasteAuraProc()`：成功处理后递减光环charge，归零移除。代码对玩家上述战士/萨满乱舞ID特别排除 `m_extraAttacksExecuting` 并要求主目标；这个case列表没有 `17687`，所以不能把玩家的额外攻击不耗乱舞充能规则原样套给安格弗。加速增益、光环充能和 `m_extraAttacks` 是三种不同状态。

##### 6. 招架加速：无痛击怪物也能很快出下一刀

[Unit.cpp](../src/game/Entities/Unit.cpp) → `Unit::DealMeleeDamage()` 在受击者招架时，若其没有 `CREATURE_EXTRA_FLAG_NO_PARRY_HASTEN`，缩短**受击者**的普通攻击计时。若有可用副手且副手剩余时间更短，处理副手，否则处理主手。代码用对应手的 `GetAttackTime()` 计算阈值：

- 剩余时间超过基础周期60%：减去基础周期40%。
- 剩余时间大于20%且不超过60%：设为基础周期20%。
- 已不超过20%：不再缩短。

例如1300ms基础周期的怪，20%阈值是260ms，因此两刀落在同一整秒在时序上完全可能；但必须有对应招架事件才能认定该次由此造成。阈值取值按当前源码的 `GetAttackTime()`，不能未经核对替换成带全部攻速修正的有效周期。该机制不添加队列，也不会因风筝时间长而多存几刀。

##### 7. 官方资料与本端实现的边界

[暴雪Aggrend于2019-10-28的官方说明](https://us.forums.blizzard.com/en/wow/t/wow-classic-era-not-a-bug-list-updated-april-22-2021/175887/139)确认部分怪有Thrash，多数此类怪可以存储触发效果，并举玛拉顿公主被风筝后接触连击为例；说明其符合参考客户端。该条支持“部分痛击怪能存触发”，没有确认“所有怪按攻速周期累计普通攻击”或统一最多5刀。玩家论坛的泛化描述不替代官方说明，Classic参考也不能单独证明TBC本端每个数值完全正确。

本端已确认的是当前源码和本地数据具备上述机制，尚未以官方TBC参考抓包证明次数上限、冷却、充能消耗、朝向检查与生命周期细节均一致。没有证据时不将实现特征写成官方机制定论，也不据同秒伤害直接改核心。

##### 8. 证据、覆盖范围与下一次复现所需字段

本轮对本地 `spell_template` 读取60条名称/指定ID匹配结果、23条含Effect19的记录和18条触发法术，读取相关13条proc覆盖记录；名称匹配中含玩具和测试法术，**不是60种实际有攻击存储的怪物**。其中58个不同法术ID完成SQL与本机DBC对照，效果、光环、基础点、触发ID四组字段无差异；未对全部法术其他字段或全库所有怪物做一致性验收。原始证据见[本地法术与proc快照](../../_agent_tmp/attack_storage_20261114/local_spell_data.json)、[DBC对照快照](../../_agent_tmp/attack_storage_20261114/dbc_spell_data.json)；可复现的只读抽取程序见[数据核查脚本](../../_agent_tmp/attack_storage_20261114/inspect_data.py)。

实际复现时记录毫秒时间、地图/实例、来源与目标GUID、`SWING/SPELL`、法术ID、主副手、`extra`、`m_extraAttacks`前后值、队列保存目标、两手剩余计时、实际攻速、招架/未命中、相关光环与proc冷却、施法及AI禁近战状态。要认定“存刀”，应看到队列增加→因条件不足未消费→稍后递减释放的连续证据，而不是只看两条相邻伤害。下列场景是后续运行验证建议，**本轮未执行**：无增益单持风筝、已触发痛击后超距、定时直施痛击追击、仅乱舞加速、仅双持、招架加速、队列目标死亡/换目标以及近战禁用/恢复。

#### 处置与验证边界

本次为**源码审计＋本地数据库只读查询＋DBC对照＋历史日志抽查**；没有修改伤害/攻击计时代码或数据库，没有新一轮游戏实测、编译或云端操作。现有证据不足以统一削为一次攻击，也不足以判定所有双刀正常。若继续定位未定因个案，应记录同一次冲锋的施法/技能命中/样条完成毫秒、来源与目标GUID、两次事件的 `SWING/SPELL` 与法术ID、主副手、`extra` 标记、剩余攻击计时、距离及 `PROPELLED` 状态。

完整过程、原始数据与筛选输出保留在[本次核查报告](../../_agent_tmp/charge_audit_20261114/REPORT.md)、[不同时刻同目标窗口](../../_agent_tmp/charge_audit_20261114/separated_attack_windows.json)、[额外攻击核查](../../_agent_tmp/charge_audit_20261114/extra_attack_audit.md)及[独立时序复核](../../_agent_tmp/charge_audit_20261114/timing_independent.md)；本节为该主题正文，后续结论在此更新，不另立重复章节。

---
