-- World database. Quest templates and entrance requirements are loaded at startup.
START TRANSACTION;

-- Kael'thas and the Verdant Sphere -> Enter, the Deceiver... -> Magisters' Terrace.
UPDATE quest_template SET PrevQuestId = 11007 WHERE entry = 11550;
UPDATE quest_template SET PrevQuestId = 11550 WHERE entry = 11488;

-- Open the normal entrance. Heroic unlocks after turning in Hard to Kill.
UPDATE areatrigger_teleport
SET required_level = 0,
    required_quest_done = 0,
    required_quest_done_heroic = 11492
WHERE id = 4887 AND target_map = 585;

COMMIT;
