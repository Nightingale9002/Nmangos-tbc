# 纳格兰 2v2 模型接入

## 原服入口

PlayerbotAI.cpp → PlayerbotAI::UpdateAI() 仅在 559 竞技场调用 ArenaModelBot.cpp → Update()。仅限非积分 2v2 和白名单内的自主机器人。排除真人、有真人主人的机器人和传送中的角色。首版支持会召唤水元素的法师和会暗影步的盗贼。其他职业保留原行为。

环境变量 `NM_ARENA_MODEL_FILE` 指向本机模型目录的 `active.json`，未设置时关闭。服务首次初始化后，后台线程每 5 秒检查文件，游戏线程不访问网络。ArenaModel.cpp → ModelFile::Refresh() 校验失败保留上一版。每个实例进入战斗时固定策略，局内不混用版本。首次异步加载未完成时，当前对局可能沿用原 AI。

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
