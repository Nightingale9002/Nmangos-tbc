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

#include "MotionGenerators/TargetedMovementGenerator.h"
#include "MotionGenerators/PathFinder.h"
#include "Util/CallerAddress.h"
#include "MotionGenerators/PfDebug.h"
#include "MotionGenerators/PfProbe.h"
#include "Entities/Unit.h"
#include "Entities/Creature.h"
#include "Entities/Player.h"
#include "World/World.h"
#include "Movement/MoveSpline.h"
#include "Movement/MovementCollision.h"
#include "MotionGenerators/WaterPath.h"
#include "Maps/GridMap.h"
#include "Maps/MapManager.h"
#include "Grids/GridNotifiers.h"
#include "Grids/GridNotifiersImpl.h"
#include "Entities/Transports.h"
#include "Maps/SpawnGroup.h"
#include "Grids/CellImpl.h"
#include <cstdlib>

#define IGNORE_M2 true // simple define for avoiding bugs due to different setting across movechase

#define CHASE_CLOSENESS_TIMER                             2000

namespace
{
    // Project only temporary airborne targets of ground chasers. This is a
    // destination query, not a relocation: PathFinder still validates the route.
    bool ProjectAirborneChasePoint(Unit const& owner, Unit const& target, float x, float y, float& z)
    {
        MovementFlags const fallingFlags = MovementFlags(MOVEFLAG_JUMPING | MOVEFLAG_FALLING | MOVEFLAG_FALLINGFAR);
        if (!target.m_movementInfo.HasMovementFlag(fallingFlags) && !target.movespline->IsFalling())
            return false;

        if (!owner.CanWalk() || owner.CanFly() || owner.IsInWater() || owner.IsLevitating() || owner.IsHovering() ||
            owner.m_movementInfo.HasMovementFlag(MovementFlags(fallingFlags | MOVEFLAG_SWIMMING)) || owner.movespline->IsFalling() ||
            owner.GetTransport() || target.GetTransport() || owner.GetTransportInfo() || target.GetTransportInfo() ||
            target.IsFlying() || target.IsLevitating() || target.IsHovering() || target.IsInWater() ||
            target.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING))
            return false;

        // Use the raw terrain only when it is below the target, then shorten
        // the downward ray at the first static/dynamic collision. The general
        // height query can discard cave floors in favor of ADT above the target.
        Map const* map = owner.GetMap();
        float const targetZ = target.GetPositionZ();
        float floorZ = map->GetTerrain()->GetHeightStatic(x, y, targetZ, false);
        if (!(floorZ > INVALID_HEIGHT && floorZ <= targetZ))
            floorZ = INVALID_HEIGHT;
        float hitX = x, hitY = y, hitZ = floorZ;
        if (floorZ < targetZ && map->GetHitPosition(x, y, targetZ, hitX, hitY, hitZ, 0.f))
            floorZ = hitZ;
        if (!(floorZ > INVALID_HEIGHT && floorZ <= targetZ))
            return false;

        z = floorZ;
        return true;
    }
}

const char* ChaseModes[] =
{
    "CHASE_MODE_NORMAL",
    "CHASE_MODE_BACKPEDAL",
    "CHASE_MODE_DISTANCING",
    "CHASE_MODE_FANNING",
};

//-----------------------------------------------//
template<class T, typename D>
bool TargetedMovementGeneratorMedium<T, D>::Update(T& owner, const uint32& time_diff)
{
    // [PATHCORRUPT-DIAG 2026-10-03] Early warning for the stray write that crashed the cloud world server on
    // 2026-10-03 10:50:06 (SIGSEGV at address 0x61: Pet::SetDeathState -> MotionMaster::DirectClean ->
    // ~FollowMovementGenerator -> PathFinder::~PathFinder): a live generator's PathFinder* member had been
    // replaced by a small integer.  Reading the pointer here costs one compare per tick and reports the FIRST
    // tick after the corruption, which pins the culprit to a single update interval instead of an eight hour
    // window.  The bogus value is dropped so the generator rebuilds its PathFinder lazily - that also keeps
    // the line one-shot, because i_path == nullptr is legal and stays quiet.
    uintptr_t const pathPtr = reinterpret_cast<uintptr_t>(i_path);
    if (pathPtr != 0 && pathPtr < 0x10000)
    {
        sLog.outError("[PATHCORRUPT] what=update gen=%u genptr=0x%llX path=0x%llX map=%u owner=%s ownerEntry=%u "
                      "ownerType=%u alive=%d deathState=%u incombat=%d target=%s caller=0x%llX base=0x%llX stack=%s",
                      uint32(static_cast<D*>(this)->GetMovementGeneratorType()),
                      static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(this)),
                      static_cast<unsigned long long>(pathPtr),
                      owner.GetMapId(), owner.GetGuidStr().c_str(), owner.GetEntry(), uint32(owner.GetTypeId()),
                      owner.IsAlive() ? 1 : 0, uint32(owner.GetDeathState()), owner.IsInCombat() ? 1 : 0,
                      i_target.isValid() ? i_target->GetGuidStr().c_str() : "-",
                      static_cast<unsigned long long>(MANGOS_CALLER_ADDR()),
                      static_cast<unsigned long long>(MANGOS_IMAGE_BASE()),
                      MaNGOS::FormatBacktrace().c_str());
        i_path = nullptr;
    }

    if (!i_target.isValid() || !i_target->IsInWorld())
        return !static_cast<D*>(this)->RemoveOnInvalid();

    // Trying to detect error
    if (i_target->GetMap() != owner.GetMap())
    {
        sLog.outCustomLog("TargetedMovementGeneratorMedium::Update(): Target %s left map id %u for map id %u out of order!",
                      i_target->GetGuidStr().c_str(), i_target->GetMapId(), owner.GetMapId());
        return !static_cast<D*>(this)->RemoveOnInvalid();
    }

    if (i_target->GetTransport() != owner.GetTransport())
    {
        HandleMovementFailure(owner);
        return true;
    }

    if (!owner.IsAlive())
        return true;

    // prevent movement while casting spells with cast time or channel time
    if (owner.IsNonMeleeSpellCasted(false, false, true, true))
    {
        if (!owner.movespline->Finalized())
        {
            if (owner.IsClientControlled())
                owner.StopMoving(true);
            else
                owner.InterruptMoving();
        }
        return true;
    }

    if (_hasUnitStateNotMove(owner) || owner.IsImmobilizedState())
    {
        HandleMovementFailure(owner);
        return true;
    }

    // prevent crash after creature killed pet
    if (static_cast<D*>(this)->_lostTarget(owner))
    {
        HandleMovementFailure(owner);
        return true;
    }

    HandleTargetedMovement(owner, time_diff);

    if (owner.movespline->Arrived() && !i_targetReached)
        HandleFinalizedMovement(owner);

    return true;
}

template<class T, typename D>
bool TargetedMovementGeneratorMedium<T, D>::IsReachable() const
{
    return (i_path) ? (i_path->getPathType() & PATHFIND_NORMAL) : true;
}

template<class T, typename D>
bool TargetedMovementGeneratorMedium<T, D>::RequiresNewPosition(T& owner, Position pos) const
{
    float dist = this->GetDynamicTargetDistance(owner, true);
    // More distance let have better performance, less distance let have more sensitive reaction at target move.
    return i_target->GetDistance(pos.x, pos.y, pos.z, DIST_CALC_NONE, owner.GetTransport()) > dist * dist;
}

//-----------------------------------------------//
bool ChaseMovementGenerator::_hasUnitStateNotMove(Unit& u) { return u.hasUnitState(UNIT_STAT_NOT_MOVE | UNIT_STAT_NO_COMBAT_MOVEMENT); }
void ChaseMovementGenerator::_clearUnitStateMove(Unit& u) { u.clearUnitState(UNIT_STAT_CHASE_MOVE); }
void ChaseMovementGenerator::_addUnitStateMove(Unit& u) { u.addUnitState(UNIT_STAT_CHASE_MOVE); }

bool ChaseMovementGenerator::_lostTarget(Unit& u) const
{
    return m_combat && u.GetVictim() != this->GetCurrentTarget();
}

void ChaseMovementGenerator::_reachTarget(Unit& /*owner*/)
{

}

void ChaseMovementGenerator::Initialize(Unit& owner)
{
    if (!i_target.isValid() || !i_target->IsInWorld())
        return;
    if (i_target->GetMap() != owner.GetMap())
    {
        sLog.outCustomLog("ChaseMovementGenerator: Owner and target are not in the same map.");
        return;
    }
    owner.addUnitState(UNIT_STAT_CHASE);                    // _MOVE set in _SetTargetLocation after required checks
    _setLocation(owner);
    i_target->GetPosition(i_lastTargetPos.x, i_lastTargetPos.y, i_lastTargetPos.z);
    m_fanningEnabled = !(owner.GetTypeId() == TYPEID_UNIT && static_cast<Creature&>(owner).IsWorldBoss());
    m_backpedalEnabled = !(owner.GetTypeId() == TYPEID_UNIT && static_cast<Creature&>(owner).GetSettings().HasFlag(CreatureStaticFlags4::DONT_REPOSITION_IF_MELEE_TARGET_IS_TOO_CLOSE));
}

void ChaseMovementGenerator::Finalize(Unit& owner)
{
    owner.clearUnitState(UNIT_STAT_CHASE | UNIT_STAT_CHASE_MOVE);
    if (m_currentMode == CHASE_MODE_DISTANCING) // cleanup in case fanning was removed
        owner.AI()->DistancingEnded();
}

void ChaseMovementGenerator::Interrupt(Unit& owner)
{
    owner.InterruptMoving();
    owner.clearUnitState(UNIT_STAT_CHASE_MOVE);
    if (m_currentMode == CHASE_MODE_DISTANCING)
        owner.AI()->UnitAI::DistancingEnded(); // just remove combat script status
}

void ChaseMovementGenerator::Reset(Unit& owner)
{
    Initialize(owner);
}

void ChaseMovementGenerator::SetOffsetAndAngle(float offset, float angle, bool moveFurther)
{
    i_offset = offset;
    i_angle = angle;
    m_moveFurther = moveFurther;
}

// Chase-Movement: These factors depend on combat-reach distance
#define CHASE_DEFAULT_RANGE_FACTOR                        0.5f
#define CHASE_RECHASE_RANGE_FACTOR                        0.75f
#define CHASE_MOVE_CLOSER_FACTOR                          0.875f

std::pair<std::string, std::string> ChaseMovementGenerator::GetPrintout() const
{
    std::string output;
    std::string commandOutput;
    auto& path = this->i_path->getPath();
    if (path.size() > 0)
    {
        output += "Start:" + std::to_string(path[0].x) + " " + std::to_string(path[0].y) + " " + std::to_string(path[0].z) + "\n";
        commandOutput += ".go xyz " + std::to_string(path[0].x) + " " + std::to_string(path[0].y) + " " + std::to_string(path[0].z) + "\n";
        for (uint32 i = 1; i < path.size() - 1; ++i)
        {
            output += "Point: " + std::to_string(path[i].x) + " " + std::to_string(path[i].y) + " " + std::to_string(path[i].z) + "\n";
            commandOutput += ".go xyz " + std::to_string(path[i].x) + " " + std::to_string(path[i].y) + " " + std::to_string(path[i].z) + "\n";
        }
        output += "End:" + std::to_string(path[path.size() - 1].x) + " " + std::to_string(path[path.size() - 1].y) + " " + std::to_string(path[path.size() - 1].z) + "\n";
        commandOutput += ".go xyz " + std::to_string(path[path.size() - 1].x) + " " + std::to_string(path[path.size() - 1].y) + " " + std::to_string(path[path.size() - 1].z) + "\n";
    }
    return {output, commandOutput};
}

void ChaseMovementGenerator::AddDelay()
{
    i_recheckDistance.Reset(1000);
}

float ChaseMovementGenerator::GetDynamicTargetDistance(Unit& owner, bool forRangeCheck) const
{
    if (m_moveFurther)
    {
        if (!forRangeCheck)
            return this->i_offset + CHASE_DEFAULT_RANGE_FACTOR * this->i_target->GetCombinedCombatReach(&owner, true) ;

        return this->i_offset + CHASE_RECHASE_RANGE_FACTOR * this->i_target->GetCombinedCombatReach(&owner, true);
    }
    else
    {
        if (!forRangeCheck) // move to melee range and then cut path to simulate retail
            return CHASE_DEFAULT_RANGE_FACTOR * this->i_target->GetCombinedCombatReach(&owner, true);

        // check against actual max range setting
        return this->i_offset + this->i_target->GetCombinedCombatReach(&owner, this->i_offset == 0.f ? true : false);
    }
}

void ChaseMovementGenerator::HandleTargetedMovement(Unit& owner, const uint32& time_diff)
{
    bool targetMoved = false;
    G3D::Vector3 currentTargetPos;
    this->i_target->GetPosition(currentTargetPos.x, currentTargetPos.y, currentTargetPos.z, owner.GetTransport());
    this->i_recheckDistance.Update(time_diff);
    if (m_closenessAndFanningTimer) // here because always need to update timer, cant reuse the timer class because we need a disablable timer
    {
        if (m_closenessAndFanningTimer <= time_diff)
        {
            m_closenessAndFanningTimer = 0;
            m_closenessExpired = true;
        }
        else m_closenessAndFanningTimer -= time_diff;
    }
    if (!this->i_recheckDistance.Passed())
        return;

    this->i_recheckDistance.Reset(250);
    bool const resume = owner.movespline->Finalized() && (owner.movespline->IsPathPrefix() ||
        owner.movespline->GetTerminationReason() == Movement::MoveSpline::TerminationReason::Blocked);
    auto vectorDest = owner.movespline->FinalDestination();
    Position dest(vectorDest.x, vectorDest.y, vectorDest.z, 0.f);
    if (dest.x == 0 && dest.y == 0 && dest.z == 0)
        owner.GetPosition(dest.x, dest.y, dest.z, owner.GetTransport());
    if (m_currentMode != CHASE_MODE_DISTANCING)
    {
        targetMoved = resume || this->RequiresNewPosition(owner, dest); // uses transport coordinates

        // Re-path when the server mover enters/leaves water so the chase spline
        // matches the new movement mode (otherwise it keeps walking the old
        // land path into the water and can get stuck / evade).
        if (Movement::IsServerDrivenMover(owner))
        {
            bool const swimNow = owner.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING);
            if (swimNow != m_lastSwimState)
            {
                m_lastSwimState = swimNow;
                targetMoved = true;
            }
        }

        if ((this->i_speedChanged && !owner.movespline->Finalized()) || targetMoved)
        {
            float x, y, z;

            // i_path can be nullptr in case this is the first call for this MMGen (via Update)
            // Can happen for example if no path was created on MMGen-Initialize because of the owner being stunned
            if (targetMoved || !this->i_path)
                _getLocation(owner, x, y, z);
            else
            {
                // the destination has not changed, we just need to refresh the path (usually speed change)
                G3D::Vector3 end = this->i_path->getEndPosition(); // supplies transport coordinates when on a transport
                x = end.x;
                y = end.y;
                z = end.z;
                if (GenericTransport* transport = owner.GetTransport()) // dispatch spline position needs global coordinates
                    transport->CalculatePassengerPosition(dest.x, dest.y, dest.z);
            }

            if (owner.GetDistance(x, y, z, DIST_CALC_NONE) > 0.3f)
            {
                if (DispatchSplineToPosition(owner, x, y, z, EnableWalking(), true, true, true))
                {
                    this->i_targetReached = false;
                    this->i_speedChanged = false;
                    /* m_prevTargetPos is updated on making new spline (normal and distancing) and also on reaching target
                    is used for determining if player moved towards target whilst the spline was going on to stop the spline prematurely
                    and prevent it going behind targets back - it will still occur in rare cases due to PF and lag */
                    this->i_target->GetPosition(this->i_lastTargetPos.x, this->i_lastTargetPos.y, this->i_lastTargetPos.z, owner.GetTransport());
                    m_closenessAndFanningTimer = 0;
                    return;
                }
                if (m_reachable == false)
                    return;
            }
            if (!IsReachablePositionToTarget(owner, owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ(), *this->i_target.getTarget()))
                m_reachable = false;
            return;
        }
        else if (!targetMoved) // we do not need new position and we are reachable
            m_reachable = true;
    }
    else if (this->i_speedChanged || resume)
    {
        if (resume && this->i_path)
        {
            auto const& goal = this->i_path->getEndPosition();
            dest = Position(goal.x, goal.y, goal.z, 0.f);
        }
        if (GenericTransport* transport = owner.GetTransport()) // dispatch spline position needs global coordinates
            transport->CalculatePassengerPosition(dest.x, dest.y, dest.z);
        if (DispatchSplineToPosition(owner, dest.x, dest.y, dest.z, false, false, true))
        {
            this->i_speedChanged = false;
            return;
        }
    }

    // while spline is engaged we have two cases: Running to target or distancing when target was standing in model
    if (!this->i_targetReached)
    {
        if (owner.movespline->Finalized())
            return;
        else if (m_currentMode == CHASE_MODE_NORMAL)
        {
            // TODO: This code would benefit greatly if "Get Target Position in 250 ms" function existed
            if (currentTargetPos != this->i_lastTargetPos)
            {
                Position ownerPos;
                owner.GetPosition(ownerPos.x, ownerPos.y, ownerPos.z, owner.GetTransport());
                float distFromDestination = owner.GetDistance(dest.x, dest.y, dest.z, DIST_CALC_NONE, owner.GetTransport());
                float distOwnerFromTarget = this->i_target->GetDistance(ownerPos.x, ownerPos.y, ownerPos.z, DIST_CALC_NONE, owner.GetTransport());
                // Explanation of magic: comparing distances between target and destination makes it so we know when mob is between destination and owner
                // - thats when forcible spline stop is needed
                float targetDist = this->i_target->GetCombinedCombatReach(&owner, this->i_offset == 0.f ? true : false);
                if (distFromDestination > distOwnerFromTarget)
                {
                    if (this->i_target->GetDistance(ownerPos.x, ownerPos.y, ownerPos.z, DIST_CALC_NONE, owner.GetTransport()) < targetDist * targetDist)
                    {
                        if (owner.IsClientControlled())
                            owner.StopMoving(true);
                        else
                            owner.InterruptMoving();
                    }
                }
            }
        }
    }
    else
    {
        // When creatures use backpedaling, they are caught in an endless cycle of it, its not critical, since they arrive at each other with precision anyhow
        if (this->i_target->GetTypeId() != TYPEID_PLAYER)
            return;

        if (m_closenessExpired)
            Backpedal(owner);
    }
}

void ChaseMovementGenerator::HandleMovementFailure(Unit& owner)
{
    if (m_currentMode == CHASE_MODE_DISTANCING)
        owner.AI()->DistancingEnded();
    m_currentMode = CHASE_MODE_NORMAL;
    _clearUnitStateMove(owner);
}

void ChaseMovementGenerator::HandleFinalizedMovement(Unit& owner)
{
    this->i_targetReached = true;
    if (!owner.HasInArc(this->i_target.getTarget(), 0.01f))
        owner.SetInFront(this->i_target.getTarget());
    this->m_closenessAndFanningTimer = CHASE_CLOSENESS_TIMER;
    this->i_target->GetPosition(this->i_lastTargetPos.x, this->i_lastTargetPos.y, this->i_lastTargetPos.z, owner.GetTransport());
    switch (m_currentMode)
    {
        case CHASE_MODE_NORMAL:
        case CHASE_MODE_BACKPEDAL:
        case CHASE_MODE_FANNING:
        {
            ChaseMovementGenerator::_reachTarget(owner);
            break;
        }
        case CHASE_MODE_DISTANCING:
        {
            owner.AI()->DistancingEnded();
            break;
        }
    }
    _clearUnitStateMove(owner);
    m_currentMode = CHASE_MODE_NORMAL;
    m_reachable = true; // just to be absolutely sure clear reachability here - if its unreachable it will reset on next update
}

void ChaseMovementGenerator::DistanceYourself(Unit& owner, float distance)
{
    float x, y, z;
    i_target->GetNearPoint(&owner, x, y, z, owner.GetObjectBoundingRadius(), distance, i_target->GetAngle(&owner));
    if (DispatchSplineToPosition(owner, x, y, z, false, false))
    {
        this->i_targetReached = false;
        m_currentMode = CHASE_MODE_DISTANCING;
        this->i_speedChanged = false;
        owner.AI()->DistancingStarted();
    }
}

void ChaseMovementGenerator::Backpedal(Unit& owner)
{
    // do not allow backpedalling during scripts
    if (!owner.AI() || owner.AI()->GetCombatScriptStatus())
        return;

    if (!m_backpedalEnabled)
        return;

    m_closenessExpired = false;
    m_closenessAndFanningTimer = CHASE_CLOSENESS_TIMER; // Just in case path doesnt generate
    float targetDist = std::min(this->i_target->GetCombinedCombatReach(&owner, false), 3.75f);
    float x, y, z;
    owner.GetPosition(x, y, z);
    // TODO: add calculation of circle on ground to core and use that
    if (i_target->GetDistance(x, y, z, DIST_CALC_NONE) < (targetDist * targetDist) * 0.33f) // is too close
    {
        float ori = MapManager::NormalizeOrientation(owner.GetOrientation() + M_PI_F);
        i_target->GetNearPoint(&owner, x, y, z, owner.GetObjectBoundingRadius(), targetDist * 0.75f, ori);
    }
    else
    {
        FanOut(owner); // if already on the radius - check fanning
        return;
    }

    if (DispatchSplineToPosition(owner, x, y, z, true, false))
    {
        this->i_targetReached = false;
        m_currentMode = CHASE_MODE_BACKPEDAL;
        this->i_speedChanged = false;
        m_closenessAndFanningTimer = 0; // restart on reaching target
    }
}

const float fanningRadius = 1.f;
const float fanAngleMin = M_PI_F / 5;
const float fanAngleMax = M_PI_F / 4;

void ChaseMovementGenerator::FanOut(Unit& owner)
{
    if (!m_fanningEnabled)
        return;

    Unit* collider = nullptr;
    MaNGOS::AnyUnitFulfillingConditionInRangeCheck collisionCheck(&owner, [&](Unit* unit)->bool
    {
        return &owner != unit && unit->GetVictim() && unit->GetVictim() == this->i_target.getTarget() && !unit->IsMoving() && !unit->HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_UNINTERACTIBLE);
    }, fanningRadius * fanningRadius, DIST_CALC_NONE);
    MaNGOS::UnitSearcher<MaNGOS::AnyUnitFulfillingConditionInRangeCheck> checker(collider, collisionCheck);
    Cell::VisitAllObjects(&owner, checker, fanningRadius);

    if (collider) // position collision found - need to find a new spot
    {
        int32 direction = irand(0, 1); // blizzlike behaviour
        if (direction == 0) direction = -1;
        float ori = MapManager::NormalizeOrientation(owner.GetOrientation() + M_PI_F + frand(fanAngleMin, fanAngleMax) * direction);
        float x, y, z;
        float targetDist = this->i_target->GetCombinedCombatReach(&owner, false);
        i_target->GetNearPoint(&owner, x, y, z, owner.GetObjectBoundingRadius(), targetDist, ori);
        if (DispatchSplineToPosition(owner, x, y, z, true, false))
        {
            this->i_targetReached = false;
            m_currentMode = CHASE_MODE_FANNING;
            this->i_speedChanged = false;
            m_closenessAndFanningTimer = 0; // restart on reaching target
            return;
        }
        // if first direction failed try second
        ori = MapManager::NormalizeOrientation(owner.GetOrientation() + M_PI_F + frand(fanAngleMin, fanAngleMax) * -direction);
        targetDist = this->i_target->GetCombinedCombatReach(&owner, false);
        i_target->GetNearPoint(&owner, x, y, z, owner.GetObjectBoundingRadius(), targetDist, ori);
        if (DispatchSplineToPosition(owner, x, y, z, true, false))
        {
            this->i_targetReached = false;
            m_currentMode = CHASE_MODE_FANNING;
            this->i_speedChanged = false;
            m_closenessAndFanningTimer = 0; // restart on reaching target
            return;
        }
        // both failed - do nothing
    }
}

namespace Movement
{
    // An underwater straight chase can dive into the seabed when the target is
    // far from shore: subdivide the swim line and keep every intermediate point
    // inside the band [floor + margin, water level] so the creature follows the
    // terrain instead of clipping through it (and getting stuck underground).
    // Return true when only a prefix is swimmable. Never launch a duplicate
    // start point when the fish is already at the edge.
    bool RefineWaterPath(Unit const& owner, PointsArray& path, bool pureSwimmer)
    {
        if (path.size() < 2)
            return false;

        // Only creatures actually inside a body of water need the [floor, surface]
        // clamping. A unit standing on the shore / shallow puddle (IsInWater true
        // from a far-below ADT pit or a wrong water layer) must keep its navmesh
        // path, otherwise this drags it down to the deep water level
        // (Magisters' Terrace 24560: z=-19.92, adt=-119, water=-92 -> pulled to -92).
        // Gate: water must be swimmable (depth > 1.5 yd) AND ADT ground < unit z
        // < water surface. WALK_IN_WATER creatures always walk the seabed instead.
        const Map* map = owner.GetMap();
        const TerrainInfo* terrain = map->GetTerrain();
        bool const walkInWater = owner.GetTypeId() == TYPEID_UNIT &&
            (static_cast<Creature const&>(owner).GetCreatureInfo()->ExtraFlags & CREATURE_EXTRA_FLAG_WALK_IN_WATER);
        if (!walkInWater && !pureSwimmer)
        {
            float const ox = owner.GetPositionX();
            float const oy = owner.GetPositionY();
            float const oz = owner.GetPositionZ();
            float const wl = terrain->GetWaterLevel(ox, oy, oz);
            if (!owner.IsInSwimmableWater())
                return false;
            float const adt = terrain->GetHeightStatic(ox, oy, oz, false);
            if (adt <= INVALID_HEIGHT || wl <= INVALID_HEIGHT || oz <= adt || oz >= wl)
                return false;
        }
        const float floorMargin = 0.5f;
        // Match the swim-state hysteresis, retaining the existing 1.5 yd shore limit.
        float const minDepth = pureSwimmer ? std::max(1.5f, owner.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING)
            ? owner.GetSwimStartDepth() : owner.GetCollisionHeight()) : 0.f;
        auto submerge = [&](Vector3& point, float probeZ)
        {
            float floor = INVALID_HEIGHT;
            float const surface = terrain->GetWaterLevel(point.x, point.y, probeZ, &floor);
            if (surface <= INVALID_HEIGHT || floor <= INVALID_HEIGHT || surface - floor <= minDepth)
                return false;
            float const upper = surface - owner.GetSwimDepthForWaterDepth(surface - floor);
            point.z = std::max(floor + floorMargin, std::min(point.z, upper));
            return true;
        };

        PointsArray refined;
        refined.reserve(path.size() + 16);
        refined.push_back(path.front()); // keep the exact start

        for (size_t i = 0; i + 1 < path.size(); ++i)
        {
            const Vector3& a = path[i];
            const Vector3& b = path[i + 1];
            const float segLen = (b - a).magnitude();
            // Short legs and the exact destination must pass the same water
            // check as intermediate samples, even if the target is high on land.
            const uint32 steps = uint32(segLen / (pureSwimmer ? 1.f : SMOOTH_PATH_STEP_SIZE)) + 1;
            for (uint32 s = 1; s <= steps; ++s)
            {
                const float t = float(s) / float(steps);
                Vector3 p = s == steps ? b : a + (b - a) * t;
                if (pureSwimmer)
                {
                    // Probe the fish's water layer, not the target's bridge or bank.
                    if (!submerge(p, refined.back().z))
                    {
                        Vector3 wet = refined.back();
                        for (uint32 j = 0; j < 4; ++j)
                        {
                            Vector3 mid = wet + (p - wet) * 0.5f;
                            if (submerge(mid, wet.z))
                                wet = mid;
                            else
                                p = mid;
                        }
                        if ((wet - refined.back()).squaredLength() > 0.000001f)
                            refined.push_back(wet);
                        path.swap(refined);
                        return true;
                    }
                    refined.push_back(p);
                    continue;
                }
                if (s == steps)
                {
                    refined.push_back(b);
                    break;
                }

                float groundZ = map->GetHeight(p.x, p.y, p.z, true);
                float waterLevel = INVALID_HEIGHT;
                if (groundZ > INVALID_HEIGHT)
                {
                    // Use the plain water level (valid even in shallow water) instead of
                    // GetWaterOrGroundLevel(swim=true), which returns the ground for shallow
                    // water and snapped swimmers onto the floor, bobbing up and down.
                    waterLevel = terrain->GetWaterLevel(p.x, p.y, p.z, &groundZ);
                    if (waterLevel > INVALID_HEIGHT)
                    {
                        if (p.z > waterLevel && groundZ > waterLevel)
                        {
                            // On solid land above the surface (shore/rock):
                            // snap to the ground instead of pulling the point
                            // down to the water surface.
                            p.z = groundZ + floorMargin;
                        }
                        else if (walkInWater)
                            p.z = groundZ + floorMargin;
                        else
                        {
                            if (p.z > waterLevel)
                                p.z = waterLevel;
                            else if (p.z < groundZ + floorMargin)
                                p.z = groundZ + floorMargin;
                        }
                    }
                    else
                    {
                        // On land: snap to the ground so the straight segment crossing the
                        // shoreline does not leave the creature hovering/bobbing above terrain.
                        // black-rabbit: guard against GetHeight falling through a WMO edge
                        // to the ADT pit below the building (z=-65.7): only snap when the
                        // height is close to the navmesh-interpolated point (<= 10 yd),
                        // otherwise keep the navmesh z (it decides walkability).
                        if (std::fabs(groundZ - p.z) <= 10.0f)
                            p.z = groundZ + floorMargin;
                    }
                }

                refined.push_back(p);
            }
        }

        path.swap(refined);
        return false;
    }
}

bool ChaseMovementGenerator::DispatchSplineToPosition(Unit& owner, float x, float y, float z, bool walk, bool cutPath, bool target, bool checkReachable)
{
    static bool const traceOpening = [] {
        char const* value = std::getenv("PB_PULL_ADMISSION_TRACE");
        return value && value[0] == '1' && value[1] == '\0';
    }();
    auto rejected = [&](char const* reason) {
        if (traceOpening && owner.IsPlayer() && !m_combat && owner.GetMapId() == 565)
            sLog.outString("[OPENING-CHASE] bot=%u reason=%s type=%u points=%zu executable=%u complete=%u pos=%.3f,%.3f,%.3f goal=%.3f,%.3f,%.3f offset=%.3f",
                owner.GetGUIDLow(), reason, this->i_path ? uint32(this->i_path->getPathType()) : 0u,
                this->i_path ? this->i_path->getPath().size() : size_t(0),
                this->i_path && this->i_path->IsPathExecutable(), this->i_path && this->i_path->IsPathComplete(),
                owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ(), x, y, z, this->i_offset);
        return false;
    };
    if (owner.IsDebuggingMovement())
    {
        for (ObjectGuid guid : m_spawns)
            if (Creature* whisp = owner.GetMap()->GetCreature(guid))
                whisp->ForcedDespawn();
        m_spawns.clear();
    }

    if (!owner.movespline->Finalized())
    {
        owner.UpdateSplinePosition();
        if (owner.IsDebuggingMovement())
        {
            Position loc = owner.GetPosition();
            if (Creature* spawn = owner.SummonCreature(1, loc.x, loc.y, loc.z, loc.o, TEMPSPAWN_TIMED_DESPAWN, 5000))
                m_spawns.push_back(spawn->GetObjectGuid()), spawn->SetVisibility(VISIBILITY_ON);
        }
    }

    if (!this->i_path)
        this->i_path = new PathFinder(&owner);

    bool gen = false;
    // Underwater combat (e.g. the player at the surface and the target on the
    // sea floor) has no reliable navmesh route: when the chasing unit itself
    // is in water, skip every previous check (distance / LOS / z-difference /
    // not-in-water) and swim straight to the target. A monster still on the
    // shore must not take this shortcut while only the target is swimming;
    // it paths normally and evades instead of diving straight into the sea.
    const bool ownerInWater = owner.IsInWater();
    // A swimming player keeps the SWIMMING flag while jumping out of the
    // water, so judge the target by its swim state as well as its position:
    // position alone flips on every jump and swaps the chase between the
    // direct swim line and the land path (teleporting the chaser).
    const bool targetInWater = i_target->IsInWater() || i_target->m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING);
    const bool walkInWater = owner.GetTypeId() == TYPEID_UNIT &&
        (static_cast<Creature const&>(owner).GetCreatureInfo()->ExtraFlags & CREATURE_EXTRA_FLAG_WALK_IN_WATER);
    bool const pureSwimmer = owner.GetTypeId() == TYPEID_UNIT && !walkInWater &&
        static_cast<Creature const&>(owner).GetCreatureInfo()->InhabitType == INHABIT_WATER;
    if (pureSwimmer && !ownerInWater)
    {
        m_reachable = false;
        return rejected("swimmer-out-of-water");
    }
    // [PFDBG] DispatchSplineToPosition 入口：目标点、owner 位置、水状态
    PFDBG_MSG(&owner, "DispatchSpline target(%.8f,%.8f,%.8f) owner(%.8f,%.8f,%.8f) ownerInWater=%d targetInWater=%d walkInWater=%d",
              x, y, z, owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ(),
              ownerInWater ? 1 : 0, targetInWater ? 1 : 0, walkInWater ? 1 : 0);
    // A chaser that is itself in water always swims straight to the target
    // (whether the target is still in the water or has reached the shore):
    // the land navmesh has no polygon under the water start point, so a
    // normal path there NOPATHs and the creature evades. Shore creatures
    // chasing a swimming target still path normally (do not dive into the sea).
    // black-rabbit: the short-range straight-line chase is disabled for
    // land units - BuildPointPath's straightLine mode re-samples the
    // line and snaps each point to the nearest navmesh polygon, so a
    // line crossing above a pit snaps to the pit polygons (z=-65.7)
    // and the creature walks down into the hole and back - endless
    // bobbing. Land chases use normal navmesh pathing (safe); only
    // swimming chasers keep the direct line (underwater navmesh is
    // the seabed and would route them along the bottom).
    if (ownerInWater)
    {
        this->i_path->calculate(x, y, z, false, true);
        auto& path = this->i_path->getPath();
        gen = true;

        // A swimming chaser goes straight to the target at its depth: the
        // underwater navmesh is the seabed, so the corridor path would make it
        // dive to the bottom and stop below the target (out of melee range),
        // re-pathing forever. End at the target's actual position instead of
        // the navmesh-snapped seabed point. WALK_IN_WATER creatures keep the
        // corridor (they must walk the seabed).
        if (ownerInWater && !walkInWater && owner.CanSwim())
        {
            // [PATH-WATER 2026-10-13] 只有「能上岸的两栖怪 + 走廊可用 + 目标不在水里」
            // 才保留上面 calculate() 已经算好的 navmesh 走廊；其余情况（纯水生 / 目标在水里 /
            // 走廊 NOPATH·INCOMPLETE）保持原来的"直线游"行为，逐字不变。
            //
            // 为什么 usableCorridor 这一条不能省：原来这一支是无条件
            // setPathType(PATHFIND_NORMAL) 的 —— 它顺手把 NOPATH 状态抹掉了。若让走廊留下却
            // 仍是 NOPATH，流程会走到下面 `if (!gen || NOPATH|INCOMPLETE)` 再寻一次，然后在
            // `if (getPathType() & PATHFIND_NOPATH) return false` 处直接放弃追击（怪脱战回家），
            // 那比"穿岸"更糟。
            //
            // 触发实例（云端 Server.log 2026-10-13 11:19:56，map=269 Darkwater Crocolisk 17952，
            // InhabitType=3 ⇒ CanWalk && CanSwim）：calculate 已经算出 26 点走廊（type=1 正常），
            // 却被这一支 clear() 成 2 点直线 ⇒ 鳄鱼直穿岸边/地形。日志：[PFDBG] FINAL … npts=26
            // 紧接 [PFDBG] SPLINE … npts=2，起终点坐标逐字相同。
            bool const usableCorridor = !(this->i_path->getPathType() & (PATHFIND_NOPATH | PATHFIND_INCOMPLETE))
                                        && path.size() >= 2;
            bool const keepCorridor = owner.CanWalk() && usableCorridor && !targetInWater;
            if (!keepCorridor)
            {
                path.clear();
                path.push_back(this->i_path->getStartPosition());
                path.push_back(G3D::Vector3(x, y, z));
                this->i_path->setPathType(PATHFIND_NORMAL);
            }
            else
                PFDBG_MSG(&owner, "ownerInWater 两栖保留走廊 npts=%zu targetInWater=%d", path.size(), targetInWater ? 1 : 0);
        }
        // The navmesh has no underwater route: fall back to a direct swim path.
        else if (ownerInWater && (this->i_path->getPathType() & (PATHFIND_NOPATH | PATHFIND_INCOMPLETE)))
        {
            path.clear();
            path.push_back(this->i_path->getStartPosition());
            path.push_back(this->i_path->getActualEndPosition());
        }

        // [PFDBG] ownerInWater 直线 shortcut 必须 LOS 可见：若直线穿过实体
        // （魔导师平台 24560 一楼浅水直线到二楼，穿过楼板），NOPATH 让怪走
        // 正常 navmesh pathing（INCOMPLETE 卡一楼）。深水怪上岸的直线在水体
        // +空气，LOS 可见，正常放行（不卡闪避）。
        if (gen && path.size() >= 2)
        {
            float const h = owner.GetCollisionHeight();
            auto const& s0 = path.front();
            auto const& s1 = path.back();
            if (!owner.GetMap()->IsInLineOfSight(s0.x, s0.y, s0.z + h, s1.x, s1.y, s1.z + h, true))
            {
                PFDBG_MSG(&owner, "ownerInWater 直线 LOS 被挡 (%.1f,%.1f,%.1f)->(%.1f,%.1f,%.1f) -> NOPATH", s0.x, s0.y, s0.z, s1.x, s1.y, s1.z);
                PfProbe::PfProbeAt(&owner, s1.x, s1.y, s1.z, "chase-water-los-dest");
                this->i_path->setPathType(PATHFIND_NOPATH);
            }
        }

        // The normalize-z rejection is land-oriented: a straight surface-to-bottom
        // swim legitimately spans more than 1 yard of Z, so skip it underwater.
        if (!ownerInWater && sWorld.getConfig(CONFIG_BOOL_PATH_FIND_NORMALIZE_Z) && (this->i_path->getPathType() & (PATHFIND_NOPATH | PATHFIND_INCOMPLETE)) == 0)
        {
            for (uint32 i = 0; i < path.size() - 1; ++i)
            {
                if (std::abs(path[i].z - path[i + 1].z) > 1.f)
                {
                    gen = false;
                    break;
                }
            }
        }
    }

    // An underwater straight chase can dive into the seabed when the target is
    // far from shore: refine the swim line so it follows the terrain instead of
    // clipping through it.
    if (ownerInWater && !pureSwimmer)
        Movement::RefineWaterPath(owner, this->i_path->getPath(), false);

    if (owner.IsDebuggingMovement())
    {
        if (i_target->IsPlayer())
        {
            Position pos = owner.GetPosition();
            std::string message = "Start X: " + std::to_string(pos.x) + " Y: " + std::to_string(pos.y) + " Z: " + std::to_string(pos.z) + "\n";
            message += "End X: " + std::to_string(x) + " Y: " + std::to_string(y) + " Z: " + std::to_string(z) + "\n";
            message += (owner.IsWithinDist3d(x, y, z, 200.f) ? "Within 200f " : "") + std::string(owner.IsWithinLOS(x, y, z + i_target->GetCollisionHeight()) ? "Within LOS " : "") +
                ((this->i_path->getPathType() & PATHFIND_NOPATH) ? " No straight path" : "") + "\n";
            static_cast<Player*>(i_target.getTarget())->SendMessageToPlayer(message);
            std::ostringstream out;
            out.precision(10);
            out << ".go xyz " << std::fixed << pos.x << " " << pos.y << " " << pos.z << std::endl;
            out << ".go xyz " << std::fixed << x << " " << y << " " << z << std::endl;
            sLog.outCustomLog("%s", out.str().data());
        }
    }

    if (!gen || (this->i_path->getPathType() & (PATHFIND_NOPATH | PATHFIND_INCOMPLETE)))
    {
        this->i_path->calculate(x, y, z);
        // black-rabbit: RefineWaterPath must NOT touch land paths. findSmoothPath
        // already gives every point the navmesh poly height; re-sampling and
        // re-heighting with GetHeight() here made WMO-edge points fall through to
        // the ADT pit below the building (z=-65.7), dragging the creature into the
        // hole. The navmesh decides walkability, so only re-height the path when
        // the chaser is actually in water (the ownerInWater branch above already
        // refined the first calculate; this one re-refines after a re-calculate).
        if (ownerInWater && !pureSwimmer)
            Movement::RefineWaterPath(owner, this->i_path->getPath(), false);
        if (this->i_path->getPathType() & PATHFIND_NOPATH)
        {
            // [PFDBG] chase gave up here (the unit will evade): is its own footing a
            // navmesh polygon the current filter accepts?
            PfProbe::PfProbeAt(&owner, owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ(), "chase-nopath-owner");
            return rejected("no-path");
        }
    }

    auto& path = this->i_path->getPath();
    Movement::RestoreSwimPathDepth(owner, path, G3D::Vector3(x, y, z));
    // Only the final chase path is authoritative after re-routing and depth restoration.
    if (pureSwimmer && Movement::RefineWaterPath(owner, path, true))
        this->i_path->setPathType(PATHFIND_INCOMPLETE);
    if (path.size() < 2)
    {
        m_reachable = false;
        return rejected("empty-path");
    }

    if (cutPath)
        CutPath(owner, path);

    if (path.size() < 2)
    {
        m_reachable = false;
        return rejected("empty-cut-path");
    }

    // A land chaser can reach the shore but not the swimming target.
    // Keep checking for a new route, without restarting the same prefix
    // every distance check or launching a vertical-only spline at its end.
    if (target && cutPath && (ownerInWater || targetInWater) &&
        owner.IsCreature() && owner.CanWalk() && !owner.CanSwim() && !owner.CanFly() &&
        !owner.GetTransport() && !owner.GetTransportInfo() &&
        (i_path->getPathType() & PATHFIND_INCOMPLETE))
    {
        auto const& end = path.back();
        auto sameEndpoint = [&](float px, float py)
        {
            return std::hypot(end.x - px, end.y - py) < 0.05f;
        };
        if (!owner.movespline->Finalized() && !owner.movespline->IsPathComplete() && !i_speedChanged)
        {
            auto const current = owner.movespline->FinalDestination();
            if (sameEndpoint(current.x, current.y))
                return true; // the existing approach is still in progress
        }
        if (owner.movespline->Finalized() && sameEndpoint(owner.GetPositionX(), owner.GetPositionY()))
        {
            _clearUnitStateMove(owner);
            m_reachable = false;
            return rejected("shore-no-progress");
        }
    }

    if (checkReachable && this->i_path->IsPathComplete())
    {
        auto& lastPoint = path[path.size() - 1];
        if (!IsReachablePositionToTarget(owner, lastPoint.x, lastPoint.y, lastPoint.z, *this->i_target.getTarget()))
        {
            m_reachable = false;
            return rejected("unreachable-endpoint");
        }
    }

    if (owner.IsDebuggingMovement())
    {
        for (auto& point : path)
            if (Creature* spawn = owner.SummonCreature(1, point.x, point.y, point.z, 0.f, TEMPSPAWN_TIMED_DESPAWN, 5000))
                m_spawns.push_back(spawn->GetObjectGuid()), spawn->SetVisibility(VISIBILITY_ON);
    }

    _addUnitStateMove(owner);


    // [PFDBG] spline 实际执行的路径点（spline 用它移动，看是否有 z 跳变）
    if (IsPfDbg(&owner))
    {
        sLog.outError("[PFDBG] SPLINE type=%d npts=%zu", (int)this->i_path->getPathType(), path.size());
        for (size_t pi = 0; pi < path.size(); ++pi)
            sLog.outError("[PFDBG] SPLINE pt%zu (%.8f,%.8f,%.8f)", pi, path[pi].x, path[pi].y, path[pi].z);
    }

    Movement::MoveSplineInit init(owner);
    init.MovebyPath(path, !ownerInWater && this->i_path->IsPathExecutable() ?
        Movement::PathOrigin::Navmesh : Movement::PathOrigin::Unverified, this->i_path->IsPathComplete());
    init.SetWalk(walk);
    if (owner.IsSlowedInCombat() && !walk)
        init.SetCombatSlowed(1.f - ((30.f - std::min(owner.GetHealthPercent(), 30.f)) * 1.67) / 100);
    if (target)
        init.SetFacing(i_target.getTarget());
    if (!init.Launch())
    {
        _clearUnitStateMove(owner);
        m_reachable = false;
        return rejected("spline-rejected");
    }

    this->i_target->GetPosition(i_lastTargetPos.x, i_lastTargetPos.y, i_lastTargetPos.z, owner.GetTransport());

    m_reachable = true;
    return true;
}

void ChaseMovementGenerator::CutPath(Unit& owner, PointsArray& path)
{
    if (this->i_offset != 0.f) // need to cut path until most distant viable point
    {
#ifdef ENABLE_PLAYERBOTS
        const float dist = (i_offset * (owner.IsPlayer() ? 1.0f : CHASE_MOVE_CLOSER_FACTOR)) + (this->i_target->GetCombinedCombatReach(&owner, false) * CHASE_DEFAULT_RANGE_FACTOR);
#else
        const float dist = (i_offset * CHASE_MOVE_CLOSER_FACTOR) + (this->i_target->GetCombinedCombatReach(&owner, false) * CHASE_DEFAULT_RANGE_FACTOR);
#endif
        const float distSquared = (dist * dist);
        float tarX, tarY, tarZ;
        this->i_target->GetPosition(tarX, tarY, tarZ);
        bool const projected = ProjectAirborneChasePoint(owner, *i_target.getTarget(), tarX, tarY, tarZ);
        Position const groundTarget(tarX, tarY, tarZ);

        // Need to start at index 1, index 0 is start position and filled in init.Launch()
        for (size_t i = 1; i < path.size(); ++i)
        {
            const G3D::Vector3& data = path.at(i);
            float const distance = projected ? groundTarget.GetDistance(Position(data.x, data.y, data.z)) :
                this->i_target->GetDistance(data.x, data.y, data.z, DIST_CALC_NONE);
            if (distance > distSquared)
                continue;
            if (!owner.GetMap()->IsInLineOfSight(tarX, tarY, tarZ + i_target->GetCollisionHeight(), data.x, data.y, data.z + owner.GetCollisionHeight(), IGNORE_M2))
                continue;
            // both in LOS and in range - advance to next and stop
            return path.resize(++i);
        }
    }
}

bool ChaseMovementGenerator::IsReachable() const
{
    return !this->i_targetReached || m_reachable;
}

bool ChaseMovementGenerator::RequiresNewPosition(Unit& owner, Position pos) const
{
    float dist = this->GetDynamicTargetDistance(owner, true);
    dist *= dist;
    float distanceToCoords = i_target->GetDistance(pos.x, pos.y, pos.z, DIST_CALC_NONE, owner.GetTransport()); // raw squared distance
    Position groundTarget = i_target->GetPosition();
    bool const projected = ProjectAirborneChasePoint(owner, *i_target.getTarget(), groundTarget.x, groundTarget.y, groundTarget.z);
    if (projected)
        distanceToCoords = groundTarget.GetDistance(pos);
    auto const inLineOfSight = [&]()
    {
        return projected ? owner.GetMap()->IsInLineOfSight(groundTarget.x, groundTarget.y, groundTarget.z + i_target->GetCollisionHeight(),
            owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ() + owner.GetCollisionHeight(), IGNORE_M2) :
            i_target->IsWithinLOSInMap(&owner, IGNORE_M2);
    };
    if (m_moveFurther)
    {
        // need a small window for running further/closer
        if (this->i_offset != 0.f) // optimization for los check
            return distanceToCoords > dist * 1.1f || distanceToCoords < dist * 0.9f || !inLineOfSight();
        else
            return distanceToCoords > dist * 1.1f || distanceToCoords < dist * 0.9f;
    }
    else
    {
        if (this->i_offset != 0.f) // optimization for los check
            return distanceToCoords > dist || !inLineOfSight();
        else
            return distanceToCoords > dist;
    }
}


bool ChaseMovementGenerator::_getLocation(Unit& owner, float& x, float& y, float& z) const
{
    if (!i_target.isValid())
        return false;

    const bool currentAngle = (i_angle == 0.f || (i_target->GetVictim() && i_target->GetVictim() == &owner));
    float angle = (currentAngle ? i_target->GetAngle(&owner) : (i_target->GetOrientation() + i_angle));

    owner.GetPosition(x, y, z); // ��ȡ�������

    // [PFDBG] Chase 计算追击目标点前：owner 位置 + 目标(玩家)位置
    PFDBG_MSG(&owner, "_getLocation owner(%.8f,%.8f,%.8f) target(%.8f,%.8f,%.8f) angle=%.8f",
              x, y, z, i_target->GetPositionX(), i_target->GetPositionY(), i_target->GetPositionZ(), angle);

    // ԭ�У�����Ŀ��㣨�������Ҷ�¥Z��
    i_target->GetNearPoint(&owner, x, y, z, owner.GetObjectBoundingRadius(), this->GetDynamicTargetDistance(owner, false), angle);

    // The shared position clamp deliberately preserves scripted aerial Z.
    // Ground chase instead requests the floor below this airborne target point;
    // the ordinary navmesh path still decides whether that floor is reachable.
    ProjectAirborneChasePoint(owner, *i_target.getTarget(), x, y, z);

    // [PFDBG] Chase 追击目标点（GetNearPoint 结果，可能是玩家脚下投影/二楼点）
    PFDBG_MSG(&owner, "_getLocation result(%.8f,%.8f,%.8f)", x, y, z);

    // PathFinder remains responsible for snapping the requested destination
    // onto a walkable navmesh surface and validating the corridor.



    return true;
}

void ChaseMovementGenerator::_setLocation(Unit& owner)
{
    if (!i_target.isValid() || !i_target->IsInWorld())
        return;

    if (_hasUnitStateNotMove(owner))
        return;

    Position pos = owner.GetPosition();
    if (RequiresNewPosition(owner, owner.GetPosition(owner.GetTransport())) && _getLocation(owner, pos.x, pos.y, pos.z))
    {
        if (DispatchSplineToPosition(owner, pos.x, pos.y, pos.z, EnableWalking(), true, true))
            this->i_target->GetPosition(this->i_lastTargetPos.x, this->i_lastTargetPos.y, this->i_lastTargetPos.z, owner.GetTransport());
    }
    else
        return;

    i_targetReached = false;
    i_speedChanged = false;
}

bool ChaseMovementGenerator::IsReachablePositionToTarget(Unit& owner, float x, float y, float z, Unit& target)
{
    Position groundTarget = target.GetPosition();
    if (ProjectAirborneChasePoint(owner, target, groundTarget.x, groundTarget.y, groundTarget.z))
    {
        float const reach = this->i_offset == 0.f ? owner.GetCombinedCombatReach(&target, true) :
            this->i_offset + owner.GetCombatReach() + target.GetCombatReach();
        return groundTarget.GetDistance(Position(x, y, z, 0.f)) <= reach * reach;
    }

    // if we arrived here something failed in PF dispatch and target is not reachable
    if (this->i_offset == 0.f)
    {
        float reach = owner.GetCombinedCombatReach(&target, true);
        float dx = x - target.GetPositionX();
        float dy = y - target.GetPositionY();
        if (dx * dx + dy * dy > reach * reach)
        {
            if (!i_target->IsJumping() && !target.IsFalling())
                return false;
        }
        else if (this->i_target->IsFlying() && !owner.CanFly())
        {
            // if npc cant fly and target flies too high up, need to evade
            if (std::max(std::fabs(target.GetPositionZ() - z) - owner.GetCombatReach() - target.GetCombatReach(), float(0))  > CREATURE_Z_ATTACK_RANGE_MELEE)
                return false;
        }
    }
    else
    {
        if (target.GetDistance(x, y, z, DIST_CALC_COMBAT_REACH, target.GetTransport()) - owner.GetCombatReach() > this->i_offset)
            if (!i_target->IsJumping() && !i_target->IsFalling())
                return false;
    }
    return true;
}

//-----------------------------------------------//
bool FollowMovementGenerator::_hasUnitStateNotMove(Unit& owner) { return owner.hasUnitState(UNIT_STAT_NOT_MOVE | UNIT_STAT_NO_FOLLOW_MOVEMENT); }
void FollowMovementGenerator::_clearUnitStateMove(Unit& owner) { owner.clearUnitState(UNIT_STAT_FOLLOW_MOVE); }
void FollowMovementGenerator::_addUnitStateMove(Unit& owner) { owner.addUnitState(UNIT_STAT_FOLLOW_MOVE); }

bool FollowMovementGenerator::_lostTarget(Unit&/* owner*/) const
{
    return false;
}

void FollowMovementGenerator::_reachTarget(Unit&/* owner*/)
{
}

bool FollowMovementGenerator::EnableWalking() const
{
    return (i_target.isValid() && i_target->IsWalking());
}

void FollowMovementGenerator::MarkMovegen()
{
    if (m_possess)
        m_main = false;
}

float FollowMovementGenerator::GetSpeed(Unit& owner) const
{
#ifdef ENABLE_PLAYERBOTS
    if (owner.IsPlayer() && !static_cast<Player&>(owner).isRealPlayer())
    {
        // Bots use their own legal movement speed, never the leader's walk,
        // backpedal or catch-up speed. Aura slows and mount bonuses remain intact.
        UnitMoveType const type = owner.IsFlying() ? MOVE_FLIGHT
            : (owner.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING) ? MOVE_SWIM : MOVE_RUN);
        return owner.GetSpeed(type);
    }
#endif
    const UnitMoveType type = i_target->m_movementInfo.GetSpeedType();
    float speed = owner.GetSpeed(type);

    if (owner.IsInCombat() || !i_target.isValid())
        return speed;

    // Followers sync with master's speed when not in combat
    // Use default speed when a mix of PC and NPC units involved (escorting?)
    if (owner.HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED) == i_target->HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED))
    {
#ifdef ENABLE_PLAYERBOTS
        if (!(!m_boost && owner.IsPlayer() && !((Player*)(&owner))->isRealPlayer())) //Do not speed up bots when not boosting. 
#endif
        speed = i_target->GetSpeedInMotion();
    }

    // Catchup boost is not allowed, stop here:
    if (!IsBoostAllowed(owner))
        return speed;

    // Catch-up speed boost if allowed:
    // * When following client-controlled units or overriden: boost up to max hardcoded speed
    // * When following server-controlled units: try to boost up to own run speed
    if (i_target->IsClientControlled() || m_boost)
    {
        const float bonus = (i_target->GetDistance(owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ(), DIST_CALC_NONE) / speed);
        return std::max(owner.GetSpeed(MOVE_WALK), std::min((speed + bonus), 40.0f));
    }

    return std::max(speed, owner.GetSpeed(MOVE_RUN));
}

bool FollowMovementGenerator::IsBoostAllowed(Unit& owner) const
{
    // Do not allow boosting when in combat
    if (owner.IsInCombat() || !i_target.isValid())
        return false;

    // Do not allow boosting outside of pet/master relationship by default, unless overriden:
    if (!m_boost && owner.GetMasterGuid() != i_target->GetObjectGuid())
        return false;

    // Boost speed only if follower is too far behind
    if (!RequiresNewPosition(owner, owner.GetPosition(owner.GetTransport())))
        return false;

    // Do not allow speed boosting when in pvp instances
    if (const MapEntry* map = sMapStore.LookupEntry(owner.GetMapId()))
        if (map->IsBattleGroundOrArena())
            return false;

    // Allow boosting when out of master's line of sight:
    if (!i_target->IsWithinLOSInMap(&owner))
        return true;

    // Do not allow boosting if follower is already in front/back of target:
    return (i_target->HasInArc(&owner) != !i_target->m_movementInfo.HasMovementFlag(MovementFlags(MOVEFLAG_BACKWARD)));
}

bool FollowMovementGenerator::IsUnstuckAllowed(Unit& owner) const
{
    if (!i_target.isValid())
        return false;

    // Do not try to unstuck outside of pet/master relationship
    if (owner.GetMasterGuid() != i_target->GetObjectGuid())
        return false;

    // Do not try to unstuck while target has not landed or stabilized on terrain in some way
    if (i_target->m_movementInfo.HasMovementFlag(MovementFlags(MOVEFLAG_FALLING | MOVEFLAG_FALLINGFAR | MOVEFLAG_FLYING)))
        return false;

    // Do not try to unstuck if not too far behind:
    return RequiresNewPosition(owner, owner.GetPosition(owner.GetTransport()));
}

void FollowMovementGenerator::Initialize(Unit& owner)
{
    if (!i_target.isValid() || !i_target->IsInWorld())
        return;

    if (i_target->GetMap() != owner.GetMap())
    {
        sLog.outCustomLog("FollowMovementGenerator: Owner and target are not in the same map.");
        return;
    }

    owner.addUnitState(UNIT_STAT_FOLLOW);                   // _MOVE set in _SetTargetLocation after required checks
}

void FollowMovementGenerator::Finalize(Unit& owner)
{
    owner.clearUnitState(UNIT_STAT_FOLLOW | UNIT_STAT_FOLLOW_MOVE);
    if (owner.AI() && i_target.isValid())
        owner.AI()->RelinquishFollow(i_target->GetObjectGuid());
}

void FollowMovementGenerator::Interrupt(Unit& owner)
{
    _clearUnitStateMove(owner);
    owner.InterruptMoving();
}

void FollowMovementGenerator::Reset(Unit& owner)
{
    Initialize(owner);
}

bool FollowMovementGenerator::GetResetPosition(Unit& owner, float& x, float& y, float& z, float& o) const
{
    if (!_getLocation(owner, x, y, z, m_targetMoving))
        return false;

    if (!_getOrientation(owner, o))
        o = owner.GetAngle(x, y);

    // must return local coords
    if (GenericTransport* transport = owner.GetTransport())
        transport->CalculatePassengerOffset(x, y, z, &o);

    return true;
}

bool FollowMovementGenerator::Move(Unit& owner, float x, float y, float z)
{
    if (!owner.movespline->Finalized())
        owner.UpdateSplinePosition(true);

    if (!i_path)
        i_path = new PathFinder(&owner);

    bool unstuck = false;

    i_path->calculate(x, y, z);

    bool generated = i_path->IsPathExecutable();
    bool complete = i_path->IsPathComplete();

    auto& path = i_path->getPath();

    // A swimming follower goes straight to the target at its depth: the
    // underwater navmesh is the seabed and would route it along the bottom,
    // ending below the target (out of follow range, re-pathing forever).
    const bool targetInWater = i_target->IsInWater() || i_target->m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING);
    // A follower in water goes straight to the master wherever the master is
    // (in the water or back on the shore): the land navmesh has no polygon
    // under the water start, so a normal path would NOPATH and the pet stops.
    if (owner.GetTypeId() == TYPEID_UNIT && owner.CanSwim() && owner.IsInWater())
    {
        path.clear();
        path.push_back(G3D::Vector3(owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ()));
        path.push_back(G3D::Vector3(x, y, z));
        i_path->setPathType(PATHFIND_NORMAL);
        generated = false;
        complete = true;
    }

    // Correct every path point Z to the real floor (floorZ)
    if (!generated && owner.GetTypeId() == TYPEID_UNIT && !owner.IsFlying() && !owner.IsLevitating() && !owner.IsHovering() && !owner.IsInWater())
    {
        for (auto& p : path)
        {
            float floorZ = owner.GetMap()->GetHeight(p.x, p.y, p.z, false);
            if (floorZ > INVALID_HEIGHT)
            {
                // The navmesh surface is the authoritative walkable floor.
                // A vmap floor far below the navmesh height means the query
                // landed on a lower layer (mushroom face / cave roof) - keep
                // the navmesh height instead of pulling the unit down.
                if (floorZ < p.z - 2.0f)
                    continue;
                p.z = floorZ;
            }
        }
    }

    Movement::RestoreSwimPathDepth(owner, path, G3D::Vector3(x, y, z));

    if ((i_path->getPathType() & (PATHFIND_NOPATH | PATHFIND_SHORTCUT)) ||
        (owner.GetTypeId() == TYPEID_UNIT && !owner.IsFlying() && !owner.IsInWater() &&
         (i_path->getPathType() & PATHFIND_NOT_USING_PATH)))
    {
        if (!IsUnstuckAllowed(owner))
            return false;

        unstuck = true;
    }
    else if (!generated && i_target->HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED))
    {
        // Trim path according to LoS when target is a PC unit
        // Follower needs to be able to see predicted location to prevent issues and exploits
        const Map* map = owner.GetMap();
        const float height = owner.GetCollisionHeight();
        const GenericTransport* transport = owner.GetTransport();

        for (size_t i = 1; i < path.size(); ++i)
        {
            float lx = path[i - 1].x, ly = path[i - 1].y, lz = path[i - 1].z;
            float nx = path[i].x, ny = path[i].y, nz = path[i].z;

            // Convert local transport spline to global spline for visibility check
            if (transport)
            {
                transport->CalculatePassengerPosition(lx, ly, lz);
                transport->CalculatePassengerPosition(nx, ny, nz);
            }

            if (map->IsInLineOfSight(lx, ly, (lz + height), nx, ny, (nz + height), true))
                continue;

            if (i != 1)
            {
                path.resize(i);
                complete = false;
            }
            else if (!IsUnstuckAllowed(owner))
                return false;
            else
                unstuck = true;
            break;
        }
    }

    if (unstuck)
    {
        float o;
        _getOrientation(owner, o);
        _getLocation(owner, x, y, z, false);

        // Do a final sanity LoS check when unstucking self to prevent landing on a wrong walkable surface
        // Target needs to be able to see this new location to prevent issues and exploits
        if (i_target->HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED))
            if (!i_target->IsWithinLOS(x, y, (z + owner.GetCollisionHeight()), true))
                i_target->GetPosition(x, y, z);

        // Follow's owner is Unit-typed; never down-cast to Creature without a
        // check (a Player owner would be UB). Creatures/pets relocate normally;
        // anything else falls back to a plain relocate (no teleport-snap).
        if (!owner.GetTransport() && !owner.GetTransportInfo() && !owner.IsFlying() &&
            !owner.IsLevitating() && !owner.IsHovering() && !owner.IsInWater())
        {
            Movement::PointsArray const relocation = {
                G3D::Vector3(owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ()), G3D::Vector3(x, y, z)};
            PathFinder direct(&owner);
            direct.calculate(relocation.front(), relocation.back(), false, true);
            if (!direct.IsPathExecutable() || !direct.IsPathComplete() || !Movement::MovementPathClear(owner, relocation))
                return false;
        }
        if (owner.GetTypeId() == TYPEID_UNIT)
        {
            owner.GetMap()->CreatureRelocation(static_cast<Creature*>(&owner), x, y, z, o);
            owner.SendHeartBeat();
        }
        else
        {
            owner.Relocate(x, y, z, o);
            owner.SendHeartBeat();
        }

        return false;
    }

    // After floorZ correction, validate steep segments: if two consecutive
    // path points differ a lot in Z and there is no clear line of sight
    // between them, the segment crosses terrain (hole/wall) - the path is
    // illegal, block it instead of letting the pet move through.
    if (!generated && owner.GetTypeId() == TYPEID_UNIT && !owner.IsFlying() && !owner.IsLevitating() && !owner.IsHovering() && !owner.IsInWater())
    {
        const float height = owner.GetCollisionHeight();
        for (size_t i = 1; i < path.size(); ++i)
        {
            if (std::fabs(path[i].z - path[i - 1].z) > 3.0f)
            {
                if (!owner.GetMap()->IsInLineOfSight(path[i - 1].x, path[i - 1].y, path[i - 1].z + height,
                                                     path[i].x, path[i].y, path[i].z + height, true))
                {
                    if (i == 1)
                        return false;
                    path.resize(i);
                    complete = false;
                    break;
                }
            }
        }
    }

    _addUnitStateMove(owner);

    Movement::MoveSplineInit init(owner);
    init.MovebyPath(path, generated ? Movement::PathOrigin::Navmesh : Movement::PathOrigin::Unverified, complete);
    bool walking = EnableWalking();
#ifdef ENABLE_PLAYERBOTS
    if (owner.IsPlayer() && !static_cast<Player&>(owner).isRealPlayer())
    {
        walking = false;
        if (GetMovementGeneratorType() == FOLLOW_MOTION_TYPE)
            init.SetNativeMovement();
    }
#endif
    init.SetWalk(walking);
    init.SetVelocity(GetSpeed(owner));
    if (!i_target->IsMoving())
        init.SetFacing(i_target->GetOrientation());
    if (!init.Launch())
    {
        _clearUnitStateMove(owner);
        return false;
    }

    return true;
}

bool FollowMovementGenerator::_getOrientation(Unit& owner, float& o) const
{
    if (!i_target.isValid())
        return false;

    o = (i_faceTarget ? owner.GetAngle(i_target.getTarget()) : i_target->GetOrientation());
    return true;
}

bool FollowMovementGenerator::_getLocation(Unit& owner, float& x, float& y, float& z, bool movingNow) const
{
    if (!i_target.isValid())
        return false;

    owner.GetPosition(x, y, z);

    float tx, ty, tz;
    i_target->GetPosition(tx, ty, tz);

    float to = i_target->GetOrientation();

    // Server-controlled moving unit: use destination
    if (!i_target->movespline->Finalized() && movingNow)
    {
        auto const& dest = i_target->movespline->CurrentDestination();
        tx = dest.x;
        ty = dest.y;
        tz = dest.z;

        if (GenericTransport* transport = i_target->GetTransport())
            transport->CalculatePassengerPosition(tx, ty, tz);
    }
    // Client-controlled moving unit: use simple prediction, unless on transport
    else if (movingNow)
    {
        const float speed = i_target->GetSpeedInMotion();
        const float o = i_target->m_movementInfo.GetOrientationInMotion(to);
        float dx = (speed * cos(o)), dy = (speed * sin(o));
        float nx = (tx + dx), ny = (ty + dy), nz = tz;
        i_target->UpdateAllowedPositionZ(nx, ny, nz);

        const float height = owner.GetCollisionHeight();

        // Attempt to trim predicted path according to LoS when following client controlled unit
        // Target needs to be able to see predicted location to prevent issues and exploits
        if (i_target->GetMap()->IsInLineOfSight(x, y, (z + height), nx, ny, (nz + height), true))
        {
            tx = nx;
            ty = ny;
            tz = nz;
        }
    }

    const float radius = owner.GetObjectBoundingRadius();
    const float range = GetDynamicTargetDistance(owner, false);
    const float angle = (to + GetAngle());

    i_target->GetNearPointAt(tx, ty, tz, &owner, x, y, z, radius, range, angle);
    return true;
}

void FollowMovementGenerator::_setOrientation(Unit& owner)
{
    // Final facing adjustment once target is reached
    float o;

    if (_getOrientation(owner, o))
    {
        m_targetFaced = true;
        owner.SetOrientation(o);
        owner.SetFacingTo(o);
    }
}

void FollowMovementGenerator::_setLocation(Unit& owner, bool movingNow)
{
    if (!i_target.isValid() || !i_target->IsInWorld())
        return;

    if (_hasUnitStateNotMove(owner))
        return;

    float x, y, z;

    _getLocation(owner, x, y, z, movingNow);

    i_targetReached = !Move(owner, x, y, z);
    i_speedChanged = false;
    m_targetFaced = false;
}

uint32 FollowMovementGenerator::_getPollRateMultiplier(Unit& owner, bool/* targetMovingNow*/, bool/* targetMovedBefore = true*/) const
{
    uint32 multiplier = (owner.HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED) ? 1 : 2);
    return multiplier;
}

uint32 FollowMovementGenerator::_getPollRate(Unit& owner, bool movingNow, bool movingBefore/* = true*/) const
{
    const uint32 multiplier = _getPollRateMultiplier(owner, movingNow, movingBefore);
    const uint32 rate = (_getPollRateBase() * uint32(owner.GetSpeedRateInMotion()));
    const uint32 max = (_getPollRateMax() * uint32(owner.GetSpeedRateInMotion()));
    return std::min(std::max(rate, (rate * multiplier)), max);
}

// Max distance from movement target point (+moving unit size) and targeted object (+size) for target to be considered too far away.
//      Suggested max: melee attack range (5), suggested min: contact range (0.5)
//      Less distance let have more sensitive reaction at target movement digressions.
#define FOLLOW_RECALCULATE_RANGE                          2.5f
// This factor defines how much of the bounding-radius (as measurement of size) will be used for recalculating a new following position
//      The smaller, the more micro movement, the bigger, possibly no proper movement updates
#define FOLLOW_RECALCULATE_FACTOR                         1.0f
// This factor defines when the distance of a follower will have impact onto following-position updates
#define FOLLOW_DIST_GAP_FOR_DIST_FACTOR                   1.0f
// This factor defines how much of the follow-distance will be used as sloppyness value (if the above distance is exceeded)
#define FOLLOW_DIST_RECALCULATE_FACTOR                    1.0f

float FollowMovementGenerator::GetDynamicTargetDistance(Unit& owner, bool forRangeCheck) const
{
    if (!forRangeCheck)
        return (GetOffset() + owner.GetObjectBoundingRadius() + i_target->GetObjectBoundingRadius());

    float allowed_dist = (FOLLOW_RECALCULATE_RANGE - i_target->GetObjectBoundingRadius());
    allowed_dist += FOLLOW_RECALCULATE_FACTOR * (owner.GetObjectBoundingRadius() + i_target->GetObjectBoundingRadius());
    if (i_offset > FOLLOW_DIST_GAP_FOR_DIST_FACTOR)
        allowed_dist += FOLLOW_DIST_RECALCULATE_FACTOR * i_offset;

    // Additional leeway for wandering units
    if (i_target->GetMotionMaster()->GetCurrentMovementGeneratorType() == RANDOM_MOTION_TYPE)
        allowed_dist *= 2;

    return allowed_dist;
}

void FollowMovementGenerator::HandleTargetedMovement(Unit& owner, const uint32& time_diff)
{
    static const MovementFlags detected = MovementFlags(MOVEFLAG_MASK_MOVING_FORWARD | MOVEFLAG_BACKWARD | MOVEFLAG_PITCH_UP | MOVEFLAG_PITCH_DOWN);
    static const MovementFlags ignored = MovementFlags(MOVEFLAG_FALLING | MOVEFLAG_FALLINGFAR);

    const bool followerMoving = owner.m_movementInfo.HasMovementFlag(detected);

    // Detect target movement and relocation (ignore jumping in place and long falls)
    const bool targetMovementIgnored = i_target->m_movementInfo.HasMovementFlag(ignored);
    const bool targetMovingLast = m_targetMoving;
    m_targetMoving = (!targetMovementIgnored && i_target->m_movementInfo.HasMovementFlag(detected));

    bool targetRelocation = false;
    bool targetOrientation = false;
    bool targetSpeedChanged = (i_speedChanged && m_targetMoving && targetMovingLast && followerMoving);
    i_speedChanged = false;

    if (m_targetMoving && !targetMovingLast)                        // Movement just started: force update
        targetRelocation = !followerMoving;
    else if (!m_targetMoving && targetMovingLast && followerMoving) // Movement just ended: delay update further
        i_recheckDistance.Reset(_getPollRate(owner, m_targetMoving, targetMovingLast));
    else                                                            // Periodic dist poll: fast when moving, slow when stationary
    {
        i_recheckDistance.Update(time_diff);

        if (!targetMovementIgnored && (i_recheckDistance.Passed() || targetSpeedChanged))
        {
            i_recheckDistance.Reset(_getPollRate(owner, m_targetMoving, targetMovingLast));

            G3D::Vector3 currentTargetPos;
            i_target->GetPosition(currentTargetPos.x, currentTargetPos.y, currentTargetPos.z, owner.GetTransport());

            Position actualPos = owner.GetPosition(owner.GetTransport());

            // Tracking PC units requires additional orientation tick
            if (i_target->HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED))
            {
                targetRelocation = (currentTargetPos != i_lastTargetPos || RequiresNewPosition(owner, actualPos));
                targetOrientation = (!targetRelocation && !m_targetMoving && !m_targetFaced);
            }
            // Tracking NPC units has no orientation tick and relaxed tracking for wandering targets
            else
            {
                if (i_target->GetMotionMaster()->GetCurrentMovementGeneratorType() == RANDOM_MOTION_TYPE)
                    targetRelocation = RequiresNewPosition(owner, actualPos);
                else
                    targetRelocation = (currentTargetPos != i_lastTargetPos || RequiresNewPosition(owner, actualPos));
            }

            targetSpeedChanged = (targetSpeedChanged && targetRelocation);
            targetRelocation = targetRelocation || (owner.movespline->Finalized() &&
                (owner.movespline->IsPathPrefix() || owner.movespline->GetTerminationReason() == Movement::MoveSpline::TerminationReason::Blocked));
            i_lastTargetPos = currentTargetPos;
        }
    }

    // Re-path when the server mover enters/leaves water (same as Chase).
    if (Movement::IsServerDrivenMover(owner))
    {
        bool const swimNow = owner.m_movementInfo.HasMovementFlag(MOVEFLAG_SWIMMING);
        if (swimNow != m_lastSwimState)
        {
            m_lastSwimState = swimNow;
            targetRelocation = true;
        }
    }

    // Decide whether it's suitable time to update position or orientation
    if (targetRelocation || targetSpeedChanged)
    {
        i_recheckDistance.Reset(_getPollRate(owner, m_targetMoving, targetMovingLast));
        _setLocation(owner, m_targetMoving);
    }
    else if (targetOrientation && !i_faceTarget && i_targetReached)
        _setOrientation(owner);
}

void FollowMovementGenerator::HandleMovementFailure(Unit& owner)
{
    _clearUnitStateMove(owner);
}

void FollowMovementGenerator::HandleFinalizedMovement(Unit& owner)
{
    i_targetReached = true;
    _reachTarget(owner);
}

FormationMovementGenerator::FormationMovementGenerator(FormationSlotDataSPtr& sData, bool main) :
    FollowMovementGenerator(*sData->GetMaster(), sData->GetDistance(), sData->GetDistance(), main, false, false),
    m_slot(sData), m_lastAngle(0), m_headingToMaster(false)
{
    if (!this->i_path)
        this->i_path = new PathFinder(sData->GetOwner());

    m_tpDistance = std::max(sData->GetDistance() * 5.0f, 200.0f);
    m_moveToMasterDistance = std::min(sData->GetDistance() * 3.0f, 100.0f);
}

FormationMovementGenerator::~FormationMovementGenerator()
{
    //sLog.outError("Removing formation movegen for %s", m_slot->GetOwner()->GetGuidStr().c_str());
}

bool FormationMovementGenerator::Update(Unit& unit, const uint32& diff)
{
    Unit* master = m_slot->GetMaster();
    if (!i_target.isValid() || !master)
        return false;

    // handle master change
    if (i_target.getTarget() != master)
        SetNewTarget(*master);

    return TargetedMovementGeneratorMedium::Update(unit, diff);
}

void FormationMovementGenerator::Interrupt(Unit& owner)
{
    // be sure we are not already interrupted before saving current pos
    if (owner.hasUnitState(UNIT_STAT_FOLLOW_MOVE))
    {
        // save the current position in case of reset
        m_resetPoint = owner.GetPosition(owner.GetTransport());
    }
    FollowMovementGenerator::Interrupt(owner);
}

bool FormationMovementGenerator::GetResetPosition(Unit&, float& x, float& y, float& z, float& o) const
{
    if (m_resetPoint.IsEmpty())
        return false;

    x = m_resetPoint.x;
    y = m_resetPoint.y;
    z = m_resetPoint.z;
    o = m_resetPoint.o;

    return true;
}

float FormationMovementGenerator::BuildPath(Unit& owner, PointsArray& path)
{
    float speed = -1.0f;
    auto const& masterSpline = i_target->movespline;

    float slotAngle = m_slot->GetAngle();
    float slotDist = m_slot->GetDistance();
    float angle = i_target->GetOrientation();
    bool isOnGround = !owner.IsFlying() && !owner.IsInWater() && !owner.HasHoverAura();

    // set owner position
    Vector3 ownerPos;
    if (!owner.movespline->Finalized())
    {
        // if on movement owner(follower) position should be computed to increase the precision
        // up to 1 yard difference from GetPosition()
        ownerPos = owner.movespline->ComputePosition();
    }
    else
        ownerPos = Vector3(owner.GetPositionX(), owner.GetPositionY(), owner.GetPositionZ());

    // set leader position
    Vector3 masterPos(i_target->GetPositionX(), i_target->GetPositionY(), i_target->GetPositionZ());

    if (masterSpline->Finalized())
    {
        bool done = false;
        angle += slotAngle;
        Position bestPos(masterPos.x, masterPos.y, masterPos.z, 0);
        owner.MovePositionToFirstCollision(bestPos, slotDist, angle);
        Vector3 nextPos(bestPos.x, bestPos.y, bestPos.z);

        float lenght = (masterPos - nextPos).magnitude();
        if (lenght > 0.1f)
        {
            path.emplace_back(ownerPos);
            path.push_back(nextPos);
            speed = owner.GetSpeed(MOVE_WALK);
        }
    }
    else
    {
        // guessed values from sniff and ingame check
        float distAhead = (masterSpline->Speed() / 3.0f) * 10.0f;
        float distGood = distAhead - (distAhead / 5.0f);

        float slaveTravelDistance = 0;
        path.emplace_back(ownerPos);

        int32 masterTravelTime = 0;
        Vector3 masterPrevPoint(masterPos);

        for (int32 pathIdx = masterSpline->GetRawPathIndex() + 1; pathIdx <= masterSpline->_Spline().last(); ++pathIdx)
        {
            float pathFactor = 1.0f;
            Vector3 nextMasterDest = masterSpline->_Spline().getPoint(pathIdx);

            float tDist = (masterPrevPoint - nextMasterDest).length();
            if (tDist > distAhead)
            {
                // path is too long we have to reduce its size a bit
                float missingDist = distAhead - slaveTravelDistance;
                pathFactor = 1.0f / (tDist / missingDist);
                nextMasterDest = masterPrevPoint.lerp(nextMasterDest, pathFactor);
            }

            // we have to compute new angle between two intermediate points
            Vector3 direction = nextMasterDest - masterPrevPoint;
            angle = atan2(direction.y, direction.x) + slotAngle;

            // make direction change more soft for angle under 90deg
            float diff = angle - m_lastAngle;
            if (fabs(diff) < M_PI_F / 2.0f && fabs(diff) > M_PI_F / 36.0f) // angle should be under 90deg but over 5deg
            {
                if (m_slot->GetFormationData()->GetCurrentShape() != SPAWN_GROUP_FORMATION_TYPE_RANDOM)
                    angle = m_lastAngle + diff / 5.0f;
                else
                    angle = m_lastAngle + diff / 20.0f;
            }
            m_lastAngle = angle;

            // get best possible point near the slot position
            Position bestPos(nextMasterDest.x, nextMasterDest.y, nextMasterDest.z, 0);
            owner.MovePositionToFirstCollision(bestPos, slotDist, angle);

            Vector3 nextPos(bestPos.x, bestPos.y, bestPos.z);
            float pathLen = 0;
            if (m_slot->GetFormationData()->CanUseMMap())
            {
                // point is found but an obstacle can exist between this point and previous one
                i_path->calculate(path.back(), nextPos, true, false);
            }
            else
                i_path->getPath().push_back(nextPos);

            // [2026-10-20 崩溃修复] PathFinder::calculate() 可能返回**空路径**（无 navmesh / 起点终点过近 /
            //   不可达都可能是空 vector：begin()==nullptr、end()==nullptr）。下面两个循环用的是
            //   `begin() + 1`，空 vector 时 begin()+1 = 0xc 与 end()=0 不相等 ⇒ 循环进得去，
            //   随后读 `nullptr + 4` ⇒ **segfault at 4**（2026-10-18/19/20 共 5 次 core 的根因，
            //   反汇编定位：BuildPath+0x488 的 `movss -0x8(%rax)`）。
            //   空/单点路径没有"长度"可算，直接跳过（speed 保持 -1 ⇒ _setLocation 本轮不移动，下一帧再算）。
            if (i_path->getPath().size() < 2)
                continue;

            for (auto posItr = i_path->getPath().begin() + 1; posItr != i_path->getPath().end(); ++posItr)
                pathLen += (*(posItr - 1) - (*posItr)).length();


            // compute travel time and slave dist
            if (pathLen > 0.5f)
            {
                // compute lenght
                slaveTravelDistance += pathLen;

                // compute time (adjust with previously computed factor)
                int32 nextPointTime = masterSpline->ComputeTimeToIndex(pathIdx) - masterTravelTime;
                masterTravelTime = masterTravelTime + (nextPointTime * pathFactor);

                // time and lenght are added properly we can then push the next position for the follower
                for (auto posItr = i_path->getPath().begin() + 1; posItr != i_path->getPath().end(); ++posItr)
                {
                    path.emplace_back(*posItr);
                    auto& pos = path.back();
                    owner.UpdateAllowedPositionZ(pos.x, pos.y, pos.z);
                }
            }

            // distance to travel is good enough the last yard will be handled in next update
            if (slaveTravelDistance > distGood)
                break;

            masterPrevPoint = nextMasterDest;
        }

        // compute slave speed
        if (slaveTravelDistance > 0.1f)
        {
            // compute the slave speed using yard/sec formulas
            speed = (slaveTravelDistance / (masterTravelTime / 1000.0f));

            // clamp the speed to some limit
            speed = std::max(1.0f, speed);
            speed = std::min(masterSpline->Speed() * 1.5f, speed);
        }
    }
    return speed;
}

// return true if follower is far from master and heading to it
bool FormationMovementGenerator::HandleMasterDistanceCheck(Unit& owner, const uint32& time_diff)
{
    Unit* master = m_slot->GetMaster();
    if (!m_headingToMaster || i_recheckDistance.Passed())
    {
        float distToMaster = owner.GetDistance(master);
        if (distToMaster > m_tpDistance)
        {
            Position const& mPos = master->GetPosition();
            owner.NearTeleportTo(mPos.x, mPos.y, mPos.z, mPos.o);

            m_slot->GetRecomputePosition() = true;
            //sLog.outString("BIG TELEPORT TO MASTER!!");
            return true;
        }
        else if (distToMaster > m_moveToMasterDistance)
        {
            Position const& mPos = master->GetPosition();
            _addUnitStateMove(owner);

            Movement::MoveSplineInit init(owner);
            init.MoveTo(mPos.x, mPos.y, mPos.z, true, true);
            init.SetFacing(mPos.o);

            init.SetWalk(false);
            //init.SetVelocity(0);

            i_recheckDistance.Reset(init.Launch() / 2);
            m_headingToMaster = true;
            //sLog.outString("MOVE BACK FOLLOWER TO MASTER!!");
            return true;
        }
        else
        {
            m_headingToMaster = false;
        }
    }
    else
    {
        i_recheckDistance.Update(time_diff);
        return true;
    }
    return false;
}

void FormationMovementGenerator::HandleTargetedMovement(Unit& owner, const uint32& time_diff)
{
    if (!m_slot->CanFollow())
        return;

    if (HandleMasterDistanceCheck(owner, time_diff))
        return;

    // Detect target movement and relocation
    const bool targetMovingLast = m_targetMoving;
    // If moving in any direction (not count jumping in place)
    m_targetMoving = i_target->m_movementInfo.HasMovementFlag(MovementFlags(movementFlagsMask & ~(MOVEFLAG_FALLING | MOVEFLAG_FALLINGFAR)));
    bool targetRelocation = false;
    bool targetOrientation = false;
    bool needToRePos = false;

    if (m_targetMoving && (!targetMovingLast || owner.movespline->Finalized()))  // Movement just started or master is moving and not owner: force update
        targetRelocation = true;
    else                                            // Periodic dist poll: fast when moving, slow when stationary
    {
        i_recheckDistance.Update(time_diff);

        if (i_recheckDistance.Passed())
        {
            i_recheckDistance.Reset(1000);

            G3D::Vector3 currentTargetPos;

            i_target->GetPosition(currentTargetPos.x, currentTargetPos.y, currentTargetPos.z);

            targetRelocation = (currentTargetPos != i_lastTargetPos);
            targetOrientation = (!targetRelocation && !m_targetMoving && !m_targetFaced);
            i_lastTargetPos = currentTargetPos;
        }
    }

    if (m_slot->GetRecomputePosition())
    {
        if (i_target->movespline->Finalized() || !targetRelocation)
            needToRePos = true;
        
        m_slot->GetRecomputePosition() = false;
    }

    // Decide whether it's suitable time to update position or orientation
    if (targetRelocation || needToRePos)
    {
        _setLocation(owner, needToRePos);
    }
}

void FormationMovementGenerator::HandleFinalizedMovement(Unit& /*owner*/)
{

    if (!i_target->movespline->Finalized())
        return;

    // signal that we have finalized the movement
    //m_slot->OnMovementStop();

    i_targetReached = true;
}

void FormationMovementGenerator::_setLocation(Unit& owner, bool needRepos)
{
    PointsArray newPath;
    float speed = -1.f;
    speed = BuildPath(owner, newPath);

    if (speed < 1.0f)
        return;

    _addUnitStateMove(owner);

    Movement::MoveSplineInit init(owner);
    init.MovebyPath(newPath);
    init.SetFacing(i_target->GetOrientation());

    if (needRepos)
        init.SetWalk(true);
    else
    {
        init.SetWalk(EnableWalking());
        init.SetVelocity(speed);
    }

    int32 nextUpdate = init.Launch() - FORMATION_FOLLOWERS_CHECK_OVERRIDE;
    if (nextUpdate < 0)
        nextUpdate = 0;

    i_recheckDistance.Reset(nextUpdate);

    // signal that we have started to move
    //m_slot->OnMovementStart();

    i_targetReached = false;
    i_speedChanged = false;
    m_targetFaced = false;
}

//-----------------------------------------------//
template bool TargetedMovementGeneratorMedium<Unit, ChaseMovementGenerator>::Update(Unit&, const uint32&);
template bool TargetedMovementGeneratorMedium<Unit, FollowMovementGenerator>::Update(Unit&, const uint32&);
template bool TargetedMovementGeneratorMedium<Unit, ChaseMovementGenerator>::IsReachable() const;
template bool TargetedMovementGeneratorMedium<Unit, FollowMovementGenerator>::IsReachable() const;
template bool TargetedMovementGeneratorMedium<Unit, ChaseMovementGenerator>::RequiresNewPosition(Unit& owner, Position pos) const;
template bool TargetedMovementGeneratorMedium<Unit, FollowMovementGenerator>::RequiresNewPosition(Unit& owner, Position pos) const;
