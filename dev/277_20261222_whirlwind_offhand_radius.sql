-- World database. Off-hand Whirlwind uses the same radius for both weapon effects.
UPDATE spell_template
SET EffectRadiusIndex2 = 14
WHERE Id = 44949 AND EffectRadiusIndex1 = 14 AND EffectRadiusIndex2 = 0;
