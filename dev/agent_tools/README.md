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
python D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\kabu_raid.py run --config D:\Game\cmangos\_agent_tmp\kabu_raid.local.json --turn-id CHAT_TURN_ID --mode full25 --gm-clear-prerequisite --pull
```

不加 `--pull` 只检查准备能力，结束后仍收尾并占用本轮尝试；不能同轮再发一条命令补战斗。`--mode fill25` 单独验证公开补位到含观察者共25人，禁止搭配 `--pull`。两种模式人数规则详见流程。

`full25` 在原生预设招募完成后先进行既定远程阵容调整，再验收最终26个互斥账号。原生公共bot使用独立的无socket会话，同账号角色在初始预设中可共存；初始预设不因这一项提前退出。替补每次读取实时队伍，从没有其他角色在线的公共账号选择；最终仍有重复时按实际招募职业和专精替换多余成员，保留小队并等待完整专精切换回执。最终账号、等级、在线及人数检查全部通过才能继续清场。招募中途失败也记录已入队GUID供收尾。

当前整条战斗流程尚未通过实际验收。2026-12-05最新一次调用停在原生狂暴战招募，连续四名候选返回“目标专精姿态或形态未准备完成”，未进入最终阵容调整或Boss起手；不要把离线用例通过当成工具已跑通。

`run` 在观察者登录、招募前自动清理本地公共 bot 的旧队伍，包含离线成员。按运行时精确公共账号集合选取，备份涉及的队伍、全员及组队存档记录；若有旧关系，确认没有公共bot池以外的角色在线后，通过现行控制台正常停服（在线公共bot由正常停服退出），在事务中清理，再启动同一二进制、同一配置、同一8086端口。存在真人或公共bot池以外的在线角色时停止。队伍关系已为空则跳过停服。

混合队伍移出公共bot后保留其余成员；bot原来是队长时改由剩余成员担任，剩余不足两人按原生移出规则解散。只清受影响的队伍与旧队长组队存档，不删角色、个人永久存档或轮换/隔离标记，不清全库online。`group_cleanup_before.json`、`group_cleanup_after.json`、`group_cleanup_runtime.json` 保存备份、回读与恢复启动结果。清理失败回滚并尝试恢复原本地服，不继续登录或招募。

执行时首先输出本轮目录，然后逐阶段输出 JSON 进度。查看报告：

```powershell
python D:\Game\cmangos\Nmangos-tbc\dev\agent_tools\kabu_raid.py report D:\Game\cmangos\_agent_tmp\本轮输出目录
```

退出码 `0` 为准备通过或击杀；`2` 为准备失败、未开战、团灭、重置、超时或中断。必须读取 `result.json`，不能仅凭退出码宣称战斗通过。`cleanup_pending` 有值时须处理本轮遗留，不得直接再开测试。

工具不会编译或部署。`preflight` 保持只读；`run` 除专用本地 `KBAGENT/Kabagent` 账号角色外，仅在上述停服事务阶段写旧bot队伍关系，游戏中的场地清理、邀请、天赋切换和退出使用原生命令。不得在 `python -O` 下运行，因为复用协议客户端包含断言检查。
