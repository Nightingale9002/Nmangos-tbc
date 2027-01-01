#pragma once

#include "Movement/BotGroundMovement.h"

namespace Movement
{
    // A directly launched bot spline has no movement generator to remember
    // its destination. Keep the intent on the unit, never on the map or AI.
    class GroundDropResume final : public BasicEvent
    {
    public:
        GroundDropResume(Unit& unit, G3D::Vector3 const& goal, bool run)
            : mover(unit), destination(goal), spline(unit.movespline->GetId()),
              map(unit.GetMapId()), instance(unit.GetInstanceId()),
              owner(unit.GetMotionMaster()->RequestedBotMovementOwner()), running(run) {}

        // Only the native fall started for this exact prefix may resume it.
        static void BindFall(Unit& unit, uint32 prefix)
        {
            for (auto const& entry : unit.m_events.GetEvents())
            {
                auto* plan = dynamic_cast<GroundDropResume*>(entry.second);
                if (plan && !plan->to_Abort && !plan->falling && plan->spline == prefix)
                {
                    plan->spline = unit.movespline->GetId();
                    plan->falling = true;
                    unit.m_events.ModifyEventTime(plan, unit.m_events.CalculateTime(unit.movespline->Duration()));
                    return;
                }
            }
        }

        bool Execute(uint64, uint32) override
        {
            auto& motion = *mover.GetMotionMaster();
            auto const& active = *mover.movespline;
            if (active.GetId() != spline || !mover.IsInWorld() || !mover.IsAlive() ||
                mover.GetMapId() != map || mover.GetInstanceId() != instance ||
                static_cast<Player&>(mover).IsBeingTeleported())
                return true;

            // Unit events run before spline advancement. A due event may
            // precede the terminal movement update in the very same tick.
            if (!active.Finalized())
            {
                mover.m_events.AddEvent(this, mover.m_events.CalculateTime(1), false);
                return false;
            }
            if (!falling || !active.Arrived() || motion.GetCurrentMovementGeneratorType() != IDLE_MOTION_TYPE ||
                !GroundBotMaySettle(mover) || motion.IsBotMovementLocked() ||
                mover.hasUnitState(UNIT_STAT_CAN_NOT_MOVE) || mover.IsNonMeleeSpellCasted(false))
                return true;

            MotionMaster::MovementScope scope(motion, owner);
            motion.MovePoint(0, destination.x, destination.y, destination.z,
                running ? FORCED_MOVEMENT_RUN : FORCED_MOVEMENT_WALK, true);
            return true;
        }

    private:
        Unit& mover;
        G3D::Vector3 const destination;
        uint32 spline;
        uint32 const map, instance;
        MovementOwner const owner;
        bool const running;
        bool falling = false;
    };
}
