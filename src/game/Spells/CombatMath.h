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
#include <algorithm>
#include <cstdint>
#include <limits>

enum DiminishingLevels
{
    DIMINISHING_LEVEL_1             = 0,         //< Won't make a difference to stun duration
    DIMINISHING_LEVEL_2             = 1,         //< Reduces stun time by 50%
    DIMINISHING_LEVEL_3             = 2,         //< Reduces stun time by 75%
    DIMINISHING_LEVEL_IMMUNE        = 3          //< The target is immune to the DiminishingGrouop
};

namespace Combat
{
constexpr std::uint32_t ManaUseWindowMs = 5000;

inline bool RecentManaUse(std::uint32_t remaining)
{
    return remaining != 0 && remaining != ManaUseWindowMs;
}

inline float ManaRegeneration(float perSecond, float rate, std::uint32_t elapsed)
{
    return perSecond * rate * std::uint32_t(float(elapsed) / 1000);
}

inline std::int32_t AngerManagementTick(std::int32_t amount)
{
    return amount * 3 / 5;
}

inline std::int32_t SchoolAbsorb(std::int32_t remaining, std::int32_t capacity)
{
    return remaining < capacity ? remaining : capacity;
}

template<class Random>
inline float RollEffect(float basePoints, std::int32_t baseDice, std::int32_t randomPoints, float basePointsPerLevel,
                        float randomPointsPerLevel, std::int32_t level, std::int32_t maxLevel, std::int32_t baseLevel,
                        std::int32_t spellLevel, bool maximum, Random irand)
{
    if (basePointsPerLevel != 0.f)
    {
        if (level > maxLevel && maxLevel > 0)
            level = maxLevel;
        else if (level < baseLevel)
            level = baseLevel;
        level -= spellLevel;
        basePoints += level * basePointsPerLevel;
        randomPoints += std::int32_t(level * randomPointsPerLevel);
    }

    switch (randomPoints)
    {
        case 0:
        case 1: basePoints += baseDice; break;              // range 1..1
        default:
        {
            if (maximum)
                basePoints += randomPoints;
            else
            {
                // range can have positive (1..rand) and negative (rand..1) values, so order its for irand
                std::int32_t randvalue = baseDice >= randomPoints
                    ? irand(randomPoints, baseDice)
                    : irand(baseDice, randomPoints);

                basePoints += randvalue;
            }
            break;
        }
    }

    return basePoints;
}

inline float ArmorDamage(float armor, float levelModifier, float damage)
{
    if (armor < 0.0f)
        armor = 0.0f;

    if (levelModifier > 59)
        levelModifier = levelModifier + (4.5f * (levelModifier - 59));

    float tmpvalue = 0.1f * armor / (8.5f * levelModifier + 40);
    tmpvalue = tmpvalue / (1.0f + tmpvalue);

    if (tmpvalue < 0.0f)
        tmpvalue = 0.0f;
    if (tmpvalue > 0.75f)
        tmpvalue = 0.75f;

    float newdamage = damage - (damage * tmpvalue);

    return (newdamage > 1) ? newdamage : 1.0f;
}

template<class Random>
inline float RollWeapon(float min_damage, float max_damage, Random frand)
{
    if (min_damage > max_damage)
    {
        std::swap(min_damage, max_damage);
    }

    if (max_damage == 0.0f)
        max_damage = 5.0f;

    return frand(min_damage, max_damage);
}

inline void TickAura(std::int32_t& m_duration, std::uint32_t diff)
{
    m_duration -= diff;
    if (m_duration < 0)
        m_duration = 0;
}

template<class List, class Group, class Diff>
inline DiminishingLevels Level(List& m_Diminishing, Group group, bool diminished, Diff elapsed)
{
    for (auto& i : m_Diminishing)
    {
        if (i.DRGroup != group)
            continue;

        if (!i.hitCount)
            return DIMINISHING_LEVEL_1;

        if (!i.hitTime)
            return DIMINISHING_LEVEL_1;


        // If enough time has passed sinc the last spell from this group was casted - reset the count
        if (diminished && i.stack == 0 && elapsed(i.hitTime) > 15000)
        {
            i.hitCount = DIMINISHING_LEVEL_1;
            return DIMINISHING_LEVEL_1;
        }
        // or else increase the count.
        return DiminishingLevels(i.hitCount);
    }
    return DIMINISHING_LEVEL_1;
}

template<class List, class Group, class Now>
inline void Increment(List& m_Diminishing, Group group, bool diminished, Now now)
{

    // Checking for existing in the table
    for (auto& i : m_Diminishing)
    {
        if (i.DRGroup != group)
            continue;

        if (!diminished)
            i.hitCount += (i.hitCount < std::numeric_limits<std::uint32_t>::max() ? 1 : 0);
        else if (i.hitCount < DIMINISHING_LEVEL_IMMUNE)
            i.hitCount += 1;
        else
            i.hitCount = DIMINISHING_LEVEL_IMMUNE;

        return;
    }
    m_Diminishing.emplace_back(group, now(), DIMINISHING_LEVEL_2);
}

template<class List, class Group, class Now>
inline void AuraStack(List& m_Diminishing, Group group, bool apply, Now now)
{
    // Checking for existing in the table
    for (auto& i : m_Diminishing)
    {
        if (i.DRGroup != group)
            continue;

        i.hitTime = now();

        if (apply)
            i.stack += 1;
        else if (i.stack)
            i.stack -= 1;

        break;
    }
}

inline std::int32_t Diminish(std::int32_t duration, DiminishingLevels Level)
{
    float mod = 1.0f;
    switch (Level)
    {
        case DIMINISHING_LEVEL_1: break;
        case DIMINISHING_LEVEL_2: mod = 0.5f; break;
        case DIMINISHING_LEVEL_3: mod = 0.25f; break;
        case DIMINISHING_LEVEL_IMMUNE: mod = 0.0f; break;
        default: break;
    }
    return std::int32_t(duration * mod);
}
}
