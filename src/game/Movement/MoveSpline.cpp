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

#include "MoveSpline.h"
#include <sstream>
#include <algorithm>
#include "Log/Log.h"
#include "Entities/Unit.h"

namespace Movement
{
    extern float computeFallTime(float path_length, bool isSafeFall);
    extern float computeFallElevation(float time_passed, bool isSafeFall, float start_velocy);
    extern float computeFallElevation(float time_passed);

    Location MoveSpline::ComputePosition() const
    {
        if (terminationReason == TerminationReason::Blocked)
            return blockedPosition;
        MANGOS_ASSERT(Initialized());

        float u = 1.f;
        int32 seg_time = spline.length(point_Idx, point_Idx + 1);
        if (seg_time > 0)
            u = (time_passed - spline.length(point_Idx)) / (float)seg_time;
        Location c;
        spline.evaluate_percent(point_Idx, u, c);

        if (splineflags.falling)
            computeFallElevation(c.z);

        if ((splineflags.done || playerMovement) && splineflags.isFacing())
        {
            if (splineflags.final_angle)
                c.orientation = facing.angle;
            else if (splineflags.final_point)
                c.orientation = atan2(facing.f.y - c.y, facing.f.x - c.x);
            // nothing to do for MoveSplineFlag::Final_Target flag
        }
        else
        {
            Vector3 hermite;
            spline.evaluate_derivative(point_Idx, u, hermite);
            c.orientation = atan2(hermite.y, hermite.x);
        }
        return c;
    }

    void MoveSpline::computeFallElevation(float& el) const
    {
        float const finalZ = FinalDestination().z;
        float const currentZ = spline.getPoint(spline.first()).z - Movement::computeFallElevation(MSToSec(time_passed));
        // The fall duration is truncated to milliseconds. Finish on the floor
        // even when the last integral tick is slightly above it.
        el = Arrived() ? finalZ : std::max(currentZ, finalZ);
    }

    inline uint32 computeDuration(float length, float velocity)
    {
        return SecToMS(length / velocity);
    }

    struct FallInitializer
    {
        FallInitializer(float _start_elevation) : start_elevation(_start_elevation) {}
        float start_elevation;
        int32 operator()(Spline<int32>& s, int32 i)
        {
            return Movement::computeFallTime(start_elevation - s.getPoint(i + 1).z, false) * 1000.f;
        }
    };

    enum
    {
        minimal_duration = 1,
    };

    struct CommonInitializer
    {
        CommonInitializer(float _velocity) : velocityInv(1000.f / _velocity), time(minimal_duration) {}
        float velocityInv;
        int32 time;
        inline int32 operator()(Spline<int32>& s, int32 i)
        {
            time += (s.SegLength(i) * velocityInv);
            return time;
        }
    };

    void MoveSpline::init_spline(const MoveSplineInitArgs& args)
    {
        const SplineBase::EvaluationMode modes[2] = {SplineBase::ModeLinear, SplineBase::ModeCatmullrom};
        if (args.flags.cyclic)
        {
            uint32 cyclic_point = 0;
            if (splineflags.enter_cycle)
                cyclic_point = args.cyclicPathStart;
            spline.init_cyclic_spline(&args.path[0], args.path.size(), modes[args.flags.isSmooth()], cyclic_point);
        }
        else
        {
            spline.init_spline(&args.path[0], args.path.size(), modes[args.flags.isSmooth()]);
        }

        // A ballistic arc is sampled in time, not at equal 3-D distances.
        // Preserve its clock even when every point has the same X and Y.
        if (!args.knockbackTimes.empty())
        {
            auto timestamp = [&](Spline<int32>& path, int32 i)
            {
                return args.knockbackTimes[i - path.first() + 1];
            };
            spline.initLengths(timestamp);
        }
        else if (splineflags.falling)
        {
            FallInitializer init(spline.getPoint(spline.first()).z);
            spline.initLengths(init);
        }
        else
        {
            CommonInitializer init(args.velocity);
            spline.initLengths(init);
        }

        // A degenerate input (all points at the same coords, e.g. a 2-point shortcut
        // whose start was overwritten by the unit's current position in Launch) used to
        // spam "zero length spline". The spline is still fully initialized here - only
        // its total duration is forced to a tiny 1ms so the unit effectively stays put.
        if (spline.length() < minimal_duration)
            spline.set_length(spline.last(), spline.isCyclic() ? 1000 : 1);
        point_Idx = spline.first();
        speed = args.velocity;
    }

    void MoveSpline::Initialize(const MoveSplineInitArgs& args)
    {
        bool const continuingPlayerMovement = playerMovement && args.playerMovement;
        splineflags = args.flags;
        facing = args.facing;
        m_Id = args.splineId;
        point_Idx_offset = args.path_Idx_offset;
        playerMovement = args.playerMovement;
        if (!continuingPlayerMovement)
            playerMovementSyncTime = 0;
        pathComplete = args.pathComplete;
        pathOrigin = args.pathOrigin;
        ballistic = !args.knockbackTimes.empty();
        pathPointIds = args.pathPointIds;
        pathCycleSize = args.pathCycleSize;
        cyclicPathStart = args.cyclicPathStart;
        blockedSplineId = 0;
        pendingCycle = args.flags.cyclic && args.flags.enter_cycle && args.cyclicPathStart > 1;
        cyclePacketPending = false;
        terminationReason = args.flags.done ? TerminationReason::Interrupted : TerminationReason::Running;
        time_passed = 0;
        playerMovementTravelRemainder = 0.0;

        // detect Stop command
        if (splineflags.done)
        {
            spline.clear();
            return;
        }

        if (pendingCycle)
        {
            // The client protocol can remove only one entry vertex. Send the
            // entire generated first lap as an ordinary finite spline, then
            // publish a native cycle after all entry vertices have been left.
            MoveSplineInitArgs firstLap = args;
            firstLap.flags.cyclic = false;
            firstLap.flags.enter_cycle = false;
            firstLap.path.push_back(args.path[args.cyclicPathStart]);
            if (!firstLap.pathPointIds.empty())
                firstLap.pathPointIds.push_back(firstLap.pathPointIds[args.cyclicPathStart]);
            splineflags = firstLap.flags;
            init_spline(firstLap);
            pathPointIds = firstLap.pathPointIds;
        }
        else
            init_spline(args);
    }

    MoveSpline::MoveSpline() : m_Id(0), speed(0), time_passed(0), point_Idx(0), point_Idx_offset(0), playerMovement(false), playerMovementSyncTime(0), pathComplete(true), pathOrigin(PathOrigin::Unverified), pathCycleSize(0), terminationReason(TerminationReason::Interrupted)
    {
        splineflags.done = true;
    }

/// ============================================================================================

    bool MoveSplineInitArgs::Validate(Unit* unit) const
    {
#define CHECK(exp) \
    if (!(exp))\
    {\
        if (unit)\
            sLog.outError("MoveSplineInitArgs::Validate: expression '%s' failed for %s", #exp, unit->GetGuidStr().c_str());\
        else\
            sLog.outError("MoveSplineInitArgs::Validate: expression '%s' failed for cyclic spline continuation", #exp);\
        return false;\
    }
        CHECK(path.size() > 1);
        CHECK(velocity > 0.f);
        CHECK(knockbackTimes.empty() || (pathOrigin == PathOrigin::Knockback &&
            !flags.cyclic && knockbackTimes.size() == path.size() && knockbackTimes.front() == 0 &&
            std::is_sorted(knockbackTimes.begin(), knockbackTimes.end()) && knockbackTimes.back() > 0));
        CHECK(pathPointIds.empty() || pathPointIds.size() == path.size());
        CHECK(!flags.cyclic || !flags.enter_cycle || cyclicPathStart < path.size());
        // CHECK(_checkPathBounds());
        return true;
#undef CHECK
    }

// MONSTER_MOVE packet format limitation for not CatmullRom movement:
// each vertex offset packed into 11 bytes
    bool MoveSplineInitArgs::_checkPathBounds() const
    {
        if (!(flags & MoveSplineFlag::Mask_CatmullRom) && path.size() > 2)
        {
            enum
            {
                MAX_OFFSET = (1 << 11) / 2,
            };
            Vector3 middle = (path.front() + path.back()) / 2;
            for (uint32 i = 1; i < path.size() - 1; ++i)
            {
                Vector3 offset = path[i] - middle;
                if (fabs(offset.x / 0.25f) >= float(MAX_OFFSET) || fabs(offset.y / 0.25f) >= float(MAX_OFFSET) || fabs(offset.z / 0.25f) >= float(MAX_OFFSET))
                {
                    sLog.outError("MoveSplineInitArgs::_checkPathBounds check failed");
                    return false;
                }
            }
        }
        return true;
    }

/// ============================================================================================

    MoveSpline::UpdateResult MoveSpline::_updateState(uint32& ms_time_diff)
    {
        if (Finalized())
        {
            ms_time_diff = 0;
            return Result_Arrived;
        }

        UpdateResult result = Result_None;

        uint32 minimal_diff = std::min(ms_time_diff, segment_time_elapsed());
        time_passed += minimal_diff;
        ms_time_diff -= minimal_diff;

        if (time_passed >= next_timestamp())
        {
            ++point_Idx;
            if (point_Idx < spline.last())
            {
                result = Result_NextSegment;
            }
            else
            {
                if (pendingCycle)
                {
                    MoveSplineInitArgs cycle;
                    cycle.path.assign(spline.getPoints().begin() + spline.first() + cyclicPathStart,
                        spline.getPoints().begin() + spline.last());
                    if (!pathPointIds.empty())
                        cycle.pathPointIds.assign(pathPointIds.begin() + cyclicPathStart, pathPointIds.end() - 1);
                    cycle.flags = splineflags;
                    cycle.flags.cyclic = true;
                    cycle.flags.enter_cycle = false;
                    cycle.velocity = speed;
                    cycle.path_Idx_offset = point_Idx_offset;
                    pendingCycle = false;
                    cyclicPathStart = 0;
                    splineflags = cycle.flags;
                    pathPointIds = cycle.pathPointIds;
                    time_passed = 0;
                    init_spline(cycle);
                    cyclePacketPending = true;
                    result = Result_NextSegment;
                }
                else if (spline.isCyclic())
                {
                    point_Idx = spline.first();
                    time_passed = time_passed % Duration();
                    result = Result_NextSegment;

                    // Remove first point from the path after one full cycle.
                    // That point was the position of the unit prior to entering the cycle and it shouldn't be repeated with continuous cycles.
                    if (splineflags.enter_cycle)
                    {
                        splineflags.enter_cycle = false;

                        MoveSplineInitArgs args{ (size_t)spline.getPointCount() };
                        args.path.assign(spline.getPoints().begin() + spline.first() + cyclicPathStart, spline.getPoints().begin() + spline.last());
                        if (!pathPointIds.empty())
                            args.pathPointIds.assign(pathPointIds.begin() + cyclicPathStart, pathPointIds.end());
                        args.facing = facing;
                        args.flags = splineflags;
                        args.path_Idx_offset = point_Idx_offset;
                        // MoveSplineFlag::Parabolic | MoveSplineFlag::Animation not supported currently
                            //args.parabolic_amplitude = ?;
                            //args.time_perc = ?;
                        args.splineId = m_Id;
                        args.velocity = 1.0f; // Calculated below
                        if (args.Validate(nullptr))
                        {
                            // New cycle should preserve previous cycle's duration for some weird reason, even though
                            // the path is really different now. Developers are weird. Or this was just a simple oversight.
                            // Since our splines precalculate length with zspeed in mind, if we want to find the desired
                            // zspeed, we have to make a fake spline, calculate its duration and then compare it to the
                            // desired duration, thus finding out how much the zspeed has to be increased for them to match.
                            MoveSpline tempSpline;
                            tempSpline.Initialize(args);
                            args.velocity = (float)tempSpline.Duration() / Duration();

                            if (args.Validate(nullptr))
                            {
                                if (!pathPointIds.empty())
                                    pathPointIds = args.pathPointIds;
                                cyclicPathStart = 0;
                                init_spline(args);
                            }
                        }
                    }
                }
                else
                {
                    _Finalize();
                    ms_time_diff = 0;
                    result = Result_Arrived;
                }
            }
        }

        return result;
    }

    std::string MoveSpline::ToString() const
    {
        std::stringstream str;
        str << "MoveSpline" << std::endl;
        str << "spline Id: " << GetId() << std::endl;
        str << "flags: " << splineflags.ToString() << std::endl;
        if (splineflags.final_angle)
            str << "facing  angle: " << facing.angle;
        else if (splineflags.final_target)
            str << "facing target: " << facing.target;
        else if (splineflags.final_point)
            str << "facing  point: " << facing.f.x << " " << facing.f.y << " " << facing.f.z;
        str << std::endl;
        str << "time passed: " << time_passed << std::endl;
        str << "total  time: " << Duration() << std::endl;
        str << "spline point Id: " << point_Idx << std::endl;
        str << "path  point  Id: " << currentPathIdx() << std::endl;
        str << spline.ToString();
        return str.str();
    }

    void MoveSpline::_Finalize()
    {
        splineflags.done = true;
        terminationReason = pathComplete ? TerminationReason::Arrived : TerminationReason::PrefixEnd;
        point_Idx = spline.last() - 1;
        time_passed = Duration();
    }

    const Vector3 MoveSpline::FinalDestination() const
    {
        if (Initialized())
        {
            if (isCyclic())
                return spline.getPoint(spline.last() - 1);
            else
                return spline.getPoint(spline.last());
        }
        return Vector3();
    }

    int32 MoveSpline::currentPathIdx() const
    {
        bool const reachedEnd = Arrived() || IsPathPrefix();
        int32 const rawPoint = point_Idx - spline.first() + int(reachedEnd);
        if (!pathPointIds.empty())
        {
            int32 point = point_Idx_offset + pathPointIds[std::min(size_t(std::max(0, rawPoint)), pathPointIds.size() - 1)];
            if (isCyclic() && pathCycleSize)
                point %= pathCycleSize;
            return point;
        }
        int32 point = point_Idx_offset + rawPoint;
        if (isCyclic())
            point = point % (spline.last() - spline.first());
        return point;
    }
}
