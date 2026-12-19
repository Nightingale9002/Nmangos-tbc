-- World database. MMAP_FORCE_DISABLE (0x4000) for Hydross's phase-change summons.
UPDATE creature_template
SET ExtraFlags = ExtraFlags | 16384
WHERE Entry IN (22035, 22036) AND ExtraFlags = 1048576;
