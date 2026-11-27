-- World database. Consolidates retired patches 267 and 268.
-- G'eras advanced badge tier (including ilvl 136 cloaks and Nether Vortex):
-- reward quest 11178 (Blood of the Warlord).
-- Sunwell attunement: 10959 (The Fall of the Betrayer)
-- -> 11550 (Enter, the Deceiver...) -> Sunwell Plateau entrance.
-- Remove the extra prerequisite for quest 11488 (Magisters' Terrace).
-- Preserve the Terrace entrance (level 70, heroic quest 11492), other badge
-- tiers, all vendor rows, and character quest progress.
-- Apply after historical patches 003/260/261. Loaded at startup; no live reload.

UPDATE conditions
SET value1 = 11178,
    comments = 'Gera badge advanced gate - quest 11178 Blood of the Warlord rewarded'
WHERE condition_entry = 28023 AND type = 8 AND value1 = 10445
  AND value2 = 0 AND value3 = 0 AND value4 = 0 AND flags = 0;

UPDATE quest_template
SET PrevQuestId = 10959
WHERE entry = 11550 AND PrevQuestId = 11007;

UPDATE quest_template
SET PrevQuestId = 0
WHERE entry = 11488 AND PrevQuestId = 11550;

UPDATE areatrigger_teleport
SET required_quest_done = 11550,
    status_failed_text = 'You must be level 70, be in a raid group, and complete Enter, the Deceiver... to enter.'
WHERE id = 4889 AND target_map = 580 AND required_quest_done = 10959;

UPDATE locales_areatrigger_teleport
SET Text_loc4 = '进入太阳之井高地需要达到70级、加入团队并交付《欺诈者降临》。'
WHERE Entry = 4889
  AND Text_loc4 = '进入太阳之井高地需要达到70级、加入团队并完成《背叛者之死》。';
