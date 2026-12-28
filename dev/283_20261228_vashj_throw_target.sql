-- World DB. Throw Tainted Core must resolve a recipient before the item
-- is consumed. Keep EXCLUDE_CASTER and add REQUIRE_ALL_TARGETS.
UPDATE spell_template
SET AttributesEx = AttributesEx | 0x04000000
WHERE Id = 38134 AND AttributesEx = 0x00080000
  AND Effect1 = 24 AND EffectImplicitTargetA1 = 21 AND EffectImplicitTargetB1 = 0
  AND EffectItemType1 = 31088 AND Effect2 = 0 AND Effect3 = 0;
