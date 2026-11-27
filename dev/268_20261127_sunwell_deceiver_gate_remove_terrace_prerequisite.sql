-- World database. Supersedes the custom quest routing in patches 003/260/261.
-- The Fall of the Betrayer -> Enter, the Deceiver... -> Sunwell Plateau.
-- Remove the extra prerequisite for the Magisters' Terrace quest.
-- Keep its level 70 entrance and heroic quest 11492 requirement unchanged.
-- Apply after historical patches; loaded at startup, no live reload.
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
