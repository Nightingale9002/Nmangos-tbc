-- Character database. Run once while the world server is stopped as part of patch 261.
-- The archive keeps the original progress for quest 11488.
CREATE TABLE IF NOT EXISTS character_queststatus_backup_261 LIKE character_queststatus;

START TRANSACTION;

INSERT INTO character_queststatus_backup_261
SELECT quest_status.*
FROM character_queststatus AS quest_status
WHERE quest_status.quest = 11488
ON DUPLICATE KEY UPDATE quest = character_queststatus_backup_261.quest;

DELETE quest_status
FROM character_queststatus AS quest_status
JOIN character_queststatus_backup_261 AS backup
  ON backup.guid = quest_status.guid AND backup.quest = quest_status.quest
WHERE quest_status.quest = 11488;

SELECT ROW_COUNT() AS reset_records;

COMMIT;
