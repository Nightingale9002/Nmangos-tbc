#ifndef MANGOS_BOT_GROUND_MOVEMENT_H
#define MANGOS_BOT_GROUND_MOVEMENT_H

#include "Entities/Player.h"
#include "Maps/Map.h"
#include "MotionGenerators/MotionMaster.h"
#include "Movement/MoveSpline.h"
#include "Movement/BotKnockbackCollision.h"
#include <cmath>

namespace Movement
{
    // Minimum falling distance required to launch a FallMovement generator.
    constexpr float MinFallDistance = 0.5f;

    // Server-driven players have no client to settle their feet after a spline.
    // Keep this separate from scripted creature placement and client movement.
    inline bool GroundBotMaySettle(Unit& unit, bool allowWading = false)
    {
#ifdef ENABLE_PLAYERBOTS
        if (!unit.IsPlayer() || static_cast<Player&>(unit).isRealPlayer() || !unit.IsAlive() || !unit.IsInWorld())
            return false;
        Player& player = static_cast<Player&>(unit);
        MovementFlags const special = MovementFlags(MOVEFLAG_JUMPING | MOVEFLAG_FALLING | MOVEFLAG_FALLINGFAR |
            MOVEFLAG_SWIMMING | MOVEFLAG_WATERWALKING | MOVEFLAG_FLYING | MOVEFLAG_LEVITATING | MOVEFLAG_HOVER | MOVEFLAG_ONTRANSPORT);
        if (player.IsBeingTeleported() || player.IsTaxiFlying() || player.IsLaunched() ||
            unit.GetTransport() || unit.GetTransportInfo() || unit.IsFlying() || unit.IsLevitating() || unit.IsHovering() ||
            (unit.IsInWater() && (!allowWading || unit.ShouldSwimAtCurrentPosition())) ||
            unit.m_movementInfo.HasMovementFlag(special) || unit.movespline->IsFalling())
            return false;
        MotionMaster const& motion = *unit.GetMotionMaster();
        if (!motion.empty())
        {
            MovementGeneratorType const type = motion.GetCurrentMovementGeneratorType();
            if (type == FALL_MOTION_TYPE || type == EFFECT_MOTION_TYPE || type == TAXI_MOTION_TYPE)
                return false;
        }
        return true;
#else
        return false;
#endif
    }

    inline bool GroundBotFloorZ(Unit& unit, float x, float y, float z, float maxDrop, float& floor,
        float probeAboveFeet = 2.0f)
    {
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z) || maxDrop <= 0.0f)
            return false;
        floor = unit.GetTerrain()->GetHeightStatic(x, y, z, false);
        // Navmesh feet may sit slightly below the ADT. This is no meaningful
        // fall, and discarding that nearby surface would expose a lower layer.
        if (std::isfinite(floor) && floor > INVALID_HEIGHT && floor > z && floor - z < MinFallDistance)
        {
            floor = INVALID_HEIGHT_VALUE;
            return false;
        }
        if (!std::isfinite(floor) || floor <= INVALID_HEIGHT || floor > z || z - floor > maxDrop)
            floor = INVALID_HEIGHT_VALUE;
        float hitX = x, hitY = y;
        // Stop at the ADT when it is below us; in a cave the ADT is overhead,
        // so use the core's maximum fall range to find the first actual floor.
        float hitZ = floor > INVALID_HEIGHT ? floor : std::max(z - maxDrop, float(INVALID_HEIGHT));
        if (unit.GetMap()->GetHitPosition(x, y, z + probeAboveFeet, hitX, hitY, hitZ, 0.0f))
        {
            if (!std::isfinite(hitZ) || hitZ > z)
                return false;
            if (z - hitZ <= maxDrop)
                floor = std::max(floor, hitZ);
        }
        return std::isfinite(floor) && floor > INVALID_HEIGHT && floor <= z && z - floor <= maxDrop;
    }

    inline bool GroundBotSupportZ(Unit& unit, float x, float y, float z, float& floor)
    {
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z))
            return false;
        auto const support = FindKnockbackSupport({x, y, z, false},
            unit.GetTerrain()->GetHeightStatic(x, y, z, false), unit.GetCollisionHeight(),
            [&unit](float fromX, float fromY, float fromZ, float& endX, float& endY, float& endZ)
            { return unit.GetMap()->GetHitPosition(fromX, fromY, fromZ, endX, endY, endZ, 0.0f); });
        if (!support)
            return false;
        floor = *support;
        return true;
    }

    inline bool GroundBotRaisedFloorZ(Unit& unit, float x, float y, float z, float& floor)
    {
        float support;
        if (!GroundBotSupportZ(unit, x, y, z, support) || support - z <= 0.01f)
            return false;
        floor = support;
        return true;
    }

    // Only correct mesh rounding on a dry walking surface. Larger drops
    // belong to falling, and the first spline vertex is the live position.
    inline bool GroundBotFootZ(Unit& unit, float x, float y, float& z, bool* above = nullptr,
        std::optional<float> adjacentZ = std::nullopt)
    {
        float floor;
        if (!GroundBotSupportZ(unit, x, y, z, floor))
        {
            // A smoothed turn can put the probe below an ascending tread.
            // Only an interior walking point has a neighbouring height reference.
            if (!adjacentZ || *adjacentZ <= z || *adjacentZ - z > 2.f * MinFallDistance ||
                !GroundBotSupportZ(unit, x, y, *adjacentZ, floor) || floor <= z ||
                std::fabs(floor - *adjacentZ) > MinFallDistance || floor - z > 2.f * MinFallDistance ||
                unit.GetTerrain()->IsInWater(x, y, z) || unit.GetTerrain()->IsInWater(x, y, floor))
                return false;
            z = floor;
            return true;
        }
        if (above)
            *above = z - floor > MinFallDistance;
        if (std::fabs(floor - z) > MinFallDistance ||
            std::fabs(floor - z) <= 0.01f || unit.GetTerrain()->IsInWater(x, y, z) ||
            unit.GetTerrain()->IsInWater(x, y, floor))
            return false;
        z = floor;
        return true;
    }

    inline bool GroundPrefixDrop(Unit& unit, float z, float floor)
    {
        return unit.movespline->HasNavmeshPath() &&
            unit.movespline->GetTerminationReason() == MoveSpline::TerminationReason::PrefixEnd &&
            z - floor > MinFallDistance && z - floor < unit.GetCollisionHeight();
    }

    inline bool GroundBotStopZ(Unit& unit, float x, float y, float& z)
    {
        if (!GroundBotMaySettle(unit) || unit.GetTerrain()->IsInWater(x, y, z))
            return false;
        float floor;
        if ((!GroundBotFloorZ(unit, x, y, z, 2.0f, floor)
            && !GroundBotRaisedFloorZ(unit, x, y, z, floor)) || std::fabs(z - floor) <= 0.01f)
            return false;
        // Leave a partial route over a ledge for MotionMaster::MoveFall.
        if (GroundPrefixDrop(unit, z, floor))
            return false;
        z = floor;
        return true;
    }
}
#endif
