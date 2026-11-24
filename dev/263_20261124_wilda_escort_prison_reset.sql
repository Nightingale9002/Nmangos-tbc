-- World database: tbcmangos. Requires the matching core condition
-- world_map_outland::CheckConditionCriteriaMeet(WILDA_NOT_ESCORTING = 21027).
-- The keeper's delayed reset and repeated deaths must not interrupt quest 10451.
-- Check each action after its buddy has been resolved; a missing original keeper
-- can otherwise skip the command 31 guard while GUID-addressed actions still run.
-- The nearby prison trigger must respect the same escort state.
-- Idempotent. Apply with the matching binary on the next normal maintenance;
-- do not reload scripts into an older core.
-- Rollback: set condition_id back to 0 on the rows below, then delete conditions
-- 2102701/2102702. No timers, paths, spawn positions or respawn times are changed.

START TRANSACTION;

INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `value3`, `value4`, `flags`, `comments`)
VALUES
    (2102701, 18, 21027, 0, 0, 0, 0, 'Wilda prison: source must not be escorting'),
    (2102702, 18, 21027, 0, 0, 0, 2, 'Wilda prison: target must not be escorting (swap source/target)')
ON DUPLICATE KEY UPDATE
    `type` = VALUES(`type`), `value1` = VALUES(`value1`), `value2` = VALUES(`value2`),
    `value3` = VALUES(`value3`), `value4` = VALUES(`value4`), `flags` = VALUES(`flags`),
    `comments` = VALUES(`comments`);

UPDATE `dbscripts_on_creature_death`
SET `condition_id` = 2102701
WHERE `id` = 20795 AND `buddy_entry` = 21027 AND `search_radius` = 86832
    AND `data_flags` IN (20, 28) AND `condition_id` IN (0, 2102701);

UPDATE `dbscripts_on_creature_movement`
SET `condition_id` = 2102701
WHERE `id` = 2104101 AND `command` = 3 AND `buddy_entry` = 21027
    AND `data_flags` = 8 AND `condition_id` IN (0, 2102701);

UPDATE `dbscripts_on_creature_movement`
SET `condition_id` = 2102702
WHERE `id` = 2104101 AND `command` = 15 AND `buddy_entry` = 21027
    AND `data_flags` = 1 AND `condition_id` IN (0, 2102702);

COMMIT;
