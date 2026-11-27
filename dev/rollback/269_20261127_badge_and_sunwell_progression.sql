-- World database. Restore the audited pre-267/268 progression requirements.
UPDATE conditions
SET value1 = 10445,
    comments = 'Gera badge P3 gate - quest 10445 Vials of Eternity'
WHERE condition_entry = 28023 AND type = 8 AND value1 = 11178
  AND value2 = 0 AND value3 = 0 AND value4 = 0 AND flags = 0
  AND comments = 'Gera badge advanced gate - quest 11178 Blood of the Warlord rewarded';

UPDATE quest_template
SET PrevQuestId = 11007
WHERE entry = 11550 AND PrevQuestId = 10959;

UPDATE quest_template
SET PrevQuestId = 11550
WHERE entry = 11488 AND PrevQuestId = 0;

UPDATE areatrigger_teleport
SET required_quest_done = 10959,
    status_failed_text = 'You must be level 70, be in a raid group, and complete The Fall of the Betrayer to enter.'
WHERE id = 4889 AND target_map = 580 AND required_quest_done = 11550
  AND status_failed_text = 'You must be level 70, be in a raid group, and complete Enter, the Deceiver... to enter.';

UPDATE locales_areatrigger_teleport
SET Text_loc4 = '进入太阳之井高地需要达到70级、加入团队并完成《背叛者之死》。'
WHERE Entry = 4889
  AND Text_loc4 = '进入太阳之井高地需要达到70级、加入团队并交付《欺诈者降临》。';
