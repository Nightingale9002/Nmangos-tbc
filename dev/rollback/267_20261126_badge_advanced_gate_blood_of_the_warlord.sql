-- World database. Roll back only the exact condition written by patch 267.
UPDATE conditions
SET value1 = 10445,
    comments = 'Gera badge P3 gate - quest 10445 Vials of Eternity'
WHERE condition_entry = 28023 AND type = 8 AND value1 = 11178
  AND value2 = 0 AND value3 = 0 AND value4 = 0 AND flags = 0
  AND comments = 'Gera badge advanced gate - quest 11178 Blood of the Warlord rewarded';
