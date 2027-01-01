#pragma once
#include "Entities/Unit.h"
#include "Spells/SpellMgr.h"
#include "Util/Util.h"

namespace Combat
{
using AbilityDie = Die<UnitCombatDieSide, UNIT_COMBAT_DIE_HIT, NUM_UNIT_COMBAT_DIE_SIDES>;

inline AbilityDie MeleeSpellDie(Unit* caster, Unit* victim, SpellEntry const* spell)
{
    AbilityDie die;
    die.set(UNIT_COMBAT_DIE_MISS, caster->CalculateSpellMissChance(victim, SPELL_SCHOOL_MASK_NORMAL, spell));
    die.set(UNIT_COMBAT_DIE_RESIST, caster->CalculateSpellResistChance(victim, SPELL_SCHOOL_MASK_NORMAL, spell));
    if (victim->CanReactOnAbility(spell))
    {
        const WeaponAttackType attack = GetWeaponAttackType(spell);
        if (victim->CanDodgeAbility(caster, spell))
            die.set(UNIT_COMBAT_DIE_DODGE, victim->CalculateEffectiveDodgeChance(caster, attack, spell));
        if (victim->CanParryAbility(caster, spell))
            die.set(UNIT_COMBAT_DIE_PARRY, victim->CalculateEffectiveParryChance(caster, attack, spell));
        if (victim->CanDeflectAbility(caster, spell))
            die.set(UNIT_COMBAT_DIE_DEFLECT, victim->CalculateAbilityDeflectChance(caster, spell));
        if (victim->CanBlockAbility(caster, spell, true))
            die.set(UNIT_COMBAT_DIE_BLOCK, victim->CalculateEffectiveBlockChance(caster, attack, spell));
    }
    return die;
}

inline AbilityDie MagicSpellDie(Unit* caster, Unit* victim, SpellEntry const* spell, SpellSchoolMask mask)
{
    AbilityDie die;
    die.set(UNIT_COMBAT_DIE_RESIST, caster->CalculateSpellResistChance(victim, mask, spell));
    return die;
}

inline SpellMissInfo AbilityMiss(UnitCombatDieSide side)
{
    switch (side)
    {
        case UNIT_COMBAT_DIE_MISS: return SPELL_MISS_MISS;
        case UNIT_COMBAT_DIE_RESIST: return SPELL_MISS_RESIST;
        case UNIT_COMBAT_DIE_DODGE: return SPELL_MISS_DODGE;
        case UNIT_COMBAT_DIE_PARRY: return SPELL_MISS_PARRY;
        case UNIT_COMBAT_DIE_DEFLECT: return SPELL_MISS_DEFLECT;
        case UNIT_COMBAT_DIE_BLOCK: return SPELL_MISS_BLOCK;
        default: return SPELL_MISS_NONE;
    }
}

inline int32 MissRefund(SpellMissInfo miss, int32 cost)
{
    switch (miss)
    {
        case SPELL_MISS_MISS:
        case SPELL_MISS_DODGE:
        case SPELL_MISS_PARRY:
        case SPELL_MISS_DEFLECT: return int32(float(cost) * 0.8f);
        default: return 0;
    }
}
}
