-- World database. TBC-DB 01064aea. Poison Cloud and Shadow Mend only.
DELETE FROM spell_script_target WHERE type = 1 AND inverseEffectMask = 0
  AND ((entry IN (37469,37775) AND targetEntry IN (17469, 21726, 21747, 21748, 21750, 21752)));
INSERT IGNORE INTO spell_script_target (entry, type, targetEntry, inverseEffectMask) VALUES
    (37469, 1, 17211, 0), (37469, 1, 21160, 0), (37469, 1, 21664, 0),
    (37469, 1, 21682, 0), (37469, 1, 21683, 0), (37469, 1, 21684, 0),
    (37775, 1, 17211, 0), (37775, 1, 21160, 0), (37775, 1, 21664, 0),
    (37775, 1, 21682, 0), (37775, 1, 21683, 0), (37775, 1, 21684, 0),
    (37824, 1, 17469, 0), (37824, 1, 21726, 0), (37824, 1, 21747, 0),
    (37824, 1, 21748, 0), (37824, 1, 21750, 0), (37824, 1, 21752, 0);
