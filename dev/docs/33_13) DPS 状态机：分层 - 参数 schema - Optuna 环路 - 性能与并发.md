# 13) DPS 状态机：分层 / 参数 schema / Optuna 环路 / 性能与并发 / 工作纪律 — 2026-10-31 ~ 2026-11-02

> 合并自 dev/DESIGN_dps_fsm.md（2026-11-02 并入；按"同一主题只保留一章"的纪律，原文件已删除）。

# DPS 决策：分层、每专精状态机、Optuna 参数（2026-10-31）

> ⚠️ **2026-11-02 复核（先读这条）**：**§1「决策模式」表已过时** —— 表里只到 `mode=0~4` 并写「`fsm`（S2 再加）」，
> 而 `mode=5`（显式状态图）已经落地，并覆盖 20 个 DPS 专精 + 四治疗 + 三坦克（代码事实：`DpsFsm.h` 的
> `[2026-11-01 站长口径] mode=5 …` 注释；实测见 `KNOWN_ISSUES.md` → `[PlayerBots]` 章 **阶段 G / H**）。
> 本文其余章节（分层 L0~L7、参数 schema、Optuna 环路、§4 测量纪律）**仍有效**。
> 过时清单总表：`KNOWN_ISSUES.md` → `[PlayerBots]` → `#### 〇-2`。

> 本文是 `src/modules/PlayerBots/playerbot/strategy/DpsFsm.cpp` 这一摊的重构**规范**。
> 定位：**每专精一个显式有限状态机**，状态从先验知识（现有 `Tick<Class>` 里的实战结论）提取，
> 阈值/权重交给 Optuna 搜索。目标不是"再写一套 if"，而是把决策压成"**状态（数据）+ 动作表（数据）+ 参数（数据）**"。
>
> 现状（2026-10-31 只读核查）：`DpsFsm.cpp` 117 KB / `DpsPolicy.inc` 68 KB / `DpsValue.inc` 44 KB，
> 内部并存 **3 套决策引擎**（`TickValue` / `TickPolicy` / 手写 `Tick<Class>`），
> 由 4 个布尔（`value/policy/pselect/pauto`）拼出 16 种组合，其中 12 种无意义。
> 手写分支 716~1902 行 ≈ **1186 行** if-chain，与策略表**同一份知识写了两遍半**。

---

### 1. 分层（修订版）

| 层 | 名称 | 职责 | 入口 | 可变性 |
|---|---|---|---|---|
| L0 | 闸门 | 生死/未进世界/disabled/无目标/被控/坦奶/仇恨门 | `dpsfsm::Tick()` 前段 | 无参数 |
| L1 | 快照 | 血量/资源/连击点/目标血量/距离/读条/目标数 | `BuildSnapshot()` | 无参数 |
| **L2** | **状态判定（新）** | `State = Evaluate(snapshot, params)`，**纯函数** | `SpecFsm::Evaluate()` | 阈值参数 |
| L3 | 候选生成 | 当前状态对应的有序动作表 | `SpecFsm::Actions(state)` | 表数据 |
| L4 | 打分（可选） | 同状态内多候选排序 | `ScoreCand()` | `w_*` |
| L5 | 选择 | 取第一个可用 / 最高分 | `Select()` | 模式 |
| L6 | 执行 | Ready→退避→CanCast→Cast | `CastChecked()` | 无参数 |
| L7 | 记账 | castCount / castThisTick / RecordSpellCast | `Tick()` 尾段 | 无参数 |

**关键变化**：L2 是新增的显式一层。现在"下一步干什么"散落在 `Tick<Class>` 的 if-chain 里；
重构后它只由"处于哪个状态"决定，状态由**可读的迁移条件表**决定。

### 决策模式（取代 4 个布尔）—— S1 已落地

```cpp
enum class DecisionMode { Legacy = 0, Table = 1, TableScored = 2, TableScoredBook = 3, Value = 4 };
```

| `mode` | 名称 | 等价旧口径 | 用途 |
|---|---|---|---|
| 0 | `legacy` | 四个键都不设 | 手写 if-chain（现默认），迁移期对照，**最终删除** |
| 1 | `table` | `policy=1` | 策略表顺序"第一条能放就放" |
| 2 | `table_scored` | `policy=1, pselect=1` | 表内两遍打分 |
| 3 | `table_scored_book` | `policy=1, pselect=1, pauto=1` | 2 + 法术书表外候选（`w_offtable` 打折） |
| 4 | `value` | `value=1` | 价值引擎（`TickValue`） |
| — | `fsm`（S2 再加） | 无 | **目标形态**：每专精显式状态机 |

- **为什么只剩 5 个**：旧代码里 `pselect` 只在 `policy=1` 时被读，`pauto` 又只在 `pselect=1` 的块内被读
  ⇒ 16 种组合里真正有差异的只有 4 种（`policy=1,pauto=1,pselect=0` 与 `table` 完全等价）。
- **旧键兼容**：`mode` 没配时从旧四键**推导一次**并打 `[DPSFSM-MODE] … WARN`，告诉你该写哪个 `mode=N`；
  调参脚本的 `k=v` 里常直接带旧键，所以兼容层保留到 tuner 改完再删。
- **唯一的语义变化**：`value=1` + `policy=1` 旧口径是"value 先跑、失败落 policy"的串联，新口径只保留 `value`；
  仓库里没有任何配置这样配过，运行时会打 WARN 留痕。
- **单一读取点**：`ResolveMode()` 在 `Tick()` 里每 tick 解析一次并写进 `BotMem::mode`，
  `TickPolicy()` 只读 `m->mode`，代码里不再有任何 `TP(m,"pselect"/"pauto")`。


---

### 2. 每专精状态机的契约

### 2.1 通用状态集（所有专精共享骨架）

| 状态 | 进入条件（先验，参数化） | 动作表含义 |
|---|---|---|
| `Idle` | 无目标 / 不在战斗 | 自我 buff、坐地回蓝（交回引擎） |
| `Opening` | 刚接战且目标无本方 debuff | 起手：上易伤/破甲/割裂 |
| `Maintain` | 任一关键 debuff 剩余 < `refresh_*` | 补 DoT / 补 buff |
| `Burst` | 冷却齐 + 目标血量 > `burst_hp` 且不在爆发中 | 开饰品/大招/爆发循环 |
| `Fill` | 以上都不满足 | 填充技能 |
| `AoE` | `packNN >= aoe_pack` | 群体循环 |
| `Recover` | 资源 < `min_resource` 或血量 < `min_hp` | 续资源（换形态/喝药/等待） |

专精可加**特有态**（示例）：
- 猫德：`PowerShift`（能量 < `shift_energy` 且蓝 > `shift_mana`）
- 奥法：`Burn`（蓝 > `burn_mana`）/ `Conserve`（否则）
- 术士：`LifeTap`（血 > `lifetap_hp` && 蓝 < `lifetap_mana`）

### 2.2 迁移 = 数据，不是代码

```yaml
# 只描述"什么条件下进什么状态"，顺序即优先级（先命中先返回）
frost_mage:
  - {to: Recover,  when: "mana_pct < min_resource"}
  - {to: AoE,      when: "pack10 >= aoe_pack"}
  - {to: Maintain, when: "aura_remain('frostbolt debuff') < refresh_dot"}
  - {to: Burst,    when: "cooldowns_ready && target_hp > burst_hp && !bursting"}
  - {to: Fill,     when: "true"}
```

**硬规矩**：`Evaluate()` 里不许施法、不许读世界、不许打日志（纯函数），
这样它能被单元测试和离线回放（拿 `[DPSFSM-HB]` 日志里的快照复算状态）。

### 2.3 动作表

```yaml
frost_mage.Burst:
  - {spell: "icy veins",  kind: Self}
  - {spell: "cold snap",  kind: Self}
  - {spell: "frostbolt",  kind: Target}
```

`kind` 沿用现有 `PKind`（Target/Self/Ground/Swing/Burst/Prereq/PowerShift/Hold，共 8 值）。
**不要再往里加枚举**——新的"意图"用参数表达，不加类型。

---

### 3. 参数 schema：唯一事实源

现状：20 个 `TP(m,key)` 键散落在 3 个文件里，代码有默认值、conf 有覆盖、Optuna 有第三份空间，
**三处会漂**。改为一份 schema，代码/tuner/文档都从它生成：

```json
{
  "burst_hp":     {"type": "float", "range": [0, 100],  "default": 20,  "scope": "global",
                   "doc": "目标血量高于该值才进 Burst"},
  "aoe_pack":     {"type": "int",   "range": [2, 8],     "default": 3,   "scope": "global"},
  "w_nuke":       {"type": "float", "range": [0.2, 3],   "default": 1.0, "scope": "global"},
  "refresh_dot":  {"type": "float", "range": [0, 6],     "default": 2.0, "scope": "global"},
  "min_resource": {"type": "float", "range": [0, 60],    "default": 15,  "scope": "global"},
  "feral.shift_energy": {"type": "float", "range": [0, 80], "default": 25, "scope": "feral"}
}
```

- 代码：启动时读 schema 校验 conf（未知键告警、类型错误拒绝启动），`TP()` 只从这一张表取值。
- tuner：`pipeline_combo.py` / `optuna_par.py` 直接从 schema 生成采样空间（含 conditional：只有 `mode==Burst` 的专精才采 `burst_hp`）。
- 文档：本文 §2/§3 与 schema 同源，不再手抄参数表。

**原则**：参数只允许三类——阈值（进/出状态的界）、权重（同状态内排序）、资源门（够不够）。
"我认为应该先打 X 再打 Y"这类规则**一律不许硬编码**，要么进动作表顺序，要么变成权重。

---

### 4. Optuna 环路

```
schema(JSON) ──生成采样空间──▶ Optuna study (每专精一个 / 每职业一组)
        ▲                              │ trial = 一组参数
        │                              ▼
   conf 写回（≥5% 才写）        .rndbot sim arms（17 专精并行、每臂独立木桩、固定 guid）
        ▲                              │
        └──── 同窗口 A/B 复核 ◀──── dps 中位数（120s、N≥3、剔除无效轮）
```

- **测量单元**必须是"同 bot、同木桩、120 秒、高血量"（现行纪律），跨轮比较前先做同批 `arms` 基线。
- **无效轮剔除**：`incombat=0 && dps=0 && casts=0 && melee=0` 一律丢弃，不能进中位数。
- **⚠ 单轮不可作结论（2026-10-31 站长确认）**：本机单轮 dps 噪声约 **±12%**
  （同一二进制实测 5 轮：988.8 / 827.7 / 757.1 / 999.6 / 840.0）。因此：
  1. 任何 A/B 至少 **5 轮取中位数**，报数必须给"**中位数 + 波动区间**"，不给单点；
  2. 同批对照用 `arms` 让新旧参数**同轮并行**（同机同场景，抵消大部分漂移）；
  3. 差值小于该区间的一律记为"未观测到差异"，**不能当回归也不能当提升**；
  4. 单轮数字只能用于"是否崩溃/是否 0 dps"这类定性判断。
- **⚠ 有蓝职业必须同时报 DPM（2026-10-31 站长口径）**：dps 只说明"打得多快"，不说明"划不划算"。
  法系（法师/术士/牧师/萨满/德/骑）每次对比都要给 **DPM = 总伤害 / 总耗蓝**：
  - FSM 侧累计每次成功施法的 `SpellCost()`，日志 `[DPSFSM-MANA] spent=<n> pct=<n>`（10 秒一条 + 结束一条）；
  - DPM 用 `[DUMMY]` 的 `dmg=` 除以 `spent=` 得到，与 dps 一起进对比表；
  - 只看 dps 会调出"疯狂泄蓝、续航崩溃"的假最优（奥法尤其明显）。
- **2026-11-09 生产固定装备接线修正（11-10 已部署二进制，未实机功能验收）**：云端 `ai_playerbot_bis_gear` 四档 1098 行已存在，但生产初始化/招募专精事务/进本入口没有统一使用它；旧 conf 112 组含重复唯一戒指饰品、双手主副手冲突。新增 `FixedGearLoadouts.h → FindFixedGearLoadout()` 提供 28 专精×4 档的静态完整套装，`BotSpecialization.cpp → PlanFixedGear()/UpdateFixedBotGear()` 统一生产换装及测量台入口；满级托管 bot 不再随机回落。按职业合法性、专精权重、阶段装等筛选，GS/装等参与同权重取舍；沿用历史套装机制约束（奥法、鸟德、盗贼、兽王、暗毁、元素萨，以及神牧 4T5、防骑 4T6），猫德保留狼头，圣物按对应技能用途固定。当前静态表随二进制发布，旧逐槽 conf/BIS 表不再决定该托管路径；阶段映射仍读现有配置。该取舍替代下文历史“生成器只产 conf”的实现要求，避免两份运行期清单互相覆盖。
  - **11-10 授权发布记录**：站长明确要求整理提交全部工作区并部署二进制；PlayerBots 提交 `8cb2e053`，主仓库功能提交 `4d120586c`。发布前全量源码同步零差异，Ubuntu-20.04 构建退出 0；评分 16,704 例与站位 73 例回归通过。此次实际发布产物 MD5 为 `41340bbde76bd04c92491d6c56b8ed3d`，56,749,048 字节，取代前轮构建指纹。安装前再次确认只有 12 个 RNDBOT 在线、无真人；30 秒优雅停机，旧二进制备份于云端 `/root/releases/workspace_20261110_0040/mangosd.old`（MD5 `4fa2867ca059438792b7922e5b5f6ef0`），仅安装二进制，没有执行 SQL/改配置。世界服 PID 47781、磁盘与 `/proc/47781/exe` MD5 一致，8086/3724 监听正常，登录服 PID 1719 未重启，维护标记已清除。
  - **发布后真实缺口**：启动后首轮 12 个托管 bot 中，202 奶骑、215 奶萨、219 奶德、205 防战、211 熊德成功记录固定装备 GS（2585/2582/2506/2524/2564）；200/208/214 报“最终装备不可用”，203/209/216/218 分别报槽 13/8/2/10 新装备合法性失败并延后重试。该记录只证明机器发布完成和部分换装成功，固定装备全角色验收仍未通过，需后续定位核心穿装返回码；不宣称已修复这些失败。
  - **事务与稳定性**：`PlayerbotFactory.cpp → InitEquipment()/EquipGear*()/UpgradeGear()`、`UpdateGearAction.cpp → Execute()` 统一到同一事务；`PlayerbotAI.cpp → UpdateAI()` 每 30 秒检查，脱战后补做进出本/登录延后换装。同套 entry 命中直接返回，不创建新件；`EquipUpgradesAction` 与 `ItemUsageValue → QueryItemUsageForEquip()` 阻止自动掉落升级覆盖。装备先规划，背包不足保留原装，安装失败走现有回滚/隔离；2026-11-10 本轮新增：`PlanFixedGear()/InstallGear()`原位复用部位及entry均匹配的实例；重复专精重设不再制造整套旧装，回滚仍恢复原附魔。站长明确允许清理旧装备后，`ClearRetiredGear()`仅清理背包里已有`specRetired:<itemGuid>`标记的淘汰武器/护甲，未标记物品、现穿装备、背包和消耗品保留；新换装通过验证后清理本次旧件。历史清理在新事务拍快照前进行，避免回滚引用已删除物品。实际满包牧师guid21清理83件后正式切换通过；本地样本均有四个36格包，空间耗尽源于历史装备积累，不能概括为所有bot缺包。云端216/218同样已有四包，裸体需按装备合法性修复。非战斗专用维护不重置天赋；野德权重不再每次随机猫熊，附魔/宝石固定路径不读临时属性 cap，附魔同分按 spell id 稳定选择，宝石禁止多彩跨类型兜底。
  - **评分口径**：`GearScoreLite.h → ItemScore()/EquippedContribution()` 对照本机真实 GearScoreLite 公式，保留品质/部位/附魔/四链接宝石字段/猎人倍率及逐层 floor；`PlayerbotAI → GetGearScoreLite()/GetEquippedAverageItemLevel()` 与旧 `GetEquipGearScore()` 分离，`WhoAction → QuerySpec()` 显示插件总 GS 和平均装等。离线 16,704 公式参考用例和 112 套清单（职业、唯一性、武器配对、机制套装）通过；这不等于客户端实测或实际换装回滚验收。未知物品类型/品质按零贡献处理，与插件异常值 -1 有边界差异，正常固定装备不含这些值。
  - **2026-11-29 熊坦128档错装及指定四件玛洛恩（仅本地SQL验收）**：妖术领主attempt9进场日志实际为phase=1、平均装等121；进场前及撤出后的phase=0读回不能代表战斗装备。11月23日GS优先重算引入33972法系头、27757巨兽之杖；`PlayerBots/sql/characters/20261129_bear_phase1_defensive_gear.sql` 初修为32088及29171。**同日站长指定四件玛洛恩，替代初修的两件套方案**：`20261129_bear_phase1_four_malorne.sql` 将头33972/32088改为29098、肩33300改为29100，与已有手29097、腿29099组成四件套，保留33579冬眠外衣与29171大地守卫者。最终装备本体护甲5268、敏捷228、耐力484、防御等级127、韧性38、精准等级24；符合既有耐力/免爆下限，本地ItemSet/法术37298核对四件套熊形态额外1400护甲。隔离表首跑2改/复跑0、完整入口重放两次、空表初始化、前一补丁重放、原始法系头、自定义旧值和缺行保护通过；本地角色库同样2改/复跑0，仍2128行。未重新开怪、未验证新装穿戴及承伤，不能把上轮倒坦全归因于装备；141档法系头的同类审计发现尚未在本次128档补丁中处理。证据在本地临时目录 `malacrass_continue_20261129/inquiry_after_attempt9/` 与 `four_malorne/`。

- **⚠ 装备必须钉死（2026-11-01）**：`BOT_EQUIP_BEST_GEAR` 会在**每次重启时重摇装备**
  （实测同一只法师 `sp 1065→1093`、武器 `15/0→10/-1`），是跨重启 A/B 的独立方差源。
  现有静态 BIS（`ai_playerbot_bis_gear`，`dev/233`）已经会把 bot 穿成同一套，但**缺 slot 14（披风）**
  ⇒ 那件回落到随机；且它只有"一套"，没有按**装备阶段**分档。
  **要求**：① 补 slot 14；② 按阶段各出一套（见下）；③ 仿真按参数选档（`bis_gear_tier = preraid|p3|s141`），跨重启对比必须同档同套。

- **⚠ BIS 不是"装等越高越好"（2026-11-01 站长口径）**：三档之外还要吃**套装与特殊件**，否则生成器会给出错误的 BIS：
  - **奥法 2T5**：T5 两件套的加成（奥冲/奥弹相关）比同部位的高装等散件更值钱；
  - **猫德狼头（Wolfshead Helm，40 级蓝装）**：变形回能量的机制件，装等极低但不可替代；
  - 其它同类：惩戒骑的圣印相关件、暗牧的 T5 两件套等。
  ⇒ 生成器不能只按"装等 + 命中 + 属性分"排序，必须支持：① **每专精的固定覆盖件**（手工清单：这是 BIS 就算装等低）；
  ② **套装加成必须按"实际套装属性"计分**（2026-11-01 站长口径）——不是给"凑齐 2 件 +10 分"这种拍脑袋的加分：
  - 数据来源：**`dbc/ItemSet.dbc`**（本机 `x64_Debug/dbc/ItemSet.dbc` 存在，85 KB）解析出
    `setID → 成员物品[]` 与 `setID → (件数 → 加成 spellId)`；
  - 再用 `spell_template` 把该加成法术的**实际效果**折算成同一套评分（法伤/攻强/命中/急速/暴击/百分比增伤都以同口径换算），
    算出来的才是这 2/4 件的真实价值；
  - **直接技能增伤类（"+X% 某技能伤害"）要按"技能伤害占比 × 提升比例"折算**（2026-11-01 站长口径）：
    ```
    套装价值(等效 %DPS) = Σ(受影响技能的伤害占比 × 该技能提升幅度)
    例：4T6 让暗影箭/烧尽 +6%，这两个技能占总伤害 60% ⇒ 等效 3.6% 总伤害
    例：奥法 2T5 让奥冲 +20%，奥冲占 70% ⇒ 等效 14% 总伤害（所以它是"根基"）
    ```
    ⇒ 需要**每专精的技能伤害占比**：从实测日志里取（`[DUMMY]` 的 `top=` 只给次数，
    **要新增 per-spell 伤害记录**：`[DPSFSM-DMG] <bot> spell=<id> dmg=<n>`，10 秒一条 + 结束一条），
    不能拍脑袋给"这件值多少分"。
    **站长给的那张取舍表只是参考/兜底**，真正的数值以占比×提升为准；两者冲突时以计算为准、并在 `note` 里注明。
  - **机制型**（改变循环节奏、资源、形态）：无法折算成分，走覆盖清单直接钉死。
  - 只有当"套装件组合的总分 > 同槽位最优散件组合的总分"时，才选套装——即**套装与散件放在同一个分数里比**，不做特权。
  ③ 输出时记录"为什么选它"（`note` 字段），便于人工复核。

- **套装取舍清单（2026-11-01 站长给的实战口径，生成器必须照这个钉死）**：

  | 专精 | 值得凑 | 明确不凑 / 注意 |
  |---|---|---|
  | **奥法** | **2T5 是保底线**（奥冲 +20%，贯穿整个 TBC，进 T6 阶段仍保留）、4T5（P2 毕业） | **T6 是负提升**（加成加在奥术飞弹上，与奥冲流脱节）⇒ 绝不为了 T6 破坏 2T5 |
  | **鸟德** | **4T5 用到太阳井**（星火对月火/虫群目标 +10%）；后期 **4T5 + 4T6 混搭** | T6 单独不超越 4T5 |
  | **盗贼** | T4 阶段 **2T4**（切割 +3 秒，神级）；T5 之后 **4T5** | 4T5+散件比 2T4 路线约 +100 dps |
  | **猎人（兽王）** | **2T5 优先于 T6**（直到 4T6 成型）；T4 阶段用 **4D3（地穴套）** 过渡 | **T4 直接跳过**（套装差、单件也没命中暴击） |
  | **术士（暗毁）** | **4T6 必出**（暗影箭/烧尽 +6%）；4T5 有条件（要求腐蚀覆盖率高） | 覆盖不住 ⇒ 改 **2T4（肩手）+ 工程头** |
  | **元素萨** | **4T6**（2T6 ≈ 多一件饰品：15 法力/5s + 35 法爆 + 45 法伤） | **T5 清一色拉垮** |
  | **增强萨** | T6 一般（★★） | 2T6 震击省蓝价值低、4T6 只有 70 攻强 |
  | **防骑** | **4T6**（奉献 +10%，群拉核心） | — |
  | **神牧** | **4T5**（P3 仍以它为核心） | T6 平平（省蓝/强效 +5%） |
  | **惩戒骑** | — | **不凑 T6**（★★→★：愤怒之锤在循环外、回蓝有别人管） |
  | **奶德** | — | **不凑 T6**（与团本定位不符） |
  | **输出战士** | — | **不凑 4T6**（嗜血占比 10~15% ⇒ 总提升 <1%）；单件破甲尚可 |
  | **暗牧** | — | T6 收益被分散（★★★），不如属性集中的散件 |

  **实现要点**：这张表是**硬约束**，优先于"分数最优"。尤其注意**跨阶段保留**（如奥法在 138~151 档仍要穿 2 件 133 的 T5），
  所以生成器必须允许"低装等的套装件压过高装等散件"，并允许覆盖件来自更低档位。

- **装备阶段（四档，2026-11-01 按站长实机 conf 修正）** —— 代码里**已经有一套** `GearProgressionSystem`，档位以它为准，不要再自己编：

  | phase | 装等区间 | 名称（conf 注释） |
  |---|---|---|
  | 0 | **100~115** | 团本前毕业 |
  | 1 | **115~125** | P1（T4）毕业 |
  | 2 | **125~138** | P2（T5）毕业 |
  | 3 | **138~151** | P4（SWP）毕业 |

  conf 键名（`PlayerbotAIConfig.cpp → PlayerbotAIConfig` 读取）：
  - 区间：`AiPlayerbot.GearProgressionSystem.<phase>.MinItemLevel` / `.MaxItemLevel`
  - 固定件：`AiPlayerbot.GearProgressionSystem.<phase>.<cls>.<spec>.<slot> = <itemId>`（`spec` 是**职业内第几系 0..3**，`slot` 0..18）
  - 实例→阶段：`AiPlayerbot.GearProgressionSystem.InstancePhases = "mapId:phase,..."`
  ⇒ BIS 生成器要按这 4 个区间各出一套，并**直接产出上面那两类 conf 行**（不要再单独维护一张"tier"表）；
    仿真侧选哪一档 = 把对应 phase 的固定件喂给 bot。

- **写回门**：≥5% 才进 conf；一次只改一个专精；改完在下一轮 `arms` 里做同批对照。
- **并行度**：`arms` 一批 17 堆 ⇒ 每专精只能 1 臂/批；要扫参数就分批，或写 `armsfile`。


---

### 5. 迁移计划（每步独立可回退）

| 步 | 内容 | 风险 | 验收 |
|---|---|---|---|
| **S1** | `Mode` 枚举 + 旧 key 兼容映射 + schema 落地（只读校验） | 低 | 17 专精 `arms` 同参数前后 dps 差 <2% |
| **S2** | `SpecFsm` 接口（`Evaluate/Actions`）+ 2 个试点专精（frost、feral） | 中 | 试点专精三模式（Fsm/Table/Legacy）同批对照，Fsm 不低于 Legacy |
| **S3** | 逐专精迁移 17 个；`Tick<Class>` 保留为 `Legacy` 对照 | 中 | 每迁一个跑一次 `arms`，记录 delta 进 KNOWN_ISSUES §10.5x |
| **S4** | 让位协议收口 `Ownership`（`SkipEngine`/`m_fsmCastLock`/`castThisTick`/`EngineCastGuardListener` 四处合一）+ `[DECIDE]` 统一日志 | 低 | 0 dps 场景能一句话归因 |
| **S5** | 删 `Legacy` 与旧 4 键；tuner 全面接 schema | 中 | 全量回归 |

**顺序要求**：S4 必须在 S3 之前做完一半——否则迁移中出问题分不清是"状态判错"还是"引擎抢了施法"。

---

### 6. 观测口径

- `[DECIDE] owner=fsm|engine mode=fsm|table|... state=Maintain reason=...`（每 tick 一条，env `DPS_TRACE=1` 才打）
- `[DPS-EST]`：候选估值（已有）
- `[DPS-OFFTABLE] castable=`：表外候选（已有）
- `[FSM-BAIL]`：闸门驳回（已有，保持只在 L0）
- **新增必须项**：`TickPolicy`/`SpecFsm` 内部零 bail 的盲点要补——`Recover` 必须区分
  `wait-resource` / `all-candidates-failed` / `no-candidate`，否则 0 dps 只能靠猜。

---

### 7. 当前阻塞（2026-10-31 18:00）

工作树里有另一路未提交改动（6 个文件 / +884 行，`DpsPolicy.inc` 最后修改 17:44），
本文件的 S1 起所有代码步骤**必须等它落定并提交**，否则改的是同一批文件。

### 4.1 测试时长协议（2026-11-01 站长确认，**为提速**）

| 场景 | 轮数 | 单轮时长 | 判据 |
|---|---|---|---|
| **开发中快速验证** | **3 轮** | **45 秒** | 中位数非 0、无崩溃、关键日志出现（够不够格看下一档） |
| **正式对比**（进文档 / 调参前） | 5 轮 | 60 秒 | 中位数 + CV；差值要超过噪声 |
| **全专精回归** | `arms` 分批 | 45 秒 × 3 | 只判"有无回归"，不逐专精看绝对值 |

**批量方式（关键提速点）**：`arms` 一批里放 **N 个专精**（同一配置），
下一批换另一个配置 ⇒ 17 专精一轮 ≈ 5~6 分钟，而不是逐个排队（每次起跑/传送/假人就位的开销被摊薄）。
限制：**同一批里一个专精只能有一个臂**（17 堆木桩），所以只能"按配置分批"。

**基线缓存**：`mode=3` 基线不随 FSM 改动变化（除非改了策略表）⇒ 每个专精只测一次并存表，之后只测 `mode=5`。
### 4.2 Optuna 的现实边界（2026-11-01 实测结论，**重要**）

**并行 A/B 已可用**（`arms` 支持同专精多臂、各占独立木桩）：同参双臂配对差 **+1.67%**（漂移被抵消）。
**但轮间抖动没解决**：150 秒单 bot 的 sd ≈ **10.7pp**（同一 bot 同参数可跑 790 / 926 / 896）。

| 样本量 | 配对中位 95% CI 半宽 |
|---|---|
| 6 轮 × 150 秒 | **±10.9pp**（实测） |
| 15 轮 | 约 ±5pp（80% 功效） |
| 29~71 轮 | ±2.5pp |

⇒ **5% 门槛在 150 秒轮次下不可达**。实测案例：`arcane:fill_margin=400` 首批 +6.82%、第二批 +2.59%、
6 轮轮转（臂位精确抵消）配对中位 **0.9919（净效应 −0.81%）**，四种统计口径全围绕 0 ⇒ **无效应**。

**结论（2026-11-01 站长确认方向）**：
1. **只认 ≥10~12% 的效应**才写 conf；1% 级微调不做（成本 > 收益）；
2. 真正的大收益来自**结构性修复**（本轮：惩戒骑 +28.8%、增强 +44%、暗牧 +19%、元素萨崩尾消除），不是参数微调；
3. Optuna 的定位是"**粗搜索大效应区域**"，不是抠 2%；
4. 若要提高分辨率，优先**加长单轮时长**（600 秒）或**同臂多 bot**，而不是堆轮数。
---

### 5. 性能与并发（2026-11-02 站长口径）

**瓶颈事实**：bot AI 全在 **mangosd 世界线程**里跑；`BuildSnapshot` 原本每 tick 至少 4 次 `CountHostilesNear`
（`pack10` / `pack30` / `nearby` / AoE 判据），每次都要重新取 `possible targets`。
实测：**5 组（25 bot）正常**（543 图 600 秒死 2~3 次），**50 组（250 bot）崩坏**（同图 900 秒死 365 次）——
同样的 FSM、同样的代码，只是并发不同，**每组死亡率恶化约 20 倍**（决策延迟从 ~0.5s 涨到数秒 ⇒ 治疗/坦克反应不过来）。

### 5.1 目标设计
| 项 | 设计 |
|---|---|
| **敌对扫描** | **每个副本实例共享一份**（key = `mapId << 32 \| instanceId`），**300ms** 刷新；一批里第一个 bot 抢到刷新权，其余读缓存 |
| **决策粒度（站长 2026-11-02 澄清）** | **100ms 是"这段时间什么都做不了就立刻返回"**，不是"每 100ms 全量扫一遍"：<br>① **第一道（最便宜）：`s.casting \|\| HasGCD()` ⇒ 直接 return**，连快照都不建（读条/GCD 期间本来就不能出手）；<br>② 第二道：`now - lastDecision < 100` ⇒ return；<br>③ 只有 GCD 空出来时，才看缓存/建快照；缓存没过期就**复用**（300ms），过期才扫 |
| **快速返回** | 一拍"什么都放不出"（射程/CD/资源全不满足）时**直接 Decline**，不做全量快照 |
| **所有缓存统一 300ms** | 敌对列表 / `possible targets` / 目标 DoT 剩余 / 自身 buff 与形态 / 威胁值 —— **300ms 与真人反应时间同量级**（站长口径） |
| **救急例外** | 低血、敌方近身等"必须立刻反应"的检查走**独立高频轻量路径**，不受 300ms 缓存限制 |
| **日志** | `[DPSFSM-HB]` 10s → **30s**（250 bot 时 25 行/秒的 I/O 也在世界线程里） |
| **度量** | 新增 `[DPSFSM-PERF] avg_us=<n> max_us=<n> scans=<n>`（30 秒一条），用于验收"同组数下耗时是否下降" |

**2026-12-16 慢更新调用栈。** `AiUpdatePerformance.h → Scope` 在单次 AI 更新达 200 毫秒时记录 Linux 线程号、单调时钟起点、耗时和 CPU 时间。`src/mangosd/perf_spike_capture.py` 配合同目录的 systemd 单元，持续保留有界的 49 Hz CPU 和阻塞调度调用栈。它按慢更新的线程及时间窗口筛选样本，把结果以 `[BOT-AI-SLOW-STACK]` 追加进现有每日性能日志。旧二进制缺少线程号时按时间窗口关联，日志明确标出候选线程。结果携带 Build ID 和地址，可用与运行件匹配的未去符号二进制解析。未捕获样本时保留对应状态，同一时间窗内的多个样本可用于区分 CPU 热点和阻塞。

### 5.2 并行档位（实测得出，不是拍脑袋）

| 用途 | 规模 |
|---|---|
| A/B 对照 | **≤5 组**（25 bot），窗口 600~900 秒 |
| 全图回归 | 分轮次，每轮 1~2 图 × 5 组 |
| 大并发 | 只有性能优化落地并用 `[DPSFSM-PERF]` 验证后才推高 |

> 推论：**并行要"并行到不崩为止"**。50 组跑出来的数字不可用（它测的是服务器过载，不是状态机）。
---

### 6. 工作纪律（2026-11-02 站长明确要求，写死）

1. **提问轮次不跑测试**：需要澄清/讨论时，只提问、只给判断，**不要顺手跑一轮测试**。
2. **测试轮次不做额外检查**：说好跑测试就只跑测试，**结束后直接汇报结果**（数字 + 日志原文），
   不要在同一个轮次里追加诊断、翻日志、改代码。
3. 想追加检查时**单独开一轮**，并说明这一轮要查什么、为什么。
4. 汇报格式：先给结论数字（表格），再给证据（日志原文），最后给"未解决/待确认"。

### 7. 真实组队与仿真必须同一条决策路径（2026-11-08 配置分叉清理）

本轮已清理此前的执行路径分叉：仿真不再逐 bot 选择 FSM，真实组队也不再依赖配置开关；两者均进入同一生产 FSM。场景仍可提供伤害、治疗、坦克、装备和准备时长等输入，但不能改变决策引擎。

当前实现：

- `PlayerbotAI::UpdateAIInternal()` 无条件调用 `dpsfsm::Tick()`。
- `DpsFsm::ResolveMode()` 固定返回 FSM；旧 legacy / table / value 选择器、外部 tune 文件和逐 bot 覆写接口已删除。
- `SimScenario` 的 `mode` 参数被拒绝；`AiPlayerbot.SimMode` 仅控制场景注入，不选择战斗引擎。
- 合法行为差异仍来自职业/专精、治疗/坦克职责、战斗状态、目标、仇恨和资源；`priority >= 5` 的普通非精英目标继续豁免坦克仇恨启动门。

源码清理后离线回归通过；Ubuntu-20.04 WSL 构建 `mangosd` 退出码 0，产物 MD5 `9afd1a77b98aa8300fc0f4a9206d7acc`，大小 56,689,672 bytes。未运行服务器实战，未部署、未改云端配置或重启服务。

#### 7.0 当前策略收敛（2026-12-08，入口审查与已覆盖规则退役）

站长反馈旧Strategy与新FSM/遭遇策略互抢，要求整理成同一条决策链。本节修正下文历史记录对当前入口的描述；**以下区分已有隔离、本轮旧规则删除和仍待迁移的能力，不把目录里仍有旧策略等同于两套完整战斗引擎同时运行。**

当前源码事实：

- `PlayerbotAI.cpp → UpdateAI()` 进入 `ai::dpsfsm::Update()`；后者调用FSM后，只有非战斗状态且FSM未处理时才调用普通 `DoNextAction()`。因此普通战斗Decline不恢复旧Engine输出队列，不能用旧职业Trigger阈值解释当前FSM的输出。
- `FsmStrategyActions.cpp → TickRegisteredActions()` 已是Boss、Support、Autonomous三个阶段共同的旧规则桥接执行器。它保留实际挂载的Trigger/Action/Multiplier、前置与替代链的准入，以及真实Execute回执；Boss来源按`custom::boss_`识别，普通输出默认动作和continuers不由该桥执行。命令、数据包及生命周期仍走事件协议。
- `DpsFsm.cpp → BeginFrame()/TickBossStrategy()` 已维护逐帧机制检查、站位尝试、施法和持位状态；并非完全没有仲裁。`PlayerbotAI.cpp → ai::dpsfsm::Update()` 同时还有直接的遭遇/回位/生存入口，其生命周期也需要纳入收敛范围。
- 入口审查时，冰法AoE在 `TryDamageLayers() → TryThreatAllowedAoe() → TryRotationAoe()` 和 `TickFrostFsm()` 的AoE状态中重复选择。2026-12-08模块 `3116c19f` 已将其收至 `TryRotationAoe()`，并以 `aoeLayerChecked` 限制帧内选择一次；`DamageRange` 与 `RangedDamageRange()` 统一职业与夜之魇的工作距离。该会话完成离线和完整构建，本轮退役直接复用，不恢复旧15码硬拒绝，也不把构建通过当实战通过。
- `PlayerbotAI.cpp → IsTank()/IsHeal()/IsRanged()` 仍读取Strategy类型；旧Strategy既承载行为，也承载职责信息。删普通规则、退役注册、删除类文件必须分开，删除前先保留对应职责来源。旧Action/Trigger还服务非战斗、事件及支持能力，不能整目录删除。

站长补充并明确更正（2026-12-08）：**以FSM为主，发生冲突以FSM为准；Strategy只保留职责识别等确有用途的标签，具体战斗动作由FSM完成；清除已经被FSM接手和覆盖的旧规则。** 清理依据是“接手和覆盖”，不是规则曾经被接受或批准。

收敛目标：**现有FSM承担唯一自主战斗决策与调度。** Strategy保留必要职责/配置标签，已经接手的触发规则、动作选择、默认动作及重复前置/替代分支实际删除，不以调低优先级、禁用开关或长期桥接保留第二份决策。现有公共施法、寻路和移动方法继续由FSM复用；这不赋予旧Strategy独立选择和执行具体战斗动作的权限。尚未覆盖的支持能力先迁入FSM，迁完同步清除旧规则，临时桥接不作为最终完成状态。

| 能力 | 收敛归属 | 旧实现处理 |
| --- | --- | --- |
| 普通输出、AoE、治疗与坦克循环 | 对应职业FSM的一份选择 | 删除已覆盖的触发/默认动作及重复分支；必要角色标签保留 |
| Boss阶段、指定集火/控制、集合/分散/躲避 | FSM调度下的既有遭遇分发及公共机制规划 | 参数、共享函数或已有Boss目录单一归属；FSM接手后同步删除旧Boss动作规则 |
| 打断、驱散、战复 | FSM打断规划、Support参数及治疗支持阶段 | 普通职业规则已迁移并删除，种族打断退出旧战斗注册；公共执行方法复用，见7.0.2 |
| 急救及其他控制、生存能力 | 既有FSM急救与尚未迁完的受限支持桥 | 继续按真实触发、目标、时机迁移，同步删除被覆盖的旧规则 |
| 普通站位、射程纠偏、危险绕行 | 同一个最终移动请求的选点与约束 | 座位算法和危险检查保留，独立提交/取消逐项并入公共移动生命周期 |
| 姿态/变身、短准备 | 既有角色FSM和公共施法准入 | 保留已存在的形态门，避免旧前置链反向切换 |
| 跟随、拾取、喝水、复活、命令和数据包 | 非战斗Engine与现有事件协议 | 保留有效能力；跨入战斗的移动/施法仍受当前意图和公共准入约束 |

统一的关键不是给整帧加一个“大锁”。Boss先确定阶段、目标资格、位置允许范围、时限和支持权限，职业循环在这些约束内选择技能；移动占用不自动等于禁止治疗/瞬发。仅用`ownsPosition=true`整体跳过工作距离修正，会把已失效的集合点长期保留；应由Boss允许范围与实际工作距离共同选最终位置。无共同可行解时，优先保时限更急的致命机制，随后恢复其余约束，不能因低优先级要求挡住主要机制。音爆优先于点名的具体落地与证据见同目录`movement_ownership_refactor.md`。

同一帧同一互斥资源只选一个最终请求；移动与允许并行的瞬发按现有原生规则协同。跨帧交接还须核对来源、阶段/请求身份及当前路线，续行、到达持位、释放和迟到取消共用一套生命周期；只把多个执行器都命名为BossMechanic不能防止旧取消停止新路线。

迁移按以下顺序推进，每步把替代来源与退役入口一起记清：

1. 按实际入口建能力归属清单，区分“注册存在”“本轮能进入”“真正执行”；同时标出职责标签、非战斗和事件消费者。逐条记录旧规则、FSM接手符号、覆盖范围和删除位置；出现同名技能或一场未触发不等于已覆盖。静态文件清单不能冒充运行覆盖。
2. 先合并FSM内部已确认的同类决策，优先输出/AoE选择和远程工作距离；Boss与职业共用约束，保留原生射程、LOS、仇恨和控制检查。
3. 在现有 `FsmStrategyActions` 与 `BeginFrame` 上迁完尚未接手的Boss/Support/Autonomous能力和执行回执；已接手的旧规则立即清除，逐项退出依赖旧Strategy规则的桥接。FSM对同类冲突作最终决定，不再按不断扩大的字符串例外放行另一套循环。保持命令/事件协议及未迁移前置、替代链的逐层准入。
4. 将直接遭遇执行入口按职责接入既有遭遇分发，逐项统一移动/目标/施法生命周期。原生击飞、恐惧、下落等物理处理保留在原公共实现；不新写轨迹或执行器。
5. 能力已接手且非战斗/事件消费者已核对后，删除对应旧战斗注册和无引用的具体动作代码；职责标签有消费者就保留，不要求为删除标签而额外重构。确认旧规则、默认动作、前置/替代及配置挂载不能再次绕回旧行为，目录移动最后做。保留通用默认及遭遇四级递进，不要求每个Boss建模块。

后续实现验收复用 `FsmDispatchTest`、`FsmStrategyActionsTest`、`EngineStrategyTypesTest` 与既有移动/职业测试，重点验证：战斗不回落普通旧队列；Boss优先且支持能力不丢；同类请求不重复提交；旧请求结束不取消新路线；角色判定及命令、死亡/复活协议保留。涉及行为变化时再按单Boss流程取实际战斗数据。

入口审查和规划最初未改生产源码；站长随后明确“可以开始”。Boss策略会话提交并释放上述三个文件和构建树后，本会话完成以下退役，不双写其行为修复。

##### 7.0.1 已覆盖的职业输出规则退役（2026-12-08，本地实现及验证）

模块 `31634c3e` 删除九职业28个Strategy源码中的 **374处普通输出/AoE触发注册、60份默认输出函数**，以及19个头文件中的20个对应默认动作声明，共47个生产文件、1405行旧代码。434处统计包含Vanilla/TBC/WotLK条件分支，不是434个独立实战场景；本服编译与注册回归只验证TBC。没有用禁用开关保留另一份普通输出决策。

| 旧Strategy所属职业 | 删除触发/默认函数数 | FSM接手入口（`DpsFsm.cpp`） |
| --- | ---: | --- |
| 德鲁伊 | 61 / 12 | `TickDruidFsm()/TickFeralFsm()/TickBalanceFsm()/TickTankFsm()` |
| 猎人 | 24 / 3 | `TickHunterFsm()/TickHunterMaintain()` |
| 法师 | 45 / 9 | `TickFrostFsm()/TickArcaneFsm()/TickFireFsm()` |
| 圣骑士 | 61 / 6 | `TickRetFsm()/TickTankFsm()` |
| 牧师 | 30 / 3 | `TickShadowFsm()/TickShadowBeat()` |
| 盗贼 | 27 / 3 | `TickRogueFsm()/TickRogueMaintain()` |
| 萨满 | 9 / 6 | `TickShamanFsm()` |
| 术士 | 50 / 9 | `TickWarlockFsmCore()/TickWarlockDotsMaintain()` |
| 战士 | 67 / 9 | `TickWarriorFsm()/TickWarriorMaintain()/TickTankFsm()` |

AoE均复用 `TryRotationAoe()`。例如旧 `FrostMageAoeStrategy → ranged high aoe → blizzard`、`WarlockAoeStrategy → seed of corruption on attacker/rain of fire` 和各专精默认输出已实际删除，不再向桥接注册旧选择。Action、Trigger和公共施法/移动执行方法仍可被FSM、命令及非战斗消费者复用；移除旧规则不等于删除这些执行能力。

职责类型、配置名称和其他成员保持；逐文件比对确认2840个非战斗、反应及死亡注册函数原文保留。输出退役时，尚依赖旧注册提供目标、时机的打断、驱散、控制、战复、急救等规则暂留受限桥接；随后打断、驱散、战复的迁移与退役见7.0.2。自定义数据库规则未逐条核验，不能宣称全部Strategy仅剩标签或所有互抢都已消除。

验证：新增 `tests/LegacyStrategyRetirementTest.py` 提取并编译1001个真实TBC职业战斗注册函数和28份职责表达式，2049项通过；通用基类注册和世界接口为显式测试替身。注回旧暴风雪规则、破坏冰法DPS标签两项负对照均按预期失败。复用 `FsmStrategyActionsTest.py` 2289项、`FsmDispatchTest.py` 100项及 `EngineStrategyTypesTest.py` 并发职责查询回归，全部通过ASan/UBSan；调度夹具补齐新 `aoeLayerChecked` 字段并纳入逐帧清理检查。

接收前一会话正式释放后，同步全树源码，在Ubuntu-20.04 `/root/nb-build` 完整构建 `mangosd`，退出码0，MD5 **`e711d6adc650256b8d08c5812a268c5a`**。构建身份记录逐文件核对47份变更源、全树2178份生产源镜像，并确认三份Boss生产文件与 `3116c19f` 一致。既有OpenSSL链接版本警告仍存在。本轮没有重启、登录、实际开战、云端部署或push，不替代游戏验收，也不复用上一场实战宣称本次退役已通过实测。

逐条旧规则/FSM接手清单、原文保留审计、四组回归与负对照、源码身份及构建日志位于工作区 `_agent_tmp/strategy_unification_20261208/`。测试和文档不改变生产构建身份。

##### 7.0.2 打断、驱散、战复迁入FSM（2026-12-08，本地实现及验证）

站长继续要求迁移这三类支持。Boss策略会话明确释放共享支持文件和构建树后，模块 `6703aec9` 改21份生产文件，删除15份职业Strategy源码中的145条旧战斗触发注册；另将种族技能的3条打断规则移出旧战斗注册，非战斗注册保留。145条包含不同资料片条件分支；本服构建和实际注册夹具只验证TBC，不代表其他资料片完成运行验收。

| 退役来源 | 原注册数 | 唯一自主决策来源及复用能力 |
| --- | ---: | --- |
| 职业打断 | 59 | `DpsFsm.cpp → TickInterrupt()`、`TargetValue.cpp → interrupts::Select()/SpellNames()`，复用原团队分配、就绪、目标控制和原生施法检查；补入牧师沉默和战争践踏 |
| 种族打断 | 3 | 同一团队打断规划；`RacialsStrategy.cpp → InitTriggers()`仅保留非战斗的战争践踏/奥术洪流注册 |
| 友方驱散 | 66 | 非治疗职责由 `FsmSupportRules.h → SupportRules` 提供唯一能力参数；治疗职责继续由 `DpsFsm.cpp → HealTryDispel()`在救急后选择，补恢复德诅咒驱散 |
| 敌方驱散/偷取 | 5 | `DpsFsm.cpp → TryOffensiveDispel()`统一调用现有 `FindDispelEnemy()`和`TryCast()`；猎人不再单独保留一份选择 |
| 战复 | 15 | FSM参数直接调用现有 `RebirthTrigger/CastRebirthAction`，保留Boss战限制、急救优先、手动复活目标、队友尸体选择及原有接近前置 |

`FsmStrategyActions.cpp → TickRegisteredActions()`直接从FSM能力参数取得公共Trigger/Action，不再依赖是否挂载旧Cure/专精Strategy。Trigger观察仍合并，候选共用原ActionNode前置/替代、Multiplier、准入与真实Execute回执；同一轮不会先执行旧职业支持再执行一份新支持。普通旧注册不能重新注入已迁移的打断、光环驱散或战复。Boss显式规则保持优先，命令及数据包事件保持原协议；治疗先处理救急，再处理普通驱散。坦克收怪期的驱散限制及祖尔金群驱所有权保留。

德鲁伊驱散/战复的形态前置复用公共 `CastCasterFormAction`，仅FSM已批准的支持父动作可带出此前置，且不得让坦克自动脱熊；执行变形本身占用本轮动作。逃脱大师等机械效果自解控制尚属生存支持，本轮不把它误认成已迁走的光环驱散而封锁。其他急救、控制及生存规则仍有受限桥接消费者，未宣称所有Strategy都已只剩标签。

退役审计逐份重放145条规则的原文减法，15份职业文件无额外行为改动；1545个非战斗、反应、死亡注册函数原文保留，37个职业Strategy头文件与原版本一致。种族公共注册体除3处战斗排除外保持，实际注册回归核对非战斗顺序和其余种族能力完整保留。未改变 `3116c19f` 的单一AoE选择/工作距离；`DpsFsm.h`、夜之魇实现及 `0209bb8a` 四份公共施法源码保持不变，ignore64仍由公共驱散准入约束。

验证：`LegacyStrategyRetirementTest` 2033项、`FsmStrategyActionsTest` 2415项、`InterruptControlTest` 234项、`OffensiveDispelAdmissionTest` 677项、`FsmDispatchTest` 100项、`HealerTargetPriorityTest` 141项、`FsmSupportDecisionTest` 24项，共七组5624项通过。夹具提取真实注册/选择/执行包装函数，世界、目标接口和原生法术发送等仍为显式替身；不能据此声称真实战斗施法成功。注回旧支持规则、删除FSM法师驱散参数两项负对照均在编译成功后按预期触发断言失败。旧 `JanalaiFriendlyDispelTest` 引用已不存在的 `JanalaiTactics.h/AllowsFriendlyDispel`，启动前即失败，未计入通过组；本轮不为它恢复旧策略，现存收怪驱散准入由实际支持执行器回归覆盖。

全树同步后在Ubuntu-20.04 `/root/nb-build` 完整构建 `mangosd`，退出码0，最终MD5 **`860f1e6ac3eea72edde4c4d2e3299c48`**，60,611,816 bytes。核对2179份生产源的Windows/WSL规范化SHA完全一致，本轮21份生产变更与构建清单一致，六份受保护的Boss/公共施法文件未改变；既有OpenSSL链接版本警告仍存在。本轮未重启、登录、实际开战、部署或push，运行验收仍待单Boss流程。

逐条旧规则映射、原文审计、回归与负对照、源码身份和构建日志位于工作区 `_agent_tmp/fsm_support_migration_20261208/`。后续接手应复用最终产物身份，不把本轮本地编译当作新的夜之魇或摩摩尔实测。

#### 7.0 历史：FSM 与策略行为交接、能源舰微动跟随（2026-11-09，本地修改，未实战验收）

2026-11-10 21:50续轮（本地构建通过，未运行/部署）：`DpsFsm.cpp → TankRescueIntercept()/TankInterceptPending()`将远程开怪与战中救场分流；仅正在打友方玩家的接战敌人、拦截范围/LOS/技能就绪且够怒时建立限时救援意图，FSM切狂暴→拦截→普通维护恢复防御；Pickup和Taunt共用，失败回常规仇恨/接近而不射箭。`TickTankFsm()`雷霆/挫志按已接战敌人、法术真实DBC半径与3秒减益缺口维护，包含单Boss，顺劈改下一击去重入口。`HealOpeningResolve()/HealOpeningPrecast()`准备排队阶段不启动治疗预读，满血无预计伤害不空读大治疗。`GenericTriggers.cpp → InterruptSpellTrigger::IsActive()`无当前目标也扫描；`Engine.cpp → TryBossMechanicAction()`受限机制支持通道不按活跃度过滤，真实可用打断经目标/冷却/LOS/施法预检、有用性/倍率检查后允许抢占自身读条。德拉克光环危险与盗贼贴近修复记录在原躲地板节。统一WSL构建6739 exit0，二进制md5=d1410eed16183c897b195bc31e8be370，模块diff --check通过；行为效果仍待统一运行验收，不能据此声称已修复云端。


2026-11-10 追加同类反馈：战士战斗/防御姿态来回切，熊德来回变身。`DpsFsm.cpp → DeferEngineFormAction()`统一角色形态所有权：FSM内调用明确放行；原生引擎在任何地图/战斗状态下不再自行补战士姿态或德鲁伊熊/巨熊/猫/枭兽/树形态。`DeferEngineShortPreparation()`在副本与战斗早退前执行同一角色形态门；`PlayerbotAI.cpp → EngineCastGuardListener::Before()`动作层共用，替换旧姿态特例。`DruidActions.cpp → CastCasterFormAction::Execute()`补直接移除形态的执行门，战斗熊坦不被旧caster-form前置动作脱成人形；FSM内机制/恢复可有意脱形态，脱战复活路径保留。未改`DrResolveRole()`角色判定。站长澄清“副本外不还手”为自己用了stay命令，因此未据此修改野外战斗门禁。`TickTankFsm()`内部Pickup战士shoot/throw也限制为自身和目标均未进战，已接战则回落正常仇恨循环。与follow/pull、躲地板、最少移动一起统一WSL构建通过（build_feedback_batch.log，任务6713，exit 0）；未启动运行测试，未部署云端，不作为形态稳定性实测通过。


站长反馈：统一 FSM 后 Boss 战策略行为、救人有缺失；具体现场为能源舰老一/老二，Boss 小幅走动时全团跟随，并无输出。本次未读取该现场的客户端包/运行日志，不能把整场零输出归为已经复现或已证明唯一根因。

源码确认与本地变更：

- `DpsFsm.cpp → Tick()` 返回战斗所有权，内层 Decline 并不返还旧引擎施法权。原战复/职业打断/副治疗策略仍存在却被 `PlayerbotAI.cpp → EngineCastGuardListener::Before()` 和施法出口锁拦截，FSM 未完整接管。普通脱战复活没有被证明一概受此锁阻断。
- `DpsFsm.cpp → TickInner()/TryBossMechanicDecision()`：机制/支持仲裁移到治疗、会返回的仇恨 Hold、普通循环 GCD/节流之前；先停敌对读条/宠物但继续允许救急。移除机制层 SIM 登记与副本地图差异。固定 mode 在早退前初始化。
- `Engine.cpp → TryBossMechanicAction()/IsRestrictedSupportAction()`：真实挂载的 Boss 显式动作含非施法动作；其他策略仅按实际 SpellEntry 效果接打断/驱散/战复及高优先级受伤友方急救。普通治疗留 FSM；最大生命治疗急救（圣疗）可供治疗职责使用，但要求低血。不是按高 relevance 全面放行伤害。
- 同一受限执行器保留倍率、有用/可能、监听器真实 Execute 回执与触发窗口回还；前置/替代有深度、节点预算、防环及逐层重分类。匹配父目标的 reach 前置可消费一 tick；不开放伤害替代链。重复攻击当前 victim 不计机制成功，伤害候选仍经实际目标的 `AttackAction::WaitingForTankThreat()`；`priority >= 5` 普通非精英豁免沿用该原生准入。
- `PartyPositionCoordinator.h → Compute()`：坦克选择增加真实职责检查，已在近战的坦克保持原位，消除按队伍质心追逐 Boss 的反馈；普通分带/分散/击退阵型在当前站位仍满足距离带和视线时保留原位，后续禁站扇区/地形/危险区/间距仍强制处理。击退沙包不再按首个非坦成员选择，不把近战推到 32 码；远程沙包不超其职责距离带。本地 SQL230 对 19219 是 spread，对 19221 是 knockback，符合两场共用此路径的条件，但不代表已核对线上库。
- `SimScenario.cpp → StartArms()`：上一轮 `mode` 拒绝中的 continue 不推进游标，会无限添加消息；现改为分配前 return 拒绝整批请求，负对照能检出旧循环。

验证：受限 Engine 真实函数体+最小 ABI 33 例；站位真实片段几何 ABI 73 例及职责/沙包静态检查；交接真实函数/连续片段最小 ABI 869 组合、7 静态合同、3 负对照，均通过。各套测试边界不同，不累加为游戏验收数。最终 WSL `Ubuntu-20.04` `/root/nb-build` 构建 `mangosd` 退出码 0；56,723,080 bytes，MD5 `36e76c1dbedd2b11d11e0d634807a320`。存在原有格式串与 OpenSSL 版本链接警告。无安装、部署、启停、云端配置写入、commit/push。

限制：受限桥不入普通队列，不续接 continuers；非支持语义的装备/姿态等前置保守拒绝。Arena 维护迁出方案经审查会覆盖同 tick 机制移动，已撤回，维持原仲裁，不能宣称已修复独立 arena 的全部时序。尚缺能源舰两场真实战斗日志/包证据：有效射程内微动不引起全队重走、危险地板仍躲、真实输出/打断/战复/队友急救成功；当前仅为代码修改和本地验证完成。

##### 2026-11-12 射程与持续机制站位核对

- **射程口径**：术士按实际攻击目标判断可用法术射程，上限 35 码；不额外要求术士距坦克 35 码。治疗以职责坦克为日常工作锚点，距离上限 35 码，短射程治疗技能另保留 0.75 码余量。当前位置安全且可正常作战时保持，不为了恢复默认距离带移动；猎人原有射程逻辑不随本次修复改变。
- **持续机制占位**：`PartyPositionCoordinator.h → MechanicOwnsPosition()` 在同地图、同实例、机制敌人仍有效且作用于本队的条件下，持续保护躲视线、集合、贴墙等已到位位置；不能因为到达站位就让普通射程纠偏立即拉走。敌人死亡或相应施法条件结束后释放，相关特殊机制仍按各自门控处理。
- **三维边界与最少移动**：`PartyPositionCoordinator.h → FindNearestCombatPosition()`、`Compute()` 对治疗和术士启用有界三维候选检查，并在地形高度调整后重新核验距离；治疗不额外受敌方 Boss 的 35 码或对敌视线约束。特殊目标 15691、16457 的治疗距离参照最终坦克站位；术士参照实际攻击目标。通用安全位置不套用击退机制的专用最小距离。
- **FSM 仲裁**：`DpsFsm.cpp → CorrectOffensivePosition()`、`CorrectHealerWorkingPosition()` 使用中心三维距离与位移平方阈值，消除碰撞半径扣减导致的边界死区，并尊重持续机制占位。`TickInner()` 只让真正发起或持续中的急救施法抢占日常移动；急救判定失败仍允许必要的射程纠偏，避免治疗分派器持续返回占用而饿死移动。
- **验收证据**：提取 15 个生产函数或代码块，在 Ubuntu 20.04、GCC 9.4、C++17 的最小接口桩下执行，普通运行与 UBSan 均为同一组 **71 项通过、0 失败**，UBSan 标准错误为空；不能累计成 142 个独立场景。负对照分别检出取消上限、取消余量、误改猎人射程造成的退化。覆盖边界距离、地形高度变化、连续纠偏收敛、急救失败后移动、持续机制占位及实际攻击目标与 Boss 不一致等情景。
- **历史结论修正**：原报告前期 49 项中的 19 项为缺陷复现，不是修复验收；早期提出的“术士也应距坦克 35 码”已被上述实际攻击目标口径取代。曾出现的 ASan 异常退出不能作为通过证据。本组验证不替代游戏、SIM、真实寻路网格或完整技能数据集成验收。
- **原始材料**：`_agent_tmp/range_review_20261112/REPORT.md` 的修复复验部分为本节来源；同目录保留 `repair_validation.json`、`extraction_manifest.json`、`results.txt` 与 `ubsan_results.txt`。原报告保留前期复现和负对照，不删除或抹去历史。

#### 2026-11-12 补充：击晕阻止不可普通打断施法（代码与离线回归完成）

- **根因与规则**：`PlayerbotAI.cpp → IsInterruptableSpellCasting()` 原入口统一要求 `target->IsInterruptible()`，使后面的 stun 分支永远看不到不可普通打断的施法。当前先确认目标正在非近战施法/引导，再按实际效果判断：普通 interrupt/silence 仍要求可普通打断；`SPELL_AURA_MOD_STUN` 独立于该标志。只对可阻止本次施法的控制效果调用 `IsImmuneToSpell()/IsImmuneToSpellEffect()`；伤害可命中不等于击晕可命中，次要效果免疫也不能挡住有效击晕。没有改核心法术可打断或免疫规则。
- **执行闭环**：`Engine.cpp → IsStunAction()` 只允许先求值触发器以发现目标；`IsRestrictedSupportAction()/TryBossMechanicAction()` 在触发后及执行阶段重核敌对、正在施法及公共止法判定，合格击晕可沿现有就绪/LOS/施法预检抢占自身读条。没有给普通非施法控制或伤害动作扩大准入。`GenericTriggers.cpp → InterruptSpellTrigger::IsActive()` 为击晕逐个扫描附近合格施法者，最近目标免晕或不读条时仍能找到后面的目标，不依赖攻击候选集或仅可打断施法值成功命中。
- **职业入口**：制裁之锤、熊德重击、暗影之怒沿用已有打断触发；`RogueAiObjectContext.cpp/RogueStrategy.cpp` 新接肾击独立施法触发，避免脚踢触发未启动时后备肾击永远没有机会；`WarriorAiObjectContext.cpp/ProtectionWarriorStrategy.cpp` 新接震荡猛击施法触发。脚踢原优先级与后备链保留；技能未学、冷却、GCD、资源、连击点、形态、距离和视线仍由原执行校验约束。
- **验证**：基础16项、扩展生产函数/准入表达式63项、静态接线10项，共89项通过；恢复旧统一 `IsInterruptible()` 门的负对照检出17项预期失败。此轮构建 MD5 `eefbea7fbebe7aff01a3b8c5e0f908d9`，日志显示 `Built target mangosd`，有既有 NULL 算术与 OpenSSL 版本链接警告。证据：[扩展回归](../../_agent_tmp/stun_interrupt_20261112/extended_summary.log)、[构建日志](../../_agent_tmp/stun_interrupt_20261112/build.log)。后续跟随/解散批次已回归这89项，最终239项与构建 MD5 统一见阶段 I「五、统一团队生命周期与默认跟随」，不能重复累计。
- **边界**：测试执行生产函数提取与最小接口桩，不是完整 Engine 执行器或游戏/SIM实测；没有证明所有职业在实际副本中均成功晕断，尚待实际施法/免晕、资源和时序的游戏验收。

#### 7.1 历史记录：2026-11-07 云端复核（已由固定 FSM 实现取代）

> 以下是当时的运行时调查及处置记录，不是当前源码或部署建议。当前源码不再定义 `AiPlayerbot.DpsFsm` / `AiPlayerbot.DpsFsmDefaultMode`，也不提供退回旧决策引擎的配置开关；本轮未改动云端运行配置或二进制。

- 现场（只读）：`/opt/mangos/etc/aiplayerbot.conf`（二进制默认 `../etc/aiplayerbot.conf`，`SYSCONFDIR` 已核）里**没有** `AiPlayerbot.DpsFsm`；
  `PlayerbotAIConfig.cpp → Initialize()` 默认 `false` ⇒ `PlayerbotAI.cpp → UpdateAIInternal()` 的 `sPlayerbotAIConfig.dpsFsm && dpsfsm::Tick(this)` 恒假。
- 证据：本次运行 17 小时、12 个 RNDBOT + 2 个玩家账号；`[DPSFSM-HB]` / `[DPSFSM-OWN]` / 逐 bot `[DPSFSM-MODE] spec=…` / `[FSM-CAST]` **全为 0**，
  同期 `[THREAT-SWITCH]`/`[TANKOT]`/`[PRIO6]` 大量（bot 确实在打）。日志里 4 条 `[DPSFSM-IDS] … reparse` **不是**状态机在跑：
  `DpsFsm.h` 导出了 `dpsfsm::DetectSpec()`，`.切天赋` 切换后会重解析技能名；它不产生 HB/OWN。
- 结论：§7 的 `DpsFsmDefaultMode=5` 在云端**空转**；20 个 DPS 专精 + `HealCore`（含 `kHealPriestDisc`）+ 三坦克全都没上过场。
  站长报的"戒律牧不加血"同因 —— 治疗核心与戒律牧专表都在运行件 `4fa2867c…` 里（`nm` 已证符号存在），但走不到。
- 处置（2026-11-07 21:35，站长批准）：`/opt/mangos/etc/aiplayerbot.conf` 末尾追加 `AiPlayerbot.DpsFsm = 1`
  （备份 `aiplayerbot.conf.bak_dpsfsm_20261107_213502`，md5 `5e4fc876…` → `5c342460…`）；**不改代码、不换二进制**，
  等 04:05 开机后的 04:06 nightly 启动读取。验收点：逐 bot `[DPSFSM-MODE] spec=… mode=5(fsm)`、`[DPSFSM-HB]` 每 30 秒一条、
  戒律牧 `[DPSFSM-MODE] … heal=1 cfg=…`。回滚 = 删该行 + 重启（或配 `AiPlayerbot.DpsFsmDefaultMode = 0`）。
- 顺带缺口：云端 world 库**缺表 `ai_playerbot_patrol_window`**（日志反复 `query ERROR`；本地库 1678 行），且**不在任何 dev SQL 里**
  ⇒ 副本巡逻窗口数据没上云，下次部署要一起同步（不是本条的修法前置）。

#### 7.2 `summon` 静默失败：先加 `[SUMMON]` 诊断（本地已编译，**未部署**）

**2026-11-13 时序修正（取代下方活bot等待确认的现行路径，旧诊断保留历史）**：`PlayerbotAI.cpp → UpdateAI()/HandleCommands()`在所属更新线程、持续避险及反应/读条等待之前处理命令；普通 `summon`直接执行动作，保留定时命令等待及原权限/命令闸门，触发传送后停止同轮出队。`UseMeetingStoneAction.cpp → SummonAction::Teleport()`对活bot走所属线程直传，消除“发请求后下一AI轮确认”及确认时进入战斗被核心拒绝的窗口；真人保留确认请求，死亡仍走 `BotSummonRevive`准入和复活请求。召唤者/目标正在传送、无LOS落点等原拒绝条件仍存在，因此“下一次bot更新执行”不等于任意状态无条件立即成功。抽取完整Teleport及HandleCommands真实函数21例通过，恢复延后确认/恢复反应事件两个负对照均检出；未覆盖原生真人领队跨图与死亡复活竞态，构建/证据见[本轮记录](../../_agent_tmp/bot_movement_20261113/RESULT.md)。

- 云端 `AiPlayerbot.NonGmFreeSummon = 1` ⇒ 玩家喊 `summon` 时走 `SummonAction::Execute()` 的第一分支 `Teleport(requester, requester, bot)`，
  **成功和失败都不回话**（只有集合石/旅店老板分支才说 hello/Welcome）⇒ "不回话"本身分不出原因。
- 代码层静默出口（都不发请求、也不通知玩家）：`requester-teleporting`、`bot-taxi`、
  `dead-target-unsafe-cross-map`（`ai->IsSafe()` 同时排除跨 map/instance 与"正在传送中"）、`no-los-spot`、`summoner|target-teleporting`；
  另有战斗竞态：`PlayerbotAI::SendSummonRequest()` 返回 true 之后，`WorldSession::HandleSummonResponseOpcode()` 开头
  `if (!_player->IsAlive() || _player->IsInCombat()) return;` **静默丢弃**，此时直传兜底不会再跑。
- 诊断（`strategy/actions/UseMeetingStoneAction.cpp` 新增 `SummonDiag()`）：每个静默出口打一条
  `[SUMMON] bot=… req=… reqmap/reqinst/botmap/botinst botdead/botcombat/bottele phase reason`，按 (bot, phase, reason) 6 秒节流；
  成功也留 `sent-summon-request` / `sent-resurrect-request` / `direct-teleport`。
  **判据**：喊了 summon 而日志里一条 `[SUMMON]` 都没有 ⇒ 命令没到动作层（命令闸门 / 不在队伍 / 机器人不 tick），不是传送流程失败。
- 编译证据：g++-10 按构建树 flags（`MANGOSBOT_ONE`）`-fsyntax-only` **rc=0 / 0 error / 0 warning**；
  全量 `make -j16 mangosd` **MAKE_RC=0、`[100%] Built target mangosd`**，FULL_MD5 `36544c1b1f6800cfed2d2434c11497f5`、
  strip 后 `d1a452f52b8717b65c819fc7707ee644`（48,082,608 B）—— 只装到本地 `/root/mangosd_pb8_all`；**未部署、云端二进制未动**。
  本次全量构建同时带进了别的在写文件（同步统计 changed=2：`aiplayerbot.conf.dist.in.tbc`、`DungeonRouteActions.cpp`），属当前工作区快照。

---

#### 7.3 集合石召唤门：机器人补第二参与者（2026-11-16，本地编译通过，**未实战**）

需求：站长点集合石选好目标后，旁边机器人要像玩家一样补点召唤门，否则只有一名真人时仪式永远停在 1/2。

源码事实（本地库 `gameobject_template` 179944 / `spell_template` 23598）：门 entry 179944 是 `GAMEOBJECT_TYPE_SUMMONING_RITUAL`（data0 `reqParticipants=2`、data1 spellId=7720、data6 `castersGrouped=1`）；集合石自身走 spell 23598（Effect 50 TRANS_DOOR，AttributesEx 含 channeled），在施法者脚下生成该门并保持引导。核心 `GameObject::Use()` 的 type 18 分支只接受“发起者仍在 `CURRENT_CHANNELED_SPELL`、点门者与其同队”的第二个参与者。

实现：`UseMeetingStoneAction.cpp → MeetingStonePortalTrigger::IsActive()` 先按“本队同图成员正在引导 23598”预筛（没有仪式就不扫格子），再用缓存值 `nearest game objects no los::179944` 找门，并只让最近的可执行机器人响应（`IsNearestPortalHelper()`：存活/脱战/未传送；stay 且够不着门者跳过；平局按 GUID）；`UseMeetingStonePortalAction::Execute()` 靠近后发送 `CMSG_GAMEOBJ_USE`，成功留一条 `[SUMMON] … phase=portal reason=clicked`。注册在 `WorldPacketActionContext`、`TriggerContext` 与 `WorldPacketHandlerStrategy` 的 default 非战斗触发。

范围与限制：机器人只补“第二参与者”，不代替真人点集合石发起仪式；召唤目标仍是真人选中的队伍成员，完成与否由核心 ritual 与客户端接受决定。WSL `Ubuntu-20.04` `/root/nb-build` 增量构建 `mangosd` exit 0（仅既有 OpenSSL 链接警告）；未启动服务器、未部署、未做游戏内实测，需站长在真实集合石旁验收（日志见 `phase=portal reason=clicked`）。

### 2026-12-24 非战斗动作与分散配置刷新

云端旧版本当天 01:03 至 02:23，38 次机器人更新达到 200 毫秒。其中玛瑟里顿 31 次，分布在 01:44:10–01:44:30 和 01:58:41–01:59:43。累计更新 36.456 秒，线程 CPU 35.985 秒，旧 tail_us 36.364 秒，单次最大 3.346 秒。累计值不能作为全服停顿时间。position_route_attempts 均为零，该指标只统计站位路线。该时段无慢更新调用栈，不能将整段耗时归给跳跃。

- MovementActions.cpp → JumpAction::Execute() 自动跟随、追击只从当前位置或步行路线尝试跳跃，省去最多 499 次随机取点。显式请求与指定位置跳跃仍可搜索路线外的起跳点。团本跟随保留原先的限制。
- EncounterSpread.cpp → Profiles() 首次加载仍串行，此后由触发刷新的线程读库，其他线程可读取已发布的配置。查询失败保留旧值，下一周期重试。SpreadGeometry.h → ValidRule() 接受恰好 1 码的安全余量。馆长本地角色库的实际连锁距离和最小间隔均为 10，载入后间隔 11，原先因严格大于 11 被拒。未修改数据库。
- AiUpdatePerformance.h → Scope 和 PlayerbotAI.cpp → 决策阶段将动作引擎、收尾和跳跃耗时分开记录。jump_us 独立累计，退出时恢复上层计时。对比旧 tail_us 须结合 engine_us、finish_us 和跳跃触发阶段。World.cpp → Update() 保留原有总项。bot_ai 与 bot_sessions 是 bots 子项，before_results、sql_callbacks 和 after_results 是 services 子项，统计时不要重复求和。
- 离线抽取分支测试覆盖分散阈值、单线程刷新期间的 10000 次读取、失败恢复、自动和手动跳跃入口以及嵌套分段计时。实际慢帧变化待上线后按相同场景比较。
