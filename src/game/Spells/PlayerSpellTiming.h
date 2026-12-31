/*
 * This file is part of the CMaNGOS Project. See AUTHORS file for Copyright information
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 */

#pragma once
#include "Entities/Player.h"

namespace Combat
{
// Shared by Player and the isolated snapshot reader. Preview must not consume charges.
inline int32 PlayerGCD(Player& player, SpellEntry const& spellEntry, bool consume)
{
    int32 gcdDuration = spellEntry.StartRecoveryTime;
    if (!spellEntry.StartRecoveryCategory && !gcdDuration)
        return 0;

    // gcd modifier auras applied only to self spells and only player have mods for this
    player.ApplySpellMod(spellEntry.Id, SPELLMOD_GLOBAL_COOLDOWN, gcdDuration, consume);

    // apply haste rating
    if (spellEntry.StartRecoveryCategory == 133 && gcdDuration == 1500 &&
        spellEntry.DmgClass != SPELL_DAMAGE_CLASS_MELEE && spellEntry.DmgClass != SPELL_DAMAGE_CLASS_RANGED &&
        !spellEntry.HasAttribute(SPELL_ATTR_USES_RANGED_SLOT) && !spellEntry.HasAttribute(SPELL_ATTR_IS_ABILITY))
    {
        gcdDuration = int32(float(gcdDuration) * player.GetFloatValue(UNIT_MOD_CAST_SPEED));
        gcdDuration = std::max(gcdDuration, 1000);
        gcdDuration = std::min(gcdDuration, 1500);
    }

    return gcdDuration;
}

inline uint32 ModifiedCooldown(Player& player, uint32 id, uint32 time, bool consume)
{
    if (!time)
        return 0;
    int32 value = static_cast<int32>(time);
    player.ApplySpellMod(id, SPELLMOD_COOLDOWN, value, consume);
    return value > 0 ? static_cast<uint32>(value) : 0;
}
}
