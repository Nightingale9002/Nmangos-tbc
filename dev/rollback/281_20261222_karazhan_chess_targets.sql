-- World database. TBC-DB 01064aea. Poison Cloud and Shadow Mend only.
DELETE FROM spell_script_target WHERE type = 1 AND inverseEffectMask = 0
  AND ((entry IN (37469,37775) AND targetEntry IN (17211, 21160, 21664, 21682, 21683, 21684))
    OR (entry = 37824 AND targetEntry IN (17469, 21726, 21747, 21748, 21750, 21752)));
INSERT IGNORE INTO spell_script_target (entry, type, targetEntry, inverseEffectMask) VALUES
    (37469, 1, 17469, 0), (37469, 1, 21726, 0), (37469, 1, 21747, 0),
    (37469, 1, 21748, 0), (37469, 1, 21750, 0), (37469, 1, 21752, 0),
    (37775, 1, 17469, 0), (37775, 1, 21726, 0), (37775, 1, 21747, 0),
    (37775, 1, 21748, 0), (37775, 1, 21750, 0), (37775, 1, 21752, 0);
