-- World database. Effect 0 uses spell points as fixed summon health (s2495 semantics).
UPDATE spell_template SET AttributesServerside = AttributesServerside & ~0x10
WHERE Id IN (8832, 11086, 12506, 15869, 23034, 23035, 23538, 23539,
    23789, 24262, 32194, 32764, 34980, 38780, 43302, 47131)
  AND Effect1 = 28 AND (AttributesServerside & 0x10) <> 0;
