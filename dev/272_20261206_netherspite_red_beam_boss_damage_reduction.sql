-- 虚空幽龙（Netherspite，creature 15689）红光束打在 Boss 身上的减伤
-- 官方：红光束每跳令 Boss 受到伤害 -1%，buff 持续 5 秒、可叠层（2007/2008 WoWWiki、现行 Warcraft Wiki）。
-- 本服现状：脚本每秒给 Boss 重上 30466，但 30466（2.4.3 客户端数据）只有 Effect1 = 每秒回 1 血，没有减伤。
-- 本补丁给 30466 补上 Effect2 = SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN(87)，-1%（EffectBasePoints=-2），
-- EffectMiscValue=127 表示全系；30466 原有 StackAmount=99、DurationIndex=28(5s)，脚本每秒重上会自然叠层。
-- 只作用于 Netherspite 的 30466（全库仅 boss_netherspite 与机器人清理动作引用）。
-- 目标库：tbcmangos。生效：维护重启时随 spell_template 加载；不要 reload。
-- 回滚：dev/rollback/272_20261206_netherspite_red_beam_boss_damage_reduction.sql
USE tbcmangos;

UPDATE `spell_template`
SET `Effect2` = 6,
    `EffectDieSides2` = 1,
    `EffectBasePoints2` = -2,
    `EffectApplyAuraName2` = 87,
    `EffectImplicitTargetA2` = 25,
    `EffectMiscValue2` = 127,
    `EffectAmplitude2` = 0
WHERE `Id` = 30466
  AND `Effect2` = 0;

-- 验证：应为 Effect1=6(回血) + Effect2=6/aura87/-2/misc127，共一行
SELECT `Id`, `SpellName`, `Effect1`, `EffectApplyAuraName1`, `Effect2`, `EffectApplyAuraName2`,
       `EffectBasePoints2`, `EffectDieSides2`, `EffectMiscValue2`, `StackAmount`, `DurationIndex`
FROM `spell_template`
WHERE `Id` = 30466;
