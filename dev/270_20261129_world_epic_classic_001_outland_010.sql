-- ============================================================================
-- 270_20261129_world_epic_classic_001_outland_010.sql（2026-11-29）
--
-- 站长定案（2026-11-29）：世界掉落紫装池回调
--   * 经典世界掉落紫装（参考组 60300-60344）外层几率 → 0.01%
--   * 外域世界掉落紫装（参考组 60345）外层几率 → 0.1%
--   * 杂兵紫装（参考组 60346）不动（保持 2.25% / 4%）
--   * 60344 内 NPC 15818「中校诺克霍尔」那 1 行 100% 必掉：上游 Full_DB 原本就是 100%，
--     081/087 都没动过它 ⇒ 本次也不动。
--
-- 背景（为什么是现在这个值）：
--   dev/081（09-18）把 0.0005% → 0.15%、0.01% → 0.25%；
--   dev/087（09-19）把全部"全紫装"参考组外层写死 ×5 → 0.75% / 1.25%；
--   dev/264（11-24）按站长"60345 调 0.01，其他不动"只把 60345 的 670 行改成 0.01%。
--   ⇒ 现在经典组 1.25% 是原始 0.01% 的 125 倍，本次回调到 0.01%；
--     60345 从 0.01% 提到 0.1%（10 倍，站长本次口径）。
--
-- 机制说明：
--   603xx 组内是 groupid=1、chance=0、等概率选 1 件；外层 ChanceOrQuestChance 是
--   "整组出现率"，单件 = 外层 ÷ 组内件数。本次只改外层，不动组内物品/等概率/数量。
--   `Rate.Drop.Item.Referenced = 1`（云端实测），外层几率即最终几率。
--
-- 范围：
--   creature_loot_template 中：
--     60300-60344 当前 1.25% 的 1,594 行 → 0.01%
--     60345       当前 0.01% 的   670 行 → 0.1%
--   不动：
--     60344 的 1 行 100%（NPC 15818，上游原值）
--     60346（2.25% / 4%，40 行）
--     item_loot_template 31952（Khorium Lockbox）→ 60345 的 0.01%：这是开锁箱路径，
--       不是怪物世界掉落，264 也明确未动；保持 0.01%。
--     gameobject_loot_template：无 603xx 引用。
--
-- 幂等：两条 WHERE 都只匹配"本次改动前"的原值（1.25 与 0.01），目标值 0.01 / 0.1
--   不在匹配集合里 ⇒ 重跑 0 行，不叠加。
--
-- 生效方式：掉落表在 mangosd 启动时载入 → 随正常维护重启生效；不 reload、不重启。
-- ============================================================================

USE tbcmangos;

-- 1) 经典世界掉落紫装 60300-60344：1.25% → 0.01%
UPDATE creature_loot_template
SET ChanceOrQuestChance = 0.01
WHERE mincountOrRef BETWEEN -60344 AND -60300
  AND ROUND(ChanceOrQuestChance, 4) = 1.25;

-- 2) 外域世界掉落紫装 60345：0.01% → 0.1%
UPDATE creature_loot_template
SET ChanceOrQuestChance = 0.1
WHERE mincountOrRef = -60345
  AND ROUND(ChanceOrQuestChance, 4) = 0.01;

-- ---------------------------------------------------------------------------
-- 校验
-- ---------------------------------------------------------------------------
-- 1) 经典组应全部 0.01%（预期 1594），且 100% 行仍在（预期 1）
SELECT 'classic 60300-60344 at 0.01' AS check_name, COUNT(*) AS n
  FROM creature_loot_template
 WHERE mincountOrRef BETWEEN -60344 AND -60300
   AND ROUND(ChanceOrQuestChance, 4) = 0.01;

SELECT 'classic 60300-60344 at 100 (15818)' AS check_name, COUNT(*) AS n
  FROM creature_loot_template
 WHERE mincountOrRef BETWEEN -60344 AND -60300
   AND ChanceOrQuestChance >= 100;

-- 2) 经典组不应再有 1.25%
SELECT 'classic leftover at 1.25 (expect 0)' AS check_name, COUNT(*) AS n
  FROM creature_loot_template
 WHERE mincountOrRef BETWEEN -60344 AND -60300
   AND ROUND(ChanceOrQuestChance, 4) = 1.25;

-- 3) 外域组应全部 0.1%（预期 670）
SELECT 'outland 60345 at 0.1' AS check_name, COUNT(*) AS n
  FROM creature_loot_template
 WHERE mincountOrRef = -60345
   AND ROUND(ChanceOrQuestChance, 4) = 0.1;

-- 4) 60346 不动（预期 40 行，2.25/4）
SELECT '60346 rows unchanged' AS check_name, COUNT(*) AS n,
       ROUND(MIN(ChanceOrQuestChance), 2) AS min_pct,
       ROUND(MAX(ChanceOrQuestChance), 2) AS max_pct
  FROM creature_loot_template
 WHERE mincountOrRef = -60346;
