#pragma once

#include "Entities/Player.h"
#include "Spells/SpellAuras.h"
#include "World/World.h"

namespace Combat
{
    // Evaluate without mutating combat state so snapshots can include both branches.
    inline int32 HealthRegeneration(Player const& player, bool inCombat, uint32 diff)
    {
        float amount=0.0f;
        if (!inCombat || player.HasAuraType(SPELL_AURA_MOD_REGEN_DURING_COMBAT))
        {
            amount=player.OCTRegenHPPerSpirit()*sWorld.getConfig(CONFIG_FLOAT_RATE_HEALTH);
            if (!inCombat)
            {
                for (auto* aura : player.GetAurasByType(SPELL_AURA_MOD_HEALTH_REGEN_PERCENT))
                    amount*=(100.0f+aura->GetModifier()->m_amount)/100.0f;
            }
            else
                amount*=player.GetTotalAuraModifier(SPELL_AURA_MOD_REGEN_DURING_COMBAT)/100.0f;
            if (!player.IsStandState())
                amount*=1.5f;
        }
        amount+=player.GetTotalAuraModifier(SPELL_AURA_MOD_HEALTH_REGEN_IN_COMBAT);
        if (amount<0) amount=0;
        return int32(amount*float(diff)/1000);
    }

    inline float RageDecay(Player const& player, uint32 diff)
    {
        float amount=uint32(float(diff)/200)*2.5*sWorld.getConfig(CONFIG_FLOAT_RATE_POWER_RAGE_LOSS);
        for (auto* aura : player.GetAurasByType(SPELL_AURA_MOD_POWER_REGEN_PERCENT))
            if (aura->GetModifier()->m_miscvalue==int32(POWER_RAGE))
                amount*=(aura->GetModifier()->m_amount+100)/100.0f;
        return amount;
    }
}
