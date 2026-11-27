-- World database. Area trigger 4889 is the entrance to Sunwell Plateau (580).
-- Historical gate, superseded by consolidated patch 269 on 2026-11-27. Apply 269 last.
-- The server loads this row at startup.
START TRANSACTION;

UPDATE areatrigger_teleport
SET required_quest_done = 10959,
    status_failed_text = 'You must be level 70, be in a raid group, and complete The Fall of the Betrayer to enter.'
WHERE id = 4889 AND target_map = 580;

INSERT INTO locales_areatrigger_teleport (Entry, Text_loc4)
SELECT id, '进入太阳之井高地需要达到70级、加入团队并完成《背叛者之死》。'
FROM areatrigger_teleport
WHERE id = 4889 AND target_map = 580
ON DUPLICATE KEY UPDATE Text_loc4 = VALUES(Text_loc4);

COMMIT;
