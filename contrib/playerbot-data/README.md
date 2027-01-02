# PlayerBots 分库数据与备份

2027-01-02 起用 [分库清单](../cloud-data/layout.json) 替代原 65 表角色库安装包和整批退役世界库的操作。分库前的历史包可从 Git 历史取回。历史 SQL 的目标库说明只适用于各自当时版本，不得批量重放。

## 当前归属

- [world](../cloud-data/world/) 保存 184 张世界基础表。按表名顺序拼接才是完整的 SQL 流。仅在空世界库恢复。
- [bots](../cloud-data/bots/) 包含 40 种表定义。世界库 25 张，角色库 16 张。两库均有 ai_playerbot_custom_strategy，世界库只存 owner=0，角色库保留私人行。公共行导出时对本地自增 ID 作归一化处理。自动挂载的 Boss 规则另存于 boss_rule，公共聊天和私人自定义策略继续使用原表。
- 角色库保留 3 张名称池和 12 张运行表。名称池保存种子，运行表仅备份结构。私人策略、角色进度、账号、日志、缓存和观测内容均不进入 Git。角色库仍需独立的运维备份。
- [offline](../cloud-data/offline/) 保存 28 份退出运行库的公共资料，含莫加尔原四组设置。导航标记、战斗样本、优先级观测单独保存在受控备份中。离线资料不参与导入和定时覆盖。dev/analyzers/bot_archive.py 读取历史刷点和路线，analyze_pull_order.py 可传 --route-csv archive。
- 优先级、控制目标、顺劈和决策权重保持独立。Boss 五表的字段、更新方式及行为归属见 [遭遇模块编写规范](../../dev/docs/PlayerBots_遭遇模块编写规范.md)。历史 boss_position 使用 offline 下的 boss_position_legacy，不能导入同名新表。

## 备份和恢复

本地计划任务 Cmangos-WeeklyWorldBotSnapshot 每周日北京时间 06:30 执行，错过后补跑。只读从库的复制双线程须正常，延迟不超过 5 秒。只在 release 分支且快照路径干净时执行，差异仅提交 world 和 bots，站长手动 push。MyISAM 无法保证跨表事务一致。新表须审核归属和隐私后更新清单及 source.json。口令由运行环境通过 PLAYERBOT_DB_PASSWORD 提供。

在主仓库运行。check.py 先检查文件与哈希，可选输出新建的基础世界库 SQL 文件。数据库操作需要 Python 3、PyMySQL 和对应 MySQL 客户端。

```sh
python -B contrib/cloud-data/check.py
python -B contrib/cloud-data/check.py world-restore.sql
python -B contrib/playerbot-data/playerbot_data.py import --package contrib/cloud-data/bots
python -B contrib/playerbot-data/playerbot_data.py verify --package contrib/cloud-data/bots
```

import 默认预览，明确指定 --apply 才初始化，必须先准备好两个库，且均无 ai_playerbot_ 表。可用 --host、--port、--user、--world、--characters 指定环境。verify 对结构及公共规则内容进行核验。部署升级使用单独的定向补丁，禁止将 Git 数据回灌已有生产规则。线上 ignore_mode 与 priority 保持云端现值，补缺只允许 INSERT IGNORE。

## 分库切换与回退

split_sql.py 仅生成 SQL。先从同步的只读副本对旧表、私人策略及离线资料做库外备份，在本地恢复后逐表核验。只对审核过的实际清单执行。先在本地按来源逐条转换并核验 4 张 split_new_ai_playerbot_boss* 实体表。prepare 将这些表和其余 21 张可更新视图一起原子换名，原角色库继续服务于旧程序。此时禁止把兼容视图当作最终快照。发布队列若回退旧程序，角色库仍为权威。

新程序通过零真人发布和健康检查后，finalize 分离公共策略并原子移动其余公共表。切换前后核对优先级、忽略位及私人策略。finish 仅清理已验收的旧表、视图和已迁移或归档的公共行。云端和本地的站位设置分别保存，禁止直接复制整包覆盖。切换后若要回到旧二进制，须先反向迁移世界库最新规则并恢复旧版依赖，不得只替换可执行文件。
