-- World database. Quest templates and entrance requirements are loaded at startup.
-- Custom quest prerequisites superseded by consolidated patch 269 on 2026-11-27.
-- Apply 269 last. The former character quest reset script is retired; do not run it.
START TRANSACTION;

-- Kael'thas and the Verdant Sphere -> Enter, the Deceiver... -> Magisters' Terrace.
UPDATE quest_template SET PrevQuestId = 11007 WHERE entry = 11550;
UPDATE quest_template SET PrevQuestId = 11550 WHERE entry = 11488;

-- Both difficulties require level 70. Heroic also requires turning in Hard to Kill.
UPDATE areatrigger_teleport
SET required_level = 70,
    required_quest_done = 0,
    required_quest_done_heroic = 11492
WHERE id = 4887 AND target_map = 585;

COMMIT;
