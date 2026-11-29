-- ============================================================================
-- 270 回滚（2026-11-29）
-- 将经典世界紫装 60300-60344 从 0.01% 恢复到 1.25%（1594 行）；
-- 将外域世界紫装 60345 从 0.1% 恢复到 0.01%（670 行）。
-- 60344 的 100% 行（NPC 15818）从未改动，无需回滚。
-- 幂等：只匹配本次目标值，重跑 0 行。
-- ============================================================================

USE tbcmangos;

UPDATE creature_loot_template
SET ChanceOrQuestChance = 1.25
WHERE mincountOrRef BETWEEN -60344 AND -60300
  AND ROUND(ChanceOrQuestChance, 4) = 0.01;

UPDATE creature_loot_template
SET ChanceOrQuestChance = 0.01
WHERE mincountOrRef = -60345
  AND ROUND(ChanceOrQuestChance, 4) = 0.1;
