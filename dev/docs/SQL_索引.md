# 核心 dev SQL 索引（2026-11-20 分类整理）

> 约定：`NNN_描述.sql` 按编号顺序执行；**不带编号**的文件是“表结构变更”，手工执行、不被批量脚本重放。
> 新增 SQL 请沿用 `NNN_YYYYMMDD_主题.sql`（近期文件已带日期）。
> `271_20261130_zuljin_spirit_paralysis_immunity.sql`：世界库为祖尔金四个灵魂（23877–23880）的默认免疫集新增 `IMMUNITY_MECHANIC / MECHANIC_STUN`（SetId=0、Type=5、Value=12），拦住麻痹43437的自施法，保留42520灵魂耗尽及42542灵魂吸收。只新增四条creature_immunities；模板原有昏迷免疫位对自施法不生效。本地首跑4行、复跑0行、回滚恢复全表后再应用4行；2026-11-30云端同样4/0行，从库完整免疫表仅新增这四条，核对时复制线程正常、延迟2秒，模板、addon及相关法术原值不变。补丁及同名回滚件已同步云端并核对MD5，DRYRUN仅列271、marker保持269；未reload/重启，缓存待正常维护启动加载，未游戏实测。
> `269_20261127_badge_and_sunwell_progression.sql`：本次唯一有效的世界库整合补丁（原267/268已移至deprecated/core-sql并加.disabled）。徽章进阶档28023改为11178《督军之血》，覆盖83件含136披风与虚空旋涡；取消平台11488额外前置，11550前置改为10959，太阳井4889要求交付11550并同步中英文提示。平台70级/普通无任务/英雄11492保留，无角色进度清理。带旧值守卫和同名回滚件，在003/260/261后执行；不重放054，不运行旧261清理脚本。本地整合首跑5行/复跑0行、回滚及八表指纹比对通过；2026-11-27云端同样5/0行，MD5及目标实际值核对一致，marker仍265、DRYRUN仅列269供维护重放；未reload/重启，缓存待下次正常启动加载。
> `266_20261125_quagmirran_enable_mmap.sql` 为普通夸格米拉17942和英雄19894移除 `MMAP_FORCE_DISABLE`，保留 `WALK_IN_WATER` 与英雄 `INSTANCE_BIND`。补丁带旧值守卫及同名回滚件。2026-11-25影子表回滚及额外位保护通过。**2026-12-12本地及云端实际世界库均已应用2行、复跑0行**，回读分别为32768和32769。八个原始路点与刷点脚本均已核对。使用云端 Map 547 网格和当前平滑函数离线检查，七段可达，第5→6段终点偏差0.509码，在 `WaypointMovementGenerator.cpp → BuildQuagmirranPath()` 的1码门槛内。第6→7段仍由既有地面及碰撞检查放行。已校验合并候选 `5858b86bda894be036cc9e31c79d3958` 并登记零真人队列，模板缓存随服务启动加载。游戏内上岸待实测。
> `265_20261124_restore_missing_speech_voices.sql`：世界库仅补 35 条已核准的广播声音（罗朱 9、绿野仙踪 16、邪蹄 6，其余 4）及阿图门缺失的 7 条旧负数脚本文本。保留已有翻译、第二声音字段及现存负数行；本地两张全表差异精确为 35 更新/7 插入，复跑 0；2026-11-24 云端同样 42/0 行、从库一致且延迟 0。未推进 marker、未执行其他补丁、未 reload/重启，声音缓存待正常维护加载。配套 `boss_midnight.cpp → boss_attumenAI()` 的两条击杀注册改用正广播 13460/15333，保留已有声音 9169/9300；须加载配套新二进制。回滚件位于 `rollback/265_20261124_restore_missing_speech_voices.sql`，执行前核查后续修改。
> `263_20261124_wilda_escort_prison_reset.sql`：世界库为维尔达（21027）的守护者死亡脚本和牢笼触发器操作增加护送状态条件，防止五分钟复位及重复释放中断任务 10451。依赖配套核心 `world_outland.cpp → CheckConditionCriteriaMeet()`；随配套二进制在正常维护时加载。本地两次执行幂等、完整核心构建及离线函数验证通过；未云端执行，未游戏实测。不调整计时与路线。
> **存放规则**：核心 SQL 留在本目录；本服 bot SQL 统一在 [PlayerBots SQL 索引](<../src/modules/PlayerBots/sql/characters/README.md>)。模块根目录有24份当前补丁，另有manual和禁用deprecated；bot SQL 不参与核心 dev 编号队列。有效性、依赖顺序与重跑覆盖行为以模块索引为准。
> `262_副本_破碎大厅_刽子手英雄静态刷点.sql`：世界库给英雄破碎大厅（map 540）补一个**英雄专属静态刷点** `creature guid 5400345 = 17301`（碎手刽子手，`spawnMask=2`，位置取脚本常量 `afExecutionerLoc` 151.443/-84.439/1.938/6.283，86400 秒）。它是处决事件的锚点：3 个囚犯改为在**刽子手所在网格加载时**由 `shattered_halls.cpp → instance_shattered_halls::SummonExecutionEventNpcs()` 召唤，避免"尾王后房间的临时召唤物被网格回收 delete"导致囚犯永远不出现（2026-11-23 线上 inst=21 存档 `data="3 3 3 1"` 证明事件启动过但房间里什么都没有）。幂等（DELETE+INSERT），本地已连跑两次结果一致；**云端未执行**。回滚：`DELETE FROM creature WHERE guid=5400345`。
> `254_20261116_mennu_earthgrab_periodic.sql`：世界库把门努地缚图腾法术 31983 从「只放一次」改成周期性：`CastingTimeIndex` 1→4（0→1000ms，`Totem::SetTypeBySummonSpell()` 才会判 ACTIVE，`TotemAI` 才会周期施放）、`RecoveryTime` 0→10000（否则 ACTIVE 图腾每 tick 重放，根须永不脱身）。30 秒寿命内约 3 次定身（8 秒定身 + 约 2 秒自由）。被动图腾加 EventAI 无效（`TotemAI::UpdateAI()` 只 `UpdateEventTimers()`、不 `ProcessEvents()`），换 EventAI 又会走 `CreatureEventAI` 的近战分支，故走这条。带旧值守卫、本地两次幂等（第二次 0 行）；回滚 `dev/rollback/254_回滚_门努地缚改周期性.sql`；未云端执行。
> `253_20261116_mennu_healing_ward_aura.sql`：世界库给 20208 门努的治疗图腾补 `creature_template_addon.auras=34978`。召唤法术 34980 的 SummonProperties=121（Title=NONE）走 `DoSummonWild()`，造的是 TemporarySpawn 而非 Totem ⇒ `Totem::Create/Summon` 那条图腾法术路径不执行；addon 又无行 ⇒ 34978（永久 aura，2 秒触发 34977 治疗 2313–2688、10 码、排除自身）从未挂上，图腾等于不回血。改走 `Creature::Create → LoadCreatureAddon` 的既有路径，不动召唤属性、AIName 与数值（`TotemAI::Permissible()` 要求 `IsTotem()`，野外召唤 subtype 不符 ⇒ 该 AIName 不会被实例化，不构成 UB）。已本地两次幂等（1 行 auras=34978），未云端执行。
> `251_20261116_coilfang_technician_remove_snare_immunity.sql`：世界库清理奴隶围栏普通杂兵的脏免疫位。17940 盘牙技师 MechanicImmuneMask 102895560→0（整套免疫为脏数据，减速/定身/眩晕/沉默/打断全部解除）；17958 盘牙卫士 15205328→0（ROOT/FEAR/SILENCE/SLEEP/SHACKLE/TURN/HORROR 同属脏数据，冰环不再被免疫，无刷点光环或 creature_immunities 来源）。已本地应用、二次复跑 0 行；已按站长授权在云端主库执行（17940 首次 1 行、合并后 17958 1 行），3307 从库已复制到位；未重启，模板缓存待下次服务启动加载。英雄版 19886 与 21127 盘牙风暴仍为旧值，未改。
> `239_20261111_attumen_mounted_encounter_credit.sql`：世界库instance_encounters652的creditEntry15550→16152，匹配最终骑马形态死亡。本地应用与幂等复跑通过；2026-12-09 云端已执行（1行，复跑0变更），同日一次性回填卡拉赞实例4/5/9的encountersMask 2→3（证据data[0]=3），两条语句各两遍零再变更。历史缺失完成位不随本补丁自动补回，须按证据单独处理；回填语句是一次性状态修复，禁止当补丁重放。生效需下次实例加载/服务重启，未reload。
> `238_20261111_big_bad_wolf_enable_mmap.sql`：世界库17521大灰狼ExtraFlags16897→513，仅移除MMAP_FORCE_DISABLE。本地验证及幂等复跑后按站长授权应用云端，已核实513；运行模板缓存须下次服务启动加载，未reload/重启、未做追逐验收。

## 结构变更（无编号，手工执行）

- `ahbot_price_pair_schema.sql`
- `ahbot_price_recipe_schema.sql`
- `ahbot_virtual_price_schema.sql`

## ahbot/经济（29 个）

- `101_刷点上限放开_GO组全刷.sql`
- `103_工头与奴隶主死亡解放奴隶.sql`
- `105_修两处相位死行.sql`
- `106_上游spell数据修正_脱战保留与术士T5.sql`
- `107_34700过敏反应只作用于玩家单位.sql`
- `108_奎岛阶段清理_恢复负事件刷怪标注.sql`
- `110_斯克提斯卡利鸟协战修复_切阵营并攻击玩家.sql`
- `111_AH上架商人可交易配方_固定商人价.sql`
- `112_元素类16件退出MM目录改category0.sql`
- `114_埃博尔保镖随主人变友善.sql`
- `116_物品名按官方API修正.sql`
- `118_矿锭加入MM书目_按矿石成本定价.sql`
- `119_魔铁宝箱data1补齐.sql`
- `121_矿石锭与致密石头补齐cat1.sql`
- `122_附魔材料强效次级按3倍对齐.sql`
- `123_棱光碎片定价方向修正.sql`
- `124_cat1挂单量统一为10组.sql`
- `126_矿石锭成对定价入库.sql`
- `127_ahbot复合锭配方表.sql`
- `128_库斯卡宝箱任务碎片恢复任务限定.sql`
- `129_卡拉伯尔鬼骑士四个刷新点统一巡逻.sql`
- `130_任务伪装不再被变形顶掉.sql`
- `131_快慢档升级_整合.sql`
- `132_ahbot去掉曝光与库存上限_按target补满.sql`
- `133_钓鱼_补全skill_fishing_base_level缺失区域.sql`
- `135_纳苏恩对话顺序_修正.sql`
- `136_ahbot金币流水定价_加列.sql`
- `137_刀锋山军团高射炮_改用可见开火法术.sql`
- `140_刀锋山高射炮_40075位置型效果脚本.sql`

## 中文 locale/翻译（16 个）

- `063_翻译错译修复_已确认17条.sql`
- `064_翻译错译修复_第二批.sql`
- `065_任务进度_ReqSpellCast修复.sql`
- `066_任务10607预言神殿中文名修复.sql`
- `067_NPC21382改为近战模式.sql`
- `068_试飞任务对话自动下坐骑.sql`
- `069_任务10911邪能火炮可被魅惑修复.sql`
- `070_删除离群刷点65905.sql`
- `071_刷新时间整改_整合版.sql`
- `072_翻译修正_侵占者古罗克.sql`
- `073_任务坐骑奖励改为多选一.sql`
- `075_精英刷新统一600秒.sql`
- `076_补哈兰NPC刷点.sql`
- `077_任务物品多重拾取_排除可交易.sql`
- `079_中文locale修复_统一整合版.sql`
- `080_中文中点回退为半角点.sql`

## 任务/NPC/刷新（18 个）

- `021_拍卖师克雷斯克表弟.sql`
- `030_中文locale更新包.sql`
- `031_upstream法术修复.sql`
- `031_中文locale整合完整包.sql`
- `032_中文locale补全_tbc_zh.sql`
- `033_中文locale其他表_tbc_zh.sql`
- `033b_quest_tbc_zh.sql`
- `034_元素套装包裹加四个基础图腾.sql`
- `035_任务物品每人一份_MULTI_DROP.sql`
- `037_关闭竞技场赛季事件.sql`
- `038_矿脉刷新加速.sql`
- `039_修复太阳之井水瓶递归叠层.sql`
- `040_任务目标数量修正_wlk文本对齐.sql`
- `051_矿脉组MaxCount提高.sql`
- `053_修复NPC26092_S3装备.sql`
- `054_公正徽章与铁匠分阶段解锁_整合版.sql`
- `055_ahbot_做市商与商品分类_整合.sql`
- `057_出生点路径错位修复合集.sql`

## 任务/掉率/价格（17 个）

- `081_超稀有掉落提升.sql`
- `082_哈兰回归原版事件逻辑_删除预置刷点.sql`
- `083_灵魂猎手伤害修复.sql`
- `084_附魔材料价按分解期望重定.sql`
- `085_ahbot报价每日限额字段.sql`
- `086_ahbot收购日预算表.sql`
- `087_掉落比例提升_能量枯竭+暗月卡牌+全紫装.sql`
- `090_ahbot去掉材料钉价_交回价格发现.sql`
- `091_任务10961沼泽花击飞修复.sql`
- `093_哈兰NPC静态刷点_原版真实坐标.sql`
- `094_任务10853_图腾光环修复.sql`
- `095_精华强弱效套利修复_强效价重定为次级3倍.sql`
- `096_虚空水晶价按新紫装价重定.sql`
- `097_至尊二戒掉率提高_0.1改为0.5.sql`
- `099_ahbot机制优化与成交日志.sql`
- `264_20261124_world_epic_60345_chance_001.sql`：世界库仅将怪物掉落表中引用60345的670条外层概率设为0.01%，其他池、21件组内等概率和引用次数不动；081/087之后执行。本地两次670/0行，十表其他记录不变；2026-11-24云端主库执行670行、从库一致。未推进marker、未执行其他队列文件，未reload/重启，待正常维护加载。
- `270_20261129_world_epic_classic_001_outland_010.sql`：世界库把经典世界紫装 60300-60344 外层 1.25%→0.01%（1,594 行）、外域世界紫装 60345 外层 0.01%→0.1%（670 行）；60346 与 60344 的 100% 必掉行（NPC 15818，上游原值）不动；item_loot 31952 保持 0.01%。本地首跑改 2,264 行、复跑 0 行，十表仅 creature_loot_template 变化；2026-11-29 12:36 云端主库执行 2,264 行、从库一致，未推进 marker、未 reload/重启。

## 副本/法术/事件（32 个）

- `141_broadcast_text男版空白补全.sql`
- `142_以太鳐巡逻路径抬高.sql`
- `143_任务11010互斥_Kronk坐姿.sql`
- `145_暗影迷宫秘教召唤师_改为每场战斗一次召唤.sql`
- `146_静态脏数据清理_队形组id笔误与无效刷怪组引用.sql`
- `147_能源舰机械师5540055_路径点悬空修正.sql`
- `148_broadcast_text_locale_中文男版空白补全.sql`
- `149_时光之穴索莉多米19935_补巡逻路径.sql`
- `150_禁魔监狱_空刷点补回本体.sql`
- `151_西瘟疫之地矿点_补刷怪组成员.sql`
- `152_暴风城战场使者组_补候选entry.sql`
- `153_幽暗沼泽泥沼巨人生长_修正.sql`
- `154_法术列表_清理无效法术行.sql`
- `155_法术列表_清理与他套重复的施法行.sql`
- `156_暗影迷宫秘教召唤师_召唤时机改为生命50以下.sql`
- `157_暗影迷宫沃尔皮尔_intro喊话补中文.sql`
- `158_炼金三专精互斥_挂RequiredCondition.sql`
- `162_箱子掉落_最终版.sql`
- `163_专精互斥_四组任务挂RequiredCondition.sql`
- `164_锻造专精奖励改走RewSpellCast_收口脚本路径.sql`
- `165_清理_门与按钮的残留重生计时.sql`
- `166_幽暗沼泽泥沼巨人_激怒事件按官方清单对齐.sql`
- `167_EventAI难度位修正_第二批.sql`
- `170_纳杉地面火_陷阱直径修正.sql`
- `171_阿弗鲁的宝珠_法术29764补召唤脚本.sql`
- `172_副本入口等级_禁魔监狱生态船能源舰改为65.sql`
- `173_副本进入等级_破碎大厅与蒸汽地窟改65_海山提示文本改70_平台出口清文本.sql`
- `174_恐惧魔补恐惧触发光环_深渊烈焰行者改官方技能.sql`
- `260_太阳井高地开门任务改为背叛者之死.sql`（旧太阳井任务门槛已被269替代，重放后须最后执行269。）
- `261_20261123_魔导师平台任务前置与入口.sql`（旧额外任务前置已被269取消，平台70级/普通无任务/英雄11492保留；重放后须最后执行269。）
  旧配套角色库清理脚本已移至 [禁用归档](deprecated/core-sql/reset_magisters_terrace_quest.sql.disabled)，禁止执行；269不清理角色进度。
- `262_副本_破碎大厅_刽子手英雄静态刷点.sql`（世界库。英雄破碎大厅 17301 静态刷点 guid 5400345，处决事件锚点。配套源码改动见 KNOWN_ISSUES `[AI/脚本] 副本与事件脚本修复` 的 2026-11-23 小节。）
- `269_20261127_badge_and_sunwell_progression.sql`
- `272_20261206_netherspite_red_beam_boss_damage_reduction.sql`（世界库。30466 补 SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN(87) -1%/层：虚空幽龙吃红光束时 Boss 每跳 -1% 受伤；配套脚本改动同批提交。）

## PlayerBots 独立入口

本服bot SQL已按站长要求迁至 [模块角色库目录](<../src/modules/PlayerBots/sql/characters/README.md>)，逐份有效性与禁用理由只维护在该索引。核心NPC/法术/物品/角色机制补丁仍留dev；三份旧测试假人/自动门核心归档保留在 `deprecated/core-sql/` 并维持.disabled。核心市场AHBot与PlayerBots内置AhBot属于不同实现，核心AHBot补丁仍留此处。

基础数据仍用 [独立导入工具](<../contrib/playerbot-data/README.md>) 与65表manifest；旧编号链不作为恢复流程。模块新增迁移及本服增量补丁在模块索引选择，不通过核心marker判断是否已执行。运行状态不从本地覆盖生产，私人策略与手调值按独立导入规则保留。

## 建库/环境（15 个）

- `001_2026.7修复sql.sql`
- `002_紧急征召任务线_完整最终版_tbcmangos.sql`
- `003_功能性sql.sql`
- `004_修复locales_gameobject.sql`
- `005_ZG召唤boss修复.sql`
- `006_原始难度恢复.sql`
- `007_MT_Wretched_fix.sql`
- `008_修复邓莫罗生物路径错配.sql`
- `009_开放npc_info命令.sql`
- `010_guid8166路径修复.sql`
- `011_中文locale修正.sql`
- `012_中文locale修正_AC.sql`
- `015_集合石使用等级不限.sql`
- `016b_撤销maxcount修改.sql`
- `017_达纳苏斯护卫跟随.sql`
