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

#include "MoveSplineInit.h"
#include "MoveSpline.h"
#include "BotGroundMovement.h"
#include "GroundDropResume.h"
#include "MovementCollision.h"
#include "packet_builder.h"
#include "Entities/Unit.h"
#include "Entities/Creature.h"
#include "Log/Log.h"
#include "World/World.h"
#include "MotionGenerators/MotionMaster.h"
#include "MotionGenerators/PfDebug.h"
#include "MotionGenerators/PfProbe.h"
#include "Maps/TransportSystem.h"
#include "Entities/Transports.h"
#include "Util/Timer.h"
#include <cstdlib>
#include <cstring>
#include <map>

namespace Movement
{
    static thread_local uint32 splineCounter = 1;

    // [2026-12-10 站长口径] bot 移动下发诊断（常开，代码内节流）。
    //   现象："走位没动画、然后突然出现在落点"，且有些移动会卡住、有些正常。
    //   三类嫌疑逐一留痕，不必开环境变量：
    //     reject-*  —— 这次移动**根本没有下发**（移动锁/非法参数/root/玩家协议条件不满足/寻路拒绝）⇒ bot 卡住
    //     replace   —— 上一条样条还没走完就被新样条替换（客户端重启动画）⇒ 观感像原地不动/瞬移
    //   正常起步不记，避免刷屏；每个 bot 每 2~5 秒最多一条。
    static inline void BotMoveTrace(Unit& unit, char const* stage, char const* proto,
        uint32 splineId, uint32 previousId, uint32 previousAge, size_t points,
        float fromX, float fromY, float fromZ, float toX, float toY, float toZ)
    {
        if (!unit.IsPlayer() || !IsServerDrivenMover(unit) || !unit.GetMap()) return;
        static thread_local std::map<uint32, std::pair<uint32, uint32>> lastLog;   // guid -> (ms, suppressed)
        uint32 const now = WorldTimer::getMSTime() ? WorldTimer::getMSTime() : 1;
        auto& slot = lastLog[unit.GetGUIDLow()];
        uint32 const minGap = strncmp(stage, "reject", 6) == 0 ? 2000u : 5000u;
        if (slot.first && WorldTimer::getMSTimeDiff(slot.first, now) < minGap) { ++slot.second; return; }
        sLog.outError("[BOTMOVE] %s guid=%u map=%u inst=%u stage=%s proto=%s spline=%u prev=%u prevAge=%u "
            "points=%zu seen=%zu from=%.2f,%.2f,%.2f to=%.2f,%.2f,%.2f suppressed=%u",
            unit.GetName(), unit.GetGUIDLow(), unit.GetMapId(), unit.GetInstanceId(), stage, proto,
            splineId, previousId, previousAge, points, unit.GetClientGuidsIAmAt().size(),
            fromX, fromY, fromZ, toX, toY, toZ, slot.second);
        slot = std::make_pair(now, 0u);
    }

    void MoveSplineInit::MovebyPath(PathFinder const& path, int32 path_offset)
    {
        MovebyPath(path.getPath(), path.IsPathExecutable() ? PathOrigin::Navmesh : PathOrigin::Unverified,
            path.IsPathComplete(), path_offset);
        // An empty rejected route is not a facing-only move. Launch would
        // otherwise substitute the current position and report arrival.
        if (unit.IsCreature() && path.getPath().empty() && (path.getPathType() & PATHFIND_NOPATH))
            m_pathRejected = true;
        else if (GroundBotMaySettle(unit))
            m_pathRejected = !path.IsPathExecutable();
    }

    void MoveSplineInit::MoveTo(const Vector3& dest, bool generatePath, bool forceDestination)
    {
        m_pathRejected = false;
        if (generatePath)
        {
            PathFinder path(&unit);
            bool const calculated = path.calculate(dest.x, dest.y, dest.z, forceDestination);
            if (calculated && !(path.getPathType() & (PATHFIND_NOPATH | PATHFIND_SHORTCUT | PATHFIND_NOT_USING_PATH | PATHFIND_SHORT)))
                RestoreSwimPathDepth(unit, path.getPath(), dest);
            MovebyPath(path);
            if (!calculated && GroundBotMaySettle(unit))
                m_pathRejected = true;
        }
        else
        {
            args.pathOrigin = PathOrigin::Unverified;
            args.pathComplete = true;
            args.pathPointIds.clear();
            args.pathCycleSize = 0;
            args.cyclicPathStart = 1;
            args.path_Idx_offset = 0;
            args.path.resize(2);
            args.path[1] = dest;
        }
    }

    // Leave a raised approach at the last point near the landing height.
    // Test both sides through the native pathfinder, then validate the actual
    // support under each leg. Mesh clearance alone can miss a second lip.
    static bool BypassGroundDrop(Unit& unit, MoveSplineInitArgs& args, size_t first, size_t last)
    {
        auto& path = args.path;
        auto const end = path[last];
        size_t anchor = first;
        while (anchor && std::fabs(path[anchor].z - end.z) > MinFallDistance)
        {
            --anchor;
            if ((path[anchor] - path[first]).squaredLength() > 64.f)
                return false;
        }
        if (!anchor || anchor == first)
            return false;

        auto const start = path[anchor];
        auto along = path[last - 1] - start;
        along.z = 0.f;
        if (along.squaredLength() < 1.f || along.squaredLength() > 144.f)
            return false;
        along = along / std::sqrt(along.squaredLength());
        Vector3 side(-along.y, along.x, 0.f);
        if (side.dot(start - path[anchor - 1]) < 0.f)
            side = -side;

        float const height = unit.GetCollisionHeight();
        for (float sign : {1.f, -1.f})
        {
            Vector3 const offset = side * (sign * height * 2.5f);
            Vector3 exit = start + offset - along * height;
            Vector3 landing = path[last - 1] + offset;
            exit.z = landing.z = end.z;
            PointsArray candidate{start};
            unsigned budget = 192;
            auto leg = [&](Vector3 const& goal)
            {
                PathFinder finder(&unit);
                if (!finder.calculate(candidate.back(), goal) || !finder.IsPathComplete())
                    return false;
                auto const& route = finder.getPath();
                for (size_t k = 1; k < route.size(); ++k)
                {
                    auto const from = candidate.back();
                    auto const delta = route[k] - from;
                    unsigned const steps = std::max(1u, unsigned(std::ceil(std::hypot(delta.x, delta.y) * 5.f)));
                    if (steps > budget)
                        return false;
                    budget -= steps;
                    size_t const base = candidate.size();
                    for (unsigned j = 1; j <= steps; ++j)
                    {
                        auto point = from + delta * (float(j) / steps);
                        float floor;
                        if (!GroundBotSupportZ(unit, point.x, point.y, candidate.back().z, floor) ||
                            std::fabs(floor - candidate.back().z) > MinFallDistance ||
                            std::fabs(floor - end.z) > height || unit.GetTerrain()->IsInWater(point.x, point.y, floor))
                            return false;
                        point.z = floor;
                        if (!MovementSegmentClear(unit, candidate.back(), point))
                            return false;
                        if (candidate.size() > base)
                        {
                            auto const& prev = candidate[candidate.size() - 2];
                            float const span = std::hypot(point.x - prev.x, point.y - prev.y);
                            auto const mid = span > 0.f ? point + (prev - point) *
                                (std::hypot(delta.x, delta.y) / steps / span) : point;
                            if (std::fabs(mid.z - candidate.back().z) < 0.01f &&
                                MovementSegmentClear(unit, prev, point))
                                candidate.pop_back();
                        }
                        candidate.push_back(point);
                    }
                }
                return (candidate.back() - goal).squaredLength() < 0.01f;
            };
            if (!leg(exit) || !leg(landing) || !leg(end) ||
                !MovementSegmentClear(unit, candidate[candidate.size() - 2], end))
                continue;
            MoveSplineInitArgs checked = args;
            auto& route = checked.path;
            route.erase(route.begin() + anchor + 1, route.begin() + last);
            route.insert(route.begin() + anchor + 1, candidate.begin() + 1, candidate.end() - 1);
            // XY changes must pass the same bot hazard policy as the original route.
            auto const planner = MoveSplineInit::BotGroundRoutePlannerProvider();
            if ((planner && !planner(unit, checked)) || !checked.Validate(&unit))
                continue;
            args = std::move(checked);
            return true;
        }
        return false;
    }

    // Refit only the vertical profile of a short, dry, grounded corridor.
    // Mesh smoothing can start a ramp early or extend a lip past its edge.
    static bool FitGroundCorner(Unit& unit, MoveSplineInitArgs& args, size_t first, size_t last,
        std::optional<Vector3>& resumeAfterFall)
    {
        auto& path = args.path;
        auto const& start = path[first];
        auto const& end = path[last];
        auto const body = GetMovementBodySize(unit);
        float const direction = end.z >= start.z ? 1.f : -1.f;
        PointsArray fitted{start};
        unsigned budget = 192; // at most twelve yards at 1/16 yard spacing
        for (size_t i = first + 1; i <= last; ++i)
        {
            auto const& a = path[i - 1];
            auto const& b = path[i];
            float const length = std::hypot(b.x - a.x, b.y - a.y);
            unsigned const steps = std::max(1u, unsigned(std::ceil(length * 16.f)));
            if (steps > budget)
                return false;
            budget -= steps;
            size_t const anchor = fitted.size() - 1;
            for (unsigned j = i == first + 1 ? 0 : 1; j <= steps; ++j)
            {
                auto point = j == steps ? b : a + (b - a) * (float(j) / steps);
                float floor;
                if (!GroundBotSupportZ(unit, point.x, point.y, point.z, floor) ||
                    unit.GetTerrain()->IsInWater(point.x, point.y, floor) ||
                    unit.GetTerrain()->IsInWater(point.x, point.y, point.z))
                    return false;
                if (!j || (i == last && j == steps))
                {
                    if (std::fabs(floor - point.z) > 0.02f)
                        return false;
                    if (!j)
                        continue;
                }
                else
                    point.z = floor;

                // Reject dips, missing steps and transitions to another floor.
                float const rise = point.z - fitted.back().z;
                if (rise * direction < -MinFallDistance || rise > MinFallDistance ||
                    -rise >= body.height || (point.z - end.z) * direction > MinFallDistance)
                    return false;
                // At a descending edge leave room for the body to clear the lip.
                if (!MovementSegmentClear(unit, fitted.back(), point))
                {
                    if (j == steps || rise >= -MinFallDistance ||
                        std::hypot(point.x - fitted.back().x, point.y - fitted.back().y) > body.width)
                        return false;
                    continue;
                }
                if (rise < -MinFallDistance)
                {
                    if (BypassGroundDrop(unit, args, first, last))
                        return true;
                    // Publish only the verified prefix. MotionMaster starts
                    // the native fall after the feet have cleared the lip.
                    Vector3 edge(point.x, point.y, fitted.back().z);
                    if (!MovementSegmentClear(unit, fitted.back(), edge) ||
                        !MovementSegmentClear(unit, edge, point))
                        return false;
                    fitted.push_back(edge);
                    if (args.pathComplete)
                        resumeAfterFall = path.back();
                    path.resize(first);
                    path.insert(path.end(), fitted.begin(), fitted.end());
                    args.pathComplete = false;
                    return true;
                }
                // Coalesce collinear samples without cutting any XY corners.
                if (fitted.size() > anchor + 1)
                {
                    auto const& prev = fitted[fitted.size() - 2];
                    auto const line = point - prev;
                    auto const mid = fitted.back() - prev;
                    if (line.squaredLength() > 0.f &&
                        (mid - line * (mid.dot(line) / line.squaredLength())).squaredLength() < 0.0001f &&
                        MovementSegmentClear(unit, prev, point))
                        fitted.pop_back();
                }
                fitted.push_back(point);
            }
        }
        path.erase(path.begin() + first + 1, path.begin() + last);
        path.insert(path.begin() + first + 1, fitted.begin() + 1, fitted.end() - 1);
        return false;
    }

    int32 MoveSplineInit::Launch()
    {
        static bool const traceEnabled = []
        {
            char const* value = std::getenv("PB_PULL_ADMISSION_TRACE");
            return value && value[0] == '1' && value[1] == '\0';
        }();
        auto trace = [&](char const* stage)
        {
            if (!traceEnabled || (unit.GetMapId() != 568 && unit.GetMapId() != 565)
                || !unit.IsPlayer() || !IsServerDrivenMover(unit)) return;
            Vector3 const end = args.path.empty()
                ? Vector3(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ()) : args.path.back();
            sLog.outString("[BOT-SPLINE] tick=%u map=%u inst=%u guid=%u stage=%s points=%zu final=%u pos=%.3f,%.3f,%.3f end=%.3f,%.3f,%.3f velocity=%.3f flags=%u",
                WorldTimer::getMSTime(), unit.GetMapId(), unit.GetInstanceId(), unit.GetGUIDLow(), stage,
                args.path.size(), unit.movespline->Finalized() ? 1u : 0u,
                unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), end.x, end.y, end.z,
                args.velocity, uint32(unit.m_movementInfo.GetMovementFlags()));
        };
        trace("enter");
        bool const previousActive = !unit.movespline->Finalized();
        uint32 const previousSplineId = unit.movespline->GetId();
        uint32 const previousSplineAge = previousActive
            ? uint32(double(unit.movespline->GetElapsedValue()) * double(unit.movespline->Duration())) : 0;
        auto botMoveTrace = [&](char const* stage, char const* proto)
        {
            Vector3 const dest = args.path.empty()
                ? Vector3(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ()) : args.path.back();
            BotMoveTrace(unit, stage, proto, 0, previousSplineId, previousSplineAge, args.path.size(),
                unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), dest.x, dest.y, dest.z);
        };
        // A facing-only request has no displacement for a movement policy to
        // forbid. Requests with a path remain subject to the movement lock.
        bool const facingOnly = args.path.empty() && args.flags.isFacing();
        // Direct bot splines can run under Idle without UNIT_STAT_MOVING.
        // A cosmetic turn must not replace their route (or a forced trajectory).
        if (facingOnly && unit.IsPlayer() && IsServerDrivenMover(unit)
            && !unit.movespline->Finalized())
        {
            trace("active-movement-facing");
            botMoveTrace("reject-facing-turn", "monster");
            return 0;
        }
        if (!facingOnly && !unit.GetMotionMaster()->IsNativeMovementRequest()
            && unit.GetMotionMaster()->IsBotMovementLocked())
        {
            trace("movement-lock");
            botMoveTrace("reject-lock", "monster");
            return 0;
        }
        if (m_pathRejected)
        {
            trace("path-rejected");
            botMoveTrace("reject-path", "monster");
            return 0;
        }
        // show path in the client if need
        if (unit.HaveDebugFlag(CMDEBUGFLAG_WP_PATH))
        {
            uint32 counter = 0;
            for (auto pt : args.path)
            {
                TempSpawnSettings settings;
                settings.spawner = &unit;
                settings.entry = VISUAL_WAYPOINT;
                settings.x = pt.x; settings.y = pt.y; settings.z = pt.z; settings.ori = 0.0f;
                settings.activeObject = true;
                settings.despawnTime = 30 * IN_MILLISECONDS;
                settings.spawnType = TEMPSPAWN_TIMED_DESPAWN;
                settings.spawnDataEntry = 2;

                settings.tempSpawnMovegen = true;
                settings.waypointId = counter++;

                WorldObject::SummonCreature(settings, unit.GetMap());
            }
        }
        MoveSpline& move_spline = *unit.movespline;
        TransportInfo* transportInfo = unit.GetTransportInfo();
        // TODO: merge these two together
        GenericTransport* transport = unit.GetTransport();

        Location real_position(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), unit.GetOrientation());

        // If boarded use current local position
        if (transportInfo)
            transportInfo->GetLocalPosition(real_position.x, real_position.y, real_position.z, real_position.orientation);
        if (transport)
            transport->CalculatePassengerOffset(real_position.x, real_position.y, real_position.z, &real_position.orientation);

        // there is a big chance that current position is unknown if current state is not finalized, need compute it
        // this also allows calculate spline position and update map position in much greater intervals
        if (!move_spline.Finalized())
            real_position = move_spline.ComputePosition();

        bool pathEmpty = false;
        if (args.path.empty())
        {
            // should i do the things that user should do?
            MoveTo(real_position);
            pathEmpty = true;
        }

        // corrent first vertex
        args.path[0] = real_position;

        // Unified in-water path handling for creatures, covering every movement
        // type (chase/follow/wander/waypoint/home): swimmers stay in the
        // [floor+0.5, surface] band, non-swimmers and WALK_IN_WATER creatures
        // walk on the seabed.
        //
        // GATE: only re-height when the unit is actually inside water. This
        // block used to run for EVERY creature spline: GetHeight() falls
        // through WMO seams to the ADT pit / seabed far below a building's
        // floor (Magisters' Terrace 24560/24685: floor z=-20/-2.6, seabed
        // z=-92.4), and re-writing land path points to groundZ+0.5 dragged
        // creatures straight through the floor into the basement. The
        // navmesh decides walkability; land units keep their path z.
        // Rewriting near-surface samples here would flatten the launch
        // and descent. The fall generator resolves water at the endpoint.
        if (!pathEmpty && args.knockbackTimes.empty() && Movement::IsServerDrivenMover(unit) && !transport && !transportInfo &&
            !unit.IsFlying() && !unit.IsLevitating() && !unit.IsHovering() && !args.flags.falling &&
            !unit.m_movementInfo.HasMovementFlag(MOVEFLAG_WATERWALKING))
        {
            bool const walkInWater = unit.GetTypeId() == TYPEID_UNIT &&
                (static_cast<Creature const&>(unit).GetCreatureInfo()->ExtraFlags & CREATURE_EXTRA_FLAG_WALK_IN_WATER) != 0;
            bool const canSwim = unit.CanSwim();
            // [WATER-POINT] Water handling is now per path-point, not gated on the
            // unit being inside water at Launch time. A patrol that STARTS on shore
            // and crosses a lake used to skip this whole block (unit.IsInWater()
            // false) -> waypoints kept their table Z -> the creature glided on the
            // water surface. The same happened to water patrols whose table Z sat
            // at/above the surface. Every point is now judged by the terrain
            // structure at its own 2D position:
            //   - no liquid there          -> keep table Z (land/bridge/boat deck)
            //   - ground < water surface   -> the point IS inside a water body:
            //       swimmer                -> submerge into [floor+0.5, surface-1.5]
            //       non-swimmer / WALK_IN_WATER -> seabed+0.5, but ONLY when the
            //       point itself is already below the surface (a land patrol
            //       crossing a bridge/shore rock must not be pulled down by a
            //       GetHeight that fell through a WMO seam, e.g. Magisters' Terrace
            //       seabed z=-92.4 below a floor at -20).
            // A land-only chase can start dry and end in shallow water.
            // Keep ordinary dry routes out of the per-point liquid loop.
            bool const startedWet = unit.IsInWater();
            bool const walker = unit.IsCreature() && unit.CanWalk() && !unit.CanFly() &&
                !walkInWater && !args.flags.isSmooth();
            auto const& end = args.path.back();
            bool const wading = walker && !canSwim && (startedWet ||
                (!args.pathComplete && unit.GetTerrain()->IsInWater(end.x, end.y, end.z)));
            if (startedWet || canSwim || wading)
            {
                bool const amphibious = walker && canSwim;
                // The swim-to-walk speed change can rebuild the last leg after the
                // creature is already dry. Keep generated ground paths on support too.
                bool const settlePath = wading || (amphibious && (args.pathOrigin == PathOrigin::Navmesh || startedWet));
                bool sawUnderwater = false;
                Map const* map = unit.GetMap();
                auto terrain = map->GetTerrain();
                for (size_t pointIndex = 1; pointIndex < args.path.size(); ++pointIndex)
                {
                    auto& p = args.path[pointIndex];
                    float const origZ = p.z;
                    float groundZ = map->GetHeight(p.x, p.y, p.z, true);
                    if (groundZ <= INVALID_HEIGHT)
                        continue;
                    // Water polygons can meet a thin dry platform slightly below
                    // its top. Resolve that support before sampling the liquid
                    // under the deck, including when the bot is still swimming.
                    if (unit.IsPlayer() && groundZ > p.z && groundZ - p.z <= MinFallDistance)
                    {
                        float support;
                        if (GroundBotRaisedFloorZ(unit, p.x, p.y, p.z, support)
                            && !terrain->IsInWater(p.x, p.y, support))
                            p.z = support;
                    }
                    // Keep the map collision surface (including dynamic objects).
                    // GetWaterLevel overwrites groundZ with the static liquid bottom.
                    float const support = groundZ;
                    float waterLevel = terrain->GetWaterLevel(p.x, p.y, p.z, &groundZ);
                    // A swimmer can re-path on the last shallow step. On the bank
                    // neither the mesh offset nor the swimming floor margin belongs
                    // under its feet. Reject distant layers at bridges and WMO seams.
                    if ((settlePath || (amphibious && sawUnderwater)) &&
                        std::fabs(p.z - support) <= 1.5f &&
                        (waterLevel <= INVALID_HEIGHT || waterLevel - support <= (wading ? unit.GetCollisionHeight() : unit.GetSwimStartDepth())))
                    {
                        p.z = support;
                        continue;
                    }
                    if (waterLevel <= INVALID_HEIGHT)
                        continue;                                   // no liquid here
                    if (walkInWater || !canSwim)
                    {
                        // land walker / crab: walk the seabed, but never drag a point
                        // that is above the surface down (bridge, shore rock, WMO seam)
                        if (p.z <= waterLevel)
                            p.z = groundZ + 0.5f;
                        continue;
                    }
                    // swimmer: submerge the point only when it is a real water body
                    // AND the point is not far above the surface (a point on a
                    // bridge/high ledge must not be dragged down if GetHeight fell
                    // through to the water below it)
                    if (groundZ < waterLevel && p.z <= waterLevel + 2.0f)
                    {
                        // [SWIM-DEPTH 2026-10-01] 只有"水深 > 碰撞高度"才算真正进入水体，
                        // 与 Unit::Update 的新判据一致（那边用同一个量：水面 - 静态地面高度）。
                        // 只没过脚踝/小腿的浅滩不再置游泳标记 —— 否则 Unit::Update 下一 tick 就会把它
                        // 清掉，而 TargetedMovementGenerator 以"标记翻转"触发重新寻路，
                        // 表现为岸边闪一下游泳动作。
                        // 注意：下面的 z 修正对**所有**水深仍然生效（那段浅水夹取逻辑本来就是为浅滩写的）。
                        if ((waterLevel - groundZ) > unit.GetCollisionHeight())
                            sawUnderwater = true;
                        // Wading bots stand on the bottom. The swimmer's
                        // clearance would lift their feet half a yard.
                        if (unit.IsPlayer() && groundZ > INVALID_HEIGHT &&
                            waterLevel - groundZ <= (unit.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING)
                                ? unit.GetSwimStartDepth() : unit.GetCollisionHeight()) &&
                            std::fabs(p.z - groundZ) <= MinFallDistance)
                        {
                            p.z = groundZ;
                            continue;
                        }
                        // fully-submerged band requires enough depth (bottom+0.5 <
                        // surface-1.5). In a shallow pocket (e.g. waterline at 18.27,
                        // floor 18.20) max(groundZ+0.5, min(p.z, surface-1.5)) used to
                        // pin the point to groundZ+0.5 = 18.70, i.e. ABOVE the surface
                        // -> creature floated out of the water. Clamp to the band when
                        // it exists, else floor or skim the waterline.
                        float const lo = groundZ + 0.5f;
                        // [SWIM/AIR HEIGHT 2026-10-03] model-derived surface margin (was a fixed 1.5 yd): the client poses the
                        // swimming model around the position we send, so a tall naga needs a deeper origin than a small fish.
                        // [SWIM-DEPTH-ADAPTIVE 2026-10-04] 但**不能对浅水也用这个固定深度**：水深不够时
                        // "水面 - 固定深度"会落到水底以下，夹取退化，原来的兜底是把点钉回水面高度 ——
                        // 于是怪贴在水面上、又因为游泳标记在那种水深不成立，客户端就成了"走水面"（没有游泳
                        // 动作）；跨水线那一步还会从 ~19.0 直接掉到 15.14（实测 3.9 码，入水/出水看着猛沉）。
                        // 改成按该点实际水深自适应：浅水只浮在水面下一点点，水够深才用设定深度。
                        float const hi = waterLevel - unit.GetSwimDepthForWaterDepth(waterLevel - groundZ);
                        if (lo <= hi)
                            p.z = std::max(lo, std::min(p.z, hi));
                        else
                            p.z = std::min(lo, waterLevel);        // 水深 < 0.5 码：贴底/擦水面（极端浅滩）
                    }
                    PFDBG_MSG(&unit, "MoveSplineInit water-rewrite pt(%.8f,%.8f) origZ=%.8f -> newZ=%.8f groundZ=%.8f waterLevel=%.8f walkInWater=%d canSwim=%d",
                              p.x, p.y, origZ, p.z, groundZ, waterLevel, walkInWater ? 1 : 0, canSwim ? 1 : 0);
                }

                // [SWIM-FLAG] A swim-capable creature whose path enters a water body
                // Enter SWIMMING only when the mover is actually in deep water.
                // Future water points must not give the land part swim speed;
                // Unit::Update switches state and re-paths at the shoreline.
                if (sawUnderwater && canSwim && !walkInWater && unit.IsAlive() && unit.ShouldSwimAtCurrentPosition() &&
                    !unit.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING))
                {
                    unit.SetSwim(true);
                    PFDBG_MSG(&unit, "MoveSplineInit set-swim: current position in water -> SWIMMING");
                }
            }
        }

        // [AIR-CLAMP] Vertical counterpart of the water handling above, for creatures that
        // float by template: creature_template.InhabitType carrying the air bit (nether rays,
        // aether rays, flight-only dragons like 23282 Obsidia) makes Creature::LoadFromDB call
        // SetLevitate(true) for the creature's whole life, which is faithful to the DB but
        // leaves the creature's paths - all produced by the ground navmesh - dragging it down
        // to the walkable floor: a ray patrolling 20 yd above Blade's Edge sinks to the floor
        // (measured: origin within +-0.3 yd of the navmesh surface) and buries the lower half
        // of its body (the model's lowest point is 0.49 yd below its origin) the moment it
        // chases a player, and a flight-only dragon gets pulled out of the sky onto the ground.
        //
        // Every point of the path is therefore held at least Creature.AirGroundClearance above
        // the floor below it. The clamp only engages while the creature is actually airborne
        // (more than half the clearance above the floor), so a windroc that walks on the ground
        // - also InhabitType 7 - is left with its feet on it. The clearance only has to cover
        // the model's own offset below its origin (0.49 yd for the ray, 0.69 for the dragon).
        if (unit.GetTypeId() == TYPEID_UNIT && unit.IsLevitating() && !unit.IsHovering() && !unit.IsInWater())
        {
            Creature* creature = static_cast<Creature*>(&unit);
            // [SWIM/AIR HEIGHT 2026-10-03] model-derived clearance for airborne flyers
            float const clearance = unit.GetAirGroundClearance();
            if (clearance > 0.0f && !creature->IsClientControlled() &&
                    (creature->GetCreatureInfo()->InhabitType & INHABIT_AIR) != 0 &&
                    creature->IsAirbornePosition(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), clearance * 0.5f))
            {
                Map const* map = unit.GetMap();
                for (auto& p : args.path)
                {
                    float const floorZ = map->GetHeight(p.x, p.y, p.z, false);
                    if (floorZ <= INVALID_HEIGHT)
                        continue;
                    if (p.z < floorZ + clearance)
                    {
                        PFDBG_MSG(&unit, "MoveSplineInit air-clamp: pt(%.2f,%.2f) z=%.2f -> %.2f (floor %.2f + clearance %.2f)",
                                  p.x, p.y, p.z, floorZ + clearance, floorZ, clearance);
                        p.z = floorZ + clearance;
                    }
                }
            }
        }

        // [FLY-FLAG] Vertical counterpart of the swim flag above: a creature whose path
        // leaves the ground has to carry the gravity flag, otherwise the client animates it
        // running through the air and drops the model to the terrain the moment the spline
        // ends (it keeps the model there until the next movement packet). This is how the
        // flying patrols work: their DB spawns are on the ground (20502 Eclipsion Dragonhawk,
        // 21721 Enslaved Netherwing Whelp, 15649 Feral Dragonhawk Hatchling are InhabitType
        // 3/1), so neither the template nor the create block can tell - only the path can.
        // The destination decides, WMO floors included, so a wolf walking up a mountain or a
        // waypoint on a bridge is not mistaken for a flyer. The flag is taken away again by
        // the first path that ends on the ground (and only if we are the one who set it).
        // The spline's flying bit controls movement animation; the unit byte flag
        // keeps that animation after the spline is stopped or completed.
        bool const creaturePath = unit.GetTypeId() == TYPEID_UNIT && !unit.IsClientControlled() && !args.path.empty();
        bool destinationAirborne = false;
        if (creaturePath)
        {
            Creature& creature = static_cast<Creature&>(unit);
            Vector3 const& dest = args.path.back();
            destinationAirborne = creature.IsAirbornePosition(dest.x, dest.y, dest.z);
        }

        if (creaturePath && !unit.IsLevitating() && !unit.IsHovering() && !unit.IsInWater())
        {
            Creature* creature = static_cast<Creature*>(&unit);
            if (destinationAirborne)
            {
                Vector3 const& dest = args.path.back();
                unit.SetLevitate(true);
                creature->SetAirborneFlagAutomatic(true);
                args.flags.flying = true;
                DEBUG_LOG("Creature entry %u guid %u moves to %.1f %.1f %.1f in the air - gravity disabled for the client",
                          creature->GetEntry(), creature->GetGUIDLow(), dest.x, dest.y, dest.z);
                PFDBG_MSG(&unit, "MoveSplineInit fly-flag: path ends at (%.2f,%.2f,%.2f) in the air -> gravity off for the client",
                          dest.x, dest.y, dest.z);
            }
        }
        else if (creaturePath && unit.IsLevitating() &&
                 static_cast<Creature&>(unit).IsAirborneFlagAutomatic() &&
                 // [AIR-CLAMP] A creature that floats by template (InhabitType air) keeps its
                 // gravity flag for good: taking it away would drop a nether ray or a
                 // flight-only dragon onto the floor with the walk animation. Landing is the
                 // business of the [AIR-CLAMP] block above, not of this flag bookkeeping.
                 (static_cast<Creature&>(unit).GetCreatureInfo()->InhabitType & INHABIT_AIR) == 0)
        {
            // We set the flag for a flight; if this movement ends on the ground the creature
            // is back to being a land unit (otherwise it would glide/fly along the ground).
            if (!destinationAirborne)
            {
                unit.SetLevitate(false);
                static_cast<Creature&>(unit).SetAirborneFlagAutomatic(false);
                args.flags.flying = false;
                PFDBG_MSG(&unit, "MoveSplineInit fly-flag: path ends on the ground -> gravity restored");
            }
        }

        if (creaturePath)
        {
            Creature& creature = static_cast<Creature&>(unit);
            bool const explicitFlyAnimation =
                (unit.GetByteValue(UNIT_FIELD_BYTES_1, UNIT_BYTES_1_OFFSET_MISC_FLAGS) & UNIT_BYTE1_FLAG_FLY_ANIM) &&
                !creature.IsFlyAnimationAutomatic();
            bool const flyingMovement = destinationAirborne || args.flags.flying || explicitFlyAnimation;
            creature.SetFlyAnimationAutomatic(flyingMovement);
            if (flyingMovement)
                args.flags.flying = true;
        }

        args.flags.enter_cycle = args.flags.cyclic;
        // Follow explicitly retains native pet splines. Other ground bot routes
        // use direction packets and timed position updates over the checked path.
        // Final facing is a preference, not the direction of the entire route.
        if (!args.playerMovement && !args.nativeMovement && !pathEmpty && args.path.size() >= 2
            && unit.IsPlayer() && IsServerDrivenMover(unit)
            && !args.flags.cyclic && !args.flags.flying && !args.flags.falling
            && !transport && !transportInfo
            && !unit.IsFlying() && !unit.IsLevitating() && !unit.IsHovering()
            && !unit.m_movementInfo.HasMovementFlag(MOVEFLAG_WATERWALKING)
            && !unit.IsInWater() && !unit.GetMotionMaster()->IsBotKnockback())
        {
            args.playerMovement = true;
        }
        // Check after terrain processing, which may enable flying. This protocol
        // is opt-in; NPCs, real players and ordinary splines keep monster-move.
        if (args.playerMovement && (!unit.IsPlayer() || !IsServerDrivenMover(unit) ||
            args.flags.flying || args.flags.falling ||
            args.flags.cyclic || transportInfo || transport))
        {
            trace("player-protocol");
            botMoveTrace("reject-proto", "player");
            return 0;
        }

        uint32 moveFlags = unit.m_movementInfo.GetMovementFlags();
        if (args.flags.runmode)
            moveFlags &= ~MOVEFLAG_WALK_MODE;
        else
            moveFlags |= MOVEFLAG_WALK_MODE;

        moveFlags |= (MOVEFLAG_SPLINE_ENABLED | MOVEFLAG_FORWARD);
        if (args.playerMovement || move_spline.UsesPlayerMovement())
            moveFlags &= ~(MOVEFLAG_FORWARD | MOVEFLAG_BACKWARD | MOVEFLAG_STRAFE_LEFT | MOVEFLAG_STRAFE_RIGHT);
        if (args.playerMovement)
            moveFlags &= ~MOVEFLAG_SPLINE_ENABLED;
        else
            moveFlags |= MOVEFLAG_FORWARD;

        if (args.velocity == 0.f) // Explicit scripted velocities still take precedence for native splines.
        {
            args.velocity = unit.GetSpeed(MovementInfo::GetSpeedType(MovementFlags(moveFlags & ~MOVEFLAG_FLYING)));
            if (args.slowed != 0.f) // when set always > 0.5
                args.velocity *= args.slowed;
        }

        if (!args.Validate(&unit))
        {
            trace("invalid-args");
            botMoveTrace("reject-args", args.playerMovement ? "player" : "monster");
            // [PFDBG] spline not launched at all (aura 10909 gated): probe the
            // destination that was rejected.
            PFDBG_MSG(&unit, "MoveSplineInit LAUNCH-FAIL: args.Validate failed, spline dropped, pathPoints=%zu", args.path.size());
            if (IsPfDbg(&unit) && !args.path.empty())
                PfProbe::PfProbeAt(&unit, args.path.back().x, args.path.back().y, args.path.back().z, "spline-launch-fail-dest");
            return 0;
        }

        if (moveFlags & MOVEFLAG_ROOT && !pathEmpty)
        {
            trace("root");
            botMoveTrace("reject-root", "monster");
            sLog.outCustomLog("Invalid movement during root. Entry: %u IsImmobilized %s, moveflags %u", unit.GetEntry(), unit.IsImmobilizedState() ? "true" : "false", moveFlags);
            sLog.traceLog();
            return 0;
        }

        // Route hand-authored ground waypoints through the same generator. A
        // later failed leg retains the earlier executable prefix, without
        // granting a direct two-point shortcut navigation provenance.
        if (!pathEmpty && args.pathOrigin == PathOrigin::Unverified &&
            !args.flags.isSmooth() && !args.flags.falling && GroundBotMaySettle(unit))
        {
            PointsArray requested = args.path;
            uint32 const originalSize = requested.size();
            bool const requestedComplete = args.pathComplete;
            if (args.flags.cyclic)
                requested.push_back(requested[args.flags.enter_cycle ? 1 : 0]);
            PointsArray generated{requested.front()};
            std::vector<int32> pointIds{0};
            bool complete = true;
            for (size_t i = 1; i < requested.size(); ++i)
            {
                if ((requested[i] - generated.back()).squaredLength() < 0.000001f)
                {
                    pointIds.back() = i < originalSize ? int32(i) : (args.flags.enter_cycle ? 1 : 0);
                    if (i == 1)
                        args.cyclicPathStart = generated.size() - 1;
                    continue;
                }
                PathFinder finder(&unit, true);
                finder.calculate(generated.back(), requested[i], false);
                if (!finder.IsPathExecutable())
                {
                    complete = false;
                    break;
                }
                auto const& leg = finder.getPath();
                generated.insert(generated.end(), leg.begin() + 1, leg.end());
                pointIds.insert(pointIds.end(), leg.size() - 1, int32(i - 1));
                if (finder.IsPathComplete())
                    pointIds.back() = i < originalSize ? int32(i) : (args.flags.enter_cycle ? 1 : 0);
                if (i == 1)
                    args.cyclicPathStart = generated.size() - 1;
                if (!finder.IsPathComplete())
                {
                    complete = false;
                    break;
                }
            }
            if (generated.size() < 2)
            {
                trace("no-executable-prefix");
                return 0;
            }
            if (args.flags.cyclic && complete && requestedComplete)
            {
                // The final generated closing point becomes the virtual cyclic
                // endpoint; retain its intermediate route, without duplicating it.
                generated.pop_back();
                pointIds.pop_back();
                if (!args.cyclicPathStart)
                    args.flags.enter_cycle = false;
            }
            args.path.swap(generated);
            args.pathPointIds.swap(pointIds);
            args.pathCycleSize = args.flags.cyclic ? originalSize : 0;
            args.pathOrigin = PathOrigin::Navmesh;
            args.pathComplete = requestedComplete && complete;
        }

        if (!pathEmpty && !args.flags.isSmooth() && !args.flags.falling
            && (GroundBotMaySettle(unit) || (unit.GetObjectGuid().IsPet() && !args.flags.cyclic
                && !args.flags.flying && !transport && !transportInfo && unit.IsInWorld()
                && unit.IsAlive() && unit.GetMap()->IsDungeon() && !unit.IsInWater() && !unit.IsFlying()))
            && !unit.GetMotionMaster()->IsBotKnockback() && BotGroundRoutePlannerProvider())
        {
            if (!BotGroundRoutePlannerProvider()(unit, args) || !args.Validate(&unit))
            {
                trace("bot-ground-route");
                botMoveTrace("reject-ground-route", "monster");
                return 0;
            }
        }

        std::optional<Vector3> resumeAfterFall;
        // The route planner may replace the entire corridor. Settle only
        // its final dry vertices, preserving both adjacent capsule sweeps.
        if (!pathEmpty && args.pathOrigin == PathOrigin::Navmesh && !args.flags.isSmooth() &&
            !args.flags.flying && !args.flags.falling && args.knockbackTimes.empty() &&
            // A shallow-water start must not suppress dry stairs later in the path.
            GroundBotMaySettle(unit, true) && !unit.GetMotionMaster()->IsBotKnockback())
        {
            std::vector<size_t> above;
            for (size_t i = 1; i < args.path.size(); ++i)
            {
                auto point = args.path[i];
                bool elevated = false;
                std::optional<float> adjacentZ;
                if (i + 1 < args.path.size())
                    adjacentZ = (args.path[i - 1].z + args.path[i + 1].z) * 0.5f;
                if (!GroundBotFootZ(unit, point.x, point.y, point.z, &elevated, adjacentZ))
                {
                    if (elevated)
                        above.push_back(i);
                    continue;
                }
                if (!MovementSegmentClear(unit, args.path[i - 1], point) ||
                    (i + 1 < args.path.size() && !MovementSegmentClear(unit, point, args.path[i + 1])))
                    continue;
                if (args.flags.cyclic)
                {
                    size_t const first = args.flags.enter_cycle ? 1 : 0;
                    if ((i == first && !MovementSegmentClear(unit, args.path.back(), point)) ||
                        (i + 1 == args.path.size() && !MovementSegmentClear(unit, point, args.path[first])))
                        continue;
                }
                args.path[i] = point;
            }
            // Insert backwards to preserve earlier indices and fixed endpoints.
            while (!above.empty() && !args.flags.cyclic && args.pathPointIds.empty())
            {
                size_t const last = above.back() + 1;
                size_t first;
                do
                {
                    first = above.back() - 1;
                    above.pop_back();
                } while (!above.empty() && above.back() == first);
                if (last < args.path.size() && FitGroundCorner(unit, args, first, last, resumeAfterFall))
                    break;
            }
        }

        // Non-ground direct routes retain their original collision semantics.
        char const* rejectedRoute = nullptr;
        // The water pass can change point heights after path admission.
        // Recheck the final swimmer spline, including a swim-to-shore exit.
        if (!pathEmpty && (args.pathOrigin == PathOrigin::Unverified ||
            (unit.IsPlayer() && unit.IsInSwimmableWater())) &&
            !args.flags.isSmooth() && !args.flags.falling && ChecksMovementCollision(unit))
        {
            if (!MovementPathClear(unit, args.path)) rejectedRoute = "path-collision";
            else if (args.flags.cyclic && !MovementSegmentClear(unit, args.path.back(), args.path[args.flags.enter_cycle ? 1 : 0]))
                rejectedRoute = "cycle-collision";
        }
        if (rejectedRoute)
        {
            trace(rejectedRoute);
            botMoveTrace("reject-collision", "monster");
            PFDBG_MSG(&unit, "MoveSplineInit LAUNCH-FAIL: unverified route collision, pathPoints=%zu", args.path.size());
            return 0;
        }

        if (!args.pathComplete)
        {
            args.flags.cyclic = false;
            args.flags.enter_cycle = false;
        }

        if (args.playerMovement)
        {
            // Observers extrapolate MSG_MOVE_* with the mover's advertised speed.
            // Every leg uses forward/strafe movement, including bends. A fixed
            // backward speed chosen from only the first leg cannot time a route
            // whose direction changes later.
            MovementFlags const speedFlags = MovementFlags(MOVEFLAG_FORWARD | (moveFlags & MOVEFLAG_WALK_MODE));
            args.velocity = unit.GetSpeed(MovementInfo::GetSpeedType(speedFlags));
        }
        args.splineId = splineCounter++;

        // Replanning an active player-protocol route is continuous movement:
        // SendPlayerMovement handles direction/facing changes without STOP/START.
        bool const continuingRoute = args.playerMovement && move_spline.UsesPlayerMovement()
            && !move_spline.Finalized();

        if (move_spline.UsesPlayerMovement() && !move_spline.Finalized())
        {
            unit.UpdateSplinePosition();
            if (!continuingRoute)
                SendPlayerMovement(unit, true);
        }

        if (continuingRoute)
        {
            uint32 const directionMask = MOVEFLAG_FORWARD | MOVEFLAG_BACKWARD |
                MOVEFLAG_STRAFE_LEFT | MOVEFLAG_STRAFE_RIGHT;
            moveFlags = (moveFlags & ~directionMask) |
                (unit.m_movementInfo.GetMovementFlags() & directionMask);
        }
        unit.m_movementInfo.SetMovementFlags(MovementFlags(moveFlags));
        move_spline.Initialize(args);
        if (resumeAfterFall && unit.GetMotionMaster()->GetCurrentMovementGeneratorType() == IDLE_MOTION_TYPE)
            unit.m_events.AddEvent(new GroundDropResume(unit, *resumeAfterFall, args.flags.runmode),
                unit.m_events.CalculateTime(move_spline.Duration()));
        trace("initialized");

        if (args.playerMovement)
        {
            unit.UpdateSplinePosition();
            if (!continuingRoute)
                SendPlayerMovement(unit);
            else
                SendPlayerMovement(unit, false, false);
            if (previousActive && previousSplineAge < 300)
                BotMoveTrace(unit, "replace", "player", move_spline.GetId(), previousSplineId, previousSplineAge,
                    args.path.size(), unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(),
                    args.path.back().x, args.path.back().y, args.path.back().z);
            return move_spline.Duration();
        }

        // Unit::KnockBackWithAngle sends the player impulse after launch.
        // A second monster route would play a running animation over it.
        if (!args.knockbackTimes.empty())
            return move_spline.Duration();

        WorldPacket data(SMSG_MONSTER_MOVE, 64);
        data << unit.GetPackGUID();

        if (transportInfo || transport)
        {
            data.SetOpcode(SMSG_MONSTER_MOVE_TRANSPORT);
            if (transportInfo)
                data << transportInfo->GetTransportGuid().WriteAsPacked();
            else if (transport)
                data << transport->GetPackGUID();
        }

        PacketBuilder::WriteMonsterMove(move_spline, data);
        unit.SendMessageToAllWhoSeeMeMove(data, ObjectGuid());

        if (previousActive && previousSplineAge < 300)
            BotMoveTrace(unit, "replace", "monster", move_spline.GetId(), previousSplineId, previousSplineAge,
                args.path.size(), unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(),
                args.path.back().x, args.path.back().y, args.path.back().z);

        return move_spline.Duration();
    }

    void MoveSplineInit::Stop(bool forceSend /*= false*/)
    {
        MoveSpline& move_spline = *unit.movespline;
        bool const playerMovement = move_spline.UsesPlayerMovement();
        bool const serverDriven = IsServerDrivenMover(unit);

        // No need to stop if we are not moving
        if (!forceSend && move_spline.Finalized())
            return;

        // A stop can occur between periodic position samples. Relocate before
        // discarding the spline so the server and its stop packet share one point.
        if (serverDriven && !move_spline.Finalized())
            unit.UpdateSplinePosition();

        TransportInfo* transportInfo = unit.GetTransportInfo();
        // TODO: merge these two together
        GenericTransport* transport = unit.GetTransport();

        Location real_position(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), unit.GetOrientation());

        // If boarded use current local position
        if (transportInfo)
            transportInfo->GetLocalPosition(real_position.x, real_position.y, real_position.z, real_position.orientation);
        if (transport)
            transport->CalculatePassengerOffset(real_position.x, real_position.y, real_position.z, &real_position.orientation);

        // there is a big chance that current position is unknown if current state is not finalized, need compute it
        // this also allows calculate spline position and update map position in much greater intervals
        if (!serverDriven && !move_spline.Finalized())
            real_position = move_spline.ComputePosition();

        if (GroundBotStopZ(unit, real_position.x, real_position.y, real_position.z))
        {
            static_cast<Player&>(unit).SetPosition(real_position.x, real_position.y, real_position.z, real_position.orientation);
            unit.m_movementInfo.ChangePosition(real_position.x, real_position.y, real_position.z, real_position.orientation);
        }

        // InterruptMoving already relocated; collision stops already published
        // their last safe point. Neither finalized path may be evaluated again.
        if (serverDriven)
        {
            unit.m_movementInfo.ChangePosition(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), unit.GetOrientation());
            unit.m_movementInfo.stime = World::GetCurrentMSTime();
        }

        if (args.path.empty())
        {
            // should i do the things that user should do?
            MoveTo(real_position);
        }

        // current first vertex
        args.path[0] = real_position;

        args.splineId = splineCounter++;

        args.flags = MoveSplineFlag::Done;
        // A stop packet does not carry the spline's flying bit. Keep the persistent
        // animation flag in sync with the creature's actual position, and retain a
        // flying stop spline only while the creature is still above the ground.
        if (unit.GetTypeId() == TYPEID_UNIT && !unit.IsClientControlled())
        {
            Creature& creature = static_cast<Creature&>(unit);
            bool const airborne = creature.IsAirbornePosition(real_position.x, real_position.y, real_position.z);
            bool const explicitFlyAnimation =
                (unit.GetByteValue(UNIT_FIELD_BYTES_1, UNIT_BYTES_1_OFFSET_MISC_FLAGS) & UNIT_BYTE1_FLAG_FLY_ANIM) &&
                !creature.IsFlyAnimationAutomatic();
            creature.SetFlyAnimationAutomatic(airborne);
            args.flags.flying = airborne || explicitFlyAnimation;
        }
        unit.m_movementInfo.RemoveMovementFlag(MovementFlags(MOVEFLAG_FORWARD | MOVEFLAG_SPLINE_ENABLED));
        if (playerMovement)
        {
            SendPlayerMovement(unit, true);
            args.playerMovement = false;
            move_spline.Initialize(args);
            return;
        }
        move_spline.Initialize(args);

        WorldPacket data(SMSG_MONSTER_MOVE, 64);
        data << unit.GetPackGUID();

        if (transportInfo || transport)
        {
            data.SetOpcode(SMSG_MONSTER_MOVE_TRANSPORT);
            if (transportInfo)
                data << transportInfo->GetTransportGuid().WriteAsPacked();
            else
                data << transport->GetPackGUID();
        }

        data << real_position.x << real_position.y << real_position.z;
        data << move_spline.GetId();
        data << uint8(MonsterMoveStop);
        unit.SendMessageToAllWhoSeeMeMove(data, ObjectGuid());
    }

    MovementFlags MoveSplineInit::PlayerMovementDirection(Vector3 const& from, Vector3 const& to, float facing)
    {
        Vector3 const delta = to - from;
        if (delta.x == 0.f && delta.y == 0.f)
            return MovementFlags(0);
        float const relative = std::remainder(std::atan2(delta.y, delta.x) - facing, 2.f * M_PI_F);
        unsigned const octant = unsigned(int(std::floor(relative / (M_PI_F / 4.f) + 0.5f)) + 8) % 8;
        uint32 const directions[] = { MOVEFLAG_FORWARD, MOVEFLAG_FORWARD | MOVEFLAG_STRAFE_LEFT,
            MOVEFLAG_STRAFE_LEFT, MOVEFLAG_BACKWARD | MOVEFLAG_STRAFE_LEFT, MOVEFLAG_BACKWARD,
            MOVEFLAG_BACKWARD | MOVEFLAG_STRAFE_RIGHT, MOVEFLAG_STRAFE_RIGHT,
            MOVEFLAG_FORWARD | MOVEFLAG_STRAFE_RIGHT };
        return MovementFlags(directions[octant]);
    }

    float MoveSplineInit::PlayerMovementFacing(Vector3 const& from, Vector3 const& to, float preferred)
    {
        Vector3 const delta = to - from;
        if (delta.x == 0.f && delta.y == 0.f)
            return preferred;
        float const heading = std::atan2(delta.y, delta.x);
        float const relative = std::remainder(heading - preferred, 2.f * M_PI_F);
        int const octant = std::max(-2, std::min(2, int(std::floor(relative / (M_PI_F / 4.f) + 0.5f))));
        // Match a legal forward/sideways direction exactly to the current leg.
        // Keeping an arbitrary facing would make client extrapolation drift off
        // the checked path; a bend must never switch to backward run speed.
        float const facing = std::fmod(heading - octant * (M_PI_F / 4.f) + 2.f * M_PI_F, 2.f * M_PI_F);
        return facing;
    }

    void MoveSplineInit::SendPlayerMovement(Unit& unit, bool stop, bool sendHeartbeat)
    {
        bool const orientationChanged = std::fabs(std::remainder(unit.GetOrientation() -
            unit.m_movementInfo.pos.o, 2.f * M_PI_F)) > 0.001f;
        MovementFlags const mask = MovementFlags(MOVEFLAG_FORWARD | MOVEFLAG_BACKWARD |
            MOVEFLAG_STRAFE_LEFT | MOVEFLAG_STRAFE_RIGHT);
        uint32 const previous = unit.m_movementInfo.GetMovementFlags() & mask;
        uint32 direction = 0;
        if (!stop)
        {
            // Player movement has eight directions; the checked server spline
            // remains authoritative and sends position corrections every 500 ms
            // and at path turns.
            direction = PlayerMovementDirection(Vector3(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ()),
                unit.movespline->CurrentDestination(), unit.GetOrientation());
        }
        unit.m_movementInfo.RemoveMovementFlag(MovementFlags(mask | MOVEFLAG_SPLINE_ENABLED));
        unit.m_movementInfo.AddMovementFlag(MovementFlags(direction));
        unit.m_movementInfo.ChangePosition(unit.GetPositionX(), unit.GetPositionY(), unit.GetPositionZ(), unit.GetOrientation());
        unit.m_movementInfo.stime = World::GetCurrentMSTime();
        bool sentPacket = false;
        auto send = [&](Opcodes opcode)
        {
            WorldPacket packet(opcode, 64);
            packet << unit.GetPackGUID();
            packet << unit.m_movementInfo;
            unit.SendMessageToAllWhoSeeMeMove(packet, ObjectGuid());
            sentPacket = true;
        };
        uint32 const side = MOVEFLAG_STRAFE_LEFT | MOVEFLAG_STRAFE_RIGHT;
        uint32 const longitudinal = MOVEFLAG_FORWARD | MOVEFLAG_BACKWARD;
        if (stop)
        {
            if (previous & side) send(MSG_MOVE_STOP_STRAFE);
            send(MSG_MOVE_STOP);
        }
        else if (previous != direction)
        {
            if ((previous & side) && !(direction & side)) send(MSG_MOVE_STOP_STRAFE);
            if ((previous & longitudinal) && !(direction & longitudinal)) send(MSG_MOVE_STOP);
            if (direction & longitudinal)
                send(direction & MOVEFLAG_BACKWARD ? MSG_MOVE_START_BACKWARD : MSG_MOVE_START_FORWARD);
            if (direction & side)
                send(direction & MOVEFLAG_STRAFE_LEFT ? MSG_MOVE_START_STRAFE_LEFT : MSG_MOVE_START_STRAFE_RIGHT);
        }
        else if (sendHeartbeat || orientationChanged)
            send(orientationChanged ? MSG_MOVE_SET_FACING : MSG_MOVE_HEARTBEAT);
        if (sentPacket)
            unit.movespline->ResetPlayerMovementSyncTimer();
    }

    MoveSplineInit::MoveSplineInit(Unit& m) : unit(m), m_pathRejected(false)
    {
        // mix existing state into new
        args.flags.runmode = !unit.m_movementInfo.HasMovementFlag(MOVEFLAG_WALK_MODE);
        MovementFlags flyingFlags = MovementFlags(MOVEFLAG_HOVER | MOVEFLAG_FLYING | MOVEFLAG_LEVITATING);
        // A bot with a flight-capability aura can still be walking. Inheriting
        // CAN_FLY makes its ground polyline CatmullRom and bypasses the ordinary
        // wall checks. Explicit SetFly and actual airborne states stay separate.
        if (!unit.IsPlayer() || !IsServerDrivenMover(unit))
            flyingFlags = MovementFlags(flyingFlags | MOVEFLAG_CAN_FLY);
        args.flags.flying = unit.m_movementInfo.HasMovementFlag(flyingFlags);
    }

    void MoveSplineInit::SetFacing(const WorldObject* target)
    {
        args.flags.EnableFacingTarget();
        args.facing.target = target->GetObjectGuid().GetRawValue();
    }

    void MoveSplineInit::SetFacing(float angle)
    {
        args.facing.angle = G3D::wrap(angle, 0.f, (float)G3D::twoPi());
        args.flags.EnableFacingAngle();
    }
}
