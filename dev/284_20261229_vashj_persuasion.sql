-- World DB. Persuasion selects combatants. The old players-only fix
-- wrote ONLY_PEACEFUL_TARGETS to AttributesEx. Keep ONLY_ON_PLAYER in AttributesEx3.
UPDATE spell_template
SET AttributesEx = 0
WHERE Id = 38511 AND AttributesEx = 0x00000100 AND AttributesEx3 = 0x00000100
  AND Effect1 = 6 AND EffectApplyAuraName1 = 177 AND MaxAffectedTargets = 2
  AND EffectImplicitTargetA1 = 22 AND EffectImplicitTargetB1 = 15;
