# [机制] GameObject 重生/NODESPAWN 与陷阱总账 — 2026-09-22 ~ 2026-10-24（本章合并自 7 章：[机制] GameObject「重生时间」被误设成 NODESPAWN：门/按钮/goober 不按 DB 时间重生（上游 e0999474b）—— 2026-09-22（源码改动，本地编译通过）、dev/113：GO 刷新组回调到 50%（向上取整）—— **⚠️ 站长 2026-09-24 改口：先不改，文件保留作备份**、[机制] `GO_FLAG_NODESPAWN` 从未被核心兑现：门/按钮自动关闭后被移出世界（破碎大厅门 184912 消失 181 秒）—— 2026-10-07（源码改动，本地编译通过，**未上云**）、[机制] 纳杉地面火没有伤害 ＝ 陷阱 GO 的触发直径是 0（`dev/170`，已上云）—— 2026-10-09、[机制] 蒸汽地窟主厅大门不开 ＝ 我们那条 `GO_FLAG_NODESPAWN` 修复的连带回归（已修，本地+云端已部署）—— 2026-10-10、[机制] 蒸汽地窟：门的两个现象定案 —— 一个是时序（非 bug）、一个是脚本切换早退（已修）—— 2026-10-10、[机制] 常驻自动门关闭后消失：卡拉赞门房之门 183450「只能点开一次」—— 2026-10-24（源码改动，本地编译通过，**待部署**；`dev/217` 清残留））

> **合章说明（2026-10-16）**：本章由 6 个旧章合并（2026-10-24 又并入 1 节：常驻自动门关闭后消失）；旧结论一律保留，被后续推翻/取代的已就地标注。

### ⚠️ 已被取代的旧结论（先看这里）
- `8997`（蒸汽地窟主厅大门 183049 不开 = 我们那条 `GO_FLAG_NODESPAWN` 修复的连带回归；根因多出 `GO_FLAG_IN_USE`；修复 `GO_JUST_DEACTIVATED` 的 `neverDespawns` 分支补回 flags 复位 + `UseDoorOrButton()` 开门后就地清 `GO_FLAG_IN_USE`；提交 `d135353b6`、云端已部署 md5 `91a277c48e81a694f6fb90c4cd3f1e3f`）⇒ **修复结论已被 `9031` 部分推翻**：`9031` 定案「主厅之门看着没开 = **时序，不是 bug**」——本会话为它加的两版补丁（清 `GO_FLAG_IN_USE`、强制值更新）**云端实测均无效 ✗ 已全部删除 ✓**，结论是"**原行为正确，不许再加补丁**"。
- `8775` 的 `neverDespawns` 分支范围（DOOR/BUTTON + `0x20` 一并豁免）⇒ **已被 `9031` 收窄为"仅 entry 184912（破碎大厅门）"**；其它门/按钮/面板全为原始行为，且代码注释写明"不要再次放宽"。
- `4203`（DB 的重生时间被误设成 NODESPAWN，上游 `e0999474b`）与 `8775`（`GO_FLAG_NODESPAWN` 从未被核心兑现）是**同一个 flag 的两面**（数据侧 vs 核心侧），须按 `4203 → 8775 → 8997/9031` 顺序读成一条链；`4203` 本身**未被推翻**（它只是把被丢弃的 DB 重生时间还回来）。
- `4825`（`dev/113`，GO 刷新组回调到 50%）是**搁置项**：站长 2026-09-24 改口「先不改，文件保留作备份」——`dev/113` 与回滚件已加 `.hold` 后缀移入 `dev/hold/`，`apply_dev_sql.sh` 永不扫描；本地库已用回滚件恢复成全刷，云端从未执行过 113（marker 停在 112）。
- `8974`（纳杉地面火 = 陷阱 GO 触发直径 0，`dev/170`）标 **"已上云"**；`8775` 标 **"未上云"**；`4825` 是"不改/备份" —— **三者状态不能混**。
- `9031` 的第二个现象（督军卡利瑟里斯 17798「进战斗不关门、脱战反而关门」= 脚本里的"切换"被静默早退，提交 `6c3762f12`，**已修**）是本条链里**唯一被 `9031` 确认有效**的修复，独立条目不能丢。
- `9031` §3「`neverDespawns` 仅 entry 184912、**禁止通改**」⇒ **2026-10-24 被站长新口径取代**：改为按类型判定
  （常驻刷出的自动门 = DOOR + `autoCloseTime>0` + `spawnedByDefault` 不再消失；BUTTON 仍不覆盖；负刷点门仍不覆盖）。
  起因是卡拉赞门房之门 183450「只能点开一次」——它连 `GO_FLAG_NODESPAWN` 都没有，老修法罩不住。详见本章末节。

---

### [机制] GameObject「重生时间」被误设成 NODESPAWN：门/按钮/goober 不按 DB 时间重生（上游 e0999474b）—— 2026-09-22（源码改动，本地编译通过）

> ⚠️ 2026-10-16 合章标注：本章是 `GO_FLAG_NODESPAWN` 这条链的**第一环**（数据侧：DB 的重生时间被误设成 NODESPAWN）——与本章后面的 `[机制] GO_FLAG_NODESPAWN 从未被核心兑现…` 是同一个 flag 的两面，须按 `4203 → 8775 → 8997/9031` 顺序读。`4203` 本身未被推翻。


#### 现象
- 部分 GameObject（门/按钮/goober）**不按 DB 里的重生时间走**：被脚本移除/实例重置/用掉后，要么当拍就回来，要么再也不回来。典型受害者是任务/节日物件（战槌监狱门、Fel Cannonball Stack、虚空龙蛋、仲夏彩带柱…）。

#### 定位/根因（`GameObject.cpp` → `GameObject::Update()` / `GO_JUST_DEACTIVATED` 分支（原 :947，行号可能已漂移） 修复前的写法）
```cpp
if (!GetGOInfo()->GetDespawnPossibility() && !GetGOInfo()->IsDespawnAtAction() && data->spawntimesecsmin >= 0)
{
    SetFlag(GAMEOBJECT_FLAGS, GO_FLAG_NODESPAWN);
    m_spawnedByDefault = true;
    m_respawnDelay = 0;          // ← DB 的 spawntimesecs 被整条丢弃
    m_respawnTime  = 0;
}
```
- `GetDespawnPossibility()`（`GameObject.h` → `GameObjectInfo::GetDespawnPossibility()`（原 :444，行号可能已漂移））只有 **DOOR / BUTTON / GOOBER / FLAGSTAND / FLAGDROP** 会按 `noDamageImmune` 返回 false，其余类型恒 true；再叠加 `IsDespawnAtAction()`（CHEST/GOOBER 看 `consumable`）⇒ 命中面就是「`noDamageImmune = 0` 的门/按钮，以及 `consumable = 0` 的 goober」。
- `m_respawnDelay = 0` 还连带把 `IsSpawned()`（`GameObject.h` → `GameObject::IsSpawned()`（原 :796，行号可能已漂移））**恒定为 true**：
  `return m_respawnDelay == 0 || (m_respawnTime > 0 && !m_spawnedByDefault) || (m_respawnTime == 0 && m_spawnedByDefault);`
  ⇒ 这些 GO 永远"处于已刷出状态"，同时 `GO_FLAG_NODESPAWN` 也发给客户端；而 `GO_JUST_DEACTIVATED` 分支里 `if (!m_respawnDelay) return;`（`GameObject.cpp` → `GameObject::Update()` 的 `GO_JUST_DEACTIVATED` 分支（原 :688，行号可能已漂移））**根本不排重生**。

#### 全库受影响面（本地 `tbcmangos` 实测）
| 类型 | 命中模板 | 命中刷点 | 其中重生时间非 0 |
|---|---|---|---|
| 0 DOOR | 547 | 556 | 548 |
| 1 BUTTON | 214 | 187 | 171 |
| 10 GOOBER | 616 | 1,253 | 1,247 |

合计 **1,972 个刷点**此前被硬当成"永不 despawn"。典型条目：`182484~182503 Warmaul Prison`（纳格兰战槌监狱门，181 秒）、`185861 Fel Cannonball Stack`（正是上游同一处 TODO 注释点名的对象）、`184867 Nether Drake Egg`（181 秒）、`181605 Ribbon Pole`、`180763/180764 Firecrackers`、`182106 Tower Banner`（900 秒）、`181148 Mummified Troll Remains`（60~120 秒）、`186287 Blackhoof Cage`（900 秒）。

#### 修复
- 采用上游提交 **e0999474b**（`src/game/Entities/GameObject.cpp`，+12/−22）：删掉该分支，**所有 `spawntimesecsmin >= 0` 的 GO 一律走 DB 的 `spawntimesecsmin/max`**；只有 `spawntimesecsmin < 0`（DB 约定 = 反重生时间）才走 `m_spawnedByDefault = false` 分支。
- 本地对 `e0999474b` 全 3 个 hunk clean apply（GameObject.cpp 命中在 944 行，offset −11）。

#### 验证
- 本地 Release 编译通过（新 `x64_Debug\mangosd.exe` md5 `BDFC221C12A182D1A76A5A74A3BF2E8D`），本地测试服已换新二进制，启动 11 秒无新增报错。
- **站长游戏内验收用例（最干净的一条）**：纳格兰 **战槌监狱门 182484~182503**（type 0 DOOR，`data3 = 0`，`spawntimesecs = 181`）——
  它的 go-use 脚本是 `dbscripts_on_go_template_use 182484`：`command 8`（kill credit）→ 3 秒后 `command 18 SCRIPT_COMMAND_DESPAWN_SELF`。
  修复前：`m_respawnDelay = 0` ⇒ despawn 之后不会排重生；修复后：门消失后应在 **181 秒**回来。

#### 残留风险
- 门/按钮的**自动关闭**走 `autoCloseTime`（`UseDoorOrButton` → `GameObject.cpp` → `GameObject::UseDoorOrButton()`（原 :1391，行号可能已漂移），`Update` GO_ACTIVATED 分支 `:529`），与本改动无关，不受影响。
- 我们 fork 在 `Use()` 里保留了「非消耗型箱子/goober 用掉后不 despawn」的早退（`GameObject.cpp` → `GameObject::Use()`（原 :653/685，行号可能已漂移），上游同款语义）⇒ **"用掉后留在原地可再点"的那类 goober 行为不变**；本次变的是"需要消失、并按 DB 时间重生"的那部分。
- 受影响的门/按钮共 743 个刷点（2026-10-16 更正：原写「受影响的门/按钮共 743 个刷点」与本页上文「全库受影响面」表格（审计行号 4232–4236）自相矛盾，需区分两个口径 —— **719 = 按"重生时间非 0"计**（DOOR 548 + BUTTON 171，即行为真正被本改动改变的刷点）；**743 = 按总命中计**（DOOR 556 + BUTTON 187）；**本句当前采用 719 这一口径**，743 仅作总命中量参考。证据：本文「全库受影响面」表格（审计行号 4232–4236）），量不小；若站长实测发现某扇门/按钮"该一直开着却关了"或反之，请回报具体 entry + 坐标，可单独把这一个 entry 的 `spawntimesecs` 调整或回滚本提交。

---

### dev/113：GO 刷新组回调到 50%（向上取整）—— **⚠️ 站长 2026-09-24 改口：先不改，文件保留作备份**

- 最终处置：**不启用**。`dev/113_GO刷新组回调50%.sql` 与 `dev/rollback/113_回滚_GO组恢复全刷.sql` **作为备份保留**在
  `dev/hold/`，文件名加 `.hold` 后缀（`113_GO刷新组回调50%.sql.hold`、`113_回滚_GO组恢复全刷.sql.hold`）——
  `apply_dev_sql.sh` 只扫 `dev/[0-9][0-9][0-9]_*.sql`（非递归），所以**永远不会被执行**。
- 本地库已用回滚件**恢复成全刷**（`Type1 sumMax=22,913`、`MaxCount=1 的组=28`，与云端一致）；云端**从未执行过** 113（marker 停在 112，`spawn_group` 一直是 22,913）⇒ 两边现状一致、都没变。
- 若以后要启用：把两个 `.hold` 文件改回 `dev/` 根目录与 `dev/rollback/`（去掉 `.hold`）即可随夜间流程生效。
- 下面是当时（启用口径下）生成的完整数据，留档备查：
站长定案：*"之前把 go 的刷新组调太高了，回调到 50%，向上取整，也就是只有一个点的依然刷新。"*

- `dev/113_GO刷新组回调50%.sql`：`spawn_group.MaxCount = ceil(成员数/2)`，**只动 `Type=1`（GO 组）**：
  - Type=1 共 **1,536 组**：空组 22（保持原值）、已符合 21、**需改 1,493 组**；
  - `MaxCount` 总和 **22,913 → 11,779（51.4%）**；
  - 目标值分布：`1 → 11 组`（单点组 ceil(1/2)=1，**依然刷新** ✓）、`2 → 378`、`3 → 430`、`4 → 143`、`5 → 93` … 最大 124（成员 247 的大组）。
- 全静态（67 条 `UPDATE … IN (…) AND MaxCount <> 目标值`，无 JOIN/子查询）、幂等（重跑 0 行）；
- 回滚件 `dev/rollback/113_回滚_GO组恢复全刷.sql`（113 条 UPDATE，恢复成 dev/101 的全刷值 = 成员数），已修好（第一版生成时把"成员数=当前值"的行全跳过了，等于空文件）。
- **本地已应用并验证**：`Type1 groups=1536 sumMax=11779`、`MaxCount=1 的组=39`、重跑 0 行；重启后 `Loading Spawn Groups` 正常。
- 生效：`spawn_group` 启动载入 ⇒ 需重启。

---

### [机制] `GO_FLAG_NODESPAWN` 从未被核心兑现：门/按钮自动关闭后被移出世界（破碎大厅门 184912 消失 181 秒）—— 2026-10-07（源码改动，本地编译通过，**未上云**）

> ⚠️ 2026-10-16 合章标注：本章的 `neverDespawns` 分支范围（DOOR/BUTTON + `0x20`）**已被 `[机制] 蒸汽地窟：门的两个现象定案 —— 一个是时序（非 bug）、一个是脚本切换早退（已修）—— 2026-10-10` 收窄为"仅 entry 184912（破碎大厅门）"**；本章修复本身**仍有效**（只是范围收窄），本章状态仍是"**未上云**"。


#### 现象（站长云端实测）
站长报：「我点开破碎大厅门之后，门关上之后就消失了」。云端 `Server.log` 里 10-06 布的 `[GO-NODESPAWN]` 定向诊断**两次**完整抓到（10:39:49 / 10:45:25）：

```
10:39:49 use        guid=25826 entry=184912 restore=5s state=1->0 loot=1->2   ← 点开（门开）
10:39:55 auto-close guid=25826 state=1 loot=3                                 ← 5 秒自动关闭
10:39:55 deactivated guid=25826 type=0 staticDbSpawn=1 newSpawningSystem=0 respawnDelay=181
                    goFlags=0x22 goState=1 animProgress=100                  ← 被移出世界（181 秒后才回）
10:48:32 respawn timer expired guid=25826 state=1 spawnedByDefault=1
10:48:32 re-added to map guid=25826                                           ← 确实回来了，但要等 181 秒
```

#### 根因（代码级，逐条可查）
那道门 = GO `184912`（模板 `type=0 DOOR`、`flags=34=0x22`、`data1=1687` 钥匙锁、`data2>>16=5` 秒自动关闭）。`flags` 里的 **`GO_FLAG_NODESPAWN (0x20)`** 在 `Globals/SharedDefines.h` → `GO_FLAG_NODESPAWN` 定义（原 :606，行号可能已漂移） 的定义就是"**never despawn, typically for doors, they just change state**"，但**核心运行期从来没读过这个旗标**（全工程扫描：只有上游一处被注释掉的 `GameObject.cpp` → 一处被注释掉的相关代码（原 :346，行号可能已漂移） + 本次已删的临时诊断）。

于是关门走 `GameObject::Update` 的 `case GO_JUST_DEACTIVATED`（`GameObject.cpp` → `GameObject::Update()` 的 `case GO_JUST_DEACTIVATED`（原 :584，行号可能已漂移） 起）后：
1. `:682`（改前）`GetGOInfo()->IsDespawnAtAction() || GetGoAnimProgress() > 0` —— 日志里 `animProgress=100` ⇒ 成立 ⇒ **还给客户端发了一次消失动画**（`SendObjectDeSpawnAnim`）；
2. `:705`（改前）"永不移除"的豁免名单只有 `CHEST` / `GOOBER`，**DOOR 不在其中**；
3. `:709/:732/:736`（改前）`m_respawnDelay = 181`（DB `gameobject.spawntimesecs`）⇒ 排重生时间 ⇒ 门从世界消失 181 秒 ✗。

#### 影响面（本地库普查，模板 `flags & 0x20` 的刷点）
| 类型 | 刷点数 | 其中"有自动关闭时间"（= 命中本 bug） |
|---|---|---|
| `type=0` DOOR | 517 | **142** |
| `type=1` BUTTON | 42 | **24** |
| 5 generic / 6 trap / 29 / 11 transport / 10 goober / 2 / 3 chest | 591 / 135 / 51 / 48 / 35 / 8 / 2 | 0（无自动关闭 ⇒ 不受影响） |

⇒ 除破碎大厅这道门外，**另有 165 个同类刷点**（门/按钮）在犯同一个错。

#### 修法（`src/game/Entities/GameObject.cpp`，最小定向，无额外兜底）
1. 在 `GO_JUST_DEACTIVATED` 的 `preventDespawn` 之后新增判据（`:652-660`）：
   `neverDespawns = (flags & GO_FLAG_NODESPAWN) && !m_forcedDespawn && (type == DOOR || type == BUTTON)`；
2. 消失动画那条加 `!neverDespawns`（`:678`）⇒ 门不再给客户端播消失动画；
3. 清完 loot、`SetLootState(GO_READY)` 之后 `if (neverDespawns) break;`（`:697-700`）⇒ **保留在世界里只切状态**（不再排重生时间、不再移出世界）；
4. 删掉 10-06 布的 4 处 `[GO-NODESPAWN]` ERROR 级临时诊断（根因已定，避免刷日志）。
   - 范围只取 DOOR/BUTTON：其余带 `0x20` 的类型（含 consumable chest/goober）行为一字不改，避免引入新问题；
   - `m_forcedDespawn`（强制移除）仍走原路径。

#### 验证
- 本地 Release 构建 0 error：`build1\bin\x64_Release\mangosd.exe`（2026-10-07 10:52:13，md5 `53e40b7b849f017a588fd96ad1911452`），已复制到本地运行目录 `x64_Debug`（md5 一致 ✓，**本地服当时是停止状态，未启动**）；
- 游戏内验收口径：点开破碎大厅门 → 5 秒自动关闭 → **门仍在原位**（保持关闭 + 保持 LOCKED，需再用钥匙）；`.gobject target` 应显示门存在；
- 云端**未同步**（等站长指令）；本改动是源码，生效要重新编译 ⇒ 随夜间构建。

#### 残留 / 注意
- `characters.gameobject_respawn`（`MapPersistentStateMgr.cpp` → `characters.gameobject_respawn` 写入处（原 :111，行号可能已漂移） 写入）里会留下本 bug 产生的"未来重生时间"行（门被加载时会把门按旧计时藏起来）。**已清理**：`dev/165_清理_门与按钮的残留重生计时.sql`（静态/幂等，只删"仍是未来时间"且属于 `GO_FLAG_NODESPAWN` 门/按钮刷点的行，`tbccharacters.` 前缀限定；回滚件说明见 `dev/rollback/165_回滚_清理残留重生计时.sql`）。
  - 本地：执行成功，核对 0 行（原那行已自然到期）。
  - 云端 2026-10-07 11:2x：删掉 **1 行**（`guid=25826 entry=184912 map=530`，原定 10:59:01 到期）⇒ 门**立即**恢复；同表另一行 `guid=154239` 不属于门/按钮，按范围未动。mangosd **未重启**（PID 2050，起于当天 04:07:10 的夜间窗口）。
- 通配分支（`!HasStaticDBSpawnData()` 的野生召唤门，`:669`）未改：那类对象要么没有静态刷点、要么 `m_forcedDespawn`，本次先不动。

#### 破碎大厅入口拉杆（183517 / guid 24397）—— 2026-11-07：开门正常，但用完消失 181 秒
- 站长报「点拉杆没反应」，随后补充「点完拉杆消失了」。云端实测：点一次拉杆，`Server.log` 抓到 `CMSG_GAMEOBJ_USE guid: Gameobject (Entry: 183517 Counter: 24397)`，门（184912 / guid 25826）**随即打开** ⇒ 开门链路正常；**拉杆自身用完被移出世界** ⇒ 按 `gameobject.spawntimesecsmin=181` 消失 3 分钟才回来。
- 开门链路：`GameObject::Use()` 的 BUTTON 分支 → `Map::ScriptsStart(SCRIPT_TYPE_GAMEOBJECT, GetDbGuid())` → `dbscripts_on_go_use` id=24397：`command 11`（`SCRIPT_COMMAND_OPEN_DOOR`）、`datalong=25826`、`datalong2=10` ⇒ `ScriptMgr::ExecuteDbscriptCommand()` 对门 25826 调 `GameObject::UseOpenableObject(true, 15)`。模板与脚本三库一致（`tbcmangos` / `tbcmangos_orig` / `tbcdb_ref`），启动与点击时 `DBErrors.log` 无该脚本报错。
- 消失链路（同一类和 184912 老 bug 同源）：拉杆是 `GAMEOBJECT_TYPE_BUTTON`，`data2=196608` ⇒ `GetAutoCloseTime()` 3 秒；3 秒后 `GameObject::Update` 的 GO_ACTIVATED 调 `GameObject::ResetDoorOrButton()` ⇒ `SetLootState(GO_JUST_DEACTIVATED)`。该分支的 `neverDespawns`（`GameObject.cpp` → GO_JUST_DEACTIVATED 里的 `autoCloseStaticDoor`）只覆盖 **DOOR**（+ 点名 184912），**BUTTON 被有意排除** ⇒ 走 `GetGoAnimProgress()>0` 的消失动画 + 按 181 s 排重生。
- 影响：拉杆脚本只给门 15 秒（`datalong2=10` 被 `min 15` 抬到 15），门随后自动关闭；此后约 166 秒拉杆不在场、门又需要 `lock 1687`（钥匙 28395）⇒ **没钥匙的玩家这 3 分钟进不去**。
- 同族：`dbscripts_on_go_use` 里 183518（guid 24398）、185123（guid 25980）也是"拉杆开门"；185123 模板是 DOOR 且 `flags=0x20` ⇒ 已被 `autoCloseStaticDoor` 覆盖，只有 183517/183518（BUTTON、flags=0）吃这个亏。
- 修法（2026-11-07 选定，本地已改、**待部署**）：给 `GameObject` 加运行时标记 `m_hasGoUseScript` —— `GameObject::Use()` 的 BUTTON 分支若真的跑起了 `dbscripts_on_go_use` 脚本（`Map::ScriptsStart(SCRIPT_TYPE_GAMEOBJECT, GetDbGuid())` 返回 true）就打上；`GameObject::Update` 的 GO_JUST_DEACTIVATED 里新增 `autoCloseScriptedLever = BUTTON && m_hasGoUseScript && autoClose>0 && m_spawnedByDefault && HasStaticDBSpawnData()`，并把它并入 `neverDespawns` ⇒ 机关拉杆复位后留在世界，只清 `GO_FLAG_IN_USE` + 回到 `GO_STATE_READY`。
  - 范围由**数据表**界定（`dbscripts_on_go_use` 里 `type=1` 且 `autoClose>0` 的刷点共 16 个：183517/183518、Deadmines 的 101831-101834、Blackrock 的 101852/101853/90567、189 的 101855/104589、179507/179508/179510/179513 火把等），不是按 GO 类型一刀切。
  - 不选的做法：① 只点名 entry（治不了同一族的 14 个刷点）；② 数据补 `flags |= 0x20` + BUTTON 认旗标（会连带放开 24 个带 0x20 的 BUTTON 刷点，2026-10-10 在这里翻过车）；③ 改 type 1→0（偏离参考库数据）。
  - **历史对照（2026-11-07 复查 `git log`，确认没踩旧坑）**：
    - `d7b3ac8a8`（2026-09-22，上游 e0999474b）删掉「非消耗型门/按钮/goober 一律 `GO_FLAG_NODESPAWN` + `respawnDelay=0`」分支，1,972 个刷点恢复按 DB `spawntimesecs` 重生 —— **拉杆会消失的源头就是这次**，不是后面哪次改坏；
    - `f5ca11d17`（2026-10-07）先按「DOOR/BUTTON + `0x20`」兑现 NODESPAWN → `d135353b6`（2026-10-10）补回失效分支的 flags 复位 → 蒸汽地窟主厅大门那次回归定案后收窄到「仅 entry 184912」，并写下**"只影响目标对象、禁止通改"**；
    - `d97bbe8b7`（2026-10-24）按「DOOR + `autoCloseTime>0` + `spawnedByDefault`」放宽，**明确不覆盖 BUTTON**（"蒸汽地窟面板连锁教训"）。
    - 本修**不重演那次连锁**：蒸汽地窟面板 184125/184126 是 `type=0 DOOR` + SD2 `go_main_chambers_access_panel` + `data2=0`（**永不自动关**）；本判据要求 `BUTTON` + 真跑过 `dbscripts_on_go_use` + `autoCloseTime>0`，三条都不满足。而且 `autoClose>0` 保证每次都会走到 `GO_JUST_DEACTIVATED` 的 flags 复位 —— 2026-10-10 的事故恰恰是「永不自动关的门」**走不到**复位那段。
  - 验收口径：点拉杆 → 门开（15 s 窗口）→ 3 秒后**拉杆仍在原位、可再点**；`.gobject target` 能选中；`Server.log` 不再出现该 GO 的重生计时。
  - 验证（2026-11-07）：WSL `Ubuntu-20.04` 的 `/root/nb-build` 编译 **0 error**，`FULL_MD5=260335264f40372dad5758e8cefab0ff`（strip 后 `/root/mangosd_pb8_all` md5 `f1d8a7074c52d0482378b519108bbede`）；本机 Linux 剖析台启动冒烟 `World initialized` ✓、`ERROR` 0 ✓、`dbscripts_on_go_use` 40 条加载 ✓。**未部署**（等站长指令），游戏内验收未做。
- ⚠️ 另记：开门脚本**不看门上的锁** —— `UseOpenableObject()` 只切状态、不校验 `lock 1687`，没钥匙也能靠拉杆开门（本次未做无钥匙对照测试）。

#### 2026-11-10 全面放宽：静态门 + 脚本机关按钮「关闭只复位、不再移出世界」（玛瑟里顿巢穴门 183847 关门＝消失）
> **2026-11-11 全面复审更正：下列是上一轮广义候选补丁及历史推断，不是全副本功能验收结论，不得凭启动成功发布。** `neverDespawns` 只影响去激活后的生命周期，不能修复错误 `GO_STATE`、跨事件初始化和残留 `IN_USE`。静态门583/159/424和副本按钮110的数量已复核；“世界图29”“世界图无脚本165”和“187/187都是已确认故障”的口径未复现，不能沿用为实测。静态门规则也包括世界图/BG门，并非只动副本；模板级dbscript且无autoClose的世界图按钮177673、177404仍有覆盖缺口。原“面板教训所以排除BUTTON”论据错位：184125/184126本身是DOOR。详见同章11-11专项复审；广义补丁仍独立待验证，本轮卡拉赞定点修复不依赖它。
- 现象（站长）：玛瑟里顿的巢穴开 boss 后房间应该关门，实际没关；并指出"许多 GO 都有问题"，要求全面检查。
- 一手证据：云端只读从库 `tbccharacters.gameobject_respawn` 有 `guid=5440006 / instance=3 / respawntime=2026-11-10 17:12:46`（= 16:57:46 关门时刻 + 900 s）⇒ **门其实被关过**，但随即被核心移出世界 900 秒，玩家看到的是"门没了 / 没关"。
- 机制：门 183847（map 544、`type=0 DOOR`、`flags=0x20`、`data0=1` 出生即开、`data2=0` 无自动关闭）由 `instance_magtheridons_lair::SetData()` → `ScriptedInstance::DoUseOpenableObject(GO_DOODAD_HF_MAG_DOOR01, false)` 关闭 ⇒ `GameObject::UseOpenableObject()` → `GameObject::ResetDoorOrButton()` → `SetLootState(GO_JUST_DEACTIVATED)`；旧 `neverDespawns` 只认 `autoCloseTime>0` 的门，这扇门 `data2=0` ⇒ 落进"移出世界 + 按 900 s 排重生"。
- 修法（`GameObject.cpp` → GO_JUST_DEACTIVATED 分支，三个判据并入 `neverDespawns`）：
  - `staticDoor = type==DOOR && m_spawnedByDefault && HasStaticDBSpawnData()`（**不再要求 autoClose>0**）⇒ 静态门关闭只复位到关闭态；
  - `autoCloseScriptedLever = type==BUTTON && (m_hasGoUseScript || GetScriptId()) && autoClose>0 && m_spawnedByDefault && HasStaticDBSpawnData()`（按钮侧从「只认 `dbscripts_on_go_use`」扩到「或带 `ScriptName`」）；
  - `staticInstanceButton = type==BUTTON && GetMap()->IsDungeon() && m_spawnedByDefault && HasStaticDBSpawnData()`（**实例内**的静态按钮一律按"机关道具"处理——黑石塔火盆 175528-175533、黑铁符文 170578-170584、厄运水晶藤 179502 这类由实例脚本 `DoUseDoorOrButton(guid)` 开关、自身没有脚本的按钮靠这条兜住）；
  - 脚本/法术当场召唤的门、负刷点门、**世界图/战场**的无脚本按钮（烟花/火把/旗帜/邮箱）行为一律不变；`m_forcedDespawn`（如 Naxx 克总触发器 181444 自己 `SetForcedDespawn`）仍走原路径。
- 影响面（云端只读从库普查 + 只读脚本审计）：
  - 静态门 **583 个刷点**（`autoClose>0` 159 + **`autoClose=0` 424（406 entry，本次新覆盖）**）；
  - 脚本/实例机关按钮：世界图 29 个（16 dbscript 拉杆 + 13 SD2 按钮：Gnomeregan `go_gnomeface_button` 142214-142219、Fire of Elune 177417、Naga Brazier 178247、Unadorned Stake 175787）+ 实例内静态按钮 **约 110 个刷点**（黑石塔/黑石深渊火盆与符文、厄运水晶、通灵/斯坦索姆/诺莫瑞根/血色等）；
  - 不动的：世界图无脚本按钮 165 个刷点（烟花/火把/旗帜）、战场旗帜（`IsDungeon()` 为假）、负刷点门。
  - 审计口径：ScriptDevAI 门/按钮调用点 291 处 → 解析到 184 个 entry / 190 个静态刷点，其中 **187 个刷点**在旧逻辑下"关一次就消失"（**187/187 的 autoClose 都是 0**，即 2026-10-24 的 autoClose 判据一个都罩不到），分布在 **31 个副本场景**（列表见审计：影牙/死亡矿井/剃刀沼泽/黑暗深渊/奥达曼/诺莫瑞根/沉没神庙/血色/黑石塔/黑石深渊/通灵/祖格/斯坦索姆/厄运/黑翼/安其拉神殿/卡拉赞/纳克萨玛斯/破碎大厅/鲜血熔炉/玛瑟里顿/蒸汽地窟/风暴要塞/禁魔监狱/能源舰/暗影迷宫/塞泰克/旧希尔斯布莱德/黑暗神殿/格鲁尔/祖阿曼/太阳井/魔导师平台等）。
- 回归复核：184912（破碎大厅门）、183450（卡拉赞门房之门）、183049（蒸汽地窟主厅门）都是静态 DOOR ⇒ 仍"关闭后留在世界"，不推翻 2026-10-10 / 10-24 的结论。
- 验证：WSL 编译 **0 error**，`FULL_MD5=5e80329eed3e842b26f54413ed921f88`（strip 后 `/root/mangosd_pb8_all` md5 `a53b11b89638f96eb58537b3a7ff8db8`）；启动冒烟 `World initialized` ✓、`SERVER STARTUP TIME 0 minutes 49 seconds`、`ERROR` 0 ✓（本机 8086 被另一会话的测试服占用，冒烟在 bind 阶段 abort，与本次改动无关）。**未部署**（站长 2026-11-10 指示"先不动云端"），游戏内验收未做。
- 部署注意：`characters.gameobject_respawn` 里遗留的"门重生行"仍会把门藏到到期（当前云端该表 0 条未来行，无需清理）；以后若再出现，按 dev/165 / dev/217 的静态清理思路处理。
- 验收口径：玛瑟里顿开 boss → 门口大门**关上并留在原位**（不再消失）；团灭/击杀按脚本重新打开；`.gobject target` 能选中门。

#### [数据] 黑暗之门旁那两个传送门："门在那儿、点不动"就是 TBC 原样（2026-11-10 定案，**不改**）
- 起点（站长）：黑暗之门旁边两个传送门点不动，怀疑"官服是可交互的传送门 GO"。
- 数据面（可查的部分）：
  - 那个位置只有两条 creature：`18967`（Alliance Portal，guid 68119）/ `18968`（Horde Portal，guid 68120），`Scale=1`；displayId 5561/1070 在**客户端 DBC**（`CreatureDisplayInfo`→`CreatureModelData`）里是 `Creature\WATERELEMENTAL\WaterElemental.mdx` / `Creature\FireElemental\FireElemental.mdx` —— 这是"库里的 NPC 用什么模型"，**不等于**玩家看到的那两个门就是它们（站长确认现场看到的是传送门造型）；
  - 三个 TBC 库（`tbcmangos` / `tbcmangos_orig` / `tbcdb_ref`）和 `wotlkmangos` 一致：这两个位置**没有任何门 GO 刷点**；只有 `acore_world`（AzerothCore WotLK 库）在同坐标多出 `195139`/`195140` 两个可点击门 GO（type 22、displayId 4396/4395 → `MagePortal_Stormwind.mdx` / `MagePortal_Ogrimmar.mdx`、spell 17334/17609、`partyOnly=0`）。
- 客户端能不能判定"该是哪一种"：**不能**。客户端只有模型库 + 地图几何（能回答"这里能用什么模型/地图里有没有烤这个模型"），而**GO 刷点与可点击性完全在服务端**（`gameobject` 表 + spell）。所以"原版该不该刷门 GO"只能靠外部实测证据。
- 外部实测（定案依据）：TBC Classic 2021-06 的官方论坛帖 [PSA - Hellfire Portal to Stormwind](https://us.forums.blizzard.com/en/wow/t/psa-hellfire-portal-to-stormwind/990170) —— 楼主贴出"黑暗之门旁、联盟飞行管理员位置的暴风城传送门"，多人回帖 **“It doesn't work” / “That portal doesnt work” / “Is that portal broken on purpose or a bug? Because you can't use it”** ⇒ **TBC（2.5.x）原版就是"门看得见、点不动"**；能用的版本是 WotLK 及以后（现代正式服当然能用）。
- 处理（站长 2026-11-10 拍板"那就不改了"）：**不改数据、不补 GO**。曾写的 `dev/240`（新增 `195139`/`195140` 模板 + guid 5850044/5850045 刷点 + 中文名）已撤回：文件在 `_agent_tmp/240_withdrawn_黑暗之门传送门.sql`（不在 `dev/` 下，不会被 apply 脚本扫到），本地库已删回，SQL 索引也已还原。以后要做"便利传送门"再拿回来（需重启生效）。
- 方法论提醒：本库**不是原版权威**，只能当强证据之一；"官服该有什么"要多库交叉 + 客户端数据 + 外部实测三条腿（今天已连续踩到门/机关消失、陷阱直径、这处传送门三处）。

#### 卡拉赞「埃兰之影」门控——2026-11-11 复审：撤回 UseOpenableObject 错补丁，改副本显式状态
- 站长报“埃兰战斗也没有关门”。模板184517的自动关闭时间为327680（5秒），本地、参考库、云端均相同；先前误读表格生成的SQL246所称“云端data2=0”已被实查推翻，文件已移出dev自动应用目录，没有应用它。
- `01d118d5f` 为修露台门，把 `OnObjectCreate()` 原本只登记的一整组GO都加入“OPERA DONE→ACTIVE”。其中图书馆门变成 `state=ACTIVE、loot=READY` 的混合态，不能再把“只加锁没有关闭”孤立视作唯一根因。
- **前一轮 `UseOpenableObject(false/true)` 补丁撤回**：该API内部调用toggle并置ACTIVATED；真实函数回归证明184517在混合态下先关门，5秒后Reset又反向开门。编译/启动不曾验证这个行为，旧构建不能作功能修复证据。
- 当前修正：`OnObjectCreate()` 不再因OPERA打开图书馆门；若ARAN正在进行则明确设READY+loot READY+清IN_USE+LOCKED。`SetData(TYPE_ARAN)` 进战斗显式设同样关闭状态，FAIL/DONE设ACTIVE+loot READY+清IN_USE+解除LOCKED。不调用toggle，不更改全局Door/Button API，不依赖广义neverDespawns候选。
- 同时恢复此前误回退丢失的歌剧幕布修正：创建和事件变化都按OPERA IN_PROGRESS/DONE→ACTIVE、FAIL/NOT_STARTED→READY；保留碰撞诊断，不宣称它已证明大灰狼闪避因果。
- 验证和限制见下一节：离线生产函数套件通过定点用例，未客户端/副本实测、未部署。该文件含非UTF8字节，本轮保持GBK/CRLF并原子按字节替换，未重编码全文。

#### 卡拉赞象棋「灰尘覆盖的箱子」初始“使用中”——2026-11-11 自研回归复审（本地定点修正，未部署）
- 报障对象：Dust Covered Chest，GO entry185119、guid5320287。初始模板为CHEST、flags16=NO_INTERACT，**不是IN_USE或LOCKED**。负刷点-86400由象棋奖励脚本控制，addon无state覆盖，掉落20712与参考库一致。本轮没有更改数据库。
- **提交归因已查实：`01d118d5f`（2026-08-05，“修复主人的露台门”）**。该提交给包含幕布、图书馆门、巨门、棋手大厅门、虚空门、象棋箱子和两扇露台门的整组case加了“OPERA DONE→SetGoState(ACTIVE)”；提交前整组仅登记。箱子因此可能在创建/网格重建时先变ACTIVE，`DoFinishChessEvent()`仅刷出、解禁、生成奖励，不清这个错误state。
- 不能将ACTIVE直接等同实际有人占用：`m_isInUse`是另一内存成员；本轮证据确认的是错误开启态与正常拾取外观同貌。客户端确切错误文本和报障对应实例仍待封包/实地验收。
- 子代理第一版报告称“upstream/master相同，属长期上游缺陷”被上述**本地提交diff及父版本**推翻；本地远端跟踪分支不是暴雪原始证据。以本节为准。
- 修正 `OnObjectCreate()`：箱子保留case及GUID登记，仅不改state；普通自闭的Gamesman's Hall Door也移出歌剧组；Massive/Netherspace门保持各自模板startOpen初态、不再挂在OPERA上。只有原补丁目标两扇MASTER_TERRACE门保留OPERA DONE开门；stage左右门原有进度规则保留，幕布单独明确状态。
- 保留奖励安全边界：不在创建/重载时按CHESS DONE重刷，不生成第二份loot，不提前清NO_INTERACT，不伪清正在拾取成员。负刷点箱子的拾取持久化不足是既有边界，不能用“重载再刷”修补，否则有重复领奖风险。
- **离线回归：真实生产函数正文编译运行，311 checks，305通过、6项全局toggle既有契约限制、0项未预期失败**。细分OnObjectCreate124/124、TYPE_ARAN140/140、源码不变量7/7、全局API34/40；HEAD负对照237/311并有68项未预期失败，9个变异全部被检测。计时只模拟Update相关两条转移，不等价整服/客户端功能验收。
- **全局范围复查而未擅改的事项**：`UseDoorOrButton/ResetDoorOrButton`是历史toggle API，直接将其改set会影响18+脚本调用；startOpen+autoClose初始timer和重生后模板静止态、无自动关闭门的IN_USE滞留另有风险，保留在审计报告，不通过继续加对象豁免掩盖。原全局候选不构成本轮定点修复已覆盖所有GO的证明。
#### 玛瑟里顿巢穴“开 boss 不关门”——2026-11-11 复审与定点修正（本地已改，未部署）
- 站长口径更正：这一处是**一直没关上**，不是“关了之后消失”；此前把 `gameobject_respawn` 里 `guid=5440006` 的历史行当作“关过”的证据不够，门当时是否真的进入关闭态需按脚本链路逐段看。
- 链路（符号级）：`mob_hellfire_channelerAI::Aggro()`（`boss_magtheridon.cpp`）→ `instance_magtheridons_lair::SetData(TYPE_CHANNELER_EVENT, IN_PROGRESS)` → 原代码 `DoUseOpenableObject(GO_DOODAD_HF_MAG_DOOR01, false)`。这条链路有两个缺陷：① `UseOpenableObject(false)` 只在 `GetGoState()==GO_STATE_ACTIVE` 时动作，且内部走 `UseDoorOrButton()/ResetDoorOrButton()`（toggle 语义）——玩家点过门、或门已经 READY 时调用会什么都不做/方向相反；② 关门若走到 `ResetDoorOrButton()`，会进入 `GO_JUST_DEACTIVATED`，该门 `autoClose=0`、不在 HEAD 豁免内 ⇒ 直接按 900 s 刷点被移出世界（这才是“关了就没”的来源）。另外原代码用 `if (m_auiEncounter[1] == uiData) break;` 早退，战斗中玩家把门点开后不会再触发关门，且关门时**没有上锁**（模板 `flags=0x20` 只有 NODESPAWN）。
- 修法（`magtheridons_lair.cpp` → `instance_magtheridons_lair::SetData()` 的 `TYPE_CHANNELER_EVENT` 分支，与卡拉赞埃兰同一套、不依赖全局重生候选）：`IN_PROGRESS` 每次调用都显式 `SetGoState(GO_STATE_READY)` + `SetLootState(GO_READY)` + 清 `GO_FLAG_IN_USE` + 上 `GO_FLAG_LOCKED`（幂等，玩家点不开、网格重建也回不到开）；`FAIL`/`DONE`/`NOT_STARTED` 显式 `GO_STATE_ACTIVE` + 清 IN_USE + 解 LOCKED。发送 `AI_EVENT_CUSTOM_B` 和重置 `m_uiCageBreakTimer` 只在状态真正变化时执行，避免重复触发。**不再调用 toggle API**，因此不进入 `GO_JUST_DEACTIVATED`，门不会再被移出世界。
- 副作用核对：`FailBoss()` 内部 `SetData(TYPE_CHANNELER_EVENT, NOT_STARTED)` 与本分支形成一次递归，行为为新代码的“开门+解锁”幂等路径（改动前同样存在该递归）；`TYPE_MAGTHERIDON_EVENT DONE` 原有的开门调用保留作冗余，随后被本分支再显式确认一次。
- 验证：WSL 编译 0 error；源码不变量检查确认 `TYPE_CHANNELER_EVENT` 分支内**不含** `DoUseOpenableObject`，且含 `GO_FLAG_LOCKED` 的设置与解除；离线行为套件（真实生产函数）`worktree: 0 unexpected failures` 依旧通过。**未部署，未做副本实战**——验收口径：开任一 channeler → 门立即关闭且在整场战斗中保持关闭、点击显示锁住；团灭/击杀后门打开且可通行。

#### 卡拉赞「夜之魇」露台门原为 toggle——改为显式状态（站长 2026-11-11 确认：开战关门、结束开门）
- 原代码 `SetData(TYPE_NIGHTBANE)` 对本就"歌剧后常开"的两扇露台门调 `DoUseDoorOrButton()`（toggle）：`NOT_STARTED` 会把门关上、之后每次事件再反向一次，方向完全取决于当前状态。
- 修法：`IN_PROGRESS` → 两门 `GO_STATE_READY` + `SetLootState(GO_READY)` + 清 `IN_USE` + 上 `LOCKED`；其余（FAIL/DONE/NOT_STARTED）→ `GO_STATE_ACTIVE` + 清 `IN_USE` + 解 `LOCKED`。不再用 toggle，幂等。
- 验证：WSL 编译 0 error；离线套件 `worktree 305/311、0 unexpected`（6 项为全局 toggle 既有契约限制）；源码不变量：`TYPE_NIGHTBANE` 分支内不含 `DoUseDoorOrButton`，且同时含 `GO_STATE_READY` 与 `GO_FLAG_LOCKED`。未做副本实战。

#### 蒸汽地窟 183049 的 `IN_USE` 滞留——站长 2026-11-11 判定"现状是对的"，不改
- 2026-10-10 已定案为时序、非 bug；本轮审计发现的"`autoClose=0` 的门被脚本打开后 `GO_FLAG_IN_USE` 无人清"在该实例不影响实际通行（门处于开启态、碰撞关闭），站长确认不改。后续若出现"门该开却点不动"再按实例显式清标记处理。


#### `startOpen=1 && autoClose>0` 的门首个 tick 就被关掉——2026-11-11（本地已改，未部署）
- 证据（只读审计）：`GameObject::Create()` 对 `startOpen=1` 设 `GO_STATE_ACTIVE` + `m_lootState=GO_ACTIVATED`，但 `m_cooldownTime` 构造为 0；`GameObject::Update()` 的 `GO_ACTIVATED` 分支是 `if (GetAutoCloseTime() && m_cooldownTime < time(nullptr)) ResetDoorOrButton();` ⇒ 带 autoClose 的 startOpen 门在**第一个 Update tick** 就被复位，而不是等 autoClose 秒。
- 数据面：本地/从库全表只有 **2 个刷点**命中 `type IN (0,1) && data0=1 && data2>0 && spawntimesecsmin>=0`——Naxx `181198`/`181199`（`data2=196608`，3 秒）。
- 修法：`GameObject::Create()` 的 DOOR/BUTTON 分支在 startOpen 且 `autoCloseTime/0x10000 > 0` 时写 `m_cooldownTime = time(nullptr) + autoClose`。
- 影响：只把这两扇 Naxx 门的关闭时刻从“立刻”推迟到“3 秒后”，不产生新的长期开门状态；其余 startOpen 门 `autoClose=0` 不受影响。
- 验证：WSL 编译 0 error、离线套件全绿；未做副本实测。


- 本轮WSL编译链接MAKE_RC=0、0 error（尾版源码：卡拉赞定点 + 夜之魇门控 + 玛瑟里顿门控 + startOpen 计时）：完整MD5 `531c707949e9aec8bf8838528648b64e`、strip MD5 `2c3e910ad3dac79a6d7ddb58419ab549`，产物在 `/root/bin_history/go_final_20261111/`（full + stripped）；二进制内 `OPERA-CURTAIN` 诊断串计数=1，证明幕布修正已编入。**未安装、未部署、未启停测试服**。
- **广义核心候选已隔离**：`GameObject::Update()` 里 `staticDoor`（所有静态门）/ `staticInstanceButton`（所有副本按钮）/ 按钮 `|| GetScriptId()` 三段扩展本轮**未验证、已从源码撤回**（该文件当前与 HEAD 逐字节一致，sha256 `10c63661…e0cdc`）；原补丁与逐字节备份在 `_agent_tmp/go_review_baseline_20261111/`，待单独做影响面与验收后再启用，本次卡拉赞定点修复不依赖它。
- 构建仍含其他会话未提交 WIP（`PlayerbotAI.cpp`、`DpsFsm.cpp/h` 等），因此该二进制**不是 karazhan-only 发布包**，不能用于"仅本修复"的归因；此前 bind 失败/仅 `World initialized` 的记录只能算加载观察。
- **广义候选验证（2026-11-11 夜，已量化证伪，不启用）**：把原文候选的三个布尔表达式从补丁里逐字提取，用独立递归下降求值器对本地库全表 72,385 行刷点求值，并用第二个手写 SQL 实现在 18 个计数上交叉核对（全部一致）：
  - HEAD 覆盖：159 刷点（steady 口径 175）；原文候选：700 / 710；**新增 535 条 / 505 entry / 51 map**；
  - 新增构成：门 424（**全部 autoClose=0**，等于删掉 auto-close 条件）、按钮 111；地图：世界 80、5 人 289、团本 146、战场 12、竞技场 8；
  - **安全问题（三条足以否决）**：① 新增门里 **103 条是 cage/prison/cell/pen/portcullis**（Bristlelimb Cage 15、Ethereum Prison 14、Cell Door 11…），生命周期归任务/脚本，不能一律常驻；② 战场/竞技场 20 条门（AV Gate、WSG Portcullis、AB 门、EotS 力场）未排除；③ 按钮侧 `|| GetScriptId()` 把 7 个世界图按钮（Fire of Elune ×5、Naga Brazier、Unadorned Stake）也纳进来，且 15 个 `autoClose>0` 的副本一次性效果按钮（Headless Horseman Candle、Steam small、两个 Hologram 等）会从"按 DB 计时重生"改成常驻——与注释声称的"世界/战场按钮保持旧行为"不符。
  - 进一步收窄到"带 `GO_FLAG_NODESPAWN` + 排除战场/竞技场"后仍新增 **365 条，其中 101 条 cage/prison/cell**（如 Warmaul Prison 182484/NODESPAWN/ac=30），笼门是否应常驻没有证据 ⇒ **也不启用**。
  - 结论：**放弃全局豁免路线**，改为"谁出问题就在该实例脚本里显式定状态"（卡拉赞埃兰/象棋/幕布、玛瑟里顿已按此修完）；全局候选补丁仅存档于 `_agent_tmp/go_review_baseline_20261111/`，不进入部署。
  - 附带修正：先前"新增 405 / C 覆盖 577"是按简化 SQL 的估算，以本节审计数字（535 / 365）为准；`m_hasGoUseScript` 只按 `dbscripts_on_go_use` 的 GUID 置位，`GetScriptId()` 在本库等价于 `ScriptName <> ''`（未注册的脚本名同样非 0）。
- 后续实际验收：箱子不因歌剧完成预开；正式胜棋后能正常拾取且友方局不重复领奖；ARAN开战关门并超过10秒保持、结束解锁；幕布在战斗中网格重建仍保持正确碰撞。上述实地项尚未完成。

---

### [机制] 纳杉地面火没有伤害 ＝ 陷阱 GO 的触发直径是 0（`dev/170`，已上云）—— 2026-10-09

#### 现象（站长）
地狱火城墙（Hellfire Ramparts，map 543）纳杉(Nazan) 落地后的**地面火没有伤害**。

#### 链路与根因
- 火球 `Effect2 = 77 (SCRIPT_EFFECT)` → C++ 脚本 `spell_vazruden_liquid_fire_script`（`spell_scripts` 绑定 **30926 / 33793 / 33794 / 36921**，四库一致 ✓）→ 脚本内 `CastSpell` 23971(普通)/30928(英雄)「Summon Liquid Fire」
- 23971/30928：`Effect1 = 76 (SUMMON_OBJECT_WILD)`、`EffectMiscValue1` = 召唤 **GO 180125(普通) / 182533(英雄)「Liquid Fire」**（`type = 6 TRAP`，`data3 = 23972 / 32492` 伤害法术「Blaze」）
- 陷阱字段映射（`GameObject.h` → 陷阱字段映射（`data0..data5`）（原 :122-139，行号可能已漂移））：`data0`=lockId、**`data1`=level**、**`data2`=diameter(触发直径)**、`data3`=spellId、`data4`=charges、`data5`=cooldown
- **`data2 = 0`** ⇒ 触发半径 `0/2 = 0` ⇒ `GameObject::Update` 的陷阱分支（`GameObject.cpp` → `GameObject::Update()` 的陷阱分支（原 :448-467，行号可能已漂移））：半径 0 时 **`valid = false`**（只有战场陷阱 `cooldown==3` 例外）⇒ **陷阱永不触发 ⇒ 火完全没有伤害** ✓
- **证据**：AzerothCore 同两条是 **`data2 = 6`**；而 mangos 系五库（本库 / tbcmangos_orig / tbcdb_ref / wotlkmangos / classicmangos_ref）**全是 0** ⇒ **上游数据缺口，不是我们改坏的** ✓

#### 修复与状态
- `dev/170_纳杉地面火_陷阱直径修正.sql`：`data2` 0 → **6**（180125 与 182533 两行，其余字段不动）；往返自检 ✓（0→6→0→6）；
- **本地已应用**（本地服已重启加载 ✓）；**云端已应用**（`applier`：`170 applied (marker -> 170)`，**未重启** ✓，随下一次夜间重启生效）；
- 表现口径：伤害来自 23972/32492「Blaze」（`Effect1 = 2` 直接伤害、无周期光环，与上游一致 ✓），触发有冷却（`GameObject.cpp` → 陷阱触发冷却（原 :1638，行号可能已漂移）：无 cooldown 时默认 4 秒）⇒ 站火里是**周期性挨打**而不是持续 DoT ✓。

#### 站长 2026-10-09 明确"不改"的两项（留档，勿反复提）
1. **纳杉落地不立刻追击**：这是脚本自带定时 —— `boss_nazan_and_vazruden.cpp` → `NAZAN_ATTACK_DELAY` 定时（原 :195-209，行号可能已漂移），落地后 `ResetTimer(NAZAN_ATTACK_DELAY, 5000)` ⇒ 5 秒后 `HandleAttackDelay()` 才 `SetCombatMovement(true)`/`SetMeleeEnabled(true)`/`AttackClosestEnemy()`；站长定**不改** ✓
2. **地狱火城墙穿墙**：map 543 的资源文件齐全（`543.vmtree` + 16 个 `.vmtile` + 20 个 `.mmtile` + `.map`）⇒ 非"文件缺失"型；站长定**不改** ✓（若日后要查，需先给具体位置：玩家/怪、哪一段）

---

### [机制] 蒸汽地窟主厅大门不开 ＝ 我们那条 `GO_FLAG_NODESPAWN` 修复的连带回归（已修，本地+云端已部署）—— 2026-10-10

> ⚠️ 2026-10-16 合章标注：**本修复（`d135353b6`）的结论已被 `9031` 部分推翻**：`9031` 定案「主厅之门看着没开 = 时序，不是 bug」，本会话为它加的两版补丁（清 `GO_FLAG_IN_USE`、强制值更新）**云端实测均无效、已全部删除**，只保留"仅 184912 的 `neverDespawns`"这一条；**以 `9031` 为准**。


#### 现象
站长报：蒸汽地窟（map 545）打死水术师瑟斯比亚 + 机械师斯蒂里格、拉完两个控制面板后**主厅大门（GO 183049，flags=34=LOCKED|NODESPAWN）不开**；且"**以前 2.5.3 客户端也正常**，是后来改坏的"。

#### 探针链（本地，纯日志）把链条逐段钉死
| 探针 | 输出 | 判读 |
|---|---|---|
| 面板 | `panel used entry=184125 guid=5450035 hydro=3 mek=0` → `SetData HYDRO=SPECIAL, mek=0 -> door call=0` | 第一块面板时对方尚未 SPECIAL ✓ 正常 |
| 面板 | `panel used entry=184126 guid=5450036 hydro=4 mek=3` → `SetData MEK=SPECIAL, hydro=4 (SPECIAL=4) -> door call=1` | **开门条件成立、调用发生** ✓ |
| 实例脚本 | 无 `DoUseDoorOrButton … not in storage` | **门对象拿得到** ✓ |
| 门 | `UseDoorOrButton entry=183049 … lootState=1 goState=1 goFlags=0x22 -> will open` | 无早退（`lootState=GO_READY`）✓ |
| 门 | `OPENED: lootState=2 goState=0 goFlags=0x23` | **服务端确实开门**（`goState 1→0` = 关→开）✓，但多出 **`0x01 GO_FLAG_IN_USE`** ✗ |

#### 根因（本会话引入的回归，链路闭环）
本会话为修"破碎大厅门关了就消失"在 `GO_JUST_DEACTIVATED` 加了 `neverDespawns`（DOOR/BUTTON + `0x20`）分支：跳过消失动画与"移出世界+排重生" ✓，但**连带跳过了那段 flags 复位**（实例内保留 LOCKED/INTERACT_COND/NO_INTERACT、其余清零 ⇒ 正是清 `GO_FLAG_IN_USE` 的地方）✗。
更关键：这扇门 `data2=0` ⇒ **没有自动关闭** ⇒ 开门后永远停在 `GO_ACTIVATED`、**走不到失效流程** ⇒ 那段复位对它不可达 ✗ ⇒ `IN_USE` 永久挂着 ⇒ 客户端一直当它是"使用中"，看不到可通行的开门 ✓ 与"以前正常、现在不行"完全吻合 ✓

#### 修复（`src/game/Entities/GameObject.cpp`，仅针对 `GO_FLAG_NODESPAWN` 的门/按钮）
1. `GO_JUST_DEACTIVATED` 的 `neverDespawns` 分支**补回 flags 复位**（仍不发消失动画、不移出世界 ✓）⇒ 覆盖"会被关上的门"；
2. `UseDoorOrButton()` 开门成功后**就地清 `GO_FLAG_IN_USE`** ⇒ 覆盖"永不自动关的门"（本例 ✓）。
站长本地实测**通过** ✓；破碎大厅那扇门的修复不受影响 ✓。**提交 `d135353b6`**（探针全撤 ✓）。
云端：`deploy_now.sh`（停服→编译→装→起→realmd 验证 ✓），二进制 md5 `1cc9ec62…` → **`91a277c48e81a694f6fb90c4cd3f1e3f`**（mangosd PID 48205，8086/3724 在听 ✓）。

---

### [机制] 蒸汽地窟：门的两个现象定案 —— 一个是时序（非 bug）、一个是脚本切换早退（已修）—— 2026-10-10

> ✅ 2026-10-16 合章标注：本章是这条链的**最终定案**——主厅之门 = 时序（非 bug，且**禁止再加补丁**），门相关代码范围收窄为"仅 entry 184912 的 `neverDespawns`"；第二个现象（督军卡利瑟里斯 17798 = 脚本切换早退）是链中唯一被确认有效的修复。


#### 1. 主厅之门（183049）看着没开 = **时序，不是 bug**

- 站长实测口径：开完开关**立刻飞/跑到门前**会先看到关闭态，**按正常速度走过去**门就是开的 ✓

- 过程留痕：本会话曾为它加过两版补丁（清 GO_FLAG_IN_USE、强制值更新），**云端实测均无效** ✗ 已全部删除 ✓

- 结论：**原行为正确，不许再加补丁**；门相关代码只保留"仅 184912 的 neverDespawns"这一条 ✓（见下一章）


#### 2. 督军卡利瑟里斯（17798）进战斗不关门、脱战反而关门 = **脚本里的"切换"被静默早退**（已修）

- 原写法 `steam_vault.cpp`：`case TYPE_WARLORD_KALITHRESH: DoUseDoorOrButton(GO_MAIN_CHAMBERS_DOOR);` —— 是一个**切换**动作

- 而 `GameObject::UseDoorOrButton()` 第一句 `if (m_lootState != GO_READY) return;`：面板把门打开后门停在 `GO_ACTIVATED`（探针实测 lootState=2）⇒ 进战斗那次切换**被静默吞掉** ✗（门不关）；脱战/失败后门被复位回 GO_READY，切换才生效 ⇒ **反而关门** ✗ 与现象完全吻合 ✓

- 修法（只改本实例脚本）：进战斗 **显式关门**（GO_STATE_READY + loot GO_READY）、失败 **显式开门**、击杀保持开门 ✓（提交 6c3762f12）


#### 3. 门相关代码的最终范围（站长定：只影响目标对象，禁止通改）

- `neverDespawns`（门被关后不消失）= **仅 entry 184912**（破碎大厅门）✓；其它门/按钮/面板**全为原始行为** ✓

- 该条已在代码注释中写明"**不要再次放宽**，放宽前必须核对其它用 GO_FLAG_NODESPAWN 的对象" ✓

- ⚠️ **本节口径已被 2026-10-24 的站长决定取代**（不是推翻「别乱放宽」，而是把范围从"按 entry"改成"按类型+刷出方式"）：
  常驻刷出的自动门（DOOR + `autoCloseTime>0` + `spawnedByDefault`）一律不再消失；按钮仍不覆盖。
  见下一节「常驻自动门关闭后消失」。

---

### [机制] 常驻自动门关闭后消失：卡拉赞门房之门 183450「只能点开一次」—— 2026-10-24（源码改动，本地编译通过，待部署）

#### 现象
站长报：**卡拉赞（map 532）门房之门只能点开一次**。点开 → 门自动关上 → 门从画面消失，之后再也点不到（要等很久才回来）。

#### 定位/根因（一手证据 + 代码级）
- 门房之门 = GO **183450**（模板 `type=0 DOOR`、`flags=0`、`data2 = 196608 ⇒ 自动关闭 3 秒`、刷点 `spawntimesecsmin/max = 43200`，与上游/官方 dump 一致，数据本身没被改坏）。
- 客户端闭环：`Use()` → `UseDoorOrButton()`（`GameObject.cpp` → `GameObject::UseDoorOrButton()`）把门切到 `GO_ACTIVATED` 并设 `m_cooldownTime = now + 3s`；
  `GameObject::Update()` 的 `case GO_ACTIVATED`（DOOR/BUTTON 分支）到点调 `ResetDoorOrButton()` ⇒ `SetLootState(GO_JUST_DEACTIVATED)`。
- 服务端在 `GO_JUST_DEACTIVATED` 分支里：`neverDespawns` 当时**只认 entry 184912**（破碎大厅门），183450 落进普通路径 ⇒
  ① 给客户端发消失动画（`SendObjectDeSpawnAnim`，客户端把门藏掉）；② 按 `m_respawnDelay = 43200` 排重生 ⇒ **门被移出世界 12 小时**。
- **一手证据（云端只读从库 3307，`tbccharacters.gameobject_respawn`）**：站长点过之后表里正好多出
  `guid=5320065 / instance=1 / respawntime=2026-10-24 12:06:28`，join `tbcmangos.gameobject` 得 `entry=183450 map=532` ——
  门的消失时刻 + 43200 秒，完全对上。
- 影响面（本地 `tbcmangos` 普查）：`type=DOOR` 且模板带自动关闭时间的门共 **142 个 entry / 161 个刷点**（其中 159 个刷点是 `spawntimesecsmin>=0` 的常驻刷出），
  全部同病：关一次就消失一个重生周期。卡拉赞同图另有 8 扇：`181032 / 181042 / 181221 / 184275 / 184276 / 184281 / 184453 / 184517`
  （模板 `flags=0` 的那批**连 `GO_FLAG_NODESPAWN` 都没有**，所以"兑现 0x20"那条老修法天生罩不住它们）。

#### 修复（`src/game/Entities/GameObject.cpp` → `GameObject::Update()` 的 `GO_JUST_DEACTIVATED` 分支）
- `neverDespawns` 的判据从「仅 entry 184912」改为：
  `!m_forcedDespawn && (entry == 184912 || (type == DOOR && GetAutoCloseTime() > 0 && m_spawnedByDefault && HasStaticDBSpawnData()))`
  - 命中后：**不发消失动画、不把门移出世界、不排重生**，门回到关闭态（`GO_READY` + `GO_STATE_READY`）并保持可点；
  - **不覆盖 BUTTON**（2026-10-10 蒸汽地窟面板连锁的历史教训）；
  - **不覆盖负刷点门**（`spawntimesecsmin<0` ⇒ `m_spawnedByDefault=false`，笼门/闸门那类任务用门保持原行为）；
  - **不覆盖法术/脚本当场召唤的门**（`HasStaticDBSpawnData()` = 必须有 `gameobject` 表的刷点行）—— 那类对象的生命周期归调用方；
  - `m_forcedDespawn`（脚本强制移除/`Delete()`）仍走原路径。
- 站长 2026-10-24 明确选此口径（备选"只点名卡拉赞这 9 扇门"已否决）。
- 配套数据清理 **`dev/217_清理_常驻自动门残留重生计时.sql`**（静态 / 幂等）：删掉上述 159 个刷点在
  `tbccharacters.gameobject_respawn` 里留下的"未来时间"行 —— 否则修复生效后那道门仍要按旧计时藏到 12:06 才回来。
  - 本地实跑：`remaining = 0`；复跑一次仍 `remaining = 0` ✓（本地库本来就没有这类行）。

#### 验证
- 本地 WSL（`Ubuntu-20.04`，构建树 `/root/nb-build`）`make -j16 mangosd`：`[100%] Built target mangosd`、`grep -c 'error:' = 0`、
  `Entities/GameObject.cpp.o` 与二进制 mtime 都是本次（2026-10-24 00:22）；`strip` 后 `/root/mangosd_pb10`，**md5 `a5610e2a8042673090c09f3200eee9cc`**。
  - 顺手做了**确定性核对**：把该文件回退到 HEAD 版本重编 → `632334e14e8da2be02fa7f38cc8699db`（≠ 修复版，说明改动确实进了二进制）；把修复版重编两次 → 都是 `a5610e2a…`（可复现）。
- 启动冒烟（本机 Linux 剖析台 `/root/run_local`，同一份新二进制、端口临时改 18086 避免撞已在跑的测试服）：
  `CMANGOS: World initialized` ✓、启动段 `ERROR` 行 **0** ✓（注：`mangosd>` 收到 `Halting process...` 是 `</dev/null` 的既定语义，不是崩溃）。
- ⚠️ **未做游戏内验收**（需要客户端去点和观察）；也**未部署云端**（P0：部署/重启要站长单独下令）。
- 部署后验收点：进卡拉赞点开门房之门 → 3 秒自动关 → **门还在、还能再点**；`tbccharacters.gameobject_respawn` 不再新增该门行。

#### 待办/残留风险
- **部署前提**：本机 WSL 现编的二进制与线上当前二进制**不是同一构建来源**（线上 `825e469bbd…` / 46,824,592 B @2026-10-23 13:28；
  本修复版 `a5610e2a…` / 46,881,936 B）⇒ 部署等于把这棵源码树（含近期其它未提交改动）一起带上，**部署前需站长确认这批源码就是要上线的那批**。
- 其它副本的同类门（共 142 个 entry）一并被这次修复罩住；若哪扇门"本来就该在关掉后消失"，只需给它设 `m_forcedDespawn` 的脚本路径（`Delete()`），不要回退本判据。

### 祖阿曼阿曼尼护符箱无法打开（2026-12-14）

青蛙解咒后的 NPC 为 70 级。SpellEffects.cpp → Spell::EffectTransmitted() 将召唤者等级写入箱子。GameObject.cpp → GameObject::GetSpellForLock() 对锁 57 使用等级乘 5，门槛为 350，普通打开法术 3365 的效果值为 100。

zulamanScripts.cpp → npc_forest_frogAI::JustSummoned() 将该事件的奖励宝箱等级归零。覆盖四种阿曼尼护符箱及同一事件的阿曼尼宝箱。WSL mangosd 构建通过，离线核对五条召唤法术、箱子模板及开启门槛。尚未游戏内验收或部署云端。
