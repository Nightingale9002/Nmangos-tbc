USE tbcmangos;

UPDATE quest_template
SET PrevQuestId = 11550
WHERE entry IN (11526, 11875, 11877, 11880)
  AND PrevQuestId = 0;
