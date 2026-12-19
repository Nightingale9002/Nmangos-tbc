-- World database. Revert only the exact flags written by patch 276.
UPDATE creature_template
SET ExtraFlags = 1048576
WHERE Entry IN (22035, 22036) AND ExtraFlags = 1064960;
