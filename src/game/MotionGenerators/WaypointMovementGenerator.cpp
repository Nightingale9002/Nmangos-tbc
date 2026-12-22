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

#include "MotionGenerators/WaypointMovementGenerator.h"
#include "vmap/CapsuleSweep.h"
#include "vmap/VMapFactory.h"
#include <cmath>
#include "Globals/ObjectMgr.h"
#include "Entities/Player.h"
#include "Entities/Creature.h"
#include "Entities/TemporarySpawn.h"
#include "AI/BaseAI/CreatureAI.h"
#include "MotionGenerators/WaypointManager.h"
#include "DBScripts/ScriptMgr.h"
#include "Movement/MoveSplineInit.h"
#include "Movement/MoveSpline.h"
#include "Maps/GridDefines.h"
#include "Entities/Transports.h"

#include <cassert>

//-----------------------------------------------//
void WaypointMovementGenerator<Creature>::LoadPath(Creature& creature, int32 pathId, WaypointPathOrigin wpOrigin, uint32 overwriteEntry)
{
    FinishQuagmirranLeg(creature, "path-reloaded");
    DETAIL_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "LoadPath: loading waypoint path for %s", creature.GetGuidStr().c_str());

    if (!overwriteEntry)
        overwriteEntry = creature.GetEntry();

    //sLog.outErrorScriptLib("LoadPath: Assign creature guid(%u) and entry(%u) path %i", creature.GetDbGuid(), overwriteEntry, pathId);

    if (wpOrigin == PATH_NO_PATH && pathId == 0)
        i_path = sWaypointMgr.GetDefaultPath(overwriteEntry, creature.GetDbGuid(), &m_PathOrigin);
    else
    {
        m_PathOrigin = wpOrigin == PATH_NO_PATH ? PATH_FROM_ENTRY : wpOrigin;
        i_path = sWaypointMgr.GetPathFromOrigin(overwriteEntry, creature.GetDbGuid(), pathId, m_PathOrigin);
    }
    m_pathId = pathId;
    m_quagmirranLegActive = false;
    m_quagmirranPath = IsQuagmirranPath(creature);

    // No movement found for entry nor guid
    if (!i_path)
    {
        if (m_PathOrigin == PATH_FROM_EXTERNAL)
            sLog.outErrorScriptLib("WaypointMovementGenerator::LoadPath: %s doesn't have waypoint path %i", creature.GetGuidStr().c_str(), pathId);
        else
            sLog.outErrorDb("WaypointMovementGenerator::LoadPath: %s doesn't have waypoint path %i", creature.GetGuidStr().c_str(), pathId);
        return;
    }

    if (i_path->empty())
        return;
    // Initialize the i_currentNode to point to the first node
    i_currentNode = i_path->begin()->first;
    m_lastReachedWaypoint = 0;
    m_currentWaypointNode = i_path->begin();

    if (i_path->size() < 2)
    {
        auto& node = i_path->begin()->second;
        if (node.delay == 0)
        {
            // db dev seem to use one wp for some specific script without delay
            sLog.outErrorDb("WaypointMovementGenerator::LoadPath()> creature %s have only one wp and without any delay. Delay forced to 5 sec!",
                creature.GetGuidStr().c_str());

            // little hack to change db data
            auto modNode = const_cast<WaypointNode&>(node);
            modNode.delay = 5000;
        }
    }
}

void WaypointMovementGenerator<Creature>::Initialize(Creature& creature)
{
    creature.addUnitState(UNIT_STAT_ROAMING);
    creature.clearUnitState(UNIT_STAT_WAYPOINT_PAUSED);
}

void WaypointMovementGenerator<Creature>::InitializeWaypointPath(Creature& u, int32 pathId, WaypointPathOrigin wpSource, uint32 initialDelay, uint32 overwriteEntry/* = 0*/)
{
    LoadPath(u, pathId, wpSource, overwriteEntry);
    i_nextMoveTime.Reset(initialDelay);
    if (!i_path)
    {
        sLog.outErrorDb("void WaypointMovementGenerator<Creature>::InitializeWaypointPath> unable to intialize path for %s", u.GetGuidStr().c_str());
        return;
    }

    i_nextMoveTime.Reset(initialDelay);

    uint32 startPoint = -1;                                 // TODO add an argument to set the start point
    if (startPoint >= 0)
    {
        auto selPoint = i_path->find(startPoint);
        if (selPoint != i_path->end())
        {
            i_currentNode = startPoint;
            m_currentWaypointNode = selPoint;
        }
        else
        {
            m_currentWaypointNode = i_path->begin();
            i_currentNode = m_currentWaypointNode->first;
        }
    }
    else
    {
        // [2026-10-25 崩溃修] startPoint < 0 时以前**不初始化** m_currentWaypointNode：
        //   它可能还是默认构造/上一次的失效迭代器，下面"fixup last reached node"会拿它和 begin()
        //   比较并 --，`SendNextWayPointPath` 再解引用 ⇒ SIGSEGV。
        //   实测栈：Map::UnloadGrid → FormationData::OnDeath → SetMasterMovement →
        //            InitializeWaypointPath → SendNextWayPointPath。
        m_currentWaypointNode = i_path->begin();
        i_currentNode = m_currentWaypointNode->first;
    }

    // fixup last reached node
    if (m_currentWaypointNode != i_path->begin())
    {
        auto lastNode = m_currentWaypointNode;
        --lastNode;
        m_lastReachedWaypoint = lastNode->first;
    }
    else
        m_lastReachedWaypoint = 0;

    // Start moving if possible
    SendNextWayPointPath(u);
    m_resetPoint = u.GetPosition(u.GetTransport());
}

void WaypointMovementGenerator<Creature>::Finalize(Creature& creature)
{
    FinishQuagmirranLeg(creature, "finalized");
    creature.clearUnitState(UNIT_STAT_ROAMING | UNIT_STAT_ROAMING_MOVE);
    creature.SetWalk(!creature.hasUnitState(UNIT_STAT_RUNNING_STATE), false);
}

void WaypointMovementGenerator<Creature>::Interrupt(Creature& creature)
{
    FinishQuagmirranLeg(creature, "interrupted");
    // be sure we are not already interrupted before saving current pos
    if (creature.hasUnitState(UNIT_STAT_ROAMING_MOVE))
    {
        // save the current position in case of reset
        m_resetPoint = creature.GetPosition(creature.GetTransport());
    }

    creature.InterruptMoving();
    creature.clearUnitState(UNIT_STAT_ROAMING | UNIT_STAT_ROAMING_MOVE);
    creature.SetWalk(!creature.hasUnitState(UNIT_STAT_RUNNING_STATE), false);
}

void WaypointMovementGenerator<Creature>::Reset(Creature& creature)
{
    creature.addUnitState(UNIT_STAT_ROAMING);
    if (!i_path || Stopped(creature))
        return;
    SendNextWayPointPath(creature);
}

void WaypointMovementGenerator<Creature>::SwitchToNextNode(Creature& /*creature*/, WaypointPath::const_iterator& nodeItr)
{
    // switch to next node
    ++nodeItr;
    if (nodeItr == i_path->end())
    {
        nodeItr = i_path->begin();
    }
}

void WaypointMovementGenerator<Creature>::OnArrived(Creature& creature)
{
    // already arrived?
    if (m_lastReachedWaypoint == i_currentNode)
        return;

    m_lastReachedWaypoint = m_currentWaypointNode->first;

    WaypointNode const& node = m_currentWaypointNode->second;

    if (node.script_id)
    {
        DEBUG_FILTER_LOG(LOG_FILTER_AI_AND_MOVEGENSS, "Creature movement start script %u at point %u for %s.", node.script_id, i_currentNode, creature.GetGuidStr().c_str());
        creature.GetMap()->ScriptsStart(SCRIPT_TYPE_CREATURE_MOVEMENT, node.script_id, &creature, m_guid ? creature.GetMap()->GetWorldObject(m_guid) : &creature);
    }

    // Inform script
    if (creature.AI())
    {
        bool inform = false;
        if (m_PathOrigin == PATH_FROM_EXTERNAL)
            inform = true;
        else if (m_PathOrigin == PATH_FROM_WAYPOINT_PATH) // temporary transitional code for transitioning from script_texts to waypoint_path
        {
            if (m_pathId == creature.AI()->GetCurrentWaypointPath())
                inform = true;
        }

        uint32 type = WAYPOINT_MOTION_TYPE;
        if (inform)
            type = EXTERNAL_WAYPOINT_MOVE;
        InformAI(creature, type, i_currentNode);
    }

    // save position and orientation in case of GetResetPosition() call
    m_resetPoint = creature.GetPosition(creature.GetTransport());

    // AI can modify node delay so we have to compute it
    int32 newWaitTime = node.delay + m_scriptTime;

    // switch to next node
    SwitchToNextNode(creature, m_currentWaypointNode);

    // Wait delay ms
    if (newWaitTime > 0)
    {
        creature.clearUnitState(UNIT_STAT_ROAMING_MOVE);
        Stop(newWaitTime);

        // if script modified the node delay we already sent path to client to move the creature so we have to stop it manually
        if (!creature.movespline->Finalized() && node.delay == 0 && m_scriptTime != 0)
        {
            Movement::MoveSplineInit init(creature);
            init.Stop();
        }
    }
    else if (newWaitTime == 0 && node.delay != 0)
    {
        // we have to manually restart movement as script changed the node delay to 0
        SendNextWayPointPath(creature);
    }

    // Fire event only if it is already moving to the next node (for normal start it is already done in SendNewPath)
    if (!m_nodeIndexes.empty() && !Stopped(creature))
    {
        bool inform = false;
        if (m_PathOrigin == PATH_FROM_EXTERNAL)
            inform = true;
        else if (m_PathOrigin == PATH_FROM_WAYPOINT_PATH) // temporary transitional code for transitioning from script_texts to waypoint_path
        {
            if (m_pathId == creature.AI()->GetCurrentWaypointPath())
                inform = true;
        }

        // Inform AI that we start to move
        if (creature.AI() && inform)
            InformAI(creature, uint32(EXTERNAL_WAYPOINT_MOVE_START), m_currentWaypointNode->first);
    }

    i_currentNode = m_currentWaypointNode->first;
    m_scriptTime = 0;
}

// The exception belongs to this encounter's original emergence route, not
// to arbitrary waypoint movement or Quagmirran's combat/home generators.
bool WaypointMovementGenerator<Creature>::IsQuagmirranPath(Creature const& creature) const
{
    if (creature.GetMapId() != 547 || creature.GetDbGuid() != 5470058 ||
        creature.GetEntry() != 17942 || m_PathOrigin != PATH_FROM_ENTRY || m_pathId != 0 ||
        !i_path || i_path->size() != 8)
        return false;

    static Vector3 const nodes[] = {
        {-272.13f, -671.506f, 8.97024f}, {-261.614f, -675.772f, 10.5416f},
        {-246.732f, -683.163f, 15.529f}, {-238.079f, -686.423f, 18.4731f},
        {-227.735f, -690.909f, 22.0258f}, {-217.953f, -695.75f, 26.7694f},
        {-204.013f, -702.269f, 37.2309f}, {-199.494f, -705.598f, 37.8027f}};
    unsigned index = 0;
    for (auto const& node : *i_path)
    {
        if (node.first != index + 1 ||
            (Vector3(node.second.x, node.second.y, node.second.z) - nodes[index]).squaredMagnitude() > 0.0001f)
            return false;
        ++index;
    }
    return true;
}

bool WaypointMovementGenerator<Creature>::BuildQuagmirranPath(PointsArray& path, Creature& creature)
{
    Vector3 const start = path.front();
    auto const& node = m_currentWaypointNode->second;
    Vector3 const end(node.x, node.y, node.z);
    PathFinder finder(&creature, true);
    bool const calculated = finder.calculate(start, end, false);
    m_quagmirranPathType = finder.getPathType();
    m_quagmirranFallback = false;
    char const* reason = "mmap";
    bool accepted = calculated && m_quagmirranPathType == PATHFIND_NORMAL &&
        finder.getPath().size() >= 2 && (finder.getPath().back() - end).squaredMagnitude() <= 1.f;
    if (accepted)
        path = finder.getPath();
    else
    {
        // A resumed leg must still start on its original adjacent segment.
        // Never turn a combat displacement, skipped node or loop into a shortcut.
        Vector3 anchor(-281.09576f, -667.1385f, 9.402116f);
        if (m_lastReachedWaypoint)
        {
            auto const previous = i_path->find(m_lastReachedWaypoint);
            if (previous == i_path->end())
                return false;
            anchor = Vector3(previous->second.x, previous->second.y, previous->second.z);
        }
        Vector3 const leg = end - anchor;
        float const length2 = leg.x * leg.x + leg.y * leg.y;
        float const progress = length2 > 0.f ?
            ((start.x - anchor.x) * leg.x + (start.y - anchor.y) * leg.y) / length2 : -1.f;
        Vector3 const projected = anchor + leg * std::clamp(progress, 0.f, 1.f);
        float const dx = start.x - projected.x, dy = start.y - projected.y;
        reason = "off-original-segment";
        accepted = m_lastReachedWaypoint == 6 && m_currentWaypointNode->first == 7 &&
            progress >= -0.1f && progress <= 1.1f && dx * dx + dy * dy <= 4.f &&
            std::fabs(start.z - projected.z) <= 4.f && !creature.GetTransport() && !creature.IsInCombat();

        auto const* display = sCreatureDisplayInfoStore.LookupEntry(creature.GetDisplayId());
        auto const* model = display ? sCreatureModelDataStore.LookupEntry(display->ModelId) : nullptr;
        float const height = creature.GetCollisionHeight();
        float const width = model ? creature.GetObjectScale() * model->Scale * display->scale * model->CollisionWidth : 0.f;
        float const radius = 0.5f * std::min(width, height);
        auto const* vmgr = VMAP::VMapFactory::createOrGetVMapManager();
        if (accepted && (!vmgr->isHeightCalcEnabled() || !vmgr->isLineOfSightCalcEnabled() ||
            !vmgr->IsMapTreeLoaded(creature.GetMapId()) || radius <= 0.f))
        {
            accepted = false;
            reason = "collision-data-unavailable";
        }
        PointsArray direct{start};
        unsigned const samples = std::max(1u, unsigned(std::ceil((end - start).magnitude() / 0.5f)));
        for (unsigned i = 0; accepted && i <= samples; ++i)
        {
            Vector3 point = start + (end - start) * (float(i) / samples);
            float const expectedZ = point.z;
            float floor = creature.GetMap()->GetHeight(point.x, point.y, point.z, true);
            float const water = creature.GetMap()->GetTerrain()->GetWaterLevel(point.x, point.y, point.z, &floor);
            // Match Launch's WALK_IN_WATER rewrite, then validate that actual
            // trajectory. Reject missing support, another floor or a cliff.
            point.z = floor + 0.5f;
            Vector3 const delta = point - direct.back();
            float const horizontal = std::sqrt(delta.x * delta.x + delta.y * delta.y);
            reason = "unsupported-floor";
            accepted = floor > INVALID_HEIGHT && std::isfinite(point.z) &&
                std::fabs(point.z - expectedZ) <= 4.f &&
                std::fabs(delta.z) <= (i == 0 ? 1.f : horizontal * 1.5f + 0.25f) &&
                (water <= INVALID_HEIGHT || expectedZ <= water || std::fabs(point.z - expectedZ) <= 1.f);
            if (accepted)
            {
                // Launch queries the already projected points again (except
                // the first, which it replaces with the real start). A layer
                // change on that second query invalidates our collision trace.
                Vector3 const launchInput = i == 0 ? start : point;
                float launchFloor = creature.GetMap()->GetHeight(launchInput.x, launchInput.y, launchInput.z, true);
                float const launchWater = creature.GetMap()->GetTerrain()->GetWaterLevel(
                    launchInput.x, launchInput.y, launchInput.z, &launchFloor);
                float const launchZ = launchFloor > INVALID_HEIGHT && launchWater > INVALID_HEIGHT && launchInput.z <= launchWater
                    ? launchFloor + 0.5f : launchInput.z;
                reason = "unstable-floor-projection";
                accepted = std::fabs(launchZ - point.z) <= 0.01f;
            }
            if (accepted)
            {
                reason = "body-collision";
                Vector3 const from = direct.back();
                accepted = creature.GetMap()->SweepCapsule({
                    {from.x, from.y, from.z + radius}, {from.x, from.y, from.z + height - radius}, delta, radius}) >= 1.f;
            }
            if (accepted)
            {
                if (i == 0)
                    direct.front() = point;
                else
                    direct.push_back(point);
            }
        }
        if (accepted)
        {
            path = std::move(direct);
            m_quagmirranFallback = true;
            reason = "validated-direct";
        }
    }
    sLog.outBasic("[QUAG-WAYPOINT] map=%u instance=%u entry=%u template=%u guid=%u path=%u origin=%u from=%u to=%u start=(%.3f,%.3f,%.3f) end=(%.3f,%.3f,%.3f) flags=0x%x accepted=%u mode=%s",
        creature.GetMapId(), creature.GetInstanceId(), creature.GetEntry(), creature.GetCreatureInfo()->Entry,
        creature.GetDbGuid(), m_pathId, uint32(m_PathOrigin), m_lastReachedWaypoint, m_currentWaypointNode->first,
        start.x, start.y, start.z, end.x, end.y, end.z, m_quagmirranPathType, uint32(accepted), reason);
    return accepted;
}

void WaypointMovementGenerator<Creature>::FinishQuagmirranLeg(Creature& creature, char const* result)
{
    if (!m_quagmirranLegActive)
        return;
    m_quagmirranLegActive = false;
    sLog.outBasic("[QUAG-WAYPOINT] map=%u instance=%u guid=%u from=%u to=%u flags=0x%x fallback=%u result=%s elapsed=%u pos=(%.3f,%.3f,%.3f)",
        creature.GetMapId(), creature.GetInstanceId(), creature.GetDbGuid(), m_lastReachedWaypoint,
        m_currentWaypointNode->first, m_quagmirranPathType, uint32(m_quagmirranFallback), result,
        creature.GetMap()->GetCurrentMSTime() - m_quagmirranStarted,
        creature.GetPositionX(), creature.GetPositionY(), creature.GetPositionZ());
}

void WaypointMovementGenerator<Creature>::UpdateQuagmirranPath(Creature& creature, uint32 diff)
{
    if (creature.IsInCombat())
    {
        if (m_quagmirranLegActive && creature.movespline->GetId() == m_quagmirranSplineId)
            creature.InterruptMoving();
        FinishQuagmirranLeg(creature, "combat-interrupted");
        return;
    }
    if (Stopped(creature) || m_speedChanged)
    {
        FinishQuagmirranLeg(creature, "paused-or-speed-changed");
        if (!creature.movespline->Finalized())
            creature.InterruptMoving();
        if (CanMove(diff, creature))
            SendNextWayPointPath(creature);
    }
    else if (!m_quagmirranLegActive)
        SendNextWayPointPath(creature);
    else if (creature.movespline->GetId() != m_quagmirranSplineId)
    {
        FinishQuagmirranLeg(creature, "spline-replaced");
        Stop(1000);
    }
    else if (creature.movespline->Finalized())
    {
        Vector3 const actual(creature.GetPositionX(), creature.GetPositionY(), creature.GetPositionZ());
        bool const arrived = creature.movespline->Arrived() && (actual - m_quagmirranDestination).squaredMagnitude() <= 1.f;
        FinishQuagmirranLeg(creature, arrived ? "arrived" : "stopped-short");
        if (!arrived)
        {
            Stop(1000);
            return;
        }
        OnArrived(creature);
        if (!Stopped(creature))
            SendNextWayPointPath(creature);
    }
}

// return added travel time - TODO: implement caching of path
uint32 WaypointMovementGenerator<Creature>::BuildIntPath(PointsArray& path, Creature& creature, Vector3 const& endPos, bool& generated, bool& complete)
{
    Vector3 startPos = path.back();
    uint32 travelTime = 0;
    auto speedType = MovementInfo::GetSpeedType(creature.m_movementInfo.GetMovementFlags());
    float creatureSpeed = creature.GetSpeed(speedType);

    PathFinder pathfinder(&creature, true);
    bool const ground = !creature.IsFlying() && !creature.IsLevitating() && !creature.IsHovering() &&
        !creature.IsInWater() && !creature.GetTransport() && !creature.GetTransportInfo();
    pathfinder.calculate(startPos, endPos, !ground);
    complete = !ground || pathfinder.IsPathComplete();
    if (ground && !pathfinder.IsPathExecutable() && !pathfinder.IsPathComplete())
        return 0;
    generated = generated && ground && pathfinder.IsPathExecutable();
    auto genPath = pathfinder.getPath();

    Vector3 firstPoint = startPos;
    bool first = true;
    for (auto& point : genPath)
    {
        if (first) // first point is already in path
        {
            first = false;
            continue;
        }
        const Vector3 offset = point - firstPoint;
        const float distance = offset.magnitude();
        travelTime += distance / creatureSpeed * 1000;
        path.push_back(point);
        firstPoint = point;
    }
    return travelTime;
}


bool WaypointMovementGenerator<Creature>::GetNodeAfter(WaypointPath::const_iterator& nodeItr, bool looped)
{
    // [WP-GNA-FIX 2026-10-13] looped 原来是死参数（无条件 wrap 回 begin）。它的语义本来由
    // LinearWPMovementGenerator 的覆写（.cpp:672）表达：looped=false 表示"只按当前方向取下一个，
    // 到头就返回 false"；looped=true 表示"可以换一个方向/绕圈再试"。基类照此实现。
    ++nodeItr;
    if (nodeItr == i_path->end())
    {
        if (!looped)
            return false;

        nodeItr = i_path->begin();
    }

    return true;
}

// minimum time that will take the unit to travel the path (much higher value have been seen in sniff)
static const uint32 MinimumPathTime = 6000;
// client need to receive new path before the end of previous path (much higher value have been seen in sniff)
static const uint32 PreSendTime     = 1500;

// build and send path to next node
void WaypointMovementGenerator<Creature>::SendNextWayPointPath(Creature& creature)
{
    FinishQuagmirranLeg(creature, "replanned");
    // make sure to reset spline index as its new path
    m_nodeIndexes.clear();

    // prevent movement while casting spells with cast time or channel time
    if (!creature.IsAlive() || creature.IsImmobilizedState() || creature.IsNonMeleeSpellCasted(false, false, true, true))
    {
        if (!creature.movespline->Finalized())
        {
            if (creature.IsClientControlled())
                creature.StopMoving(true);
            else
                creature.InterruptMoving();
        }
        return;
    }

    creature.addUnitState(UNIT_STAT_ROAMING_MOVE);
    m_speedChanged = false;

    // [2026-10-25 崩溃修] 防御：路径不存在或当前节点失效 ⇒ 不再解引用（宁可原地不动）
    if (!i_path || i_path->empty() || m_currentWaypointNode == i_path->end())
    {
        creature.clearUnitState(UNIT_STAT_ROAMING_MOVE);
        return;
    }

    WaypointNode const* nextNode = &m_currentWaypointNode->second;

    bool inform = false;
    if (m_PathOrigin == PATH_FROM_EXTERNAL)
        inform = true;
    else if (m_PathOrigin == PATH_FROM_WAYPOINT_PATH && creature.AI()) // temporary transitional code for transitioning from script_texts to waypoint_path
    {
        if (m_pathId == creature.AI()->GetCurrentWaypointPath())
            inform = true;
    }

    // Inform AI that we start to move or reached last node
    if (creature.AI() && inform)
    {
        uint32 type = uint32(EXTERNAL_WAYPOINT_MOVE_START);
        if (i_path->begin()->first == i_currentNode && i_path->rbegin()->first == m_lastReachedWaypoint)
            type = uint32(EXTERNAL_WAYPOINT_FINISHED_LAST);

        InformAI(creature, type, i_currentNode);

        if (creature.IsDead() || !creature.IsInWorld()) // Might have happened with above calls
            return;
    }

    // will contain generated path
    PointsArray genPath;
    genPath.reserve(20);    // little optimization

    Vector3 startPos(creature.GetPositionX(), creature.GetPositionY(), creature.GetPositionZ());
    if (!creature.movespline->Finalized())
    {
        if (GenericTransport* transport = creature.GetTransport())
            transport->CalculatePassengerPosition(startPos.x, startPos.y, startPos.z, nullptr);
        startPos = creature.movespline->ComputePosition();
    }

    genPath.push_back(startPos);

    // compute path to next node and put it in the path
    uint32 travelTime = 0;
    bool generated = true;
    bool complete = true;
    if (m_quagmirranPath)
    {
        if (creature.IsInCombat() || !BuildQuagmirranPath(genPath, creature))
        {
            creature.clearUnitState(UNIT_STAT_ROAMING_MOVE);
            Stop(10000); // Bound retries/logging; a rejected leg never reaches a node.
            return;
        }
        generated = !m_quagmirranFallback;
    }
    else
        travelTime = BuildIntPath(genPath, creature, Vector3(nextNode->x, nextNode->y, nextNode->z), generated, complete);

    bool looped = false;
    auto currPointItr = m_currentWaypointNode;
    // [WP-GUARD 2026-12-04] 病态巡逻路径会让本循环原地绕圈：零位移/寻路失败的节点 ⇒ travelTime 不增长
    //   ⇒ 每轮都 new PathFinder，且 getPolyByLocation 里 m_pathPolyRefs 持续 push_back 扩容。
    //   网格加载时每个巡逻 NPC 都会走这条链，实测把 mangosd 从 600MB 推到 1.4GB。
    //   两个硬边界：一轮没有任何推进就停；总共最多延长 64 个节点 / 点数上限 4×MAX_POINT_PATH_LENGTH。
    uint32 extensionSteps = 0;
    uint32 const maxExtensionSteps = 64;
    size_t const maxPathPoints = size_t(MAX_POINT_PATH_LENGTH) * 4;
    // The Lurker removes immunity only at waypoint 6. Early re-sends
    // can replan from mid-water back around the same ledge indefinitely.
    bool const ambusher = creature.GetMapId() == 548 && creature.GetEntry() == 21865
        && creature.GetSpawnerGuid().GetEntry() == 21217;
    while (!ambusher && !m_quagmirranPath && complete && !nextNode->delay && travelTime < MinimumPathTime)
    {
        // we'll add path to node after this one too to make animation more smoother
        auto nodeAfterItr = currPointItr;

        if (!GetNodeAfter(nodeAfterItr, looped))
        {
            if (looped) //that should never happen. (Well can but with abnormally short path)
                break;

            // [WP-EXT-FIX 2026-10-13] "另换方向重试"只适用于**自身循环**的路径；对外部脚本路径
            // （PATH_FROM_EXTERNAL = script_waypoint，如护送）不适用 —— 那类路径的收尾由脚本负责
            // （专门的 EXTERNAL_WAYPOINT_FINISHED_LAST 钩子），绕回起点是错的。
            // 实例：旧希尔斯布莱德护送决战，123/124 同坐标 ⇒ travelTime 长时间为 0 ⇒ 延长循环一路
            // append 到 126 后 wrap 到 1 号点（副本门口 ~690 码）⇒ 萨尔"喊完往回跑、到门口才刷小怪"。
            // 判据用路径来源本身表达，不用距离阈值（站长口径：距离阈值不能作为依据）。
            if (m_PathOrigin == PATH_FROM_EXTERNAL)
                break;

            // The failed lookup can leave nodeAfterItr at end(). Retry from the
            // current node so circular paths wrap and linear paths reverse.
            looped = true;
            nodeAfterItr = currPointItr;
            if (!GetNodeAfter(nodeAfterItr, true))
                break; // did all the path and not reached MinimumPathTime?
        }

        auto const nodeAfter = nodeAfterItr->second;

        // extend path only if next node is different than current node
        m_nodeIndexes.push_back(genPath.size() - 1);
        Vector3 nodeAfterCoord(nodeAfter.x, nodeAfter.y, nodeAfter.z);
        uint32 const travelBefore = travelTime;
        travelTime += BuildIntPath(genPath, creature, nodeAfterCoord, generated, complete);
        // [WP-GUARD] 没有推进（时间没涨）或点数已经过多 ⇒ 停止延长，避免原地绕圈放大内存
        if (travelTime == travelBefore || genPath.size() > maxPathPoints)
            break;
        if (++extensionSteps >= maxExtensionSteps)
            break;
        currPointItr = nodeAfterItr;
        nextNode = &nodeAfterItr->second;
    }

    // Note: the GetHeightInRange ground-snap for every genPath point was removed
    // on 2026-08-24. genPath comes from PathFinder (navmesh poly heights), which
    // already decides walkability - re-snapping with GetHeightInRange here dragged
    // points onto wrong terrain layers (WMO-edge pit z=-65.7) and caused
    // waypoint patrol creatures to hover/sink. Trust the navmesh path.

    Movement::MoveSplineInit init(creature);
    if (genPath.size() < 2)
    {
        Stop(1000);
        return;
    }
    init.MovebyPath(genPath, generated ? Movement::PathOrigin::Navmesh : Movement::PathOrigin::Unverified, complete);
    if (nextNode->orientation && nextNode->delay != 0)
        init.SetFacing(*nextNode->orientation);
    if (m_forcedMovement == FORCED_MOVEMENT_WALK)
        init.SetWalk(true);
    else if (m_forcedMovement == FORCED_MOVEMENT_RUN)
        init.SetWalk(false);
    else
        init.SetWalk(!creature.hasUnitState(UNIT_STAT_RUNNING));

    // send path to client
    m_pathDuration = init.Launch();

    if (m_quagmirranPath)
    {
        m_quagmirranLegActive = m_pathDuration > 0;
        m_quagmirranSplineId = creature.movespline->GetId();
        m_quagmirranDestination = creature.movespline->FinalDestination();
        m_quagmirranStarted = creature.GetMap()->GetCurrentMSTime();
        if (!m_quagmirranLegActive)
            Stop(1000);
        return; // Wait for actual arrival; no concatenation or early pre-send.
    }

    // remove presend time if next node have no delay
    if (ambusher)
        m_pathDuration = std::numeric_limits<int32>::max(); // advance on actual arrival only
    else if (nextNode->delay == 0)
        m_pathDuration -= PreSendTime;
    if (i_path->size() == 1)
        m_lastReachedWaypoint = 0;
}

void WaypointMovementGenerator<Creature>::InformAI(Creature& creature, uint32 type, uint32 data)
{
    creature.AI()->MovementInform(type, data);
    if (creature.IsTemporarySummon())
    {
        if (creature.GetSpawnerGuid().IsCreatureOrPet())
            if (Creature* pSummoner = creature.GetMap()->GetAnyTypeCreature(creature.GetSpawnerGuid()))
                if (pSummoner->AI())
                    pSummoner->AI()->SummonedMovementInform(&creature, type, data);
    }
}

bool WaypointMovementGenerator<Creature>::Update(Creature& creature, const uint32& diff)
{
    // Waypoint movement can be switched on/off
    // This is quite handy for escort quests and other stuff
    if (creature.hasUnitState(UNIT_STAT_NOT_MOVE))
    {
        if (m_quagmirranLegActive && creature.movespline->GetId() == m_quagmirranSplineId)
            creature.InterruptMoving();
        FinishQuagmirranLeg(creature, "movement-disabled");
        creature.clearUnitState(UNIT_STAT_ROAMING_MOVE);
        return true;
    }

    // prevent a crash at empty waypoint path.
    if (!i_path || i_path->empty())
    {
        creature.clearUnitState(UNIT_STAT_ROAMING_MOVE);
        return true;
    }

    if (m_quagmirranPath)
    {
        UpdateQuagmirranPath(creature, diff);
        return true;
    }

    if (Stopped(creature) || m_speedChanged)
    {
        // If a script just have set the waypoint to be paused or stopped we have to check
        // if the client did get a path for this creature. If it is the case, we have to
        // explicitly send stop so the client knows that we want that creature to be stopped
        if (!creature.movespline->Finalized())
        {
            Movement::MoveSplineInit init(creature);
            init.Stop();
        }

        if (CanMove(diff, creature))
            SendNextWayPointPath(creature);
    }
    else
    {
        if (creature.IsStopped())
        {
            if (creature.IsNonMeleeSpellCasted(false, false, true, true))
                return true;
            Stop(1000);
        }
        else
        {
            // Consume crossed markers before retrying an unfinished final leg.
            while (!m_nodeIndexes.empty() && creature.movespline->GetTerminationReason() != Movement::MoveSpline::TerminationReason::Blocked &&
                creature.movespline->GetTerminationReason() != Movement::MoveSpline::TerminationReason::Interrupted &&
                creature.movespline->currentPathIdx() >= m_nodeIndexes.front())
            {
                m_nodeIndexes.pop_front();
                OnArrived(creature);
                if (Stopped(creature))
                    return true;
            }
            if (creature.movespline->Finalized())
            {
                if (creature.movespline->Arrived())
                {
                    // A stopped creature can turn during the waypoint script.
                    creature.clearUnitState(UNIT_STAT_ROAMING_MOVE);
                    OnArrived(creature);
                    if (!Stopped(creature))
                        SendNextWayPointPath(creature);
                }
                else
                    Stop(1000);
            }
            else
            {
                if (m_pathDuration <= 0)
                {
                    // time to send new packet
                    if (m_currentWaypointNode->second.delay == 0)
                        SendNextWayPointPath(creature);
                }
                else
                    m_pathDuration -= diff;

            }
        }
    }

    return true;
}

bool WaypointMovementGenerator<Creature>::Stopped(Creature& u)
{
    return !i_nextMoveTime.Passed() || u.hasUnitState(UNIT_STAT_WAYPOINT_PAUSED);
}

bool WaypointMovementGenerator<Creature>::CanMove(int32 diff, Creature& u)
{
    i_nextMoveTime.Update(diff);
    if (i_nextMoveTime.Passed() && u.hasUnitState(UNIT_STAT_WAYPOINT_PAUSED))
        i_nextMoveTime.Reset(1);

    return i_nextMoveTime.Passed() && !u.hasUnitState(UNIT_STAT_WAYPOINT_PAUSED);
}

bool WaypointMovementGenerator<Creature>::GetResetPosition(Creature& creature, float& x, float& y, float& z, float& o) const
{
    // [WP-RESET-FIX 2026-10-13] 恢复"以最后到达的路点为重置点"（跟着路点进度走），并做软失败处理。
    // 原来本函数一开头就无条件 `x=m_resetPoint…; return true;`，使下面这段永远执行不到（死代码），
    // 结果是：任何"回位/回家"都会把生物送回**路点运动开始时的位置**（= 路径起点）。
    // 实例：旧希尔斯布莱德(560)护送决战 —— 到 122 路点等完 18 秒后，萨尔被判"回位"，
    // 一路跑回副本门口(2230.91,118.77,82.29) 才触发 123 路点、士兵才被刷出来（站长报的 bug）。
    // m_resetPoint（原来唯一被返回的值）只记录路径起点（`.cpp:132/147/208`），本函数下方则是
    // 上游原本的意图实现，这里把它恢复；MANGOS_ASSERT 改成软失败以免个别路径状态导致断言崩溃。
    if (!i_path || i_path->empty())
        return false;

    WaypointPath::const_iterator lastPoint = i_path->find(m_lastReachedWaypoint);
    // Special case: Before the first waypoint is reached, m_lastReachedWaypoint is set to 0 (which may not be contained in i_path)
    if (!m_lastReachedWaypoint && lastPoint == i_path->end())
        return false;

    if (lastPoint == i_path->end())                     // 原为 MANGOS_ASSERT(lastPoint != i_path->end())
        return false;

    WaypointNode const* curWP = &(lastPoint->second);

    x = curWP->x;
    y = curWP->y;
    z = curWP->z;

    if (curWP->orientation)
        o = *curWP->orientation;
    else                                                    // Calculate the resulting angle based on positions between previous and current waypoint
    {
        WaypointNode const* prevWP;
        if (lastPoint != i_path->begin())                   // Not the first waypoint
        {
            --lastPoint;
            prevWP = &(lastPoint->second);
        }
        else                                                // Take the last waypoint (crbegin()) as previous
            prevWP = &(i_path->rbegin()->second);

        float dx = x - prevWP->x;
        float dy = y - prevWP->y;
        o = atan2(dy, dx);                                  // returns value between -Pi..Pi

        o = (o >= 0) ? o : 2 * M_PI_F + o;
    }

    return true;
}

void WaypointMovementGenerator<Creature>::GetPathInformation(std::ostringstream& oss) const
{
    oss << "WaypointMovement: Last Reached WP: " << m_lastReachedWaypoint << " ";
    oss << "(Loaded path " << m_pathId << " from " << WaypointManager::GetOriginString(m_PathOrigin) << ")\n";
}

void WaypointMovementGenerator<Creature>::AddToWaypointPauseTime(int32 waitTimeDiff, bool force)
{
    if (force)
        Stop(waitTimeDiff);
    else if (!i_nextMoveTime.Passed())
    {
        // creature is stopped already
        // Prevent <= 0, the code in Update requires to catch the change from moving to not moving
        int32 newWaitTime = i_nextMoveTime.GetExpiry() + waitTimeDiff;
        i_nextMoveTime.Reset(newWaitTime > 0 ? newWaitTime : 1);
    }
    else
    {
        // creature is not stopped yet (script with 0 delay may be calling this)
        m_scriptTime = waitTimeDiff;
    }
}

bool WaypointMovementGenerator<Creature>::SetNextWaypoint(uint32 pointId)
{
    if (!i_path || i_path->empty())
        return false;

    // point id should not be bigger than the size of the path -1
    pointId = uint32(pointId % i_path->size());

    WaypointPath::const_iterator currPoint = i_path->find(pointId);
    if (currPoint == i_path->end())
        return false;

    // Allow Moving with next tick
    // Handle allow movement this way to not interact with PAUSED state.
    // If this function is called while PAUSED, it will move properly when unpaused.
    i_nextMoveTime.Reset(1);

    m_quagmirranLegActive = false;

    // Set the point
    i_currentNode = pointId;
    m_currentWaypointNode = currPoint;

    // set last reached point accordingly to avoid going back to point 0 if the
    // movegen is interrupted before reaching next point
    if (pointId > 0)
        m_lastReachedWaypoint = pointId - 1;
    else
        m_lastReachedWaypoint = i_path->rbegin()->first;
    return true;
}

void LinearWPMovementGenerator<Creature>::SwitchToNextNode(Creature& creature, WaypointPath::const_iterator& nodeItr)
{
    // switch to next node
    if (!m_driveWayBack)
    {
        if (std::next(nodeItr) == i_path->end())
        {
            --nodeItr;

            m_driveWayBack = true;
            // call end of path hook
            if (creature.GetFormationSlot())
                creature.GetFormationSlot()->GetFormationData()->OnWPEndNode();
        }
        else
            ++nodeItr;
    }
    else
    {
        if (nodeItr == i_path->begin())
        {
            m_driveWayBack = false;
            ++nodeItr;
            // call start of path hook
            if (creature.GetFormationSlot())
                creature.GetFormationSlot()->GetFormationData()->OnWPStartNode();
        }
        else
            --nodeItr;
    }
}

bool LinearWPMovementGenerator<Creature>::GetNodeAfter(WaypointPath::const_iterator& nodeItr, bool looped /*= false*/)
{
    bool movingToLastNode = looped ? m_driveWayBack : !m_driveWayBack;

    if (movingToLastNode)
    {
        if (std::next(nodeItr) == i_path->end())
            return false;
        else
            ++nodeItr;
    }
    else
    {
        if (nodeItr == i_path->begin())
            return false;
        else
            --nodeItr;
    }
    return true;
}
