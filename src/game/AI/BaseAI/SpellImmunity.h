/*
 * This file is part of the CMaNGOS Project. See AUTHORS file for Copyright information
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */

#ifndef MANGOS_AI_SPELL_IMMUNITY_H
#define MANGOS_AI_SPELL_IMMUNITY_H

#include "Entities/Unit.h"
#include "Spells/SpellMgr.h"
#include "Spells/Scripts/SpellScript.h"

namespace AI
{
namespace SpellImmunityDetail
{
// Effects with another execution path (scripts, summons, triggers, caster movement,
// area auras, etc.) cannot be rejected using one explicit unit's immunity.
inline bool IsOrdinaryHostileEffect(SpellEntry const* spellInfo, SpellEffectIndex index)
{
    switch (spellInfo->Effect[index])
    {
        case SPELL_EFFECT_SCHOOL_DAMAGE:
        case SPELL_EFFECT_ENVIRONMENTAL_DAMAGE:
        case SPELL_EFFECT_HEALTH_LEECH:
        case SPELL_EFFECT_WEAPON_DAMAGE_NOSCHOOL:
        case SPELL_EFFECT_WEAPON_PERCENT_DAMAGE:
        case SPELL_EFFECT_WEAPON_DAMAGE:
        case SPELL_EFFECT_NORMALIZED_WEAPON_DMG:
        case SPELL_EFFECT_POWER_DRAIN:
        case SPELL_EFFECT_POWER_BURN:
        case SPELL_EFFECT_INTERRUPT_CAST:
        case SPELL_EFFECT_KNOCK_BACK:
        case SPELL_EFFECT_DISPEL:
        case SPELL_EFFECT_DISPEL_MECHANIC:
            return true;
        case SPELL_EFFECT_APPLY_AURA:
            if (IsSpellEffectDamage(*spellInfo, index))
                return true;
            switch (spellInfo->EffectApplyAuraName[index])
            {
                case SPELL_AURA_MOD_CONFUSE:
                case SPELL_AURA_MOD_FEAR:
                case SPELL_AURA_MOD_TAUNT:
                case SPELL_AURA_MOD_STUN:
                case SPELL_AURA_MOD_ROOT:
                case SPELL_AURA_MOD_SILENCE:
                case SPELL_AURA_MOD_PACIFY:
                case SPELL_AURA_MOD_PACIFY_SILENCE:
                case SPELL_AURA_MOD_DISARM:
                case SPELL_AURA_MOD_DECREASE_SPEED:
                case SPELL_AURA_MOD_ATTACKSPEED:
                case SPELL_AURA_MOD_CASTING_SPEED_NOT_STACK:
                case SPELL_AURA_MOD_DAMAGE_DONE:
                case SPELL_AURA_MOD_DAMAGE_TAKEN:
                case SPELL_AURA_MOD_DAMAGE_PERCENT_DONE:
                case SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN:
                case SPELL_AURA_MOD_RESISTANCE:
                case SPELL_AURA_MOD_RESISTANCE_PCT:
                case SPELL_AURA_MOD_STAT:
                case SPELL_AURA_MOD_TOTAL_STAT_PERCENTAGE:
                case SPELL_AURA_MOD_HIT_CHANCE:
                case SPELL_AURA_MOD_SPELL_HIT_CHANCE:
                case SPELL_AURA_MOD_ATTACK_POWER:
                case SPELL_AURA_MOD_RANGED_ATTACK_POWER:
                case SPELL_AURA_MOD_HEALING_PCT:
                    return true;
                default:
                    return false;
            }
        default:
            return false;
    }
}
}

// A conservative, deterministic admission check, not a prediction of hit rolls.
// Player ownership is deliberately left to the caller: autonomous PetAI also
// uses this check, while Spell::CheckCast preserves player-controlled casting.
inline bool IsSpellIneffectiveForAI(Unit* caster, Unit* target, SpellEntry const* spellInfo)
{
    if (!caster || !target || !spellInfo || caster == target || !target->IsAlive()
        || spellInfo->HasAttribute(SPELL_ATTR_NO_IMMUNITIES)
        || !caster->CanAttackSpell(target, spellInfo))
        return false;

    if (spellInfo->MaxAffectedTargets > 1
        || spellInfo->HasAttribute(SPELL_ATTR_EX2_CHAIN_FROM_CASTER)
        || spellInfo->HasAttribute(SPELL_ATTR_EX4_BOUNCY_CHAIN_MISSILES)
        || spellInfo->HasAttribute(SPELL_ATTR_EX5_MELEE_CHAIN_TARGETING)
        || spellInfo->HasAttribute(SPELL_ATTR_EX5_IMPLIED_TARGETING)
        || SpellScriptMgr::GetSpellScript(spellInfo->Id)
        || SpellScriptMgr::GetAuraScript(spellInfo->Id))
        return false;

    // These may change the actual recipient before immunity is resolved.
    // Inspecting their presence neither rolls a hit nor consumes an aura charge.
    if (target->HasAuraType(SPELL_AURA_SPELL_MAGNET)
        || target->HasAuraType(SPELL_AURA_ADD_CASTER_HIT_TRIGGER)
        || target->HasAuraType(SPELL_AURA_REFLECT_SPELLS)
        || target->HasAuraType(SPELL_AURA_REFLECT_SPELLS_SCHOOL))
        return false;

    uint8 effectMask = 0;
    uint8 firstEffect = MAX_EFFECT_INDEX;
    bool sameTargetGroup = true;
    for (uint8 i = 0; i < MAX_EFFECT_INDEX; ++i)
    {
        if (!spellInfo->Effect[i])
            continue;

        const SpellEffectIndex index = SpellEffectIndex(i);
        if (spellInfo->EffectChainTarget[i] > 1 || spellInfo->EffectTriggerSpell[i]
            || !SpellImmunityDetail::IsOrdinaryHostileEffect(spellInfo, index)
            || IsPositiveEffect(spellInfo, index, caster, target))
            return false;

        const uint32 targetA = spellInfo->EffectImplicitTargetA[i];
        const uint32 targetB = spellInfo->EffectImplicitTargetB[i];
        if ((targetA != TARGET_UNIT_ENEMY && targetA != TARGET_UNIT && targetA != TARGET_NONE)
            || (targetB != TARGET_UNIT_ENEMY && targetB != TARGET_UNIT && targetB != TARGET_NONE)
            || (targetA == TARGET_NONE && targetB == TARGET_NONE))
            return false;

        effectMask |= uint8(1 << i);
        if (firstEffect == MAX_EFFECT_INDEX)
            firstEffect = i;
        else if (targetA != spellInfo->EffectImplicitTargetA[firstEffect]
            || targetB != spellInfo->EffectImplicitTargetB[firstEffect]
            || spellInfo->EffectChainTarget[i] != spellInfo->EffectChainTarget[firstEffect]
            || spellInfo->EffectRadiusIndex[i] != spellInfo->EffectRadiusIndex[firstEffect])
            sameTargetGroup = false;
    }

    if (!effectMask)
        return false;

    // Match the immunity-only part of SpellHitResult, including piercing rules.
    // The damage mask is the candidate spell's actual school, never ALL schools.
    if (target->IsImmuneToSpell(spellInfo, false, effectMask, caster)
        || (IsSpellEffectsDamage(*spellInfo, effectMask)
            && target->IsImmuneToDamage(GetSpellSchoolMask(spellInfo))))
        return true;

    uint8 notImmuneMask = 0;
    for (uint8 i = 0; i < MAX_EFFECT_INDEX; ++i)
        if ((effectMask & (1 << i))
            && !target->IsImmuneToSpellEffect(spellInfo, SpellEffectIndex(i), false))
            notImmuneMask |= uint8(1 << i);

    // AddUnitTarget applies NO_PARTIAL_IMMUNITY per target group. Different
    // implicit target groups are retained unless every effect is ineffective.
    return !notImmuneMask || (sameTargetGroup
        && spellInfo->HasAttribute(SPELL_ATTR_EX4_NO_PARTIAL_IMMUNITY)
        && notImmuneMask != effectMask);
}
}

#endif
