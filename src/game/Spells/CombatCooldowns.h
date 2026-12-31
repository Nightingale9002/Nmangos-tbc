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

#ifndef MANGOS_COMBAT_COOLDOWNS_H
#define MANGOS_COMBAT_COOLDOWNS_H

#include "Util/GameplayClock.h"
#include <chrono>
#include <cstdint>
#include <map>
#include <memory>

using CooldownTimePoint = std::chrono::time_point<std::chrono::system_clock, std::chrono::milliseconds>;

class CooldownData
{
        friend class CooldownContainer;
    public:
        CooldownData(CooldownTimePoint clockNow, std::uint32_t spellId, std::uint32_t duration, std::uint32_t spellCategory, std::uint32_t categoryDuration, std::uint32_t itemId = 0, bool isPermanent = false) :
            m_spellId(spellId),
            m_category(spellCategory),
            m_expireTime(duration ? std::chrono::milliseconds(duration) + clockNow : CooldownTimePoint()),
            m_catExpireTime((spellCategory && categoryDuration) ? (std::chrono::milliseconds(categoryDuration) + clockNow) : CooldownTimePoint()),
            m_typePermanent(isPermanent),
            m_itemId(itemId)
        {}

        // return false if permanent
        bool GetSpellCDExpireTime(CooldownTimePoint& expireTime) const
        {
            if (m_typePermanent)
                return false;

            expireTime = m_expireTime;
            return true;
        }

        void SetCatCDExpireTime(CooldownTimePoint expireTime)
        {
            m_catExpireTime = expireTime;
        }

        // return false if permanent
        bool GetCatCDExpireTime(CooldownTimePoint& expireTime) const
        {
            if (m_typePermanent)
                return false;

            expireTime = m_catExpireTime;
            return true;
        }

        bool IsSpellCDExpired(CooldownTimePoint const& now) const
        {
            if (m_typePermanent)
                return false;

            return now >= m_expireTime;
        }

        bool IsCatCDExpired(CooldownTimePoint const& now) const
        {
            if (m_typePermanent)
                return false;

            if (!m_category)
                return true;

            if (now >= m_catExpireTime)
                return true;

            return false;
        }

        bool IsPermanent() const { return m_typePermanent; }
        std::uint32_t GetItemId() const { return m_itemId; }
        std::uint32_t GetSpellId() const { return m_spellId; }
        std::uint32_t GetCategory() const { return m_category; }

    private:
        std::uint32_t            m_spellId;
        std::uint32_t            m_category;
        CooldownTimePoint         m_expireTime;
        CooldownTimePoint         m_catExpireTime;
        bool              m_typePermanent;
        std::uint32_t            m_itemId;
};

typedef std::unique_ptr<CooldownData> CooldownDataUPTR;
class CooldownContainer
{
    public:
        typedef std::map<std::uint32_t, CooldownDataUPTR> spellIdMap;
        typedef spellIdMap::const_iterator ConstIterator;
        typedef spellIdMap::iterator Iterator;
        typedef std::map<std::uint32_t, ConstIterator> categoryMap;

        void Update(CooldownTimePoint const& now)
        {
            auto spellCDItr = m_spellIdMap.begin();
            while (spellCDItr != m_spellIdMap.end())
            {
                auto& cd = spellCDItr->second;
                if (cd->IsSpellCDExpired(now) && cd->IsCatCDExpired(now)) // will not remove permanent CD
                    spellCDItr = erase(spellCDItr);
                else
                {
                    if (cd->m_category && cd->IsCatCDExpired(now))
                    {
                        m_categoryMap.erase(cd->m_category);
                        cd->m_category = 0;
                    }
                    ++spellCDItr;
                }
            }
        }

        // Object.cpp supplies the live category's DBC flags.
        bool AddCooldown(CooldownTimePoint clockNow, std::uint32_t spellId, std::uint32_t duration, std::uint32_t spellCategory = 0, std::uint32_t categoryDuration = 0, std::uint32_t itemId = 0, bool onHold = false);

        bool AddCooldownWithCategoryRule(CooldownTimePoint clockNow, std::uint32_t spellId, std::uint32_t duration, std::uint32_t spellCategory, std::uint32_t categoryDuration, std::uint32_t itemId, bool onHold, bool categoryIsGlobal);

        void RemoveBySpellId(std::uint32_t spellId)
        {
            auto spellCDItr = m_spellIdMap.find(spellId);
            if (spellCDItr != m_spellIdMap.end())
            {
                auto& cdData = spellCDItr->second;
                if (cdData->m_category)
                {
                    auto catCDItr = m_categoryMap.find(cdData->m_category);
                    if (catCDItr != m_categoryMap.end())
                        m_categoryMap.erase(catCDItr);
                }
                m_spellIdMap.erase(spellCDItr);
            }
        }

        void RemoveByCategory(std::uint32_t category)
        {
            auto spellCDItr = m_categoryMap.find(category);
            if (spellCDItr != m_categoryMap.end())
            {
                spellCDItr->second->second->m_category = 0;
                m_categoryMap.erase(spellCDItr);
            }
        }

        Iterator erase(ConstIterator spellCDItr)
        {
            auto& cdData = spellCDItr->second;
            if (cdData->m_category)
            {
                auto catCDItr = m_categoryMap.find(cdData->m_category);
                if (catCDItr != m_categoryMap.end())
                    m_categoryMap.erase(catCDItr);
            }
            return m_spellIdMap.erase(spellCDItr);
        }

        ConstIterator FindBySpellId(std::uint32_t id) const { return m_spellIdMap.find(id); }

        ConstIterator FindByCategory(std::uint32_t category) const
        {
            auto itr = m_categoryMap.find(category);
            return itr != m_categoryMap.end() ? itr->second : end();
        }

        void clear() { m_spellIdMap.clear(); m_categoryMap.clear(); }

        ConstIterator begin() const { return m_spellIdMap.begin(); }
        ConstIterator end() const { return m_spellIdMap.end(); }
        bool IsEmpty() const { return m_spellIdMap.empty(); }
        size_t size() const { return m_spellIdMap.size(); }

        bool IsGlobalCooldownExpired(CooldownTimePoint& now) const;

    private:
        spellIdMap m_spellIdMap;
        categoryMap m_categoryMap;
        CooldownTimePoint m_globalCooldown;
};

inline bool CooldownContainer::AddCooldownWithCategoryRule(CooldownTimePoint clockNow, std::uint32_t spellId, std::uint32_t duration, std::uint32_t spellCategory, std::uint32_t categoryDuration, std::uint32_t itemId, bool onHold, bool categoryIsGlobal)
{
    RemoveBySpellId(spellId);
    auto resultItr = m_spellIdMap.emplace(spellId, std::make_unique<CooldownData>(clockNow, spellId, duration, spellCategory, categoryDuration, itemId, onHold));
    // do not overwrite one permanent category cooldown with another permanent category cooldown
    if (resultItr.second && spellCategory && categoryDuration)
    {
        if (categoryIsGlobal)
        {
            m_globalCooldown = std::chrono::milliseconds(categoryDuration) + clockNow;
            return resultItr.second;
        }

        auto catItr = FindByCategory(spellCategory);
        if (!onHold || catItr == m_spellIdMap.end() || !catItr->second->IsPermanent())
        {
            // we must keep original category cd owner for sake of client sync
            if (catItr != m_spellIdMap.end())
            {
                catItr->second->SetCatCDExpireTime(std::chrono::milliseconds(categoryDuration) + clockNow);
                catItr->second->m_typePermanent = false;
                resultItr.first->second->m_category = 0;
            }
            else
                m_categoryMap.emplace(spellCategory, resultItr.first);
        }
        else
            resultItr.first->second->m_category = 0;
    }

    return resultItr.second;
}
inline bool CooldownContainer::IsGlobalCooldownExpired(CooldownTimePoint& now) const
{
    return m_globalCooldown <= now;
}

// GCD is an elapsed duration; wall-clock adjustments must not extend it.
typedef std::map<std::uint32_t, std::chrono::steady_clock::time_point> GCDMap;

namespace Combat
{
inline void StartGCD(GCDMap& m_GCDCatMap, std::uint32_t category, std::uint32_t recovery, std::uint32_t forcedDuration = 0)
{
    std::uint32_t gcdRecTime = forcedDuration ? forcedDuration : recovery;
    if (!gcdRecTime)
        return;

    m_GCDCatMap.emplace(category, std::chrono::milliseconds(gcdRecTime) + GameplayClock::SteadyNow());
}

inline bool HasGCD(GCDMap const& m_GCDCatMap, std::uint32_t category)
{
    auto gcdItr = m_GCDCatMap.find(category);
    return gcdItr != m_GCDCatMap.end() && (*gcdItr).second > GameplayClock::SteadyNow();
}

inline void UpdateGCD(GCDMap& m_GCDCatMap)
{
    auto const gcdNow = GameplayClock::SteadyNow();
    auto cdItr = m_GCDCatMap.begin();
    while (cdItr != m_GCDCatMap.end())
    {
        auto& cd = cdItr->second;
        if (cd <= gcdNow)
            cdItr = m_GCDCatMap.erase(cdItr);
        else
            ++cdItr;
    }
}

inline bool Ready(CooldownContainer const& m_cooldownMap, CooldownTimePoint now, std::uint32_t id,
                  std::uint32_t spellCategory, bool fromItem = false, std::uint32_t itemId = 0)
{
    {
        auto itr = m_cooldownMap.FindBySpellId(id);
        if (itr != m_cooldownMap.end() && !(*itr).second->IsSpellCDExpired(now))
            if (!fromItem || itemId == (*itr).second.get()->GetItemId())
                return false;
    }

    if (spellCategory)
    {
        auto itr = m_cooldownMap.FindByCategory(spellCategory);
        if (itr != m_cooldownMap.end() && !(*itr).second->IsCatCDExpired(now))
            return false;
    }

    return true;
}
}
#endif
