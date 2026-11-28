#ifndef MANGOS_MOVEMENT_COLLISION_H
#define MANGOS_MOVEMENT_COLLISION_H

#include "Entities/Player.h"
#include "Entities/Creature.h"
#include "Maps/Map.h"
#include "Maps/GridMap.h"
#include "Combat/HostileRefManager.h"
#include "Combat/ThreatManager.h"
#include "MotionGenerators/MotionMaster.h"
#include "MotionGenerators/PathFinder.h"
#include "Movement/MoveSpline.h"
#include <algorithm>
#include <cmath>

namespace Movement
{
    inline bool IsServerDrivenMover(Unit const& unit)
    {
        if (unit.IsPlayer())
        {
#ifdef ENABLE_PLAYERBOTS
            return !const_cast<Player&>(static_cast<Player const&>(unit)).isRealPlayer();
#else
            return false;
#endif
        }
        return !unit.IsClientControlled();
    }

    // Ordinary server-driven movement, including swimming. Forced trajectories and
    // transport-local coordinates have their own movement/collision semantics.
    inline bool ChecksMovementCollision(Unit const& unit)
    {
        if (!unit.IsInWorld() || !unit.IsAlive() || unit.GetTransport() || unit.GetTransportInfo() ||
            unit.IsFlying() || unit.IsLevitating() || unit.IsHovering() ||
            unit.m_movementInfo.HasMovementFlag(MovementFlags(MOVEFLAG_FALLING | MOVEFLAG_FALLINGFAR | MOVEFLAG_JUMPING)))
            return false;

        if (!IsServerDrivenMover(unit))
            return false;

        MotionMaster const* motion = unit.GetMotionMaster();
        if (!motion->empty())
        {
            MovementGeneratorType const type = motion->GetCurrentMovementGeneratorType();
            if (type == FALL_MOTION_TYPE || type == EFFECT_MOTION_TYPE || type == TAXI_MOTION_TYPE)
                return false;
        }
        return true;
    }

    inline bool MovementSegmentClear(Unit const& unit, Vector3 const& from, Vector3 const& to)
    {
        if ((to - from).squaredLength() < 0.000001f)
            return true;

        // Test the center and upper body, not the feet: navmesh points can lie
        // slightly below a floor. Include M2 as well as WMO/dynamic collision.
        // This is a center-line wall test, not a full capsule/step controller.
        float const height = unit.GetCollisionHeight();
        for (float const offset : {height * 0.5f, height * 0.9f})
            if (!unit.GetMap()->IsInLineOfSight(from.x, from.y, from.z + offset,
                    to.x, to.y, to.z + offset, false))
                return false;
        return true;
    }

    inline bool MovementPathClear(Unit const& unit, PointsArray const& path)
    {
        for (size_t i = 1; i < path.size(); ++i)
            if (!MovementSegmentClear(unit, path[i - 1], path[i]))
                return false;
        return true;
    }

    // A ground navmesh stores the seabed, not a swimmer's requested depth.
    // Preserve that intent without changing the XY corridor or extending an
    // incomplete route. Launch still applies the local floor/surface bounds.
    inline void RestoreSwimPathDepth(Unit const& unit, PointsArray& path, Vector3 const& requested)
    {
        if (!IsServerDrivenMover(unit) || !unit.CanSwim() || path.size() < 2 ||
            unit.GetTransport() || unit.GetTransportInfo() || unit.IsFlying() || unit.IsLevitating() || unit.IsHovering() ||
            unit.m_movementInfo.HasMovementFlag(MOVEFLAG_WATERWALKING) ||
            (unit.IsCreature() && (static_cast<Creature const&>(unit).GetCreatureInfo()->ExtraFlags & CREATURE_EXTRA_FLAG_WALK_IN_WATER)))
            return;

        auto depthAt = [&unit](Vector3 const& point)
        {
            GridMapLiquidData liquid;
            auto const status = unit.GetTerrain()->getLiquidStatus(point.x, point.y, point.z, MAP_ALL_LIQUIDS, &liquid);
            return status && point.z <= liquid.level + 0.2f ? std::max(0.f, liquid.level - point.z) : 0.f;
        };
        Vector3 const current(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ());
        float const startDepth = depthAt(current);
        float const endDepth = depthAt(requested);
        float total = 0.f;
        for (size_t i = 1; i < path.size(); ++i)
            total += std::hypot(path[i].x - path[i - 1].x, path[i].y - path[i - 1].y);
        float travelled = 0.f;
        for (size_t i = 1; i < path.size(); ++i)
        {
            travelled += std::hypot(path[i].x - path[i - 1].x, path[i].y - path[i - 1].y);
            auto& point = path[i];
            GridMapLiquidData liquid;
            if (!unit.GetTerrain()->getLiquidStatus(point.x, point.y, point.z, MAP_ALL_LIQUIDS, &liquid) ||
                point.z > liquid.level + 0.2f || liquid.level - liquid.depth_level <= unit.GetCollisionHeight())
                continue;
            float const fraction = total > 0.f ? travelled / total : float(i) / (path.size() - 1);
            point.z = liquid.level - (startDepth + (endDepth - startDepth) * fraction);
        }
    }

    // Observe each real linear segment, including cycle boundaries. A single
    // chord across a turn would falsely collide with the inside wall. On a
    // blocked segment keep the last safe location and interrupt before callers
    // publish the newly computed position.
    template<class SegmentCheck>
    bool AdvanceSplineWithCollision(MoveSpline& spline, uint32 diff, SegmentCheck const& clear, Location& safe)
    {
        safe = spline.ComputePosition();
        Vector3 next = spline.CurrentDestination();
        bool blocked = false;
        auto handler = [&](MoveSpline::UpdateResult result)
        {
            if (blocked)
                return;
            Location end = spline.ComputePosition();
            if (result == MoveSpline::Result_NextSegment || result == MoveSpline::Result_Arrived)
            {
                end.x = next.x;
                end.y = next.y;
                end.z = next.z;
            }
            if (!clear(safe, end))
            {
                blocked = true;
                spline._Interrupt();
                return;
            }
            safe = end;
            next = spline.CurrentDestination();
        };
        spline.updateState(diff, handler);
        return !blocked;
    }

    inline bool BotCombatGroundPathReachable(Unit const& bot, PointsArray const& path)
    {
#ifdef ENABLE_PLAYERBOTS
        if (!bot.IsPlayer() || !IsServerDrivenMover(bot) || !bot.IsInCombat())
            return true;

        std::vector<Unit const*> enemies;
        auto addEnemy = [&bot, &enemies](Unit const* enemy)
        {
            if (!enemy || !enemy->IsCreature() || !enemy->IsAlive() || !enemy->IsInWorld() ||
                enemy->GetMap() != bot.GetMap() || !enemy->IsEnemy(&bot) || !enemy->CanWalk() ||
                enemy->IsFlying() || enemy->IsInWater() || enemy->GetTransport() || enemy->GetTransportInfo())
                return;
            if (std::find(enemies.begin(), enemies.end(), enemy) == enemies.end())
                enemies.push_back(enemy);
        };
        addEnemy(bot.GetVictim());
        for (Unit const* attacker : bot.getAttackers())
            if (attacker->GetVictim() == &bot)
                addEnemy(attacker);
        // Healers/ranged bots can already be on a creature's threat list while
        // it attacks the tank. Validate before an aggro switch, not just after
        // that creature starts chasing an inaccessible bot position.
        for (HostileReference* ref = const_cast<HostileRefManager&>(bot.getHostileRefManager()).getFirst(); ref; ref = ref->next())
            addEnemy(ref->getSource()->getOwner());

        for (Unit const* enemy : enemies)
        {
            // Use the pursuer's capabilities/filter, not the bot's broader
            // player filter. Reuse its corridor across successive samples.
            PathFinder reverse(enemy);
            Vector3 const start = !enemy->movespline->Finalized() ? enemy->movespline->ComputePosition() :
                Vector3(enemy->GetPositionX(), enemy->GetPositionY(), enemy->GetPositionZ());
            float const reach = enemy->GetCombinedCombatReach(&bot, true);
            for (size_t i = 1; i < path.size(); ++i)
            {
                Vector3 const delta = path[i] - path[i - 1];
                // Optimization can remove several points. Check the route in
                // between too, so an accessible final point cannot hide an
                // inaccessible water/ledge crossing during combat.
                unsigned const samples = std::max(1u, unsigned(std::ceil(delta.length() / 4.f)));
                for (unsigned sample = 1; sample <= samples; ++sample)
                {
                    Vector3 const destination = path[i - 1] + delta * (float(sample) / samples);
                    if (!reverse.calculate(start, destination) || reverse.getPath().size() < 2 ||
                        (reverse.getPathType() & (PATHFIND_NOPATH | PATHFIND_SHORTCUT | PATHFIND_NOT_USING_PATH | PATHFIND_SHORT)) ||
                        !(reverse.getPathType() & (PATHFIND_NORMAL | PATHFIND_INCOMPLETE)))
                        return false;
                    auto const& route = reverse.getPath();
                    Vector3 const& end = route.back();
                    // INCOMPLETE is usable only if its actual end can attack
                    // the candidate. NPC melee's XY-only check is insufficient
                    // for stacked floors; require 3D range and body LOS here.
                    if ((end - destination).squaredLength() > reach * reach ||
                        !MovementPathClear(*enemy, route) ||
                        !bot.GetMap()->IsInLineOfSight(end.x, end.y, end.z + enemy->GetCollisionHeight() * 0.5f,
                            destination.x, destination.y, destination.z + bot.GetCollisionHeight() * 0.5f, false))
                        return false;
                }
            }
        }
#endif
        return true;
    }
}

#endif
