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
cl /std:c++17 /O2 /DNDEBUG /MT /EHsc /utf-8 /Isrc/game /Isrc/shared /Idep dev/agent_tools/pvp_duel.cpp /Fo..\_agent_tmp\pvp_duel.obj /Fe..\_agent_tmp\pvp_duel.exe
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
