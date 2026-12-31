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
## 教师训练器与原生桥接（尚未接入世界服）

`pvp_teacher.py status` 和 `train` 只连接本机 `127.0.0.1:18087`，不会回退到外服或假环境。无对应二进制哈希的原生驱动时直接停止；无有效对局时不产出权重。训练器使用 CPU PyTorch、合法动作掩码、共享演员/价值网络和四人的真实轨迹。每个成功批次保留独立的教师轨迹、模型分数和核心执行确认。它不负责联系外服。

驱动在自己控制的实验服地图线程上实现 JSONL：

- `hello`：返回 `ok:true`、`protocol:1`、`native:true`、`isolated:true`、`build_sha256`（实验世界进程二进制）、`features`、`actions`、`supported_maps`。特征和动作顺序固定。
- `reset`：接受一条夹具任务；检查四人完成清场、重新应用夹具、双方入场与开门，再返回 `fresh:true`、`job_identity`（夹具 ID、地图 key、地图 ID、种子、A/B 队 Key）、独立 `episode` token 和新快照。
- 非终态快照返回 `terminal:false`、`tick` 和四个 `agents`（A0、A1、B0、B1）。每人返回归一化 `features`、布尔 `legal`，以及公开视角的 `observation`（self、visible、geometry）。即使不能操作也需要合法的等待动作。遮挡和隐身遵守原生规则。
- `step`：按同一原生地图线程的决策 tick 校验 A0/B0/A1/B1 的动作，执行或明确拒绝。返回下一快照及每人的 `execution`（applied / rejected_state_changed / not_executed）。终态返回 `terminal:true`、`reason`（win / draw / timeout / path_failure / backend_failure）、`winner`（A/B 或 null）。客户端不能伪造胜负或强制非法施法。

完成实际桥接后，先在本地打出且校验一场完整的真实 2v2，再执行 `python -B dev/agent_tools/pvp_teacher.py train --iterations 4 --rollouts 4`。第一个固定留出种子 401 不参加训练，这不等于已经完成泛化评估。