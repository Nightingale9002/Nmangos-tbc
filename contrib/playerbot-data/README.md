# PlayerBots 独立数据导入（TBC）

当前入口为 `playerbot_data.py` 与 `tbc/manifest.json`，目标是角色数据库。不要执行旧的 bot SQL；本服bot增量及结构升级统一见 [模块SQL索引](<../../src/modules/PlayerBots/sql/characters/README.md>)，不使用 dev SQL 编号、最大编号标记或“缺表时回退世界库”。世界库只保留原生生物、物品、地图与副本数据。

**云端已有ignore/prio保护（2026-12-02站长明确要求）**：`ai_playerbot_priority_target.priority`与`ignore_mode`以云端现值为准，普通同步不得用本地值、数据包或历史补丁覆盖、重置、按位合并改写。下述`replace`是整表替换，不能用于已有云端目标规则表；导入器现有替换行为没有因此改变。已有库升级须排除该表的数据替换，并把必要结构迁移与数据补丁分开；需要补缺行时只用`INSERT IGNORE`保留已有主键行。修改现有标记必须取得站长对相应条目及数值的明确授权，不能把“幂等”当作可覆盖手调值的依据。首次空库基线导入不受已有行保护的限制。

2026-11-25 的公共自定义策略基线已清理12个生物entry下19条重复驱散候选：18条纯驱散行删除，斯卡洛克混合行仅保留徽章解控；本表98→80行，其他表不变。旧包升级使用[定向清理补丁](<../../src/modules/PlayerBots/sql/characters/20261125_retire_redundant_boss_dispels.sql>)，不要为这次清理整包替换已有手调配置。该行数是包内公共策略基线，不是当前角色库或Boss规则总数。

运行环境：Python 3 与 PyMySQL（`python -m pip install PyMySQL`）。口令通过 `PLAYERBOT_DB_PASSWORD` 环境变量提供，不写入参数、数据包或日志。

```sh
# 离线检查包；不需要数据库连接
python playerbot_data.py check --package tbc

# 预览：不修改数据库
python playerbot_data.py import --package tbc --characters tbccharacters

# 停止游戏进程后导入，备份放在数据库外的专用目录
python playerbot_data.py import --package tbc --characters tbccharacters --apply --backup-dir /path/to/release/backup

# 逐表验证，静态表逐行哈希必须一致
python playerbot_data.py verify --package tbc --characters tbccharacters

# 新二进制验证通过后，先预览世界库旧表退役，再执行
python playerbot_data.py retire-world --package tbc --characters tbccharacters
python playerbot_data.py retire-world --package tbc --characters tbccharacters --apply --backup-dir /path/to/release/backup
```

`--world`、`--characters`、`--host`、`--port` 可指定实例；工具不推断库名。角色库与世界库必须不同。首次迁移必须同时切换配套二进制；旧二进制仍从世界库读 bot 策略。

数据规则写在 manifest 中：

- `replace`：完整静态基线，事务内 DELETE + INSERT；导入后按包内行数与 SHA-256 验证。公共自定义策略仅覆盖 owner=0，私人策略保留。
- `preserve`：角色、缓存、日志、观测与职责等环境状态，不把本地运行行复制给生产；原有角色库表保留，世界库独有运行表复制到角色库；原表保留到单独退役，供首次切换失败时回滚旧二进制，缺表才建空结构。
- `seed`：名字池仅新建时填充；已有池不替换，避免角色名称与运行记录失配。

包中不保存角色、账号、物品实例、背包、天赋、密码和历史备份表。装备固定清单由配套 `ai_playerbot_fixed_gear` 数据表读取、编译表仅作失败回退，配套种子见模块SQL索引；旧 BIS 表留作兼容参考；不能用 BIS 表行数证明角色已穿装。

每份压缩 JSONL 都同时校验文件 SHA-256、解压行数与规范化行哈希。升级已有 `ai_playerbot_avoid_spell` 表时，先只读检查 `break_los`：缺列才执行 [break_los结构迁移](<../../src/modules/PlayerBots/sql/characters/20261112_avoid_spell_break_los.sql>)，已有该列则跳过；新建库由 manifest 建表，不需要该迁移。导入器保留结构不一致即拒绝的规则，不会自行改生产结构。导入前验证整个包，遇错退出；需要按实际错误修复，不使用忽略错误继续执行。`export` 用于维护者从已审查环境生成下一版包，生成后必须复核差异并完成空库导入、重复导入及运行测试，才能发布。导出逐表优先角色库的结构与内容（即使该表为空），只有角色库缺表才从世界库兼容导出；同名旧副本不覆盖权威数据，`--dry-run` 可查看来源及差异提示。通用怪物仇恨表 `ai_playerbot_threat_rule` 的 `tank_rank/dps_pct/melee_only` 分别控制第N坦克上限、DPS百分比和近战坦克筛选，`tank_rank=0`关闭；适用于普通怪、精英和Boss，原 `rank/pct` 保留原坦克追仇恨语义。

此工具是维护工具，不在运行中的地图线程里执行迁移，不通过 `.reload` 生效。生产发布纪律和实际验证记录统一见主仓库的 `dev/KNOWN_ISSUES.md` → PlayerBots 章节。
## 云端快照与分库计划（2027-01-02）

[快照目录](../cloud-data/) 独立于安装包 tbc。source.json 记录当前来源，proposed.json 逐表列出计划归属，仅用于迁移设计。当前二进制继续读写角色库。上文 retire-world 的整批删除步骤暂停，世界库旧副本不得直接启用。

- 世界库按白名单导出 184 张原生表。排除 17 张历史备份与 48 张旧机器人表。世界库 SQL 分片按文件名排序后才是完整的 mysqldump 流。
- 角色库 81 张 ai_playerbot 表中，62 张公共规则和地图数据拟移入世界库。custom_strategy 按 owner 拆分，公共行进入世界库，私人行留角色库。读取、列出、编辑、删除均按同一规则选库。
- 15 张运行表含观测、缓存、角色档案和带玩家身份的导航标记，仅保存结构。3 张名称池保存种子并留角色库，已有池不替换。快照不覆盖私人策略和账号数据，不能用于恢复角色进度。
- 切换前按实际运行版本核查全部查询、写入和事务。优先级、忽略位、固定配装等只取云端角色库最新值。旧世界表先归档，按新结构准备目标，冻结相关写入后逐表比对数据和主键，再同时切换程序、SQL 入口和快照来源。原角色表保留用于回滚。禁止直接将 Git 快照回灌生产库。

本机计划任务 Cmangos-WeeklyWorldBotSnapshot 每周日北京时间 06:30 运行，错过后补跑。通过本地 3307 从库导出，复制双线程须正常且延迟不超过 5 秒。仅在 release 分支且快照路径干净时运行，有差异只提交 world 和 bots 两个目录。站长手动 push。新机器人表需先审核来源和隐私，新世界表需人工加入白名单。MyISAM 表不保证跨表事务一致性。

在主仓库运行以下命令。check.py 不连接数据库，加文件名时会新建完整 SQL 文件，仅供空库恢复。机器人包由 playerbot_data.py 校验，适用上文已有库保护规则。

```sh
python -B contrib/cloud-data/check.py
python -B contrib/cloud-data/check.py world-restore.sql
```
