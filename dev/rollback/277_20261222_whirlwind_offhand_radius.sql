-- World database. Restore the original off-hand Whirlwind radius.
UPDATE spell_template
SET EffectRadiusIndex2 = 0
WHERE Id = 44949 AND EffectRadiusIndex1 = 14 AND EffectRadiusIndex2 = 14;
