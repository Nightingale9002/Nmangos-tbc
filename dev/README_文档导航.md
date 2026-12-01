# dev 文档导航（按主题查阅）

> 新会话只需项目根 `AGENTS.md`；本页用于查技术结论或修改技术文档，不要求每次全文读取。先搜主题/符号，再读正文所需小节。这里不重复修复结论、不滚动堆放历史更新摘要。

## 〇、书写规范
- 技术问题、运维结论和代码验收统一并入 `KNOWN_ISSUES.md` 既有主题，同一主题一章；误报不记，dev 不另立技术 md（站长点名除外）。记录前先与站长确认；站长已明确要求的文档整理直接执行。
- 章节用 `## [分类] 名称`，复用正文现有分类。内部按现象、根因/来源、修复、验证证据与覆盖范围、实际缺口组织；不把计划写成已完成，也不堆部署状态标签。
- 结论必须有一手证据；区分实现、编译、离线测试和游戏实测。代码定位写 `文件 → 符号名()`；旧结论被取代须注明日期与替代内容，不抹掉历史事实。
- 新主题才开新章；新增/合并/改名后同步本页索引。仅更新正文小节时，不在导航另抄一份进度。
- 本页及总账随源码提交，禁止写云端 IP、密钥路径、口令等敏感信息；那些只在工作区根本地交接。
- 宣发、视频脚本与角色设定留各自项目；原始日志、报告、失败与负对照保留为证据，第三方资料与工具使用指引保持原入口。

## 一、常用文件
| 入口（相对本目录） | 用途 |
|---|---|
| `KNOWN_ISSUES.md` | 技术总账；32 个主题见下节。PlayerBots 合并总章含阶段 A～J 与章内导读表 |
| `SQL_索引.md`、编号 SQL | 核心补丁；bot SQL 见 [模块SQL索引](<../src/modules/PlayerBots/sql/characters/README.md>)，不参与核心marker队列 |
| `功能更新手册_卡布魔兽.md` | 功能入口与使用说明；技术及验收以总账为准 |
| `玩家指南_开门任务与徽章兑换.md` | 面向玩家的路线与兑换指南 |
| `快慢档升级模式_设计文档.md` | 站长指定独立设计；现行数值核对对应 SQL 与实际库 |
| `寻路工具使用手册.md`、`PLAYER_NAV_OBS_标注日志.md` | 寻路工具操作与真人导航观测；历史 off-mesh 补连已废弃，不据旧流程恢复 |
| `部署注意事项_conf文件的坑.md`、`dbc_自定义补丁清单.md` | 配置编码排障与 DBC 存废记录 |
| `内存基线_20260917.md`、`运营分析_人数与常在线玩家_20260922.md` | 历史测量/分析，不能当作当前状态 |
| `patches/README.md` | PlayerBots 子模块维护；当前 HEAD 查实际 git，不照旧提交列表 |
| [单Boss并发测试流程.md](<单Boss并发测试流程.md>) | 站长指定独立流程；按副本人数P、固定N队独立实例并发，含贞洁圣女10×10本地实测与永久item规则 |
| `tools/` | 离线工具；按具体任务查使用说明与依赖 |
| `rollback/`、`hold/`、`deprecated/`、`archive/sql/` | 未验收回退、搁置、废弃与历史 SQL；不当作现行自动执行队列 |

## 二、KNOWN_ISSUES 主题索引

按下列标题在正文搜索定位，不维护易漂移的行号；标题日期是历史范围，不代表当前验收状态。PlayerBots 阶段/专精等细目看该章章首导读及所需小节。

- [地图] 地图素材（Map/VMap/MMap）编号命名规则与全量重烘焙 — 2026-08-19 ~ 2026-09-30
- [寻路] 寻路/地形系统总账（相对上游的全部改动与时间线）— 2026-08-19 ~ 2026-09-16
- [寻路/地形] 卡闪避与孤岛：navmesh 生成参数 + offmesh 补连 — 2026-09-29 ~ 2026-10-15
- [寻路] 移动/追击与碰撞个案（Blink、水下追击、召唤物吸附、拴绳、悬空点）— 2026-08-19 ~ 2026-10-13
- [水移动] 水中移动总账（游泳判定、深度、动画）— 2026-08-18 ~ 2026-10-07
- [内存] mangosd 内存增长与泄漏总账 — 2026-08-17 ~ 2026-10-16
- [崩溃] 服务端崩溃/段错误总账 — 2026-08-23 ~ 2026-10-20
- [稳定性][安全] 登录/握手与断线总账 — 2026-09-18 ~ 2026-09-30
- [客户端兼容] 2.4.3 / 2.5.3 客户端差异与封包 — 2026-10-09 ~ 2026-10-12
- [机制] 飞行/出租车（taxi）总账 — 2026-09-17 ~ 2026-09-24
- [本地化] 中文/译名修正总账 — 2026-09-17 ~ 2026-10-12
- [任务] 任务奖励/坐骑/物品与交付链路 — 2026-08-20 ~ 2026-10-13
- [任务] 任务文本/对话与剧情 NPC — 2026-09-17 ~ 2026-10-05
- [AI] 生物 AI / EventAI 冲突与全库普查 — 2026-09-22 ~ 2026-10-14
- [AI/脚本] 副本与事件脚本修复 — 2026-09-22 ~ 2026-10-13
- [机制] 生物战斗行为（仇恨/Tap/潜行侦测/激怒/宠物）— 2026-09-16 ~ 2026-10-07；含「怪物攻击存储、痛击、乱舞与冲锋双刀核查」（2026-11-14）
- [数据] 刷新时间 / 尸体与重生规则 — 2026-09-17
- [数据] 刷点/刷怪组与静态脏数据 — 2026-09-16 ~ 2026-10-31
- [掉落] 掉率与掉落表审计 — 2026-09-19 ~ 2026-10-12
- [经济] AHBot 价格引擎与结算/回收机制 — 2026-09-01 ~ 2026-09-26
- [经济] AH 市场商人：商品覆盖与库存 — 2026-09-19 ~ 2026-09-26
- [平衡] 装备/徽章/商人分档与数值 — 2026-08-20 ~ 2026-10-02
- [配置/数据] 服务端配置与静态数据基线 — 2026-08-21 ~ 2026-10-14
- [机制] GameObject 重生/NODESPAWN 与陷阱总账 — 2026-09-22 ~ 2026-10-24
- [数据] 副本进入等级与实例内容审计 — 2026-10-10 ~ 2026-10-12
- [核心] 核心引擎与法术数据修复 — 2026-08-30 ~ 2026-10-10
- [运维] 云端运维、部署与流程铁律 — 2026-09-18 ~ 2026-10-02
- [工具/方法] 自研工具与取证方法 — 2026-10-01 ~ 2026-10-16
- [待办] 尚未落地的改动与待定项 — 2026-09-16
- [资源] 矿点（矿脉刷点）三方对比 — 2026-08-29 ~ 2026-09-16
- [机制] 钓鱼技能门槛 — 2026-09-22 ~ 2026-09-27
- [PlayerBots] 机器人与副本 AI 总账（名单/轮换 → 副本行为 → 寻路 → DPS 状态机 → 假人测量 → 调优 → 构建）— 2026-10-16 ~ 2026-11-12；阶段C末含「地面 bot 停步悬空、失败寻路捷径与恢复下落」（2026-11-14）；章首含「Bot 的 PvP 实现现状核查（战场/竞技场/决斗）」（2026-12-01，只读审计：本构建实际编入 WSG/AB/AV/EotS）
## 三、工作区外部入口
- 工作区根 `HANDOFF_卡布魔兽运维.md`：敏感运维交接，按需读取，不提交；长期技术结论看总账。
- 工作区根 `HANDOFF_详细历史存档_2026-09-22.md`：早期交接历史，不是现行操作指令。
- 工作区根 `qq_bot_local/README.md`：QQ 机器人运行与排障。
- 工作区根 `宣传/README.md`：宣传项目入口；事实、视觉规范、文案及各集资料继续在该项目维护。
- 工作区根 `_agent_tmp/`：临时脚本、每轮进度、原始测试报告；不提交。具体工具参数按任务核查，不在导航复制。

## 四、跨会话技术材料证据入口

663 份材料的目录登记不等于逐篇实质验收；原件及失败/负对照保留，长期结论并入总账。完整路径和分类查[逐文件清单](../../_agent_tmp/doc_consolidation_20261112/technical_documents.tsv)。

| 主题 | 登记份数 | 正文位置 | 代表证据入口 |
|---|---:|---|---|
| 路线与寻路 | 161 | [寻路]各主题及 PlayerBots 阶段C | [pullback_expert_20261111](<../../_agent_tmp/pullback_expert_20261111/RESULT.md>)；[closure_all_20261107](<../../_agent_tmp/closure_all_20261107/ACCEPTANCE_CRITERIA_20261110.md>)；[route_diagnostics_20261104](<../../_agent_tmp/route_diagnostics_20261104/route_guard_round12/r17_rescue_verdict.md>) |
| 运维与工具 | 18 | [运维]与[工具/方法] | [deploy_20261113](<../../_agent_tmp/deploy_20261113/RUNBOOK_20261113.md>)；[deployment_recovery_20261112.md](<../../_agent_tmp/deployment_recovery_20261112.md>)；[dungeon_recheck_20261107](<../../_agent_tmp/dungeon_recheck_20261107/log_audit/REPORT.md>) |
| 历史技术研究 | 243 | 按既有机制/核心/PlayerBots主题检索；旧假设保留历史 | [config_unify_20261108_progress.md](<../../_agent_tmp/config_unify_20261108_progress.md>)；[config_unify_20261108_audit.md](<../../_agent_tmp/config_unify_20261108_audit.md>)；[bot_behavior_fixes_20261107_2220](<../../_agent_tmp/bot_behavior_fixes_20261107_2220/RESULT.md>) |
| SQL与静态数据 | 10 | [数据]/[掉落]及 PlayerBots 阶段C SQL整合 | [sql_audit_20261110](<../../_agent_tmp/sql_audit_20261110/audit_report.md>)；[db_上游位置_20261018.md](<../../_agent_tmp/db_上游位置_20261018.md>)；[掉落表_wowhead重做_报告.md](<../../_agent_tmp/掉落表_Wowhead重做_报告.md>) |
| 战斗与职业FSM | 46 | PlayerBots 阶段J及13/14职业口径 | [range_review_20261112](<../../_agent_tmp/range_review_20261112/REPORT.md>)；[manual_haste_20261112](<../../_agent_tmp/manual_haste_20261112/tests/RESULT.md>)；[bot_release_20261110](<../../_agent_tmp/bot_release_20261110/shaman_totem_test/PASS.md>) |
| 准备与仿真监护 | 130 | PlayerBots 阶段C 准备/监护、阶段J治疗准备 | [preparation_20261105](<../../_agent_tmp/preparation_20261105/login_fix_20261106/REPORT.md>)；[water_provisioning_review_20261105.md](<../../_agent_tmp/water_provisioning_review_20261105.md>)；[water_provisioning_20261105](<../../_agent_tmp/water_provisioning_20261105/REPORT.md>) |
| 机制避险与仇恨 | 20 | PlayerBots 躲地板技及阶段J | [boss_mechanics_20261111](<../../_agent_tmp/boss_mechanics_20261111/BEHAVIOR_PROGRESS.md>)；[bot_release_20261110](<../../_agent_tmp/bot_release_20261110/latest_feedback_batch.md>)；[bm_audit_20261111](<../../_agent_tmp/bm_audit_20261111/核查结果.md>) |
| 招募与团队生命周期 | 26 | PlayerBots 阶段I | [leader_follow_20261112](<../../_agent_tmp/leader_follow_20261112/REPORT.md>)；[cloud_bot_roster_20261111](<../../_agent_tmp/cloud_bot_roster_20261111/RESULT.md>)；[recruit_bot_20261106](<../../_agent_tmp/recruit_bot_20261106/cloud/final/DOCS_CLOSEOUT.md>) |
| GameObject | 9 | [机制] GameObject 重生/NODESPAWN 与陷阱总账 | [go_regression_20261111](<../../_agent_tmp/go_regression_20261111/out/summary.md>)；[go_candidate_20261111](<../../_agent_tmp/go_candidate_20261111/REPORT_go_candidate_20261111.md>)；[go_review_baseline_20261111](<../../_agent_tmp/go_review_baseline_20261111/REPORT_go_review_baseline_20261111.md>) |

不批量删除、移动原始报告或改写原始运行结论，避免破坏既有脚本/证据引用；已经读过并合并的独立报告标注统一正文位置。663份原件存在性检查通过，11份字节相同的副本关系登记在[重复证据映射](../../_agent_tmp/doc_consolidation_20261112/duplicate_evidence.json)，其中含负对照与不同测试轮次，保留原路径。旧稿、生成片段与阶段记录在清单中登记其历史属性，不另立第二份现行技术规范。
