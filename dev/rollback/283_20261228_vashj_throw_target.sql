-- World DB. Only use for a row changed from 0x00080000 by patch 283.
UPDATE spell_template
SET AttributesEx = 0x00080000
WHERE Id = 38134 AND AttributesEx = 0x04080000
  AND Effect1 = 24 AND EffectImplicitTargetA1 = 21 AND EffectImplicitTargetB1 = 0
  AND EffectItemType1 = 31088 AND Effect2 = 0 AND Effect3 = 0;
