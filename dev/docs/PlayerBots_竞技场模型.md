# 纳格兰 2v2 模型接入

## 原服入口

PlayerbotAI.cpp → PlayerbotAI::UpdateAI() 仅在 559 竞技场调用 ArenaModelBot.cpp → Update()。仅限非积分 2v2 和白名单内的自主机器人。排除真人、有真人主人的机器人和传送中的角色。2027-01-02 起支持冰法、敏锐贼、武器战、戒律牧、恢复德和灵魂链接加生命虹吸的术士。以在场角色已学的标志性技能匹配，无对应策略时保留原行为。

环境变量 `NM_ARENA_MODEL_FILE` 优先，未设置时读取 mangosd.conf 的 `ArenaModel.File`。值为本机模型目录的 `active.json` 路径。空路径关闭入口，文件内容为 off 加换行时关闭后续对局的接管。服务首次初始化后，后台线程每 5 秒检查文件，游戏线程不访问网络。ArenaModel.cpp → ModelFile::Refresh() 校验失败保留上一版。每个实例进入战斗时固定策略，局内不混用版本。首次异步加载未完成时，当前对局可能沿用原 AI。

## 离线准备

下列命令在 PlayerBots 目录执行，示例 GUID 需要替换。只接收可信来源的包，SHA-256 校验不提供发布者身份认证。训练端不自动写入原服。

```text
python tools/arena_model.py models publish candidate.zip terrain.txt --bots 301 302 --mode shadow
python tools/arena_model.py models publish candidate.zip terrain.txt --bots 301 302 --mode active
python tools/arena_model.py models rollback <发布命令输出的64位摘要>
python tools/arena_model.py models off
```

默认 shadow 记录模型选择并保留原 AI。active 才执行动作。工具校验候选包、权重和地形格式，候选清单提供地形摘要时还核对原始文件字节。发布和回退均用原子替换，观察日志中的实例号、模式与版本摘要。

## 接口与验证边界

ArenaModel.cpp → Policy::Choose() 使用 32 个输入和动态动作列表。动作决策间隔至少 500 毫秒，方向决策间隔至少 1 秒。接口复用原服施法、物品、宠物与公共移动能力。训练场用按键驱动，原服移动执行路径不同，同一策略的实际轨迹可能不同。

2027-01-01 在隔离 Windows x64 Release 环境完成联编。tools/arena_model_test.cpp 验证读入、损坏文件、回退和关闭。12 局已保存轨迹上的 33,213 次选择与参考结果一致，覆盖学习方与随机对照方。原速隔离服用法牧对战战牧验证白名单法师的跨局 shadow 到 active 切换。上述结果没有验证完整贼法镜像的操作一致性、线上性能或对真人胜率。Linux 构建待验证。

## 训练与评估的含义

实验池用三个独立精简原生进程训练，一个全量数据进程异步评估。每 6 局合并一次更新，每 360 局冻结一次，评估双方交换出生点各 30 局。评估对手在合法选项中均匀抽样。5 分钟为训练截断，超时单列。统计耗时须区分游戏内时间、并行总吞吐折算时间和单进程耗时。跨进程续训时，轨迹按批次、工作进程、局号共同定位。

## 2027-01-01 客户端可见性与遮挡

旧版将直线检测绑定到目标观察。旧记录的不可见标记只能说明观察输入被清空，不能判断客户端是否收到了目标。第 18 轮起，Z7 训练程序和原服接口采用同一份 ArenaPerception.h，候选清单用 `client-los-memory-v1` 标记观察语义，旧权重仅用于继续训练。此前的动作回放一致性结果覆盖旧版输入。

- ArenaPerception.h → ClientKnows() 依据客户端对象集合和原生侦测。ArenaModelBot.cpp → Observe() 对已知目标另做直线检测。目标受遮挡时保留实时方向、距离、血量，目标动作仍由原有菜单与原生施法检查限制。这是服务端对客户端已知对象的判断，不能还原第三人称相机的实际画面。
- ArenaPerception.h → LastSeen::Update() 分角色、分敌人记录最后一次可见的位置。目标实际潜行或隐形、未被侦测、已从客户端移除且仍在同步范围内时才开始搜索。普通遮挡、从未见过的目标、死亡或单纯离开同步范围不会开启搜索。重新获得目标后使用实时观测，死亡、目标更换、超时或换局清除记忆。
- 32 维输入沿用原布局。下标 6、7 的值 1、0.5、0 分别表示直线无遮挡、已知但被遮挡、未知。仅未知且存在搜索记忆时，下标 8、9 用负值记录 60 秒内剩余时间占比，距离与方向基于历史点重新计算。隐藏目标不可作为实时攻击目标。训练只在没有已知敌人且有搜索记忆时，对接近最后位置、附近搜索和重新发现目标给予移动奖励，仍由策略选键。

Z7 Windows x64 Release 训练版与原服接口均已联编，独立状态测试覆盖潜行仍被侦测、隐形、移除延迟、重新发现、死亡、超距和记忆过期。第 18 轮前 60 局，受遮挡但位置已知的观测 52,012 次，未发现受遮挡目标进入直接攻击菜单、历史坐标漂移或计时错误。18 局达到截断时间。新输入下尚未复测原速服对局或 Linux 构建。

## 2027-01-01 脱战使用魔法点心

第 18 轮前 150 局有 42 局超时，上轮同样取前 150 局为 43 局。42 局中，11 局末分钟没有伤害或死亡，其中 9 局无人获得对敌直线视野。另有 24 局到截断前 15 秒仍有伤害或死亡。旧记录未采集战斗标记，不能用伤害间隔推算实际可用食物的时间。

ArenaRefreshment.h → Refreshment::Available() 读取原生战斗状态、资源缺口、控制、读条、物品使用条件与冷却。非战斗状态下允许模型选择物品 34062。动作 50 停步并尝试使用，走 UseItemAction.cpp → UseAction::UseItem()。无实物时依赖已有的物品作弊。物品施法由服务端处理，模型不直接改生命或法力。

ArenaRefreshment.h → Refreshment::Eating() 从物品的使用技能读取触发光环。实验库中 44166 瞬发，33725 和 46755 才是持续光环。早期用 44166 判断吃喝的实验已作废，修正后从加点心前的检查点重新训练。吃喝期间每 500 毫秒可选择保持坐姿（0）或主动起身（51），原生打断仍然有效。选择起身后下一次决策恢复正常动作菜单。

第 21 轮前 60 局训练有 3,955 次触发光环，3,332 次在 1 秒内结束，仅 39 次持续至少 3 秒。未发现战斗中提供或选用点心。判定恢复效果应区分使用请求、光环、持续时间和资源变化。自然回复也可能发生在光环持续期间。旧模型在未训练过的动作上没有对应权重，冻结模型的对照只验证动作开放后的表现。

全量隔离服使用第 18 轮冻结权重、相同的 60 个种子和出生侧，比较双方开放点心前后对均匀随机对手的表现。两次均为 30 胜、0 负、30 超时。逐对比较有 14 局胜转超时，14 局超时转胜。开放后两队共 3,474 次触发光环，时长中位数 0.5 秒，75 次持续至少 3 秒。没有观察到总体超时率下降。该轮 Z7 Windows x64 Release 训练版与原服模型版均已编译，实战数据来自加速隔离服。未在原速服复测点心或验证 Linux 构建。

## 2027-01-02 六套策略与正式服边界

ArenaModel.cpp → Decode() 保留 nagrand-candidate-1 双策略包。nagrand-candidate-2 的角色表按 frost_mage、subtlety_rogue、arms_warrior、discipline_priest、restoration_druid、sl_sl_warlock 排列。每个角色独立一张动作权重表，仍使用 32 维输入，按 500 毫秒选择动作、1000 毫秒选择方向。发布工具与读取器都要求全量评估字段 scope=0。训练中间存档和统计证据包不能直接用作候选包。

ArenaModelBot.cpp → Update() 复用 BotMovement.h → Face() 面向客户端已知且存活的对手。宠物技能检查存活、技能和冷却，水元素冰冻走原生地面施法，其他命令走宠物指令处理。徽章检查两个已装备饰品的使用技能。原服不导入实验角色，不刷天赋、宠物、装备，不修改原服时钟，不连接训练机。需要已有装备和宠物才能使用相应动作。

tools/arena_model_test.cpp 可在原四个参数后附加六角色文件验证新旧策略切换。离线格式检查与正式服实战效果分别记录，未取得验证过的候选前保持关闭。

## 同步候选权重

在训练机上将 tools/arena_export.py、tools/arena_model.py 放在一起。使用同一份冻结权重的已结束评估目录，合计覆盖六个专精。假设评估目录为 evalA、evalB，在训练根目录执行

```text
python arena_export.py out f9arena/phase38/evalA f9arena/phase38/evalB
```

导出器只读评估记录和对应原生服回执，校验权重、阵容覆盖、双方换边、比赛结果、作用域和地形。输出目录按权重库摘要命名。将其中的 candidate.zip 和 terrain.txt 一起复制到发布机。训练中的 bank、证据归档、旧一轮评估与新一轮权重混合的输入均不能替代评估。格式验收不判定对战强度。

在发布机上使用已配好 SSH 的账号。下面的主机别名、目录和正式机器人 GUID 需要按实际环境替换。服务端目录必须是 ArenaModel.File 指向的 active.json 所在目录，已有初始文件。preview 不联网。

```powershell
$tool = 'tools/arena_sync.py'
$dest = @('--host', 'game-server', '--directory', '/path/to/arena-model')
python $tool preview candidate.zip terrain.txt --bots 10001 10002
$before = python $tool @dest status | ConvertFrom-Json
$shadow = python $tool @dest shadow candidate.zip terrain.txt --bots 10001 10002 | ConvertFrom-Json
# 确认影子版本后单独执行
python $tool @dest activate $shadow.file
# 需要回退时单独执行
if ($before.file -eq 'off') { python $tool @dest off } else { python $tool @dest rollback $before.file }
```

以上命令按需分开执行。shadow 保留原 AI，确认新局日志中出现对应版本的 [ARENA-MODEL] shadow 后再决定是否 activate。activate 只改变当前影子版本的运行模式，白名单和权重不变。file 是含模式的版本摘要，weights 是权重摘要。要恢复原先接管的策略，请保留切到 shadow 前的 file 值。原来是 off 时直接使用 off。

发布器通过标准输入发送模型，远端在同一目录内加锁、检查原版本、校验临时文件、留存版本并原子替换，随后读回。并发冲突会拒绝写入。status 只表示磁盘状态，实际加载以新局日志为准。正在进行的对局继续使用开局锁定的版本。无需重新编译或重启游戏服。
