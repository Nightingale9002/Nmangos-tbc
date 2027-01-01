#pragma once
#include <cmath>
#include <cstdint>

namespace Movement
{
    constexpr std::uint32_t NativePositionDelayMs = 400;

    inline float Bearing(float x, float y, float ox, float oy)
    {
        float angle = std::atan2(oy-y, ox-x);
        return angle >= 0 ? angle : 6.28318530717958647692f + angle;
    }

    // Initial destination before MovePositionToFirstCollision projects onto the navmesh.
    inline void OffsetPoint(float x, float y, float dist, float angle, float& destX, float& destY)
    {
        destX = x + dist * cos(angle);
        destY = y + dist * sin(angle);
    }

    // A route change alone does not restart the player's position correction timer.
    inline bool PlayerSyncDue(bool playerMovement, std::uint32_t& elapsed, std::uint32_t diff)
    {
        if (!playerMovement || diff >= 500 || elapsed + diff >= 500)
        {
            elapsed = 0;
            return playerMovement;
        }
        elapsed += diff;
        return false;
    }

    inline std::int32_t SegmentEnd(std::int32_t start, float length, float velocityInv)
    {
        return std::int32_t(start + length * velocityInv);
    }

    inline float SegmentProgress(std::int32_t elapsed, std::int32_t duration)
    {
        return duration > 0 ? elapsed / float(duration) : 1.f;
    }

    template<class T>
    inline T LinearPoint(T const& from, T const& to, float u)
    {
        return from + (to - from) * u;
    }
}
