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

#include "MotionGenerators/MotionMaster.h"
#include "Util/CallerAddress.h"
#include "MotionGenerators/PfDebug.h"   // [PFDBG]
#include "MotionGenerators/PlayerNavObs.h"   // [2026-10-19] 跳跃观测
#include "HomeMovementGenerator.h"
#include "IdleMovementGenerator.h"
#include "MotionGenerators/PathMovementGenerator.h"
#include "MotionGenerators/PointMovementGenerator.h"
#include "MotionGenerators/RandomMovementGenerator.h"
#include "MotionGenerators/TargetedMovementGenerator.h"
#include "MotionGenerators/WaypointMovementGenerator.h"
#include "MotionGenerators/WrapperMovementGenerator.h"
#include "Movement/MoveSpline.h"
#include "Movement/MoveSplineInit.h"
#include "Movement/BotGroundMovement.h"
#include "Movement/GroundDropResume.h"
#include "Maps/GridDefines.h"
#include "Maps/Map.h"
#include "AI/CreatureAISelector.h"
#include "Entities/Creature.h"
#include "Entities/CreatureLinkingMgr.h"
#include "Entities/Player.h"
#include "Entities/Pet.h"
#include "Server/DBCStores.h"
#include "Log/Log.h"

#ifdef BUILD_METRICS
 #include "Metric/Metric.h"
#endif

#include <cassert>
#include <cstdlib>

class MotionMaster::KnockbackAirMovement : public EffectMovementGenerator
{
    public:
        KnockbackAirMovement(Movement::MoveSplineInit& spline, uint32 id, G3D::Vector3 const& destination,
            bool fallAtEnd, std::optional<float> supportZ = std::nullopt)
            : EffectMovementGenerator(spline, id), m_destination(destination), m_fallAtEnd(fallAtEnd), m_supportZ(supportZ) {}

        bool Update(Unit& owner, uint32 const& diff) override
        {
            if (EffectMovementGenerator::Update(owner, diff))
                return true;

            m_arrived = owner.movespline->Arrived() && std::abs(owner.GetPositionX() - m_destination.x) < 0.01f &&
                std::abs(owner.GetPositionY() - m_destination.y) < 0.01f &&
                std::abs(owner.GetPositionZ() - m_destination.z) < 0.01f;
            return false;
        }

        void Finalize(Unit& owner) override
        {
            EffectMovementGenerator::Finalize(owner);
            if (m_arrived && m_fallAtEnd)
                owner.GetMotionMaster()->StartFall(ObjectGuid(), 0, true, m_supportZ);
        }

        float DestinationZ() const { return m_supportZ.value_or(m_destination.z); }

    private:
        G3D::Vector3 const m_destination;
        bool const m_fallAtEnd;
        std::optional<float> const m_supportZ;
        bool m_arrived = false;
};

class MotionMaster::KnockbackFallMovement : public FallMovementGenerator
{
    public:
        using FallMovementGenerator::FallMovementGenerator;
};

inline bool isStatic(MovementGenerator* mv)
{
    return (mv == &si_idleMovement);
}

// [PATHCORRUPT-DIAG 2026-10-03] Single funnel for deleting a movement generator.
//
// Cloud core 2026-10-03 10:50:06 (see dev/KNOWN_ISSUES.md): SIGSEGV at address 0x61 because
// Pet::SetDeathState -> Unit::SetDeathState -> MotionMaster::DirectClean -> delete FollowMovementGenerator
// read i_path == 1 (object+0x50) and called PathFinder::~PathFinder() with this == 1.  The generator itself
// was alive and correctly linked - only that one pointer member had been overwritten from outside, i.e. this
// is a stray write (use-after-free class), not a double delete.  The corruption itself has to be found by the
// [PATHCORRUPT] line that TargetedMovementGeneratorMedium::Update emits on the first tick after it happens;
// this guard makes sure the server survives the deletion until then, and records who was being deleted.
void MotionMaster::GuardedDeleteGenerator(MovementGenerator* gen, char const* site)
{
    if (!gen || isStatic(gen))
        return;                                             // static generators are never owned

    uintptr_t const path = reinterpret_cast<uintptr_t>(gen->GetPathPointerForDiag());
    if (path != 0 && path < 0x10000)
    {
        uint32 const topGen = empty() ? 0xFFFFFFFF : uint32(top()->GetMovementGeneratorType());

        sLog.outError("[PATHCORRUPT] site=%s gen=%u genptr=0x%llX path=0x%llX stackTop=%u map=%u owner=%s ownerEntry=%u "
                      "ownerType=%u alive=%d deathState=%u incombat=%d caller=0x%llX base=0x%llX stack=%s",
                      site, uint32(gen->GetMovementGeneratorType()),
                      static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(gen)),
                      static_cast<unsigned long long>(path), topGen,
                      m_owner->GetMapId(), m_owner->GetGuidStr().c_str(), m_owner->GetEntry(),
                      uint32(m_owner->GetTypeId()), m_owner->IsAlive() ? 1 : 0, uint32(m_owner->GetDeathState()),
                      m_owner->IsInCombat() ? 1 : 0,
                      static_cast<unsigned long long>(MANGOS_CALLER_ADDR()),
                      static_cast<unsigned long long>(MANGOS_IMAGE_BASE()),
                      MaNGOS::FormatBacktrace().c_str());

        // The value is not a PathFinder this generator owns, so there is nothing to free: forget it and let
        // the generator rebuild one lazily on its next update.
        gen->ClearPathPointerForDiag();
    }

    delete gen;
}

// Pending cleanup belongs to the currently tracked generator and spline only.
// Use the next MotionMaster clean flag, independent of delayed stack cleanup.
static constexpr uint8 MMCF_STOP_OWNED_BOT = MMCF_RESET << 1;

void MotionMaster::ForgetBotMotion()
{
    m_cleanFlag &= ~MMCF_STOP_OWNED_BOT;
    m_movementOwnership.InvalidateMotion();
    m_ownedGenerator = nullptr;
    m_ownedSpline = 0;
    m_botRequest.clear();
}

void MotionMaster::ResetBotMovement()
{
    ForgetBotMotion();
    m_movementOwnership.Reset();
    m_botStuckAt = 0;
}

void MotionMaster::BeginBotMovementUpdate()
{
    m_botMovementEnabled = true;
    if (m_botMap != m_owner->GetMapId() || m_botInstance != m_owner->GetInstanceId()
        || !m_owner->IsAlive() || (m_owner->IsPlayer() && static_cast<Player*>(m_owner)->IsBeingTeleported()))
        ResetBotMovement();
    m_botMap = m_owner->GetMapId();
    m_botInstance = m_owner->GetInstanceId();
    RefreshBotMotion();
    m_movementOwnership.BeginUpdate();
    // The caller may already have discarded its avoidance state during a stun.
    // RefreshBotMotion above discarded any stop for a superseded route.
    if (m_cleanFlag & MMCF_STOP_OWNED_BOT)
        StopOwnedBotMovement(m_movementOwnership.Active());
    RecoverStalledBotMovement();
}

void MotionMaster::RecoverStalledBotMovement()
{
    // An unfinished bot-owned route is movement intent. Standing at a slot,
    // casting, and native control effects must never count as a stalled route.
    MovementOwner const owner = m_movementOwnership.Active();
    MovementScope scope(*this, owner);
    float x, y, z;
    if (!m_owner->IsAlive() || !m_owner->IsInWorld()
        || (m_owner->IsPlayer() && static_cast<Player*>(m_owner)->IsBeingTeleported())
        || owner == MovementOwner::Native || !m_ownedGenerator || !CanChangeMovement()
        || m_owner->IsNonMeleeSpellCasted(false, false, true)
        || m_owner->movespline->IsFalling() || !GetDestination(x, y, z))
    {
        m_botStuckAt = 0;
        return;
    }
    float const px = m_owner->GetPositionX(), py = m_owner->GetPositionY(), pz = m_owner->GetPositionZ();
    float const gx = x - px, gy = y - py, gz = z - pz;
    if (gx * gx + gy * gy + gz * gz <= 0.25f)
    {
        m_botStuckAt = 0;
        return;
    }
    uint32 const raw = WorldTimer::getMSTime();
    uint32 const now = raw ? raw : 1;
    float const dx = px - m_botStuckX, dy = py - m_botStuckY, dz = pz - m_botStuckZ;
    if (!m_botStuckAt || owner != m_botStuckOwner || dx * dx + dy * dy + dz * dz > 0.25f)
    {
        m_botStuckAt = now;
        m_botStuckX = px;
        m_botStuckY = py;
        m_botStuckZ = pz;
        m_botStuckOwner = owner;
        return;
    }
    if (WorldTimer::getMSTimeDiff(m_botStuckAt, now) < 2000
        || (m_botStuckResetAt && WorldTimer::getMSTimeDiff(m_botStuckResetAt, now) < 10000))
        return;
    m_botStuckResetAt = now;
    sLog.outError("[BOT-MOVE-STUCK] guid=%u map=%u inst=%u pos=%.2f,%.2f,%.2f goal=%.2f,%.2f,%.2f owner=%u type=%u spline=%u moving=%u",
        m_owner->GetGUIDLow(), m_owner->GetMapId(), m_owner->GetInstanceId(), px, py, pz, x, y, z,
        uint32(owner), uint32(GetCurrentMovementGeneratorType()), m_owner->movespline->GetId(), uint32(m_owner->IsMoving()));
    // Drop the broken generator/spline as well as its ownership. The normal AI
    // can submit its route again this update, without changing the coordinates.
    StopOwnedBotMovement(owner);
    ResetBotMovement();
}

void MotionMaster::RefreshBotMotion()
{
    if (m_ownedGenerator && (empty() || top() != m_ownedGenerator
        || m_ownedSpline != m_owner->movespline->GetId()
        || (m_owner->movespline->Finalized() && top()->GetMovementGeneratorType() != FOLLOW_MOTION_TYPE
            && top()->GetMovementGeneratorType() != CHASE_MOTION_TYPE)))
        ForgetBotMotion();
}

bool MotionMaster::CanChangeMovement()
{
    if (!m_botMovementEnabled || m_requestedOwner == MovementOwner::Native) return true;
    if (IsBotMovementLocked()) return false;
    RefreshBotMotion();
    // Core effects and control loss are not bot positioning decisions.
    if (!m_owner->IsInWorld() || (m_owner->IsPlayer() && static_cast<Player*>(m_owner)->IsBeingTeleported())
        || m_owner->hasUnitState(UNIT_STAT_CAN_NOT_MOVE | UNIT_STAT_PROPELLED)) return false;
    if (!empty())
        switch (top()->GetMovementGeneratorType())
        {
            case EFFECT_MOTION_TYPE: case FALL_MOTION_TYPE: case TAXI_MOTION_TYPE:
            case CONFUSED_MOTION_TYPE: case FLEEING_MOTION_TYPE: case TIMED_FLEEING_MOTION_TYPE:
                return false;
            default: break;
        }
    return m_movementOwnership.MaySubmit(m_requestedOwner);
}

bool MotionMaster::OwnsBotMovement(MovementOwner owner)
{
    RefreshBotMotion();
    return m_movementOwnership.Owns(owner);
}

bool MotionMaster::ReserveBotMovement(MovementOwner owner)
{
    MovementScope scope(*this, owner);
    return CanChangeMovement() && m_movementOwnership.Reserve(owner);
}

bool MotionMaster::HoldBotPosition(MovementOwner owner)
{
    MovementScope scope(*this, owner);
    if (!CanChangeMovement()) return false;
    if (m_ownedGenerator)
    {
        m_owner->InterruptMoving(true);
        Clear(false, true);
        MoveIdle();
    }
    return m_movementOwnership.Reserve(owner);
}

void MotionMaster::StopOwnedBotMovement(MovementOwner owner)
{
    MovementScope scope(*this, owner);
    if (OwnsBotMovement(owner))
    {
        if (!CanChangeMovement())
        {
            m_cleanFlag |= MMCF_STOP_OWNED_BOT;
            return;
        }
        m_owner->InterruptMoving(true);
        Clear(false, true);
        MoveIdle();
    }
    m_movementOwnership.Release(owner);
}

void MotionMaster::AdoptBotSpline()
{
    if (!m_botMovementEnabled || m_requestedOwner == MovementOwner::Native
        || empty() || m_owner->movespline->Finalized()) return;
    m_cleanFlag &= ~MMCF_STOP_OWNED_BOT;
    m_ownedGenerator = top();
    m_ownedSpline = m_owner->movespline->GetId();
    m_movementOwnership.Commit(m_requestedOwner);
}

bool MotionMaster::ContinueBotRequest(std::vector<float> const& request)
{
    if (!m_botMovementEnabled || m_requestedOwner == MovementOwner::Native
        || !CanChangeMovement() || !OwnsBotMovement(m_requestedOwner)) return false;
    if (m_botRequest == request) return true;
    // Paths are revalidated before submission; a changing current-position prefix
    // alone is not a new intent. Keep the already-running route to the same end.
    if (request.size() >= 11 && m_botRequest.size() >= 11
        && request[0] == float(PATH_MOTION_TYPE) && m_botRequest[0] == request[0]
        && std::equal(request.begin(), request.begin() + 5, m_botRequest.begin())
        && request.size() <= m_botRequest.size()
        && std::equal(request.begin() + 8, request.end(),
            m_botRequest.end() - (request.size() - 8))) return true;
    return false;
}

void MotionMaster::RecordBotRequest(std::vector<float> request)
{
    if (m_botMovementEnabled && OwnsBotMovement(m_requestedOwner)) m_botRequest = std::move(request);
}

void MotionMaster::Initialize()
{
    MovementScope native(*this, MovementOwner::Native);
    ResetBotMovement();
#ifdef BUILD_METRICS
    metric::duration<std::chrono::microseconds> meas("motionmaster.initialize", {
        { "entry", std::to_string(m_owner->GetEntry()) },
        { "guid", std::to_string(m_owner->GetGUIDLow()) },
        { "unit_type", std::to_string(m_owner->GetGUIDHigh()) },
        { "map_id", std::to_string(m_owner->GetMapId()) },
        { "instance_id", std::to_string(m_owner->GetInstanceId()) }
    }, 1000);
#endif
    // [DOOR-DIAG 2026-10-03] This is the ONLY path that (re)installs the default movement generator of a
    // creature (random wander / waypoints). Doing that for a non-alive creature is what the "corpse with
    // RANDOM_MOTION_TYPE" report showed (2026-10-02 [DOOR] move-while-dead, movegen=1), so name the
    // caller here - `caller` resolves against the linker map (Util/CallerAddress.h).
    // Filter: only a CORPSE (client-visible body) is suspicious.  A creature that is merely DEAD
    // (respawn pending, despawned/invisible) is deliberately loaded with an armed AI and default motion
    // by Creature::LoadFromDB -> Creature::AIM_Initialize -> here, which is normal upstream behaviour and
    // would otherwise print one line per killed creature at every grid load (2026-10-03: the very first
    // run of this hook caught exactly that path, stack = LoadFromDB <- ObjectGridLoader <- EnsureGridLoaded).
    if (!m_owner->IsAlive() && m_owner->GetTypeId() == TYPEID_UNIT && m_owner->GetMap() &&
        !static_cast<Creature*>(m_owner)->IsDespawned())
    {
        m_owner->GetMap()->ReportCorpseDriver(static_cast<Creature*>(m_owner), "mm-initialize",
                                              MANGOS_CALLER_ADDR());
    }

    // stop current move
    m_owner->StopMoving();

    // clear ALL movement generators (including default)
    Clear(false, true);

    // set new default movement generator
    if (m_owner->IsCreature() && !m_owner->hasUnitState(UNIT_STAT_POSSESSED))
    {
        auto creature = static_cast<Creature*>(m_owner);
        m_currentPathId = m_defaultPathId;
        MovementGenerator* movement = FactorySelector::selectMovementGenerator(creature);
        push(movement == nullptr ? &si_idleMovement : movement);
        top()->Initialize(*m_owner);

        if (top()->GetMovementGeneratorType() == WAYPOINT_MOTION_TYPE || top()->GetMovementGeneratorType() == LINEAR_WP_MOTION_TYPE)
        {
            // check if creature is part of formation and use waypoint path as path origin
            WaypointPathOrigin pathOrigin = WaypointPathOrigin::PATH_NO_PATH;
            auto creatureGroup = creature->GetCreatureGroup();
            if (creatureGroup && creatureGroup->GetFormationData() && creatureGroup->GetGroupEntry().GetFormationSlotId(m_owner->GetDbGuid()) == 0)
            {
                m_currentPathId = creatureGroup->GetFormationData()->GetFormationEntry().MovementIdOrWander;
                pathOrigin = WaypointPathOrigin::PATH_FROM_WAYPOINT_PATH;
            }

            (static_cast<WaypointMovementGenerator<Creature>*>(top()))->InitializeWaypointPath(*creature, m_currentPathId, pathOrigin, 0);
        }
    }
    else
        push(&si_idleMovement);
}

MotionMaster::~MotionMaster()
{
    // just deallocate movement generator, but do not Finalize since it may access to already deallocated owner's memory
    while (!empty())
    {
        MovementGenerator* m = top();
        pop();
        GuardedDeleteGenerator(m, "dtor");                  // no Finalize: owner memory may already be gone
    }
}

bool MotionMaster::ApplyBotMovementLock()
{
    if (!m_botMovementEnabled) return false;
    bool const locked = IsBotMovementLocked();
    if (locked != m_botLockObserved)
    {
        m_botLockObserved = locked;
        sLog.outError("[BOT-MOVE-LOCK] guid=%u map=%u inst=%u locked=%u x=%.3f y=%.3f z=%.3f",
            m_owner->GetGUIDLow(), m_owner->GetMapId(), m_owner->GetInstanceId(), uint32(locked),
            m_owner->GetPositionX(), m_owner->GetPositionY(), m_owner->GetPositionZ());
    }
    if (locked && !empty())
    {
        MovementScope native(*this, MovementOwner::Native);
        RefreshBotMotion();
        MovementGeneratorType const type = top()->GetMovementGeneratorType();
        bool const forced = m_ownedGenerator != top() && (type == EFFECT_MOTION_TYPE || type == FALL_MOTION_TYPE
            || type == TAXI_MOTION_TYPE || type == CONFUSED_MOTION_TYPE
            || type == FLEEING_MOTION_TYPE || type == TIMED_FLEEING_MOTION_TYPE
            || m_owner->hasUnitState(UNIT_STAT_PROPELLED));
        if (!forced)
        {
            if (m_owner->IsMoving() || !m_owner->movespline->Finalized())
                m_owner->InterruptMoving(true);
            if (type != IDLE_MOTION_TYPE) { Clear(false, true); MoveIdle(); }
            m_owner->clearUnitState(UNIT_STAT_CHASE | UNIT_STAT_FOLLOW | UNIT_STAT_CHASE_MOVE | UNIT_STAT_FOLLOW_MOVE);
            return true;
        }
    }
    return false;
}

void MotionMaster::UpdateMotion(uint32 diff)
{
    MovementScope native(*this, MovementOwner::Native);
    RefreshBotMotion();
    if (m_owner->hasUnitState(UNIT_STAT_CAN_NOT_MOVE)
        && !(m_owner->movespline->Finalized() && IsBotKnockback()))
        return;

    // Before a generator can replace the completed prefix, recheck the
    // landing against current collision and use the ordinary fall generator.
    if (m_owner->movespline->GetTerminationReason() == Movement::MoveSpline::TerminationReason::PrefixEnd &&
        m_owner->movespline->HasNavmeshPath() && Movement::GroundBotMaySettle(*m_owner) &&
        !m_owner->IsNonMeleeSpellCasted(false))
    {
        float floor;
        float const z = m_owner->GetPositionZ();
        if (Movement::GroundBotFloorZ(*m_owner, m_owner->GetPositionX(), m_owner->GetPositionY(), z, 2.f, floor) &&
            Movement::GroundPrefixDrop(*m_owner, z, floor))
        {
            uint32 const prefix = m_owner->movespline->GetId();
            bool const direct = GetCurrentMovementGeneratorType() == IDLE_MOTION_TYPE;
            if (MoveFall())
            {
                // Point generators already replan through Reset on landing.
                if (direct && m_owner->movespline->IsFalling())
                    Movement::GroundDropResume::BindFall(*m_owner, prefix);
                return;
            }
        }
    }

    // [DOOR-DIAG] 2026-10-02: a non-alive creature should sit on its idle generator (set by
    // Unit::SetDeathState -> MoveIdle). Anything else means a path started movement on a corpse.
    // [DIAG 2026-10-03] FALL_MOTION_TYPE is whitelisted: Unit::SetDeathState itself calls MoveFall() so a
    // creature killed in mid-air drops to the ground (observed 2026-10-03 01:38 on guid 5300854, entry
    // 25063: mm-mutate newgen=18 came from Unit::SetDeathState, and this hook then reported the完全正常的
    // fall every tick).  Only generators that can not belong to a corpse are worth a line.
    if (!m_owner->IsAlive() && m_owner->GetTypeId() == TYPEID_UNIT && m_owner->GetMap() &&
        top()->GetMovementGeneratorType() != IDLE_MOTION_TYPE &&
        top()->GetMovementGeneratorType() != FALL_MOTION_TYPE)
    {
        m_owner->GetMap()->ReportCorpseDriver(static_cast<Creature*>(m_owner), "move-while-dead",
                                              MANGOS_CALLER_ADDR());
    }
#ifdef BUILD_METRICS
    metric::duration<std::chrono::microseconds> meas("motionmaster.updatemotion", {
        { "entry", std::to_string(m_owner->GetEntry()) },
        { "guid", std::to_string(m_owner->GetGUIDLow()) },
        { "unit_type", std::to_string(m_owner->GetGUIDHigh()) },
        { "map_id", std::to_string(m_owner->GetMapId()) },
        { "instance_id", std::to_string(m_owner->GetInstanceId()) }
    }, 1000);
#endif

    MANGOS_ASSERT(!empty());
    m_cleanFlag |= MMCF_UPDATE;

    if (!top()->Update(*m_owner, diff))
    {
        m_cleanFlag &= ~MMCF_UPDATE;
        MovementExpired();
    }
    else
        m_cleanFlag &= ~MMCF_UPDATE;

    if (m_expList)
    {
        for (auto mg : *m_expList)
            GuardedDeleteGenerator(mg, "update-expire");

        delete m_expList;
        m_expList = nullptr;

        if (empty())
            Initialize();

        if (m_cleanFlag & MMCF_RESET)
        {
            top()->Reset(*m_owner);
            m_cleanFlag &= ~MMCF_RESET;
        }
    }
    if (m_ownedGenerator && !empty() && top() == m_ownedGenerator)
    {
        // A generator can renew its spline in place. A deferred stop was
        // requested for the old spline, never for the replacement.
        if (m_ownedSpline != m_owner->movespline->GetId())
            m_cleanFlag &= ~MMCF_STOP_OWNED_BOT;
        m_ownedSpline = m_owner->movespline->GetId();
    }
    RefreshBotMotion();
}

void MotionMaster::DirectClean(bool reset, bool all)
{
    while (all ? !empty() : size() > 1)
    {
        MovementGenerator* curr = top();
        pop();
        curr->Finalize(*m_owner);

        GuardedDeleteGenerator(curr, "direct-clean");
    }

    if (!all && reset)
    {
        MANGOS_ASSERT(!empty());
        top()->Reset(*m_owner);
    }
}

void MotionMaster::DelayedClean(bool reset, bool all)
{
    if (reset)
        m_cleanFlag |= MMCF_RESET;
    else
        m_cleanFlag &= ~MMCF_RESET;

    if (empty() || (!all && size() == 1))
        return;

    if (!m_expList)
        m_expList = new ExpireList();

    while (all ? !empty() : size() > 1)
    {
        MovementGenerator* curr = top();
        pop();
        curr->Finalize(*m_owner);

        if (!isStatic(curr))
            m_expList->push_back(curr);
    }
}

void MotionMaster::DirectExpire(bool reset)
{
    if (empty() || size() == 1)
        return;

    MovementGenerator* curr = top();
    bool onlyRemoveOne = false; // this is an ugly hack and is indicative of a need for a rework
    if (curr->GetMovementGeneratorType() == EFFECT_MOTION_TYPE)
        onlyRemoveOne = true;
    pop();

    // also drop stored under top() targeted motions
    if (!onlyRemoveOne)
    {
        while (!empty() && (top()->IsRemovedOnExpire()))
        {
            MovementGenerator* temp = top();
            pop();
            temp->Finalize(*m_owner);
            GuardedDeleteGenerator(temp, "direct-expire");
        }
    }

    // Store current top MMGen, as Finalize might push a new MMGen
    MovementGenerator* nowTop = empty() ? nullptr : top();
    // it can add another motions instead
    curr->Finalize(*m_owner);

    GuardedDeleteGenerator(curr, "direct-expire");

    if (empty())
        Initialize();

    // Prevent reseting possible new pushed MMGen
    if (reset && top() == nowTop)
        top()->Reset(*m_owner);
}

void MotionMaster::DelayedExpire(bool reset)
{
    if (reset)
        m_cleanFlag |= MMCF_RESET;
    else
        m_cleanFlag &= ~MMCF_RESET;

    if (empty() || size() == 1)
        return;

    MovementGenerator* curr = top();
    pop();

    if (!m_expList)
        m_expList = new ExpireList();

    // also drop stored under top() targeted motions
    while (!empty() && (top()->IsRemovedOnExpire()))
    {
        MovementGenerator* temp = top();
        pop();
        temp ->Finalize(*m_owner);
        m_expList->push_back(temp);
    }

    curr->Finalize(*m_owner);

    if (!isStatic(curr))
        m_expList->push_back(curr);
}

void MotionMaster::MoveIdle()
{
    if (!CanChangeMovement()) return;
    if (empty() || !isStatic(top()))
        push(&si_idleMovement);
}

void MotionMaster::MoveRandomAroundPoint(float x, float y, float z, float radius, float verticalZ, uint32 timer, bool walk)
{
    if (m_owner->GetTypeId() == TYPEID_PLAYER)
    {
        sLog.outError("%s attempt to move random.", m_owner->GetGuidStr().c_str());
    }
    else
    {
        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s move random.", m_owner->GetGuidStr().c_str());
        if (timer)
            Mutate(new TimedWanderMovementGenerator(*m_owner, timer, x, y, z, radius, verticalZ, walk));
        else
            Mutate(new WanderMovementGenerator(*m_owner, x, y, z, radius, verticalZ, walk));
    }
}

void MotionMaster::MoveTargetedHome(bool runHome, bool evade)
{
    if (m_owner->hasUnitState(UNIT_STAT_LOST_CONTROL))
        return;

    Clear(false);

    if (m_owner->GetTypeId() == TYPEID_UNIT)
    {
        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s targeted home", m_owner->GetGuidStr().c_str());
        Mutate(new HomeMovementGenerator<Creature>(runHome, evade));
    }
    else
        sLog.outError("%s attempt targeted home", m_owner->GetGuidStr().c_str());
}

void MotionMaster::MoveConfused()
{
    MovementScope native(*this, MovementOwner::Native);
    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s move confused", m_owner->GetGuidStr().c_str());

    Mutate(new ConfusedMovementGenerator(*m_owner));
}

void MotionMaster::MoveChase(Unit* target, float dist, float angle, bool moveFurther, bool walk, bool combat, bool delayed)
{
    if (!CanChangeMovement()) return;
    // ignore movement request if target not exist
    if (!target)
        return;

    if (GetCurrentMovementGeneratorType() == CHASE_MOTION_TYPE)
    {
        auto gen = (ChaseMovementGenerator*)top();
        // Opening and combat chases have different native-victim requirements.
        if (gen->IsCombat() == combat)
        {
            gen->SetOffsetAndAngle(dist, angle, moveFurther);
            gen->SetNewTarget(*target);
            AdoptBotSpline();
            if (delayed)
                gen->AddDelay();
            return;
        }
    }

    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s chase to %s", m_owner->GetGuidStr().c_str(), target->GetGuidStr().c_str());

    Mutate(new ChaseMovementGenerator(*target, dist, angle, moveFurther, walk, combat));
}

void MotionMaster::DistanceYourself(float dist)
{
    if (!CanChangeMovement()) return;
    if (GetCurrentMovementGeneratorType() == CHASE_MOTION_TYPE)
    {
        auto gen = (ChaseMovementGenerator*)top();
        gen->DistanceYourself(*m_owner, dist);
        return;
    }
}

void MotionMaster::MoveFollow(Unit* target, float dist, float angle, bool asMain/* = false*/, bool alwaysBoost/* = false*/)
{
    if (!CanChangeMovement() || m_owner->hasUnitState(UNIT_STAT_LOST_CONTROL)) return;
    bool const botRequest = m_botMovementEnabled && m_requestedOwner != MovementOwner::Native;
    if (botRequest && !target) return;
    std::vector<float> request;
    if (botRequest)
    {
        uint64 const guid = target->GetObjectGuid().GetRawValue();
        request = {float(FOLLOW_MOTION_TYPE), float(guid & 0xffff), float((guid >> 16) & 0xffff),
            float((guid >> 32) & 0xffff), float(guid >> 48), dist, angle, float(asMain), float(alwaysBoost)};
        if (ContinueBotRequest(request)) return;
    }
    else
    {
        if (asMain) Clear(false, true);
        else Clear(!empty());
    }
    if (!target) return;
    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s follow to %s", m_owner->GetGuidStr().c_str(), target->GetGuidStr().c_str());
    Mutate(new FollowMovementGenerator(*target, dist, angle, asMain,
        (m_owner->IsPlayer() && !m_owner->HasFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_PLAYER_CONTROLLED)), alwaysBoost));
    if (botRequest) RecordBotRequest(std::move(request));
}

void MotionMaster::MoveInFormation(FormationSlotDataSPtr& sData, bool asMain /*= false*/)
{
    if (!CanChangeMovement()) return;
    if (m_owner->hasUnitState(UNIT_STAT_LOST_CONTROL))
        return;

    if (!m_botMovementEnabled || m_requestedOwner == MovementOwner::Native)
    {
        if (asMain) Clear(false, true);
        else Clear(!empty());
    }

    auto master = sData->GetMaster();
    // ignore movement request if target not exist
    if (!sData->GetOwner() || !master)
        return;

    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s is in formation with %s", m_owner->GetGuidStr().c_str(), master->GetGuidStr().c_str());
    //sLog.outString("%s is in formation with %s", m_owner->GetGuidStr().c_str(), master->GetGuidStr().c_str());

    Mutate(new FormationMovementGenerator(sData, asMain));
}

void MotionMaster::MoveStay(float x, float y, float z, float o, bool asMain)
{
    if (!CanChangeMovement()) return;
    if (m_owner->hasUnitState(UNIT_STAT_LOST_CONTROL))
        return;

    if (!m_botMovementEnabled || m_requestedOwner == MovementOwner::Native)
    {
        if (asMain) Clear(false, true);
        else Clear(!empty());
    }

    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s stays at position (X: %f Y: %f Z: %f)", m_owner->GetGuidStr().c_str(), x, y, z);

    Mutate(new StayMovementGenerator(x, y, z, o));
}

void MotionMaster::MovePoint(uint32 id, Position const& position, ForcedMovement forcedMovement/* = FORCED_MOVEMENT_NONE*/, float speed/* = 0.f*/, bool generatePath/* = true*/, ObjectGuid guid/* = ObjectGuid()*/, uint32 relayId/* = 0*/)
{
    if (!CanChangeMovement()) return;
    bool const botRequest = m_botMovementEnabled && m_requestedOwner != MovementOwner::Native;
    uint32 const now = WorldTimer::getMSTime();
    if (m_botMovementEnabled && m_hasRejectedPoint
        && m_rejectedPointMap == m_owner->GetMapId() && m_rejectedPointInstance == m_owner->GetInstanceId()
        && m_rejectedPointX == position.x && m_rejectedPointY == position.y && m_rejectedPointZ == position.z
        && uint32(now - m_rejectedPointTime) < 1000)
        return;

    std::vector<float> request;
    if (botRequest)
    {
        request = {float(POINT_MOTION_TYPE), float(id & 0xffff), float(id >> 16),
            position.x, position.y, position.z, position.o, float(forcedMovement), speed, float(generatePath),
            float(relayId & 0xffff), float(relayId >> 16),
            float(guid.GetRawValue() & 0xffff), float((guid.GetRawValue() >> 16) & 0xffff),
            float((guid.GetRawValue() >> 32) & 0xffff), float(guid.GetRawValue() >> 48)};
        if (ContinueBotRequest(request)) return;
    }

    // [MOVETO-FLOOR-GUARD] Validate before allocating a generator or planning a path.
    // Native creature relays retain their floor correction (e.g. marker entries
    // 19421/19437 spawned at z=0); bots reject underground planner destinations.
    Position dest = position;
    if (m_owner->IsInWorld())
    {
        float const floorZ = m_owner->GetMap()->GetHeight(position.x, position.y, position.z);
        if (floorZ > INVALID_HEIGHT && position.z - floorZ < -5.0f)
        {
            // Bot planners must supply a valid destination. Clamping hides the
            // bad intent: the next AI tick resubmits it and replaces the path.
            if (m_botMovementEnabled)
            {
                if (!m_hasRejectedPoint || m_rejectedPointMap != m_owner->GetMapId()
                    || m_rejectedPointInstance != m_owner->GetInstanceId()
                    || uint32(now - m_rejectedPointLogTime) >= 10000)
                {
                    sLog.outError("[MOVETO-BELOWFLOOR] %s entry=%u MovePoint id=%u dest(%.2f,%.2f,%.2f) floor=%.2f diff=%+.2f movegen=%u target=%s relay=%u -> rejected bot destination",
                                  m_owner->GetGuidStr().c_str(), m_owner->GetEntry(), id,
                                  position.x, position.y, position.z, floorZ, position.z - floorZ,
                                  uint32(GetCurrentMovementGeneratorType()), guid.GetString().c_str(), relayId);
                    m_rejectedPointLogTime = now;
                }
                m_hasRejectedPoint = true;
                m_rejectedPointX = position.x;
                m_rejectedPointY = position.y;
                m_rejectedPointZ = position.z;
                m_rejectedPointMap = m_owner->GetMapId();
                m_rejectedPointInstance = m_owner->GetInstanceId();
                m_rejectedPointTime = now;
                return;
            }
            sLog.outError("[MOVETO-BELOWFLOOR] %s entry=%u MovePoint id=%u dest(%.2f,%.2f,%.2f) floor=%.2f diff=%+.2f movegen=%u target=%s relay=%u -> z clamped to floor",
                          m_owner->GetGuidStr().c_str(), m_owner->GetEntry(), id,
                          position.x, position.y, position.z, floorZ, position.z - floorZ,
                          uint32(GetCurrentMovementGeneratorType()), guid.GetString().c_str(), relayId);
            dest.z = floorZ;
        }
        PFDBG_MSG(m_owner, "MovePoint id=%u dest(%.2f,%.2f,%.2f) floor=%.2f diff=%+.2f movegen=%u target=%s relay=%u",
                  id, position.x, position.y, position.z, floorZ, position.z - floorZ,
                  uint32(GetCurrentMovementGeneratorType()), guid.GetString().c_str(), relayId);
    }

    if (!botRequest)
    {
        Mutate(new PointMovementGenerator(id, dest.x, dest.y, dest.z, dest.o, generatePath, forcedMovement, speed, guid, relayId));
        return;
    }
    Mutate(new PointMovementGenerator(id, dest.x, dest.y, dest.z, dest.o, generatePath, forcedMovement, speed, guid, relayId));
    RecordBotRequest(std::move(request));
}

void MotionMaster::MovePoint(uint32 id, float x, float y, float z, ForcedMovement forcedMovement/* = FORCED_MOVEMENT_NONE*/, bool generatePath/* = true*/)
{
    return MovePoint(id, Position(x, y, z, 0.f), forcedMovement, 0.f, generatePath);
}

void MotionMaster::MovePointTOL(uint32 id, float x, float y, float z, bool takeOff, ForcedMovement forcedMovement/* = FORCED_MOVEMENT_NONE*/)
{
    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s targeted point for %s (Id: %u X: %f Y: %f Z: %f)", m_owner->GetGuidStr().c_str(), takeOff ? "liftoff" : "landing", id, x, y, z);
    Mutate(new PointTOLMovementGenerator(id, x, y, z, takeOff, forcedMovement));
}

void MotionMaster::MovePath(std::vector<G3D::Vector3>& path, ForcedMovement forcedMovement, bool flying, bool cyclic)
{
    return MovePath(path, 0, forcedMovement, flying, cyclic);
}

void MotionMaster::MovePath(std::vector<G3D::Vector3>& path, float o, ForcedMovement forcedMovement, bool flying, bool cyclic)
{
    if (path.empty())
        return;

    const auto& dest = path.back();
    const float x = dest.x, y = dest.y, z = dest.z;

    if (o != 0.f)
        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s follows a pre-calculated path to X: %f Y: %f Z: %f O: %f", m_owner->GetGuidStr().c_str(), x, y, z, o);
    else
        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s follows a pre-calculated path to X: %f Y: %f Z: %f", m_owner->GetGuidStr().c_str(), x, y, z);

    if (!m_botMovementEnabled || m_requestedOwner == MovementOwner::Native)
    {
        Mutate(new FixedPathMovementGenerator(path, o, forcedMovement, flying, 0.0f, 0, cyclic));
        return;
    }
    std::vector<float> request = {float(PATH_MOTION_TYPE), o, float(forcedMovement), float(flying), float(cyclic)};
    for (auto const& point : path)
    {
        request.push_back(point.x); request.push_back(point.y); request.push_back(point.z);
    }
    auto trace = [&](char const* stage)
    {
        static bool const enabled = []
        {
            char const* value = std::getenv("PB_PULL_ADMISSION_TRACE");
            return value && value[0] == '1' && value[1] == '\0';
        }();
        if (!enabled || m_owner->GetMapId() != 568 || !m_owner->IsPlayer()) return;
        sLog.outString("[BOT-PATH] tick=%u map=%u inst=%u guid=%u stage=%s owner=%u points=%zu final=%u",
            WorldTimer::getMSTime(), m_owner->GetMapId(), m_owner->GetInstanceId(), m_owner->GetGUIDLow(), stage,
            uint32(m_requestedOwner), path.size(), m_owner->movespline->Finalized() ? 1u : 0u);
    };
    if (!CanChangeMovement()) { trace("movement-owner-rejected"); return; }
    if (ContinueBotRequest(request)) { trace("continued"); return; }
    trace("mutate");
    Mutate(new FixedPathMovementGenerator(path, o, forcedMovement, flying, 0.0f, 0, cyclic));
    trace("mutated");
    RecordBotRequest(std::move(request));
}

void MotionMaster::MovePath(int32 pathId, WaypointPathOrigin wpOrigin /*= PATH_NO_PATH*/, ForcedMovement forcedMovement, bool flying, float speed, bool cyclic, ObjectGuid guid/* = ObjectGuid()*/)
{
    m_currentPathId = pathId;
    Mutate(new FixedPathMovementGenerator(*m_owner, pathId, wpOrigin, forcedMovement, flying, speed, 0, cyclic, guid));
}

void MotionMaster::MoveRetreat(float x, float y, float z, float o, uint32 delay)
{
    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s retreats for assistance (X: %f Y: %f Z: %f)", m_owner->GetGuidStr().c_str(), x, y, z);
    Mutate(new RetreatMovementGenerator(x, y, z, o, delay));
}

void MotionMaster::MoveFleeing(Unit* source, uint32 time)
{
    MovementScope native(*this, MovementOwner::Native);
    if (!source)
        return;

    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s flee from %s", m_owner->GetGuidStr().c_str(), source->GetGuidStr().c_str());

    if (time)
        Mutate(new PanicMovementGenerator(*source, time));
    else
        Mutate(new FleeingMovementGenerator(*source));
}

void MotionMaster::MoveWaypoint(uint32 pathId /*= 0*/, uint32 source /*= 0*/, uint32 initialDelay /*= 0*/, uint32 overwriteEntry /*= 0*/, ForcedMovement forcedMovement /*= FORCED_MOVEMENT_NONE*/, ObjectGuid guid /*= ObjectGuid()*/)
{
    if (m_owner->GetTypeId() == TYPEID_UNIT)
    {
        if (GetCurrentMovementGeneratorType() == WAYPOINT_MOTION_TYPE)
        {
            sLog.outError("%s attempt to MoveWaypoint() but is already using waypoint", m_owner->GetGuidStr().c_str());
            return;
        }

        Creature* creature = (Creature*)m_owner;
        m_currentPathId = pathId;

        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s start MoveWaypoint()", m_owner->GetGuidStr().c_str());
        WaypointMovementGenerator<Creature>* newWPMMgen = new WaypointMovementGenerator<Creature>(*creature);
        newWPMMgen->SetForcedMovement(forcedMovement);
        newWPMMgen->SetGuid(guid);
        Mutate(newWPMMgen);
        newWPMMgen->InitializeWaypointPath(*creature, pathId, (WaypointPathOrigin)source, initialDelay, overwriteEntry);
    }
    else
    {
        sLog.outError("Non-creature %s attempt to MoveWaypoint()", m_owner->GetGuidStr().c_str());
    }
}

void MotionMaster::MoveLinearWP(uint32 pathId /*= 0*/, uint32 source /*= 0*/, uint32 initialDelay /*= 0*/, uint32 overwriteEntry /*= 0*/, ForcedMovement forcedMovement /*= FORCED_MOVEMENT_NONE*/, ObjectGuid guid /*= ObjectGuid()*/)
{
    if (m_owner->GetTypeId() == TYPEID_UNIT)
    {
        if (GetCurrentMovementGeneratorType() == LINEAR_WP_MOTION_TYPE)
        {
            sLog.outError("%s attempt to MoveWaypoint() but is already using waypoint", m_owner->GetGuidStr().c_str());
            return;
        }

        Creature* creature = (Creature*)m_owner;
        m_currentPathId = pathId;

        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s start MoveWaypoint()", m_owner->GetGuidStr().c_str());
        LinearWPMovementGenerator<Creature>* newWPMMgen = new LinearWPMovementGenerator<Creature>(*creature);
        newWPMMgen->SetForcedMovement(forcedMovement);
        newWPMMgen->SetGuid(guid);
        Mutate(newWPMMgen);
        newWPMMgen->InitializeWaypointPath(*creature, pathId, (WaypointPathOrigin)source, initialDelay, overwriteEntry);
    }
    else
    {
        sLog.outError("Non-creature %s attempt to MoveLinearWP()", m_owner->GetGuidStr().c_str());
    }
}

void MotionMaster::MoveTaxi()
{
    MovementScope native(*this, MovementOwner::Native);
    if (m_owner->GetTypeId() == TYPEID_UNIT)
    {
        sLog.outError("%s can't be in taxi flight", m_owner->GetGuidStr().c_str());
        return;
    }

    if (GetCurrentMovementGeneratorType() == TAXI_MOTION_TYPE)
    {
        static_cast<TaxiMovementGenerator*>(top())->Resume(*m_owner);
        return;
    }

    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s is now in taxi flight", m_owner->GetGuidStr().c_str());

    Mutate(new TaxiMovementGenerator());
}

void MotionMaster::MoveDistract(uint32 timer)
{
    DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "%s distracted (timer: %u)", m_owner->GetGuidStr().c_str(), timer);
    DistractMovementGenerator* mgen = new DistractMovementGenerator(timer);
    Mutate(mgen);
}

// [2026-10-19] 跳跃/跃迁：TBC 分支只有声明没有实现（MoveJump/MoveJumpFacing），
//   这里补一个最小实现：沿直线（不寻路）以 fall 样条移动到落点。
//   用途：路线跳点（DungeonRoute.h → TryRouteLink）、bot 跟随主人跳下楼层。
void MotionMaster::MoveJump(float x, float y, float z, float horizontalSpeed, float max_height, uint32 id,
    bool fallingSpline)
{
    if (!CanChangeMovement()) return;
    (void)max_height;   // 该分支 MoveSplineInit 没有 parabolic 参数，先按"下落样条"处理

    // [2026-10-19 站长口径] bot 的服务端跳跃也记一份样本（is_bot=1；真人走客户端包）
    navobs::OnServerJump(m_owner, m_owner->GetPositionX(), m_owner->GetPositionY(), m_owner->GetPositionZ(), x, y, z);

    if (m_owner->hasUnitState(UNIT_STAT_NO_FREE_MOVE))
        return;

    Movement::MoveSplineInit init(*m_owner);
    init.SetWalk(false);
    init.SetVelocity(horizontalSpeed > 0.1f ? horizontalSpeed : 8.0f);
    init.MoveTo(x, y, z, false);   // 跳跃走直线，不生成寻路
    if (fallingSpline)
    {
        init.SetFall();
        Mutate(new EffectMovementGenerator(init, id, false));
    }
    else
        Mutate(new KnockbackAirMovement(init, id, G3D::Vector3(x, y, z), true));
}

bool MotionMaster::IsBotKnockback() const
{
    if (empty())
        return false;
    if (top()->GetMovementGeneratorType() == EFFECT_MOTION_TYPE)
        return dynamic_cast<KnockbackAirMovement const*>(top()) != nullptr;
    return top()->GetMovementGeneratorType() == FALL_MOTION_TYPE
        && dynamic_cast<KnockbackFallMovement const*>(top()) != nullptr;
}

bool MotionMaster::MoveBotKnockback(std::vector<G3D::Vector3> const& trajectory, float horizontalSpeed,
    std::optional<float> supportZ, std::vector<int32> const& times)
{
    if (trajectory.size() < 2 || m_owner->hasUnitState(UNIT_STAT_NO_FREE_MOVE))
        return false;

    // Use the collision-tested segments as the TBC movement spline.
    float distance = 0.f;
    for (size_t index = 1; index < trajectory.size(); ++index)
        distance += (trajectory[index] - trajectory[index - 1]).length();
    auto const delta = trajectory.back() - trajectory.front();
    float const horizontal = std::hypot(delta.x, delta.y);
    if (distance < 0.01f || (times.empty() ? horizontal < 0.001f : times.back() <= 0))
        return false;

    MovementScope native(*this, MovementOwner::Native);
    if (IsBotKnockback())
        MovementExpired(false);
    G3D::Vector3 const& endpoint = trajectory.back();
    navobs::OnServerJump(m_owner, trajectory.front().x, trajectory.front().y, trajectory.front().z,
        endpoint.x, endpoint.y, supportZ.value_or(endpoint.z));
    Movement::MoveSplineInit init(*m_owner);
    init.SetWalk(false);
    if (!times.empty())
    {
        init.SetNativeMovement();
        init.SetKnockbackTimes(times);
        // Nominal speed for spline metadata only. Samples own the clock.
        init.SetVelocity(distance * 1000.f / times.back());
    }
    else
        init.SetVelocity(horizontalSpeed * distance / horizontal);
    init.MovebyPath(trajectory, Movement::PathOrigin::Knockback, true);
    bool const fallAtEnd = !supportZ || *supportZ < endpoint.z;
    Mutate(new KnockbackAirMovement(init, EVENT_JUMP, endpoint, fallAtEnd, supportZ));
    return !m_owner->movespline->Finalized();
}

void MotionMaster::MoveCharge(float x, float y, float z, float speed, uint32 id/* = EVENT_CHARGE*/)
{
    MovementScope native(*this, MovementOwner::Native);
    if (m_owner->hasUnitState(UNIT_STAT_NO_FREE_MOVE))
        return;

    Movement::MoveSplineInit init(*m_owner);
    init.SetWalk(false);
    init.SetVelocity(speed);
    // navmesh charge: PathFinder snaps every point (incl. the endpoint) to the    // walkable surface, so a charge never leaves the creature stuck floating in
    // the air / inside a wall after clipping through geometry (straight-line
    // charge was tried and removed 2026-08-24 for that reason).
    init.MoveTo(x, y, z, true);

    Mutate(new EffectMovementGenerator(init, id, false));
}

void MotionMaster::MoveCharge(Unit& target, float speed, uint32 id/* = EVENT_CHARGE*/)
{
    MovementScope native(*this, MovementOwner::Native);
    if (m_owner->hasUnitState(UNIT_STAT_NO_FREE_MOVE))
        return;

    Position pos;
    target.GetFirstCollisionPosition(pos, target.GetCombatReach(), target.GetAngle(m_owner));

    pos.z += 1; // blizzlike
    Movement::MoveSplineInit init(*m_owner);
    init.SetWalk(false);
    // A targeted charge is a spell spline. The server-driven walking
    // protocol would replace its explicit velocity with normal run speed.
    init.SetNativeMovement();
    init.SetVelocity(speed);
    init.SetFacing(&target);
    // navmesh charge (see MoveCharge(x,y,z) comment): endpoint lands on the
    // walkable surface instead of floating over cliffs / clipping into walls.
    init.MoveTo(pos.x, pos.y, pos.z, true);

    Mutate(new EffectMovementGenerator(init, id, false));
}

bool MotionMaster::MoveFall(ObjectGuid guid/* = ObjectGuid()*/, uint32 relayId/* = 0*/)
{
    return StartFall(guid, relayId, false);
}

bool MotionMaster::StartFall(ObjectGuid guid, uint32 relayId, bool fromKnockback, std::optional<float> supportZ)
{
    MovementScope native(*this, MovementOwner::Native);
    const float x = m_owner->GetPositionX(), y = m_owner->GetPositionY(), z = m_owner->GetPositionZ();

    // Clientless ground players need the first actual floor BELOW their feet;
    // the general height API may choose the outdoor ADT above a cave.
    bool const groundBot = Movement::GroundBotMaySettle(*m_owner);
    if (fromKnockback && !groundBot)
        return false;

    float tz;
    if (groundBot)
    {
        // The collision trace already clipped the Bot under any ceiling. Probing
        // from above its feet here can start on the other side of that ceiling.
        float const probeAboveFeet = fromKnockback ? 0.0f : 2.0f;
        if (!supportZ && m_owner->IsRooted())
            return false;
        if (supportZ)
            tz = *supportZ;
        else if (!Movement::GroundBotFloorZ(*m_owner, x, y, z, MAX_FALL_DISTANCE, tz, probeAboveFeet))
            return false;
        // Deep water is a landing surface, not a reason to abort a fall.
        // A solid ledge above the liquid still wins over the submerged floor.
        GridMapLiquidData liquid;
        if (m_owner->CanSwim() && m_owner->GetTerrain()->IsInWater(x, y, tz, &liquid))
        {
            float const depth = liquid.level - tz;
            if (depth > m_owner->GetCollisionHeight())
                tz = liquid.level - m_owner->GetSwimDepthForWaterDepth(depth);
        }
    }
    else
        tz = m_owner->GetMap()->GetHeight(x, y, z);

    if (tz <= INVALID_HEIGHT || (groundBot && tz >= z))
    {
        DEBUG_LOG("MotionMaster::MoveFall: unable retrive a proper height at map %u (x: %f, y: %f, z: %f).", m_owner->GetMap()->GetId(), x, y, z);
        return false;
    }

    // The usual height tolerance avoids gratuitous falls from navmesh points.
    // Knockback has already identified the collision floor for this descent.
    if (!supportZ && fabs(z - tz) < Movement::MinFallDistance)
        return false;

    if (groundBot)
        static_cast<Player*>(m_owner)->SetFallInformation(0, z);
    Movement::MoveSplineInit init(*m_owner);
    init.MoveTo(x, y, tz);
    init.SetFall();
    if (supportZ)
        Mutate(new KnockbackFallMovement(init, EVENT_FALL, false, guid, relayId));
    else
        Mutate(new FallMovementGenerator(init, EVENT_FALL, false, guid, relayId));
    return !groundBot || !m_owner->movespline->Finalized();
}

void MotionMaster::Mutate(MovementGenerator* m)
{
    if (!CanChangeMovement())
    {
        GuardedDeleteGenerator(m, "bot-intent-rejected");
        return;
    }
    bool const botRequest = m_botMovementEnabled && m_requestedOwner != MovementOwner::Native;
    if (botRequest)
    {
        // One active bot generator. Never resume a superseded intent from the stack.
        Clear(false, true);
        push(&si_idleMovement);
    }
    else ResetBotMovement();
    // [DOOR-DIAG 2026-10-03] Mutate() is the single funnel through which every Move* helper installs a
    // movement generator (21 call sites, no direct push(new ...) anywhere), so a corpse that suddenly
    // holds a non-idle generator is named here - together with the generator being installed and the
    // caller chain (Util/CallerAddress.h).
    // Filter: same rule as the other two hooks - only a client-visible CORPSE is suspicious.  The first run
    // (2026-10-03 01:37) caught a legitimate DEAD path instead: Unit::SetDeathState -> MoveFall for a
    // creature killed in mid-air (newgen=18 FALL_MOTION_TYPE), which is not worth a log line.
    if (m && !m_owner->IsAlive() && m_owner->GetTypeId() == TYPEID_UNIT && m_owner->GetMap() &&
        !static_cast<Creature*>(m_owner)->IsDespawned())
    {
        m_owner->GetMap()->ReportCorpseDriver(static_cast<Creature*>(m_owner), "mm-mutate",
                                              MANGOS_CALLER_ADDR(), m->GetMovementGeneratorType());
    }

    if (!empty())
    {
        switch (top()->GetMovementGeneratorType())
        {
            // HomeMovement is not that important, delete it if meanwhile a new comes
            case HOME_MOTION_TYPE:
            // DistractMovement interrupted by any other movement
            case DISTRACT_MOTION_TYPE:
                MovementExpired(false);
            default:
                break;
        }

        if (!empty())
            top()->Interrupt(*m_owner);
    }

    m->Initialize(*m_owner);
    push(m);
    if (botRequest && (!m_owner->movespline->Finalized()
        || m->GetMovementGeneratorType() == FOLLOW_MOTION_TYPE || m->GetMovementGeneratorType() == CHASE_MOTION_TYPE))
    {
        m_ownedGenerator = m;
        m_ownedSpline = m_owner->movespline->GetId();
        m_movementOwnership.Commit(m_requestedOwner);
    }
}

void MotionMaster::InterruptPanic()
{
    if (!empty())
        if (top()->GetMovementGeneratorType() == TIMED_FLEEING_MOTION_TYPE)
            MovementExpired(false);
}

void MotionMaster::PauseWaypoints(uint32 time)
{
    if (!m_owner->IsCreature())
        return;

    m_owner->StopMoving();

    if (time == 0) // permanently
        static_cast<Creature*>(m_owner)->addUnitState(UNIT_STAT_WAYPOINT_PAUSED);
    else if (GetCurrentMovementGeneratorType() == WAYPOINT_MOTION_TYPE)
    {
        auto gen = (WaypointMovementGenerator<Creature>*)top();
        gen->AddToWaypointPauseTime(time, true);
        return;
    }
    else if (GetCurrentMovementGeneratorType() == PATH_MOTION_TYPE)
    {
        auto gen = (FixedPathMovementGenerator*)top();
        gen->AddToPathPauseTime(time, true);
        return;
    }
    else if (GetCurrentMovementGeneratorType() == RANDOM_MOTION_TYPE)
    {
        auto gen = (WanderMovementGenerator*)top();
        gen->AddToRandomPauseTime(time, true);
        return;
    }
}

void MotionMaster::UnpauseWaypoints()
{
    if (!m_owner->IsCreature())
        return;

    static_cast<Creature*>(m_owner)->clearUnitState(UNIT_STAT_WAYPOINT_PAUSED);
    if (GetCurrentMovementGeneratorType() == WAYPOINT_MOTION_TYPE)
    {
        auto gen = (WaypointMovementGenerator<Creature>*)top();
        gen->AddToWaypointPauseTime(0, true);
        return;
    }
    else if (GetCurrentMovementGeneratorType() == PATH_MOTION_TYPE)
    {
        auto gen = (FixedPathMovementGenerator*)top();
        gen->AddToPathPauseTime(0, true);
        return;
    }
}

void MotionMaster::UnMarkFollowMovegens()
{
    Impl::container_type::iterator it = Impl::c.begin();
    for (; it != end(); ++it)
    {
        if ((*it)->GetMovementGeneratorType() == FOLLOW_MOTION_TYPE)
        {
            static_cast<FollowMovementGenerator*>((*it))->MarkMovegen();
        }
    }
    if (top()->GetMovementGeneratorType() == FOLLOW_MOTION_TYPE)
        MovementExpired();
}

void MotionMaster::propagateSpeedChange()
{
    Impl::container_type::iterator it = Impl::c.begin();
    for (; it != end(); ++it)
    {
        (*it)->UnitSpeedChanged();
    }
}

bool MotionMaster::SetNextWaypoint(uint32 pointId)
{
    for (Impl::container_type::reverse_iterator rItr = Impl::c.rbegin(); rItr != Impl::c.rend(); ++rItr)
    {
        if ((*rItr)->GetMovementGeneratorType() == WAYPOINT_MOTION_TYPE)
            return (static_cast<WaypointMovementGenerator<Creature>*>(*rItr))->SetNextWaypoint(pointId);
    }
    return false;
}

uint32 MotionMaster::getLastReachedWaypoint() const
{
    for (Impl::container_type::const_reverse_iterator rItr = Impl::c.rbegin(); rItr != Impl::c.rend(); ++rItr)
    {
        if ((*rItr)->GetMovementGeneratorType() == WAYPOINT_MOTION_TYPE)
            return (static_cast<WaypointMovementGenerator<Creature>*>(*rItr))->getLastReachedWaypoint();
    }
    return 0;
}

MovementGeneratorType MotionMaster::GetCurrentMovementGeneratorType() const
{
    if (empty())
        return IDLE_MOTION_TYPE;

    return top()->GetMovementGeneratorType();
}

void MotionMaster::GetWaypointPathInformation(std::ostringstream& oss) const
{
    for (Impl::container_type::const_reverse_iterator rItr = Impl::c.rbegin(); rItr != Impl::c.rend(); ++rItr)
    {
        if ((*rItr)->GetMovementGeneratorType() == WAYPOINT_MOTION_TYPE)
        {
            static_cast<WaypointMovementGenerator<Creature>*>(*rItr)->GetPathInformation(oss);
            return;
        }
    }
}

bool MotionMaster::GetDestination(float& x, float& y, float& z) const
{
    if (m_owner->movespline->Finalized())
        return false;

    const G3D::Vector3& dest = m_owner->movespline->FinalDestination();
    x = dest.x;
    y = dest.y;
    z = dest.z;
    if (!empty())
        if (auto const* knockback = dynamic_cast<KnockbackAirMovement const*>(top()))
            z = knockback->DestinationZ();
    return true;
}
