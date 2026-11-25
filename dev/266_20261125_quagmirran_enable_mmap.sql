-- World database. Requires the matching Quagmirran waypoint recovery binary.
-- Restore MMAP for both difficulties; preserve WALK_IN_WATER and INSTANCE_BIND.
-- Guard the audited old values. Do not replay unrelated historical patches.
UPDATE creature_template SET ExtraFlags = 32768 WHERE Entry = 17942 AND ExtraFlags = 49152;
UPDATE creature_template SET ExtraFlags = 32769 WHERE Entry = 19894 AND ExtraFlags = 49153;
