#pragma once
#include <cstdint>

namespace Combat
{
    constexpr std::uint32_t CombatCheckMs = 1200;
    constexpr std::uint32_t PvPCombatMs = 5000;

    // DBC attribute bits. Unit.cpp checks these against SpellDefines.h so
    // the standalone consumer doesn't have to link the world headers.
    constexpr std::uint32_t NoThreat = 0x00000400;
    constexpr std::uint32_t NoInitialThreat = 0x00400000;
    constexpr std::uint32_t PvPEnabling = 0x00000001;

    inline bool IgnoreInitialThreat(std::uint32_t ex2, std::uint32_t ex3)
    {
        return (ex2 & NoInitialThreat) && !(ex3 & PvPEnabling);
    }

    inline void AdvanceCombatTimer(std::uint32_t& timer, std::uint32_t diff)
    {
        timer = timer <= diff ? 0 : timer - diff;
    }

    inline bool CombatCheckDue(std::uint32_t& elapsed, std::uint32_t diff)
    {
        elapsed += diff;
        if (elapsed < CombatCheckMs)
            return false;
        elapsed -= CombatCheckMs;
        return true;
    }
}
