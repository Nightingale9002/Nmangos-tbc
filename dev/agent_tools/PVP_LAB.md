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

## Native offline runner: implementation boundary

The native route reuses CMaNGOS + PlayerBots for damage, targeting, cooldowns,
auras, pets, equipment, consumables and movement. Do not export the approximate
Python policy as a native checkpoint.

- Gameplay clock seam: GCD, `WorldTimer` (including PvP diminishing-return
  timing), and map time (spell/category cooldowns) accept the same fixed-step
  clock. Live processes retain their existing real clocks. This change does not
  enable virtual time in `mangosd`.
- Runner still required: load a versioned local fixture with the exact actor
  state (gear, enchants, gems, known spells/talents, pet, inventory), spell/DBC
  data and just the Gurubashi collision/navigation tiles. Use the existing data
  loaders and game objects where possible. Any required SQL extraction should
  happen before training, never in reset/step. Prove a fresh process can launch
  with the database and auth service unavailable.
- Reset both actors and all duel-local state. Run existing update order in
  50 ms ticks, return next observation on demand, and keep measurement and I/O
  timeouts on wall time. Audit remaining direct wall-time calls in PlayerBots
  and item/passive paths, and seed the actual engine RNG before measuring parity.
- First integration acceptance: run the same scripted Frost-vs-Arms sequence
  with consumables enabled, then compare cast results, aura/DR timestamps,
  cooldown readiness, health events and positions against the native lab.
  Benchmark only after this succeeds.
