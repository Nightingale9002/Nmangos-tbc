# PlayerBots 遭遇模块编写规范

> 2026-12-06 站长确认。适用于 `Nmangos-tbc/src/modules/PlayerBots/playerbot` 下所有副本/首领行为。
> 一句话：**默认走通用方案；能用参数表解决的不用写文件；只有真需要状态的才建目录。一个 boss 一个归属，公共头只暴露外部实际调用的接口。**

## 一、四级递进（按顺序升级，不跳级）

1. **通用默认（不写任何东西）**
   直接用通用走位/分散/仇恨/躲避方案。多数坦克站桩、宽松分散的 boss 属于这一档。
   默认档必须能正常打完；没有专属代码不等于“不支持”。

2. **参数表**
   boss 只需要一点参数（内圈半径、固定点、扇区、分散形状、音爆余量等）时，在
   `EncounterSpreadPolicy.h → PositionRules()` / `Profiles()` / `AbilityRules()` 加一行数据，不写代码。

3. **共享机制函数**
   多个 boss 共享同一行为（跑出光环、换位、集火分配）时，在 `EncounterPositioning.h → mechanics::`
   写一个可复用函数，多家引用；不按 boss 复制。

4. **专属目录**
   只有真正需要阶段/序列状态机的（Kaelthas 引力、Akilzon 鹰道+风暴、Janalai 炸弹、Nightbane 恐惧）才建目录：

   ```
   playerbot/encounters/<boss>/
     <boss>.h    ← 唯一公共接口，只放外部真正调用的声明/常量
     <boss>.cpp  ← 实现主体
     movement.h / bomb_grid.h / slows.h … ← 内部子头，仅本目录或 <boss>.cpp include
   ```

   外部（`DpsFsm.cpp`、`PossibleAttackTargetsValue.cpp`、`BossBurstControl.h`、`PartyPositionActions.cpp` 等）
   **只允许 include `<boss>.h`**，不得直接 include 内部子头。

升级门槛：先在实战/日志里确认通用方案确实不行，再升表；表不够再升机制函数；只有出现“阶段/序列/点名队列”才建目录。禁止“先建模块再找用途”（Vexallus 式过度实现）。

## 二、文件与头文件约定

- 一个 boss 一个目录，目录名 = boss（小写，如 `janalai/`、`maulgar/`）。
- **一个公共头 + 一个 cpp**：多份内部头合并进 `<boss>.cpp`（匿名命名空间或同目录内部头），不要合并成一个大而全的头文件——header-only 会被 `DpsFsm.cpp` 这类大 TU 整体 include，改一行重编一大片。
- 例外：模板/必须 inline 的热路径小函数可以留在公共头；其余全部下沉。
- 公共头只声明外部实际调用的函数；被多个 TU 调用的普通函数改为非 inline、在 cpp 定义。
- 参考已有成对结构：`NightbaneTactics.h/.cpp`、`NalorakkTactics.h/.cpp`。
- 0KB/空壳文件（如 `MaulgarTargetPolicy.h`）直接删除，不保留占位。

## 三、Boss/Add 查找（硬性）

- **禁止** `bot->GetMap()->GetObjectsStore()` 全图遍历按 entry 找 Boss/Add。
- 统一顺序：
  1. 队友当前目标（`Group::GetFirstMember()` → `Player::GetVictim()`，O(队伍)）；
  2. 本团附近已加载 Cell：`MaNGOS::CreatureListSearcher` + `Cell::VisitAllObjects(x, y, map, searcher, radius, true)`（`true` = 不加载新网格）；
  3. 必要时用 `partypos::ScanHostiles(bot, radius)`（内部就是有界 Cell 查询）。
- 参考实现：`JanalaiTactics.h → ArenaCreatures()`（2026-12-05 用该模式替换了 4 处全图遍历）、`EncounterGroupRuntime.cpp → EnsureCombatReady()`（已知 GUID → 队友交战对象 → 120 码有界扫描）。
- 多候选取“最低 GUID/最近者”的语义要保留，不能改成“第一个命中”。

### Boss 爆发的归属（2026-12-12）

Boss 的阶段、光环、血量门槛、目标和专属爆发技能选择，放在对应 `encounters/<boss>/<boss>.cpp`。共享 `BossBurstControl` 只负责调用顺序和通用准入；`DpsFsm` 只传入既有职业动作与施法能力，不保存 Boss 身份或阶段判据。Curator、Prince、Kaelthas、Vexallus、Maulgar 已按此拆分。

过载复用 `AuraHazardRules` 的既有参数表，`AuraHazardRules.cpp → TickSeparation()` 调用公共 `EscapeFromHazards()`；删除 FSM 中 `SeparateOverload()` 的独立半径与环形搜索。六个遭遇焦点布尔合并为 `EncounterTactics.cpp → UpdateFocus()` 的决策结果；Aran 的远程恢复判据继续使用 `CombatRules()`，无需另建重复策略。

本轮已完成 WSL 完整编译链接及公共危险寻路、爆发策略、目标选择、AOE 准入等离线回归。游戏实战尚待共享本地服测试窗口；不能把离线结果记作副本实测。

## 四、移动、危险与所有权（禁止重复造轮子）

- 走位/追击/回位/跳跃/脱困/击退/下落：复用 `BotMovement.h`、`BotMovementPrimitives.h`、`JumpAction`、`MotionMaster`。
- 位置所有权：`MovementOwner`、`spread::OwnsPosition()`、`partypos::MechanicOwnsPosition()`；别在模块里自行决定“谁该让位”。
- 危险区：走既有危险模型（`HazardModel.h`、`HazardsValue`、`SafeFromHazards`），模块只提供参数/半径。
- 施法准入/治疗资格/目标分配（Vexallus 火花、Delrissa 控制、Malacrass 控制、Akilzon 起手保持）属于“分配层”，不是站位层；单独小模块，不写移动。

## 五、注册与分发

- 新 boss 不新增 `TickMechanic()` 的 switch 分支；走统一分发（现有 `mechanics::` 分发或注册表）。
- 机制函数统一返回 `ownsPosition / allowsSupport / consumesTick`（或等价 `Result`），语义与现有 `TickMechanic` 保持一致。
- 不在战斗热路径里查 DB/加载 SQL；表在启动或 5 秒级缓存里读（参考 `EncounterAddRange.h` 的缓存写法）。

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
- 公共头保持最小；改 boss 实现不触发 `DpsFsm.cpp` 重编（或至少不因内部子头变化触发）。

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
