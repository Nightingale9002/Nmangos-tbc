-- World database, TBC-DB 750745f0. Restore the pre-279 zero IDs only where the patch value remains.
UPDATE item_template SET DisenchantID = 0 WHERE DisenchantID = 67 AND entry IN (34228, 34231, 34232, 34241, 34242, 34247, 34329, 34331, 34333, 34335, 34336, 34337, 34340, 34341, 34343, 34344, 34355, 34372, 34374, 34376, 34378, 34427, 34430, 35514, 37597);
UPDATE item_template SET DisenchantID = 0 WHERE DisenchantID = 48 AND entry IN (17982);
UPDATE item_template SET DisenchantID = 0 WHERE DisenchantID = 52 AND entry IN (38506);
