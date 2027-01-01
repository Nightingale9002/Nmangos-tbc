#pragma once
#include <cstdint>

namespace Combat
{
    inline bool WithinMeleeReach(float dx, float dy, float dz, float reach)
    {
        return dx*dx + dy*dy + dz*dz < reach*reach;
    }

    inline std::uint32_t AdjustedSwingTimer(std::uint32_t remaining, std::int32_t change)
    {
        return change < -std::int32_t(remaining) ? 0 : remaining + change;
    }
}
