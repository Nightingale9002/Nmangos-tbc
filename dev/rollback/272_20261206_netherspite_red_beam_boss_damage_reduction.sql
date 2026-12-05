-- 回滚 272：把 30466 恢复为原始 2.4.3 数据（只有 Effect1 = 每秒回 1 血）
USE tbcmangos;

UPDATE `spell_template`
SET `Effect2` = 0,
    `EffectDieSides2` = 0,
    `EffectBasePoints2` = 0,
    `EffectApplyAuraName2` = 0,
    `EffectImplicitTargetA2` = 0,
    `EffectMiscValue2` = 0,
    `EffectAmplitude2` = 0
WHERE `Id` = 30466;
