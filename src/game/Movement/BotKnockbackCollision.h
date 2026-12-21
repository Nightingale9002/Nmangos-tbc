#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>
#include <vector>

namespace Movement
{
    struct KnockbackLanding
    {
        float x, y, z;
        bool blocked;
        float elapsed = 0.f; // Seconds from launch, including partial collision segments.
    };

    // Allow for a slight gap between navmesh feet and the collision floor.
    // A larger drop is handled by native falling after the horizontal move.
    template<class Trace>
    std::optional<float> FindKnockbackSupport(KnockbackLanding const& landing, float terrainZ,
        float bodyHeight, Trace&& trace)
    {
        float const top = landing.z + 0.5f;
        float const bottom = landing.z - 2.0f;
        float hitX = landing.x, hitY = landing.y, hitZ = bottom;
        std::optional<float> floor;
        if (std::isfinite(terrainZ) && terrainZ >= bottom && terrainZ <= top)
            floor = terrainZ;
        if (trace(landing.x, landing.y, top, hitX, hitY, hitZ)
            && hitZ >= bottom && hitZ <= top && (!floor || hitZ > *floor))
            floor = hitZ;
        if (!floor)
            return std::nullopt;

        hitX = landing.x;
        hitY = landing.y;
        hitZ = *floor + bodyHeight;
        if (trace(landing.x, landing.y, *floor + 0.05f, hitX, hitY, hitZ))
            return std::nullopt;
        return floor;
    }

    // Each callback returns the first contact fraction along that arc segment.
    template<class Sweep>
    KnockbackLanding TraceKnockbackLanding(float x, float y, float z, float angle,
        float horizontalSpeed, float verticalSpeed, Sweep&& sweep,
        std::vector<KnockbackLanding>* trajectory = nullptr)
    {
        float constexpr gravity = 19.291105f;
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z) || !std::isfinite(angle)
            || !std::isfinite(horizontalSpeed) || !std::isfinite(verticalSpeed))
            return {x, y, z, true};
        float const horizontal = std::max(0.f, horizontalSpeed);
        float const vertical = std::max(0.1f, verticalSpeed);
        float const flight = 2.0f * vertical / gravity;
        uint32_t const steps = uint32_t(std::max(1.0f, std::min(4096.0f, std::ceil(flight / 0.025f))));
        float const dx = std::cos(angle) * horizontal, dy = std::sin(angle) * horizontal;
        KnockbackLanding previous{x, y, z, false};
        if (trajectory)
        {
            trajectory->clear();
            trajectory->reserve(steps + 1);
            trajectory->push_back(previous);
        }
        for (uint32_t step = 1; step <= steps; ++step)
        {
            float const time = flight * float(step) / float(steps);
            KnockbackLanding next{x + dx * time, y + dy * time,
                z + vertical * time - 0.5f * gravity * time * time, false, time};
            float const contact = sweep(previous, next);
            if (contact < 1.f)
            {
                float const dx = next.x - previous.x, dy = next.y - previous.y, dz = next.z - previous.z;
                float const length = std::sqrt(dx * dx + dy * dy + dz * dz);
                float const safe = length > 0.f ? std::max(0.f, contact - 0.1f / length) : 0.f;
                KnockbackLanding const endpoint{previous.x + dx * safe, previous.y + dy * safe,
                    previous.z + dz * safe, true, previous.elapsed + (time - previous.elapsed) * safe};
                if (trajectory && safe > 0.f)
                    trajectory->push_back(endpoint);
                return endpoint;
            }
            if (trajectory)
                trajectory->push_back(next);
            previous = next;
        }
        return previous;
    }
}
