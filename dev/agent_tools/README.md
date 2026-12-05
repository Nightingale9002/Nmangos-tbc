# Agent 本地格鲁尔测试入口

`kabu_raid.py` 供 Codex 等 agent 从 PowerShell 调用。复用已有原生 TBC 协议客户端、公开招募、ready check 和生产 `pull`，通过 JSON/JSONL 与退出码交接。当前适配**本地格鲁尔 map565 / entry19044、单实例、单次尝试**。

在现有源码仓库内就地运行；若使用压缩包，从 `D:\Game\cmangos\Nmangos-tbc` 根目录展开并保持 `dev/agent_tools/` 结构。操作码从该仓库当前 `src/game/Server/Opcodes.h` 读取，不能单独把脚本拷到其他目录运行。

唯一完整流程见 [`../单Boss并发测试流程.md` 的 2.2 节](../单Boss并发测试流程.md#22-agent-命令行工具与执行流程2026-12-05)。其他 Boss 或并发场景须先适配，不能照抄坐标和刷点。

运行环境：Windows Python 3.10+、PyMySQL、WSL Ubuntu-20.04 内 python3，以及运维文档规定的既有本地服与数据库。安装 Python 依赖：

```powershell
python -m pip install -r D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\requirements.txt
```

将 `kabu_raid.local.example.json` 复制为工作区 `_agent_tmp/kabu_raid.local.json`，从本地敏感运维交接获取开发库凭据；环境变量名为 `KABU_LOCAL_DB_PASSWORD`。也可将密码填入私有配置的 `mysql.password`。凭据不写入正文、报告或 Git。

```powershell
python D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\kabu_raid.py preflight --config D:\Game\cmangos\_agent_tmp\kabu_raid.local.json
```

完整战斗调用示例，`--turn-id` 必须换成本轮真实会话/回合标识。`--gm-clear-prerequisite` 表示允许原生 GM 击杀莫加尔议会作为格鲁尔前置准备，报告会单独标明，此过程不验收议会打法；前置未完成且没有该参数时停止。

```powershell
python -u D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\kabu_raid.py run --config D:\Game\cmangos\_agent_tmp\kabu_raid.local.json --turn-id CHAT_TURN_ID --mode full25 --gm-clear-prerequisite --pull
```

2026-12-05站长修正：只有实际开战并取得战斗数据才计一次实战，准备失败不占次数。准备失败须保留原始目录、处理本轮自有遗留，再用同一真实 `--turn-id` 和新输出目录继续；CLI guard保留准备历史，上一准备仍在运行、收尾未完成、已保留/发送pull或已观察战斗时拒绝重复。发送结果不明确须先查原生状态，不能盲目补发。`--mode fill25` 及不加 `--pull` 只验证准备能力，不作为实战次数或实战通过。两种模式人数规则详见流程。

实时输出使用 `python -u`。stdout 中的阶段和进度 JSON 显式刷新：准备等待约每10秒更新一次，战斗每5秒采样一次；外层命令工具可能按批次返回。查看输出目录中的 `agent_events.jsonl`、`events.jsonl` 与 `packets.jsonl` 修改时间可区分仍在收包和停止推进；不要因为界面暂时无新文字就重复起手。可用 `Get-Content <输出目录>\agent_events.jsonl -Tail 5 -Wait` 跟踪原始进度。

`full25` 在原生预设招募完成后先进行既定远程阵容调整，再验收最终26个互斥账号。原生公共bot使用独立的无socket会话，同账号角色在初始预设中可共存；初始预设不因这一项提前退出。替补每次读取实时队伍，从没有其他角色在线的公共账号选择；最终仍有重复时按实际招募职业和专精替换多余成员，保留小队并等待完整专精切换回执。最终账号、等级、在线及人数检查全部通过才能继续清场。招募中途失败也记录已入队GUID供收尾。

2026-12-05最新实战run14已完成25bot招募、清场、准备、唯一起手、自然终态、原始采集和自动收尾：实际交战444.933秒，结果WIPE，Boss21.694%，约6005.2 DPS，34次死亡/9次恢复存活。29自有角色全部离线无队伍，自动执行流程已走通；击杀未通过。副坦约125秒距Boss47.5码并长期无对Boss施法，后续多名非坦死于痛苦打击，是下一定位点。原始数据和详细限制见工作区`_agent_tmp/gruul2_flow_20261205/run14/FINAL_REPORT.md`；54项正式工具检查通过。准备失败不计实战，run12/run13保留失败证据并在完整收尾后继续同真实turn-id。

需要处理已有尝试的 `cleanup_pending` 时使用以下命令，不会再次招募或起手。它只读取该轮拥有的角色GUID，核对原进程/MD5，最多等待180秒让观察者和战斗角色自然退出；仅处理已回到map530的公共bot。其他角色在线、成员关系混入外人、角色仍战斗或原进程变化时停止。成功保留原战斗结果，并将新回执及清理前结果存入该轮 `cleanup_recovery_*`。

```powershell
python -u D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\kabu_raid.py cleanup --config D:\Game\cmangos\_agent_tmp\kabu_raid.local.json D:\Game\cmangos\_agent_tmp\EXISTING_ATTEMPT
```

数据限制：当前 `State` 的位置字段只解析对象更新，尚未合并移动/样条包；不能用 `fight_samples.jsonl` 中的缓存坐标验收碎裂间距。血量、死亡状态、战斗标记和伤害另由各自原生字段/包核对。死亡人数应逐包计入救赎之魂等死亡状态，不能把某一帧25人存活写成全程零死亡。

2026-12-05 run11 已载入新产物，但准备停在清场、未起手：静态12点中只观察到9只怪，原工具仍要求12具尸体。已补 `.worldstate variables` 新鲜回执与原生刷怪条件核验，区分当前启用及禁用刷点；仍巡检全部静态坐标，复活表覆盖全部启用刷点，未知条件或缺失原生回执则停止。该修正已由后续run12/run14原生回执与实际清场补证；当前正式工具54项离线检查通过。run11 的30个自有角色已全部离线、无队伍遗留，证据在 `_agent_tmp/gruul2_flow_20261205/run11/FINAL_REPORT.md`。

`run` 在观察者登录、招募前自动清理本地公共 bot 的旧队伍，包含离线成员。按运行时精确公共账号集合选取，备份涉及的队伍、全员及组队存档记录；若有旧关系，确认没有公共bot池以外的角色在线后，通过现行控制台正常停服（在线公共bot由正常停服退出），在事务中清理，再启动同一二进制、同一配置、同一8086端口。存在真人或公共bot池以外的在线角色时停止。队伍关系已为空则跳过停服。

混合队伍移出公共bot后保留其余成员；bot原来是队长时改由剩余成员担任，剩余不足两人按原生移出规则解散。只清受影响的队伍与旧队长组队存档，不删角色、个人永久存档或轮换/隔离标记，不清全库online。`group_cleanup_before.json`、`group_cleanup_after.json`、`group_cleanup_runtime.json` 保存备份、回读与恢复启动结果。清理失败回滚并尝试恢复原本地服，不继续登录或招募。

执行时首先输出本轮目录，然后逐阶段输出 JSON 进度。查看报告：

```powershell
python D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\kabu_raid.py report D:\Game\cmangos\_agent_tmp\本轮输出目录
```

退出码 `0` 为准备通过或击杀；`2` 为准备失败、未开战、团灭、重置、超时或中断。必须读取 `result.json`，不能仅凭退出码宣称战斗通过。`cleanup_pending` 有值时须处理本轮遗留，不得直接再开测试。

工具不会编译或部署。`preflight` 保持只读；`run` 除专用本地 `KBAGENT/Kabagent` 账号角色外，仅在上述停服事务阶段写旧bot队伍关系，游戏中的场地清理、邀请、天赋切换和退出使用原生命令。不得在 `python -O` 下运行，因为复用协议客户端包含断言检查。

2026-12-05 收尾顺序：每次结束并脱战后，观察者回副本外，先完整召唤自有成员两遍，再leave、移除bot并原生退组；`cleanup_outdoor_summons.json`保存两遍回执。异常恢复涵盖本场已离线的自有角色，使用原生离线summon，同样先完整召唤两遍再leave，分别保存`outdoor_summon_1.json`及`outdoor_summon_2.json`，保留原战斗结果，最终核对自有角色map530/online0/group0。
