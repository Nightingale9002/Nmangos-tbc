-- World database. G'eras advanced badge tier, including ilvl 136 cloaks
-- and Nether Vortex: require rewarded quest 11178 (Blood of the Warlord).
-- Change only the audited old condition. Vendor rows and other gates stay intact.
-- Loaded at server startup; do not reload conditions on the live server.
UPDATE conditions
SET value1 = 11178,
    comments = 'Gera badge advanced gate - quest 11178 Blood of the Warlord rewarded'
WHERE condition_entry = 28023 AND type = 8 AND value1 = 10445
  AND value2 = 0 AND value3 = 0 AND value4 = 0 AND flags = 0;
