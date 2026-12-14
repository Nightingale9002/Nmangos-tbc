-- Remove Enter, the Deceiver... from the Shattered Sun daily quest chains.
-- The Missing Magistrix remains the prerequisite for Blood for Blood and Blast the Gateway.
USE tbcmangos;

UPDATE quest_template
SET PrevQuestId = 0
WHERE entry IN (11526, 11875, 11877, 11880)
  AND PrevQuestId = 11550;
