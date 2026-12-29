-- World DB. Roll back only a row changed by patch 284.
UPDATE spell_template
SET AttributesEx = 0x00000100
WHERE Id = 38511 AND AttributesEx = 0 AND AttributesEx3 = 0x00000100
  AND Effect1 = 6 AND EffectApplyAuraName1 = 177 AND MaxAffectedTargets = 2
  AND EffectImplicitTargetA1 = 22 AND EffectImplicitTargetB1 = 15;
