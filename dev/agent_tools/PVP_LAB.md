# Nmangos TBC PvP 实验台

## 现在可以运行

在仓库根目录：

```powershell
python -B dev/agent_tools/pvp_lab.py preflight
python -B dev/agent_tools/pvp_lab.py provision
python -B dev/agent_tools/pvp_lab.py seed-static
python -B dev/agent_tools/pvp_lab.py start
python -B dev/agent_tools/pvp_fixtures.py --out ../_agent_tmp/pvp_lab_v1/fixtures.json
python -B -m unittest discover -s dev/agent_tools -p test_pvp_lab.py
```

只运行一次 `provision`。它从指定、本机 MySQL 的 TBC 源库复制世界表，账号和角色库只克隆结构与版本行；使用独立的库、`_agent_tmp/pvp_lab_v1`、日志和二进制副本，拒绝覆盖已有实验库，不写原库。运行时配置内含本地凭据，不能提交或共享。`seed-static` 只在空表拷贝白名单里的派生缓存、文本和名字字典，不导入玩家角色或记录。`start` 强制核对实验库与 loopback 的 13724/18086，拒绝启动占用的端口。

`preflight` 检查真实 DBC、地图、vmap 和 mmap 资产；三个实例场地使用各自的原生出生点。古拉巴什是开放地图上的对照，不是第四张原生竞技场。清单中的 `reference_xyz_not_spawn` 只是入口参考，进场前仍须在游戏核心确认环形可走面、两侧起点和禁止上看台的边界。

`pvp_fixtures.py` 用 TBC `Talent.dbc` 核对满级 61 点的预设、先决天赋和关键技能，校验隔离世界库里的 S1 主件、武器、解控饰品。固定赛季预算和每职业种族，缺少的散件、附魔、宝石暂未冻结，**不是完整平衡测试装**。四图、11 阵容、对手、镜像和交换出生边的任务清单只是计划，所有任务都标为未打；不能当作战斗数据或胜率。古拉巴什数据单列。

## 实战接入和训练顺序

1. 在实验库创建专用角色；用核心正常角色/天赋/装备接口把夹具应用到角色，不复用线上角色。独立实现并验证原生开门/退出、四人重置（位置、生命、资源、技能冷却、光环、递减、宠物）、胜负/超时和失败归因；确认一场实战有效再扩跑。不要用私服之外的客户端，也不用联网大语言模型来执行高频动作。
2. 给教师 RL 只喂玩家可见状态与服务端合法动作；留遮挡、距离和短时间历史，不给隐藏冷却或隐身位置。固定地图与对手分割、多个随机种子、对手历史快照和旧策略基线。胜负为主，超时、寻路失败、后端失败分别记录。先验证教师有没有超过旧脚本、有没有绕开对局目标，再蒸馏。
3. 每个真实对局单独存 JSONL：首行 `match`（v1、live、四人分组、地图、夹具、服务端和策略哈希）；中间 `decision`（agent、tick、obs.self/visible/geometry、legal、chosen、execution、可选 teacher_logits）；末行 `result`。动作必须在合法列表内且应区分选择与核心实际执行。用 `pvp_trace.py` 校验；它不会产生训练数据，合成回放不能标记为真实对局。
4. 用同一批教师轨迹做两条对照：更小的网络（能拿到教师分数时可学软分布）和可导出普通 C++ 的浅决策树/状态机。规则只做意图挑选，核心继续把关技能与动作。用没参与拟合的地图/阵容/对手、配对换边胜率和 p95 决策开销比较，不靠动作一致率单独验收；性能差异的样本不足就不下结论。
## 教师训练器与纳格兰原生桥接

`pvp_teacher.py status` 和 `train` 只连接本机 `127.0.0.1:18087`，不会回退到外服或假环境。无对应二进制哈希的原生驱动时直接停止；无有效对局时不产出权重。训练器使用 CPU PyTorch、合法动作掩码、共享演员/价值网络和四人的真实轨迹。每个成功批次保留独立的教师轨迹、模型分数和核心执行确认。它不负责联系外服。

驱动在自己控制的实验服地图线程上实现 JSONL：

- `hello`：返回 `ok:true`、`protocol:1`、`native:true`、`isolated:true`、`build_sha256`（实验世界进程二进制）、`features`、`actions`、`supported_maps`。特征和动作顺序固定。
- `reset`：接受一条夹具任务；检查四人完成清场、重新应用夹具、双方入场与开门，再返回 `fresh:true`、`job_identity`（夹具 ID、地图 key、地图 ID、种子、A/B 队 Key）、独立 `episode` token 和新快照。
- 非终态快照返回 `terminal:false`、`tick` 和四个 `agents`（A0、A1、B0、B1）。每人返回归一化 `features`、布尔 `legal`，以及公开视角的 `observation`（self、visible、geometry）。即使不能操作也需要合法的等待动作。遮挡和隐身遵守原生规则。
- `step`：按同一原生地图线程的决策 tick 校验 A0/B0/A1/B1 的动作，执行或明确拒绝。返回下一快照及每人的 `execution`（applied / rejected_state_changed / not_executed）。终态返回 `terminal:true`、`reason`（win / draw / timeout / path_failure / backend_failure）、`winner`（A/B 或 null）。客户端不能伪造胜负或强制非法施法。

完成实际桥接后，先在本地打出且校验一场完整的真实 2v2，再执行 `python -B dev/agent_tools/pvp_teacher.py train --iterations 4 --rollouts 4`。第一个固定留出种子 401 不参加训练，这不等于已经完成泛化评估。
### 纳格兰试点

PlayerBots 的 PvPLabNagrand.h 通过现有 SimScenario::Update 接入。仅隔离服的 AiPlayerbot.SimMode = 1、WorldServerPort = 18086、BindIP = "127.0.0.1" 和本地 NMPVP_LAB_MAILBOX 同时成立才处理请求。启动时把实验二进制 SHA-256 放在 NMPVP_LAB_BINARY_SHA，和 lab.json 一起验证。不要为正式服设置这些开关。

试点白名单只接受实验账号 PVPLAB0 下的冰法、武器战和两名戒律牧，全部使用 TBC 70 级天赋和同档 S1 基础装备。一次只打一个原生实例。账号/角色清单仅放实验运行目录；若有额外的测试候选，native_roster.json 用 {"guids":[...]} 明确固定 A0/A1/B0/B1，再由数据库校验归属和职业。不把临时角色数据提交至 Git。

启动世界服后，python -B dev/agent_tools/pvp_native_driver.py serve 启动本机适配器，再用 pvp_teacher.py status 核对原生握手；检查通过才可开一场 train --iterations 1 --rollouts 1。后续从同一已验证二进制上的本地权重恢复用 --resume。策略先选择是否让旧 AI 执行或请求几个职业动作；不能从单场探针推断模型强度。
### 古拉巴什内场 1v1 基线（不启动强化学习）

隔离世界进程单独设定 NMPVP_LAB_MAILBOX 指向实验目录下的 duel_mailbox，不要共用 2v2 的 native_mailbox。待 world 和专用 Bot 上线后运行：
    python -B dev/agent_tools/pvp_duel_probe.py --lab D:\Game\cmangos\_agent_tmp\pvp_lab_v1

取固定名单中 A0 冰法和 B0 武器战，在地图 0 的可决斗内场核对地面与视线。倒计时走原生决斗接口。开场与重新接敌都由 Bot 决斗策略完成，测试脚本不代选目标或施法。隔离服可启用 DisableActivityPriorities 和 DisableBotOptimizations，避免无人旁观时降频；不修改正式服。仅原生 DUEL_WON 事件算胜负；超时、逃离、读不到结束事件都不得计成击败，也不输出训练轨迹或权重。这是链路测试，不是职业强度结论。

本地冰法基线允许安全读寒冰箭，近身压力下改用冰枪。施法走 Bot 正常接口和核心判定，不注入伤害，不修改胜负；这不是强化学习策略。无限消耗品沿用隔离服配置，跑结果时注明是否开启。

### 古拉巴什独立训练接口（实验版）

通过同一个隔离 world 的专用 duel_mailbox 启动，不共用纳格兰桥接：

    python -B dev/agent_tools/pvp_duel_train.py --lab D:\Game\cmangos\_agent_tmp\pvp_lab_v1 --mailbox D:\Game\cmangos\_agent_tmp\pvp_lab_v1\duel_mailbox --episodes 1 --seed 42

冰法动态枚举已学的主动法师法术各等级，按原生目标类型生成施法动作；被动、传送、造物不作为决斗动作。当前不包含物品按钮、宠物指令或种族技能。移动为等待、停步、趋近、后退、两侧移步、转向。每次动作受对局、视线、地图、技能限制和核心施法／寻路检查；读条期要主动选择打断，移动不能隐式打断。武器战仍用原规则策略。无限消耗品沿用隔离服设置。

每个对局保存 JSONL（状态、合法动作、选择、原生执行反馈和结果）。首轮策略梯度仅使用有原生击败结果、真实施法、移动和对手掉血的对局；超时或中断不计胜负，也不更新权重。只有完成更新才生成 policy.pt。一个完成对局只能验证采样和更新流水线，不是胜率或职业强度证据。

首局若超时但动作链路已验证，可使用 --aux-from 指向本地 episode-000.jsonl，按短窗口伤害交换做一次辅助更新。只接受首个未更新策略生成的真对局，输出 policy-auxiliary.pt；不推定输赢、不作为胜率成绩。胜负训练仍要求原生击败。

### 无人值守续训

沿用同一个隔离决斗进程和专用 mailbox。跑一轮恢复权重、再做模型/规则对照：

    python -B dev/agent_tools/pvp_duel_train.py --lab D:\Game\cmangos\_agent_tmp\pvp_lab_v1 --mailbox D:\Game\cmangos\_agent_tmp\pvp_lab_v1\duel_mailbox --unattended --episodes 1 --check-every 1

不指定 --resume 时优先恢复最近 policy-latest.pt，没有时才选最近辅助权重；--fresh 才明确从头开始。每局原子保存模型及优化器、随机数状态和计数器。12/16/22 码标称起手距离轮换训练，14/20/24 码不进训练集，仅让当前权重和规则冰法各打一局，保持对手、装备、起点及无限消耗品一致，交替测试顺序，评测不更新权重。报表分别列原生胜负、超时、无效、辅助更新；伤害对照用共同采样的最低敌方血量，不用不同频率累计损血量冒充可比指标。默认每 10 局对照，连续 3 局无有效伤害或结果自动停；总局数由 --episodes 限制。

### 轻量训练服

仅在本机 18086 隔离服启用环境变量 NMPVP_LAB_LEAN=1（仍需原有 SimMode 与专用 mailbox）。启动时跳过漫游传送缓存和 Bot 命令监听；地图地面、碰撞、寻路、施法、冷却和胜负判定均不缩减。低资源模式仅用于固定场地，不适合一般随机 Bot 漫游。带 step_observation 功能的 world 合并动作回执与下一帧观察，保留原生战斗时间；旧 world 则回退为单独拉取。不要调快世界钟：真实秒数驱动多个 Bot 决策和冷却。

## Offline fast screening (Frost vs Arms, Gurubashi)

Historical approximation only; use the native-runner route below for trustworthy PvP iteration.

Use a completed native 1v1 trace to seed health for the two pinned actors. The
offline program reads only that input file and runs independent in-memory matches.
It does not need MySQL, auth/world processes, client files, DBCs, or network access.
Every decision advances 250 ms of simulated time without sleeping. For example:

    python -B dev/agent_tools/pvp_duel_offline.py --trace PATH_TO_NATIVE_EPISODE.jsonl --output offline-report.json --workers 2

The CLI searches eight policy thresholds (cross-entropy method). Workers evaluate
candidates in parallel with matched seeds; selection never reads the 48 holdout
seeds. The report includes paired holdout scores and outcomes, simulated time and
wall time. Run the same seed with `--workers 1` to check serial/parallel consistency.
Unlimited inventory with approximate cooldown-limited items is on by default;
`--no-items` is a separate condition. No native checkpoints are modified.

The arena is an approximate unobstructed disk. Only starting HP is sourced from
the trace; damage, range, costs, cooldowns, durations, recovery, and opponent
behavior are simplified hypotheses. The action subset is cast/hold, move,
Frostbolt, Ice Lance, Frost Nova, Blink, Ice Barrier, and Ice Block. There is no
native spell-data parity, pet, proc, DR, reflect, or detailed terrain. The offline
result is not a live win rate or a deployable checkpoint. Next: calibrate with
attributed spell/cooldown/damage events, then compare selected and baseline on
the isolated native fixture at matching starting distances and item settings.

## 原生战斗子集原型（2026-12-31）

本节更新原先的运行器计划。已有独立 C++ 进程，仍未通过隔离服逐事件对照。上面的 Python 筛选实验不参与本流程。

### 生成与运行

在仓库根目录执行。只有导出需要 Python、PyMySQL、隔离库和客户端 DBC。只读事务读取已保存状态，在线角色当前血蓝、姿态和位置可能不同。更改参战角色、技能、物品或姿态后重新导出。仅调整脚本优先级无需导出。

```powershell
python dev/agent_tools/pvp_snapshot.py ../_agent_tmp/pvp_lab_v1 dev/agent_tools/gurubashi.json ../_agent_tmp/pvp-sub.json
```

在 VS 2022 x64 开发者命令提示符构建。输出放在仓库外。

```bat
cl /std:c++17 /O2 /DNDEBUG /MT /EHsc /utf-8 /Isrc/game /Isrc/shared /Isrc/modules/PlayerBots /Idep dev/agent_tools/pvp_duel.cpp /Fo..\_agent_tmp\pvp_duel.obj /Fe..\_agent_tmp\pvp_duel.exe
..\_agent_tmp\pvp_duel.exe ..\_agent_tmp\pvp-sub.json dev\agent_tools\gurubashi.json 10 42 ..\_agent_tmp\first.csv
```

Linux 使用相同输入。以下命令假设临时目录已存在。

```sh
g++ -std=c++17 -O2 -DNDEBUG -Isrc/game -Isrc/shared -Idep dev/agent_tools/pvp_duel.cpp -o ../_agent_tmp/pvp_duel
g++ -std=c++17 -O2 -DNDEBUG -Isrc/game -Isrc/shared dev/agent_tools/test_combat_subset.cpp -o ../_agent_tmp/test_subset
../_agent_tmp/test_subset
../_agent_tmp/pvp_duel ../_agent_tmp/pvp-sub.json dev/agent_tools/gurubashi.json 10 42 ../_agent_tmp/first.csv
python3 dev/agent_tools/check_pvp_subset.py ../_agent_tmp/pvp_duel ../_agent_tmp/pvp-sub.json dev/agent_tools/gurubashi.json
```

Windows 便携包将 run_pvp.cmd、pvp_duel.exe、pvp-sub.json、gurubashi.json 放在同一目录。双击批处理生成 results.jsonl 和 first.csv。每局种子为起始值加局序号（从 0 开始）。输出 hp 顺序与 actors 一致，winner_guid 为 0 表示 180 秒超时，程序退出码 2 表示有超时。末行统计批次墙钟时间与完成局数每秒，包括局内重置和可选首局轨迹写入，不含启动、解析及结果打印。短批次抖动大。

### 模型边界

- pvp_snapshot.py → export() 只取脚本指定的已学技能、主动姿态、天赋和被动、穿戴与选定物品、附魔、持久宠物和召唤模板，递归追踪 EffectTriggerSpell、附魔和宠物初始技能。仅保存所需 DBC 行。未解析脚本隐式依赖、所有套装奖励和通用宠物法术列表。地图只核验古拉巴什位置与单块地图文件摘要，运行时使用保存坐标所在的平面，不读取高度、碰撞或导航网格。
- pvp_duel.cpp → profile() 将角色映射为资源、主手、护甲和可选动作。技能 ID、职业选择、姿态和脚本顺序位于场景文件。每 50 ms 按行尝试动作，actor 是从 0 开始的下标。cast 和 interrupt 取技能 ID，heal 取物品 ID 及血量百分比，swing 使用主手，chase 直线接近，chase_if_empty 在法力不足以施放任一法术时接近。只支持法力和怒气，新增技能须检查效果及特殊脚本。每局重建局内对象和时钟，快照解析一次。一次只运行一局，不能在线程间并发使用全局模拟时钟。
- CombatCooldowns.h → Ready()、StartGCD() 和 CooldownContainer 复用技能、类别及 GCD。CombatMath.h → RollEffect()、RollWeapon()、ArmorDamage()、TickAura()、Level()、Increment()、AuraStack()、Diminish() 与 CombatRage.h → Rage() 由真服和独立程序共同调用。递减单测覆盖 15 秒边界、叠层和免疫，本场只处理主动定身组。
- 尚未运行完整 Spell、Unit、PlayerBots 更新链。生命上限以起始存档值代替，缺少派生属性、攻击和法术强度、天赋与附魔修正、命中暴击、吸收抵抗、触发、宠物 AI、破控逻辑和完整光环叠加。只使用基础读条、直线弹道、简化打断锁系、平面追击、固定近战距离。随机源为独立 mt19937。药水有限量，验证数量、使用触发、等级和冷却覆盖，缺完整原服物品条件和事件冷却，不开放无限使用。
- 首轮快照含 80 条技能、15 种物品、15 条附魔和水元素初始技能。WSL 隔离网络首局无网络系统调用。Windows 和 Linux 各十局结果一致，首局事件一致。该证据只说明可复现。PvPLabNagrand.h → Step() 只接收法师动作，决策间隔至少 250 ms，真服起始距离至少 10 码，已保存坐标相距约 7.6 码。待真服能固定双方初态、种子、动作及记录完整事件后，对齐施法返回码、GCD、类别、光环、递减、伤害和位置。此前不作真服胜率、正式吞吐或策略训练结论。

### Windows 局域网验证节点

PvPWorker.cs 是一次性配对的前台进程。只接受固定包内的 pvp_duel.exe 和两份固定 JSON，任务字段限于编号、局数（1 至 1000）和起始种子。每次运行前核验三个文件的摘要，不下载可执行程序，不支持远程命令或自启动。关窗口停止领取任务。配对从打包时起有效 24 小时，过期后需另建目录打包。网络只用于调度和回传，战斗子进程仍独立运行。当前仅能做子集验证，尚未接入策略训练。

调度端使用 Python 标准库和 Windows .NET Framework 编译器。以下在仓库根目录执行，变量指向新建的私有临时目录、便携包目录、本机局域网 IPv4、对方 IPv4 和 Windows 机器名。

```powershell
$tool = 'dev/agent_tools/pvp_lan.py'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /optimize+ /r:System.Web.Extensions.dll "/out:$root\PvP-Worker.exe" (Resolve-Path dev/agent_tools/PvPWorker.cs).Path
python -B $tool $root package $bundle $hostIp $peerIp $computer
python -B $tool $root queue 10 42
python -B $tool $root serve
```

只把临时目录下的 PvP-Worker.zip 交给指定机器，解压至可写目录并启动 PvP-Worker.exe。包和 config.json 含临时密钥，不提交或公开分享。使用可信专用局域网，调度仅绑定指定地址 TCP 18461，校验对端地址、机器名、消息签名和响应随机数。流量未加密。没有为主机改动系统防火墙。status.json 记录最后报到时间和待执行任务，任务编号对应的 JSON 保存回执和运行统计。收到回执后可用 queue 下发下一批。向调度目录写入名为 stop 的文件停止接单。若配对文件丢失或泄露，停用该目录并重新配对。

### 2026-12-31 双边脚本对照进度

此前关于 Step() 仅控制法师的结论仍适用于原训练入口。新增的隔离服 duel_parity_start 和 duel_parity_observe 独立控制两名实验角色。训练入口未放开。所有后续 PvP 编译、实战、重放与训练均放在 Z7-RA5，本机只做编辑、轻量调度和结果核对，不在本机或本机 WSL 启动作业。

- gurubashi_parity.json 的每个动作依次指定相对毫秒、角色下标和技能 ID。零代表沿用原有 Destination() 向目标前进 4 码，执行使用 BotMovement.h → MoveTo()。每条命令只发一次。记录实际发起时间和返回码。
- PvPParity.h → Snapshot() 读取开战时的血蓝、实际装备、姿态、护甲、速度、武器伤害和技能修正，预先枚举直接魔法伤害的普通命中值。pvp_parity.py → join() 只把开战前的属性合入快照，不回填战斗结果。PlayerSpellTiming.h 与真服共用 GCD 和冷却修正，CombatProjectile.h → FlightMs() 共用飞行延时。未同步完整 RNG、命中、暴击、抵抗、触发、吸收、动态光环与自动攻击。
- 首场 11 个动作、68 个样本。原生冰箭读条 2500 ms，冰霜新星类别冷却 21000 ms。收取时遇到异步错误，最终从已完成的邮箱回执收回同一场数据。两次冰霜新星返回 92，需核对以自身为中心的目标选择。不能把该场视为已通过验证。
- 在指定隔离环境使用 pvp_parity.py capture 输出目录 隔离目录。若已完成的最终回执仍在邮箱，recover 输出目录 邮箱目录 只读补收。独立程序参数为 fixture.json script.json --replay 42 output.json。compare 输出目录 远端回执文件 核对输入摘要、施法接受状态、观测到的冷却和光环时间、掉血与终点。首版报告始终标记为诊断，原服观测间隔和随机流尚未对齐。

#### 对照回执监督（2026-12-31）

调度端可用 `pvp_lan.py <配对目录> serve --parity-dir <本场目录>` 接收已配对的远端重放。启动时核验程序、快照及脚本摘要，参加对照的原服二进制标识与开战属性必须匹配。旧版运行端的 status.json 只表示在线。只有本次重放回执 parity_remote.json 到达且输入匹配时，才在本场目录生成 comparison.json。重复的相同结果允许确认，冲突回执拒收。后一场使用新的目录和清单。

窗口按动作序号对齐，起点为双方各自动作下达后的同帧观测，终点为下一次动作后的观测，最后一个窗口止于记录结束。各个窗口同时保存两侧的时间边界。net_hp、net_power 分别记录窗口内的血量和资源净变化，顺序为真服、子集。一个窗口可能包含多个伤害事件、回复或下一条瞬发动作，不能据此断言单个技能的伤害。计时器缺失与观测值为零分开记录。当前真服样本最大间隔 909 ms，不能证明逐帧一致性。自动对照不会启动本机战斗或自动开放训练。

#### 首场远端回放对照（2026-12-31）

Windows PowerShell 5.1 将 Get-Content -Raw 的附加属性一起序列化，导致请求超过 256000 字节。发送时用 `replay=[string](Get-Content -Raw -LiteralPath '.\parity_output.json')`，再对最终请求体签名。首场从共享目录补收，核对配对配置、启动脚本、程序、快照、操作脚本与输出文件，保留来源 smb。回放从 0 到 19300 ms 共 387 帧。

- 两次移动和九次施法中，接受或拒绝共 10 项相同。7500 ms 冰霜新星在真服返回 92（超出范围），子集成功并施加 8000 ms 定身。15000 ms 双方均拒绝，但真服仍返回 92，子集为冷却中。核对施法目标后才能重测。
- 拳击类别冷却均为 10000 ms。真服和子集观测到的初始 GCD 分别为 1499、1500 ms。冰箭减速总时长均为 12000 ms，首次观测的剩余时长分别为 11295、12000 ms。终点距离误差均小于 0.002 码。子集法师少 42 血，战士少 12 血，期间血量变化不同，真服战士另有一次回复 85。
- pvp_parity.py → unexpected_spell_timers() 分别记录双方开战快照中技能冷却为零却出现独立倒计时的观测，保留类别冷却与原始数值。首场子集两项类别冷却共 412 个观测把空时间点与模拟时钟之差缩窄为有符号 32 位数后溢出。pvp_duel.cpp → sample() 修正待双端回归。核对全部帧仅这些错误的独立计时读数归零，并确认其他观测和施法判定保持不变。

#### 施法目标与拒绝原因（2026-12-31）

首场中有三次双方同时拒绝。6050 ms 与 11500 ms 真服均返回 63，子集分别报告 GCD 和打断锁定。15000 ms 真服返回 92，子集报告冷却。pvp_parity.py → decision_report() 保留双方原始结果，把共同拒绝单独列为原因未核实。新记录中的 caster_area 表示本次脚本使用以施法者为中心的范围技能，target_guid 记录传入 CastSpell 的单位。对照检查目标与开战技能资料是否相符。该值不代表最终命中对象。首场缺失目标字段，保持原样。隔离服目标选择修正尚待编译和实测，旧训练入口未改。

#### 直接伤害对照与远程构建（2026-12-31）

pvp_parity.py → damage_report() 以来源、目标和技能分组，分别保留两边的时间与伤害。同一技能的多次命中按原始顺序保留。原服伤害包另记暴击、吸收、抵抗和格挡。生命值净变化仍按各自观测窗口计算。缺少事件流的历史场次标记 unobserved，缓冲区溢出标记 truncated。recorded 只表示存在该观测流且没有报告截断，不能据此判定某个未记录的施法必然未命中。当前首场双方都缺少直接伤害流，无法用它判断末次冰枪是否暴击。已核对旧报告各项不变与合成事件分组。原服和子集新版采集端尚待编译与实测。

远端前台构建队列仅处理签名清单列出的独立 C++ 目标、快照和脚本，执行种子 42 的双人重放。不会启动隔离服、训练或通用远程命令。每个任务使用独立目录。ready 表示输入已发出，started 表示远端已领取，finished 仍需核对产物与对照报告，failed.txt 保存失败原因。若缺少 Ubuntu-20.04，查看 build.log 并将 Linux 验证记为待完成。不要用共享目录可访问或旧运行器的心跳代替本次执行回执。

#### 2026-12-31 更新，Z7-RA5 离线交叉训练

本节替代上文“训练未启用”和“直接伤害采集待编译”的状态。旧的 Python 战斗实验不参与。隔离真服负责导出开局属性和机制表、产生诊断回放。训练进程只接收只读快照与动作清单，使用独立的 C++ 可执行文件。每局重建内存状态，游戏时钟每步推进 50 ms。没有外部时钟等待，不需要 MySQL、登录服或世界服。只有隔离真服导出阶段依赖实验数据库和地图文件。

- `pvp_catalog.py → generate()` 在实验库读取 PvP 预设并核验 70 级天赋点数、阶层、前置、本服 S1 主件、武器、种族和阵营限制。9 职业 64 套预设可进入后续核对，1.5 有多解、2.6 无合法解。盗贼 4.13 与 4.12 实际天赋、装备相同。保留两个名称，调度时去重后共有 63 套不同配置、1,722 对不同职业的无序组合。装备只覆盖已列槽位，未补齐散件、宝石、附魔和宠物。含 13 个道具和 16 条法术资料，不代表已接全。目录不会被对局运行器整份加载。
- `pvp_parity.py → capture()` 保存原服脚本和快照。启用 `NMPVP_LAB_EXPORT` 会额外在隔离决斗中切换三姿态，记录每次实际保留的怒气上限、类别冷却和姿态下的属性与技能许可，恢复起始姿态和怒气。此操作会影响开局的姿态冷却。无此变量的常规对照不切换姿态。训练要使用含 forms 和 floor 的导出件。
- `PvPLabNagrand.h → UpdateParity()` 在古拉巴什中心半径 25 码内取 0.5 码网格高度，另用双方碰撞高度在 2 码格上查询原生视线。7,845 个有效高度点，489 个视线节点。当时无一条射线被挡住。边缘取最近采样高度，场地内移动复用直线段插值，缺少完整寻路、胶囊碰撞和有掩体实测。不能把此场景计为已学会卡视野。
- `PvPParity.h → Snapshot()` 读取实战天赋、属性、武器熟练度和物品可用性。工程固定 375。空包能否使用由 `UseItemAction.cpp → RequiresItemToUse()` 决定。两种手雷共享类别 24，动作决策时取目标所在点，命中按延迟后的位置和作用半径判断。移动目标、打断和道具冷却仍需分别做原服脚本对照。未接入装置故障、装备切换及所有饰品。
- `pvp_subset_train.py → train()` 用专家动作清单做两轮交替最优响应搜索，按双方对战胜局数、剩余血量差排序。只改候选策略的优先级、距离、血量阈值和道具选择。原始专家策略保留在 `gurubashi.json`，输出不会自动用于正式角色。训练种子与留出种子分离，四个对照组合共用同一组 4096 个留出种子。固定出生位置和出手顺序，不外推到其他场地、阵容和真人。严格区分离线表现与真服战绩。

在 Z7-RA5 的独立目录执行。参数依次为子集程序、已导出快照、场景、全新的输出目录。

```powershell
python -B pvp_subset_train.py .\pvp_duel.exe .\fixture.json .\gurubashi.json .\trial01
```

**专家知识与实际接入范围**

[冰法](https://www.icy-veins.com/tbc-classic/frost-mage-pvp-guide)采用控制与走位换取输出窗口。冻结命中和普通减速分开，未接水元素、急冷、冰箱等完整技能组。[武器战](https://www.icy-veins.com/tbc-classic/arms-warrior-pvp-guide)贴身断筋，狂暴姿态打断，低血量采用防御姿态。主实验仍使用最早冻结的 28298 双手斧，但战士天赋包含锤专，目录里的 28299 双手锤作为后续单独对照，不混入本批。未接拦截、换盾反射、武器专精触发等。

后续按本服预设和 DBC 落地。攻略只提供意图和候选装备，数值以实验库及 CMaNGOS 为准。下列职业尚无可执行的完整对局模型。

| 职业 | 预设示例 | 待接入的决策 |
|---|---|---|
| [圣骑士](https://www.icy-veins.com/tbc-classic/holy-paladin-pvp-guide) | 神圣、惩戒 | 自由祝福应对限制移动，评估保护和治疗读条窗口 |
| [猎人](https://www.icy-veins.com/tbc-classic/marksmanship-hunter-pvp-guide) | 兽王、射击、生存 | 控宠、陷阱、维持射程和关键沉默 |
| [盗贼](https://www.icy-veins.com/tbc-classic/subtlety-rogue-pvp-guide) | 暗步、毁伤 | 预留脚踢能量，检查流血和控制递减 |
| [牧师](https://www.icy-veins.com/tbc-classic/discipline-priest-pvp-guide) | 戒律、暗影 | 盾、驱散、预判爆发、恐惧拆火 |
| [萨满](https://www.icy-veins.com/tbc-classic/restoration-shaman-pvp-guide) | 恢复、增强、元素 | 根基图腾应对关键法术，地震术打断 |
| [术士](https://www.icy-veins.com/tbc-classic/demonology-warlock-pvp-guide) | 双吸、痛苦无常 | 护宠、持续伤害与恐惧冲突、法术封锁 |
| [德鲁伊](https://www.icy-veins.com/tbc-classic/restoration-druid-pvp-guide) | 恢复、野性、枭兽混合 | 变形、预铺治疗、吹风和追击 |

#### 2026-12-31 Z7-RA5 第七版子集回执

隔离服 `native-20261231-210838/paired` 和 `subset07` 共用角色快照。隔离服退出后进行独立回放和搜索。前一次对照中，拳击未命中时实扣 2 点怒气，子集曾按必定命中处理。现从核心提取 `CombatSpellHit.h`，导出开局命中表，未命中时按核心规则返还资源并跳过打断。抽测 476 次拳击，427 次命中，49 次未命中，49 次返还。开局表不能反映对局中全部属性和触发变化。冰枪在命中时判定冻结，普通减速不满足条件。已接入复苏之风的周期效果、开局普通吸收盾，未覆盖脚本吸收盾与法力盾。

同一段脚本中，两次移动与九次施法的接受或拒绝结果一致。三个拒绝原因未独立确定。双方终点 XY 误差为零，真服采样最大间隔 72 ms。冰霜新星冷却 21 秒、定身 8 秒，寒冰箭减速 12 秒，拳击冷却 10 秒。两边复苏之风均有五次 170 点治疗。首发寒冰箭真服暴击 2207、子集普通命中 1186，真服另有三次 85 点恢复。最终战士血量真服 6673、子集 7416，法师均为 6683。随机序列、暴击、恢复、怒气、法力、弹道到达和瞬发读条记录仍有差异。真服未逐帧采样，`comparison.json` 保持 `verified=false`。

`subset07/epoch01` 完成 47,232 局参数搜索、16,384 局留出评估，含进程启动和记录共 36.19 秒，约 1,758 局/秒。另取相同 2,048 局，单进程 1.140 秒，双进程 0.584 秒，逐局输出一致。下表每行复用相同的 4,096 个留出种子，仅表示当前离线子集的计数。

| 策略 | 冰法胜 | 武器战胜 |
|---|---:|---:|
| 双方专家 | 273 | 3823 |
| 仅冰法候选 | 1210 | 2886 |
| 仅武器战候选 | 153 | 3943 |
| 双方候选 | 655 | 3441 |

双方候选首局种子 1000000，`joint.csv` 记录开局相距 12 码，4.70 秒进入 5 码，4.75 秒战士断筋，7.15 秒双方重新拉开到至少 12 码。战士依次在 0、10.20、11.20、33.85 秒切到战斗、狂暴、战斗、防御姿态。此局没有遮挡。贴身目前追至 5 码，掩体动作仅在敌方读条时查可见且能遮挡敌方视线的采样点，尚无绕障路线验证。候选未替换默认策略，未在真服跑候选胜率。

#### 2026-12-31 暴击、资源和移动中的坐标

第九版更新第七版的暴击、周期恢复和坐标口径。直接伤害通过 `PvPParity.h → DirectTable()` 导出施法者对目标的暴击阈值和韧性减伤后的离散伤害表。核心和子集共享碎冰加成，当前装备和天赋下三种冰系法术的阈值为 647，冻结时为 5647，按核心的严格大于比较处理。冰枪的冻结倍率与碎冰暴击分别计算。尚未覆盖普攻、规范化武器伤害的完整暴击和所有动态修正。

隔离服导出时核对血之狂热天赋、实际光环和 `spell_proc_event` 触发条件。子集分别维护血之狂热与复苏之风的计时。固定种子测试的单发寒冰箭 87 次普通命中、9 次暴击，后者才在命中后 2、4、6 秒各治疗 85 点。冻结冰枪 12 次普通命中、20 次暴击，全部落在对应的原生伤害表内。该测试检查分支和时间，不能证明随机分布已对齐。

按快照保存的恢复相位推进法力和愤怒掌控。独立记录出手方和受击方的战斗状态，按原生 PvP 计时和检查间隔尝试脱战。只适用于无其他仇恨来源的两人对局，未接完整仇恨、脱战回血和怒气衰减。基线 `native-20261231-212838` 的 11 项接受判定一致，法师血量和法力终值相同，战士子集多 54 点生命、少 5 个内部怒气单位（0.5 点怒气）。三个拒绝仍只有通用返回码 63。两次能看到对应的公共冷却与类别冷却，不能单凭该码断言拒绝分支。

位置对照改为同时记录终点和移动过程。子集保存正在推进的直线段位置和已公布给战斗判定的坐标，复用 `MoveSpline.h → PlayerMovementSyncDue()` 的同步计时，抵达时立即公布。对每个原生采样取最近的 50 ms 状态，最大时间差 25 ms，不插值。基线战士终点误差 0 码，384 个配对中有 2 个偏差超过 1 码，峰值 3.496 码，均值 0.021 码。时间差跨过坐标更新时会出现跳变，仍会影响射程边缘的判断。脚本前三列为毫秒、角色序号和法术编号。编号为 0 时可追加第 4 列，2 为接近，3 为远离，4 和 5 为两侧横移。方向由双方当前位置决定，目标点复用 `PvPDuelPosition.h → DuelDestination()`，真服执行走公共移动入口。

`gurubashi_movement_parity.json` 的首次采集 `native-20261231-213336` 返回通用操作错误，缺少完整轨迹，已排除。增加错误种类、数值码和操作序号后，`native-20261231-213644` 完整采集，先前错误原因未复现。左右横移、拉开、接近、冻结时拒绝移动和施法共 10 项的接受判定均一致。两侧各有 299 个配对，终点误差为零，法师与战士的平均坐标偏差分别为 0.028 和 0.027 码，峰值均约 3.50 码。法师冰霜新星、冰枪和寒冰箭的真服伤害分别为 144、910、2126，子集为 154、894、2146。末次寒冰箭双方都暴击，随后均有血之狂热治疗。真服 15008 ms 的复苏之风还剩 34 ms。子集在 15000 ms 已经结算 170 点生命和 40 个内部怒气单位。战士终值分别相差 +166 和 +42，前一个采样时点分别相差 −4 和 +2。保留两项对照的原始终值，未通过全面一致性验证。

`subset09/epoch01` 使用第九版基线快照。41,472 局策略搜索和 16,384 局留出评估共耗时 29.64 秒，平均 1,952 局/秒。专家、仅冰法候选、仅武器战候选、双方候选四组的冰法胜局数依次为 125、1450、101、494，每组 4,096 局。另测 2,048 个种子，单进程和双进程结果一致。候选没有自动晋升。仅在 Z7-RA5 上完成 Windows x64 Release 构建，Linux 验证待补。

#### 2026-12-31 第十一版，分离随机输入与伤害结果

现在对同一场隔离服回放做两种检查。先按原流程运行独立随机数回放并保存 `comparison.json`。再在 Z7-RA5 的同一对照目录运行下列命令。诊断用的原始随机数只在 `native.json` 中，角色快照不包含这些数据。没有完整采集标记的旧回放不能用于第二种检查。

```powershell
python -B pvp_parity.py audit-draws $paired "$paired\receipt.json"
```

`PvPDuelControl.h → DamageWindow` 只观察隔离脚本两名玩家之间的随机抽取。诊断子进程输入为独立回放的快照、脚本和随机数列表，不传入已扣血量、技能判定结果或目标状态。按来源、目标、法术、用途与效果序号分别顺序消费，严格检查范围和数量。漏项、多项、越界或标签错误会中止诊断。命令只支持脚本回放，不接受训练策略。结果单独写入 `draw-replay.json` 和 `draw-comparison.json`。其中 `equal_direct_hits` 检查按出现顺序的来源、目标、技能、伤害、暴击及吸收，时刻差另列。未采集的触发器和随机机制不在证明范围，整体仍标记 `verified=false`。

本次从实际光环导出了冰甲术 27124 的近战触发 7321。完全吸收的拳击仍能触发，战士挥击间隔由 3.6 秒变为 4.5 秒。寒冰箭的实际移动减速为 50%，冰甲为 40%，两者并存时采用更强者。冰甲单独生效时跑速由 7 变成 4.2。法师的深冬之寒叠层、节能施法消耗和霜寒刺骨触发按开局天赋及原生触发配置接入。单位目标射程读取核心 `Spell::GetMinMaxRange()`，近战复用核心的严格距离判定，追击目标点选在基础触及范围内半码。双方持续移动时考虑原生移动补偿，尚未完整区分运动朝向。

前三段同随机数回放共消费 108 次抽取。下表差值均为子集减真服，怒气按内部单位。独立回放和同随机数回放的 34 项接受判定各自与真服一致。后者 21 次直接伤害逐次一致，事件提前 14 至 156 ms。

| 脚本 | 操作 | 直接伤害 | 独立回放战士生命差 | 同随机数战士生命差 | 同随机数战士怒气差 |
|---|---:|---:|---:|---:|---:|
| 基线 215228 | 11 | 5 | +48 | 0 | 0 |
| 走位 215356 | 10 | 3 | +121 | +170 | +40 |
| 连续施法 215552 | 13 | 13 | −70 | 0 | 0 |

走位脚本最后一次采样，真服复苏之风还剩 38 ms，子集已经结算最后一次治疗和怒气。连续施法脚本实际触发两次节能施法，深冬之寒达到五层。上述三组法师的同随机数生命和法力终值均一致，双方终点一致。独立回放的法力差依次为 +234、+379、−150。

#### 2026-12-31 第十二版，追击与脱战

使用 `pvp_parity.py capture` 的可选参数 `--timeline` 指定 `gurubashi_movement_parity.json`、`gurubashi_proc_parity.json` 或 `gurubashi_chase_parity.json`，省略时沿用基线。启动隔离服、采集、正常退出后再进行离线核对。隔离服只在已验证的回环环境运行。

追击脚本 215954 首次核对发现战士脱战后真服每跳恢复 66 点血，子集缺四跳，同时没有扣减剩余的 59 个内部怒气单位。法师断筋光环真服 10 秒、子集 15 秒。第十二版由 `PlayerRegeneration.h` 共享核心的自然回血与怒气衰减计算，保存开局恢复相位。此处替代上文关于未接脱战恢复的描述。恢复率仍以开局状态为准，未覆盖战斗中全部装备、坐姿和光环变化。持续时间调用 `Unit.cpp → ApplyDiminishingToDuration()` 取得初次 PvP 限制。

新对照 220318 在同随机数回放中复现断筋 10 秒、寒冰箭 12 秒、冰甲减速 8 秒。两次直接伤害均相同，断筋暴击被完整吸收 129 点。双方同随机数终点、血量和资源一致。独立回放中冰甲触发霜寒刺骨，8.4 秒战士被定身，无法执行真服接受的移动，终点差 4 码，子集战士多 863 点生命及 157 个内部怒气单位。

用第十二版子集重放前三段历史快照及新追击快照。前三段历史快照不含新增的脱战字段。独立随机回放 43/44 项接受判定一致。同随机数诊断消费 118 次抽取，44/44 项接受判定和 23/23 次直接伤害一致。保留走位脚本末跳差异及最高约 3.52 码的移动中坐标偏差。四种错误输入（缺项、多项、越界、错误用途）均被拒绝。仍未完成全机制验证，未将诊断随机数用于训练。

`subset12/epoch01` 的固定快照来自 220318。Z7-RA5 单进程参数搜索 41,472 局，加留出 16,384 局，共 35.48 秒，约 1,630 局/秒。独立 2,048 局单进程和双进程结果逐局相同。专家、仅冰法候选、仅武器战候选、双方候选各 4,096 局，冰法胜局数依次为 3481、4068、2488、3259。仅在诊断副本中去掉冰甲反应效果后，专家组冰法胜局数降至 208。此项同时影响减速、攻击间隔、霜寒刺骨触发机会与后续随机数顺序，不能归结为单项减速的净收益。拦截、白字攻防、完整碰撞寻路、掩体和部分触发条件仍需核对。未更改默认策略。

#### 2026-12-31 第十四版，拦截与打断

`PvPParity.h → Snapshot()` 从已学的 25275 及其 EffectTriggerSpell2 导出 25274，触发技能不对策略开放。本组实测狂暴姿态可用，消耗内部怒气 100，射程 11 至 28 码，类别冷却 15 秒，速度 27 码/秒，朝施法者方向距目标 1.5 码落地。数值来自当前快照。复用 `Object.cpp → MovePositionToFirstCollision()` 的初始投影及原生线段插值，尚不处理后续 NavMesh 修正或障碍。训练中可用 charge_stance 指定姿态及对应能力。只有显式脚本的施法命令会在施法检查成功后替换正在读的普通法术，优先级列表仍等待读条结束。

Z7-RA5 隔离服的 221437、221623 两次取样均正常下线，首场拦截的眩晕被抵抗，战士仍突进。次场眩晕命中并中断读条，持续 3000 毫秒。触发法术造成 99 点护甲减免后伤害，寒冰护体剩余的 23 点被消耗，法师损失 76 点生命。两组类别冷却都与真服的 15000 毫秒一致。两场均开启了自动攻击。子集对白字的武器浮动另行抽取，尚未对齐白字命中表、暴击等机制。两次诊断的法师终局生命差（子集减真服）分别为 -34 和 +27。16 码拦截的终点相同，中途已发布坐标最大偏差 8.07 码。此版本的突进还沿用普通移动的同步时机。

`subset14/regression` 六组独立回放 56/58 项动作接受判定一致，两处差异为霜寒刺骨限制移动、拦截抵抗与否影响冰枪。诊断回放消费 150 个已记录的随机输入，58/58 项动作、28/28 次直接技能伤害一致，另有 4 次白字未记录随机输入。仍保留未验证标记。单进程与双进程同种子 2048 局逐局相同。对 96 个寒冰箭种子发现复苏之风回怒与脱战扣怒可在同一帧发生，测试改为同时核对扣除量和净变化。

`subset14/epoch01` 固定 221437 快照，含搜索和留出评估共 57856 局，50.45 秒，约 1147 局/秒。专家、仅冰法候选、仅武器战候选、双方候选的冰法胜局分别为 1251、2135、526、1456（各 4096 局）。同种子对照禁用拦截和相应姿态决策后，专家组战士胜局由 2845 降为 577，双方候选组由 2640 降为 812。这个对比也改变后续抽取顺序，仅描述子集。默认策略未更新。

#### 2026-12-31 第十六版，突进期间的位置发布与脱战

`Unit.h → GetSplineSyncRemaining()` 导出移动计时器余量。子集在拦截中按原生位移的 400 毫秒更新间隔使用该余量，持续从出发点按固定速度插值。普通跑步仍使用 500 毫秒同步。旧快照缺少计时器时不能用于本版拦截。223125 这组无遮挡同快照独立回放，战士途中最大位置偏差从 10.87 码降至 8.09 码，平均误差从 0.0905 变为 0.0911 码，超过一码的样本从 4 个增至 6 个。终点相同，尚不能认为过程对齐。原生发布时机与固定步长仍有偏差。

`Unit.cpp → CasterHitTargetWithSpell()` 共享不产生初始威胁的判定。25275 不产生威胁，25274 在这里不产生初始威胁。伤害被全吸收时不能用零伤害刷新双方战斗时间。复用原生脱战计时后停止自动攻击，223125 延迟拦截对照不再多消耗一次冰甲抽取。诊断回放 7 项判定、两次技能直接伤害、终局血量、资源和坐标均相同。

Z7-RA5 的 222938、223125、223726 均取得隔离服正常退出及两名实验角色下线回执。最后一组使用新编译的 Windows x64 Release 服务端。第十六版比较前四组无拦截历史快照与这三组新快照，共 7 组独立回放，66/69 项接受判定相同。6 组完成随机数诊断，144 次抽取，60/60 项判定与 28/28 次技能直接伤害一致。以下差异保留，不能标记 verified。

- 222938 的霜寒刺骨阻止两次拦截。同随机数时动作均相同，但子集给额外触发的定身无条件附加复苏之风。真服没有 29842，战士终局差 +680 生命及 +160 内部怒气。还需核实触发法术的事件资格。
- 223726 独立回放 9/9 项接受判定及终点坐标一致，血量差为法师 -14、战士 -523。诊断回放需要第二次 7321 抽取，真服只记录一次，严格拒绝缺项。保留失败记录，不补随机数。下一步应记录普通攻击结果和附加伤害的实际来源，核对护甲、未命中、暴击、怒气及冰甲触发条件。
- 215356 的末次周期效果及移动过程采样误差仍保留。第十四版的 221437 和 221623 缺少初始计时器，未混入第十六版统计。

离线检查覆盖重置、姿态、拦截命中和抵抗、读条替换、击中与未命中、资源、技能冷却及定身。第十六版单进程与双进程 2048 局结果一致。保留 `subset16/receipts/diagnostics.json` 及逐组对照。暂缓新的策略搜索，未应用第十四版候选。Z7-RA5 无可用 Ubuntu-20.04 环境，未完成 Linux 验证。
