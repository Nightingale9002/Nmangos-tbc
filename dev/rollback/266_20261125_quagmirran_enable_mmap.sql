-- World database. Roll back only the exact values written by patch 266.
UPDATE creature_template SET ExtraFlags = 49152 WHERE Entry = 17942 AND ExtraFlags = 32768;
UPDATE creature_template SET ExtraFlags = 49153 WHERE Entry = 19894 AND ExtraFlags = 32769;
