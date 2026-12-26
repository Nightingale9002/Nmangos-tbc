#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>
#include <vector>

#ifdef ENABLE_PLAYERBOTS
#include "MotionGenerators/MoveMapSharedDefines.h"
#include <Detour/Include/DetourCommon.h>
#include <Detour/Include/DetourNavMeshQuery.h>
#endif

namespace Movement
{
    struct KnockbackLanding
    {
        float x, y, z;
        bool blocked;
        float elapsed = 0.f; // Seconds from launch, including partial collision segments.
    };

    constexpr float KnockbackContactBackoff = 0.1f;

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
        // Stopping short of a collision can leave the feet just below a sloped
        // deck. Only probe the extra contact margin if the normal search missed.
        if (!floor && landing.blocked)
        {
            float const probeTop = top + KnockbackContactBackoff;
            hitX = landing.x;
            hitY = landing.y;
            hitZ = top;
            if (trace(landing.x, landing.y, probeTop, hitX, hitY, hitZ)
                && hitZ >= top && hitZ <= probeTop)
                floor = hitZ;
        }
        if (!floor)
            return std::nullopt;

        hitX = landing.x;
        hitY = landing.y;
        hitZ = *floor + bodyHeight;
        if (trace(landing.x, landing.y, *floor + 0.05f, hitX, hitY, hitZ))
            return std::nullopt;
        return floor;
    }

#ifdef ENABLE_PLAYERBOTS
    // A wall can stop the body just beyond the baked edge. Trim only the last
    // swept segment and stay on the same floor and polygon, never snap to it.
    template<class Support, class Sweep>
    void TrimBlockedKnockback(dtNavMeshQuery const& query, float radius, KnockbackLanding& landing,
        float& floor, std::vector<KnockbackLanding>& samples, Support&& support, Sweep&& sweep)
    {
        dtQueryFilter filter;
        filter.setIncludeFlags(NAV_GROUND | NAV_GROUND_STEEP | NAV_WATER);
        filter.setExcludeFlags(NAV_MAGMA_SLIME);
        float const point[] = {landing.y, floor, landing.x}, bounds[] = {1.f, 2.f, 1.f};
        dtPolyRef ref = 0;
        float projection[3];
        bool over = false;
        if (dtStatusFailed(query.findNearestPoly(point, bounds, &filter, &ref, projection, &over)) || !ref || over)
            return;
        dtMeshTile const* tile = nullptr;
        dtPoly const* poly = nullptr;
        if (dtStatusFailed(query.getAttachedNavMesh()->getTileAndPolyByRef(ref, &tile, &poly)) || (poly->flags & NAV_WATER))
            return;

        // Keep GroundPathQuery::JoinSurface's actual reach and climb limits.
        float const reach = std::max(tile->header->walkableRadius, radius);
        float const climb = tile->header->walkableClimb;
        float const gap = dtVdist2D(point, projection);
        if (gap <= reach || gap > reach + KnockbackContactBackoff || std::fabs(projection[1] - floor) > climb)
            return;
        auto const& prev = samples[samples.size() - 2];
        float const before[] = {prev.y, floor, prev.x};
        if (dtStatusFailed(query.closestPointOnPoly(ref, before, projection, nullptr)))
            return;
        float const previousGap = dtVdist2D(before, projection);
        if (previousGap >= reach)
            return;

        // Distance to a convex polygon is convex along this segment. Leave
        // a small contact margin and retain the matching flight time.
        float const t = (gap - reach + radius * 0.01f) / (gap - previousGap);
        if (t >= 1.f || t * dtVdist2D(point, before) > KnockbackContactBackoff)
            return;
        KnockbackLanding const candidate{landing.x + t * (prev.x - landing.x), landing.y + t * (prev.y - landing.y),
            landing.z + t * (prev.z - landing.z), true, landing.elapsed + t * (prev.elapsed - landing.elapsed)};
        if (std::lround(candidate.elapsed * 1000.f) <= std::lround(prev.elapsed * 1000.f))
            return;
        auto const corrected = support(candidate);
        if (!corrected || std::fabs(*corrected - floor) > KnockbackContactBackoff)
            return;
        float const feet[] = {candidate.y, *corrected, candidate.x};
        if (dtStatusFailed(query.closestPointOnPoly(ref, feet, projection, &over))
            || dtVdist2D(feet, projection) > reach || std::fabs(projection[1] - *corrected) > climb)
            return;
        float const z = *corrected + radius * 0.01f;
        if (!over && sweep({candidate.x, candidate.y, z, false}, {projection[2], projection[0], z, false}) < 1.f)
            return;
        samples.back() = landing = candidate;
        floor = *corrected;
    }
#endif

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
                float const safe = length > 0.f ? std::max(0.f, contact - KnockbackContactBackoff / length) : 0.f;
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
