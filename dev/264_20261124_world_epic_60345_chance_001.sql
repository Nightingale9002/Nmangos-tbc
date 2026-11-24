-- World database: tbcmangos.
-- 2026-11-24: set only creature references to world epic pool 60345 to 0.01%.
-- Pool contents, equal item selection, reference counts and other pools stay unchanged.
-- Apply after historical 081/087. Repeating this assignment is idempotent.
-- The item_loot_template reference is already 0.01% and needs no change.
-- Loot templates are cached: load at the next authorized normal maintenance;
-- do not reload or restart the server for this patch.

UPDATE creature_loot_template
SET ChanceOrQuestChance = 0.01
WHERE mincountOrRef = -60345;
