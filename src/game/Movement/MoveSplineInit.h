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

#ifndef MANGOSSERVER_MOVESPLINEINIT_H
#define MANGOSSERVER_MOVESPLINEINIT_H

#include "Entities/Object.h"
#include "Movement/MoveSplineInitArgs.h"
#include "MotionGenerators/PathFinder.h"
#include "MotionGenerators/MotionMaster.h"

class Unit;
class WorldObject;

namespace Movement
{
    /*  Initializes and launches spline movement
     */
    class MoveSplineInit
    {
        public:

            explicit MoveSplineInit(Unit& m);

            /* Final pass of initialization that launches spline movement.
             * @return duration - estimated travel time
             */
            int32 Launch();

            // Modules may validate or detour a bot's complete voluntary ground
            // route after native path generation, before the spline is sent.
            using BotGroundRoutePlanner = bool (*)(Unit&, MoveSplineInitArgs&);
            static BotGroundRoutePlanner& BotGroundRoutePlannerProvider()
            { static BotGroundRoutePlanner provider = nullptr; return provider; }

            /* Stop any creature movement */
            void Stop(bool forceSend = false);

            /* Adds final facing animation
             * sets unit's facing to specified point/angle after all path done
             * you can have only one final facing: previous will be overriden
             */
            void SetFacing(float angle);
            void SetFacing(Vector3 const& spot);
            void SetFacing(const WorldObject* target);

            // Ground routes retain the checked server spline. Follow uses the
            // native pet protocol; other ground movement uses player packets.
            void SetPlayerMovement() { args.playerMovement = true; args.nativeMovement = false; }
            void SetNativeMovement() { args.nativeMovement = true; args.playerMovement = false; }
            static void SendPlayerMovement(Unit& unit, bool stop = false, bool sendHeartbeat = true);
            static MovementFlags PlayerMovementDirection(Vector3 const& from, Vector3 const& to, float facing);
            static float PlayerMovementFacing(Vector3 const& from, Vector3 const& to, float preferred);

            /* Initializes movement by path
             * @param path - array of points, shouldn't be empty
             * @param pointId - Id of fisrt point of the path. Example: when third path point will be done it will notify that pointId + 3 done
             */
            void MovebyPath(const PointsArray& controls, int32 path_offset = 0);
            void MovebyPath(PathFinder const& path, int32 path_offset = 0);
            void MovebyPath(const PointsArray& controls, PathOrigin origin, bool complete, int32 path_offset = 0);

            /* Initializes simple A to B mition, A is current unit's position, B is destination
             */
            void MoveTo(const Vector3& dest, bool generatePath = false, bool forceDestination = false);
            void MoveTo(float x, float y, float z, bool generatePath = false, bool forceDestination = false);

            /* Sets Id of fisrt point of the path. When N-th path point will be done ILisener will notify that pointId + N done
             * Needed for waypoint movement where path splitten into parts
             */
            void SetFirstPointId(int32 pointId) { args.path_Idx_offset = pointId; }

            /* Enables CatmullRom spline interpolation mode, enables flying animation. Disabled by default
             */
            void SetFly();
            /* Enables walk mode. Disabled by default
             */
            void SetWalk(bool enable);
            /* Makes movement cyclic. Disabled by default
             */
            void SetCyclic();
            /* Enables falling mode. Disabled by default
             */
            void SetFall();

            /* Sets the zspeed (in case you want to have custom movement zspeed)
             * if no set, speed will be selected based on unit's speeds and current movement mode
             * Has no effect if falling mode enabled
             * zspeed shouldn't be negative
             */
            void SetVelocity(float vel);
            void SetKnockbackTimes(std::vector<int32> const& times) { args.knockbackTimes = times; }

            PointsArray& Path() { return args.path; }

            void SetCombatSlowed(float slowed) { args.slowed = slowed; }
            bool CheckBounds() const { return args._checkPathBounds(); }
        protected:

            MoveSplineInitArgs args;
            Unit&  unit;
            bool m_pathRejected;
    };

    inline void MoveSplineInit::SetFly() { args.flags.flying = true;}
    inline void MoveSplineInit::SetWalk(bool enable) { args.flags.runmode = !enable;}
    inline void MoveSplineInit::SetCyclic() { args.flags.cyclic = true;}
    inline void MoveSplineInit::SetFall() { args.flags.falling = true;}
    inline void MoveSplineInit::SetVelocity(float vel) { args.velocity = vel;}

    inline void MoveSplineInit::MovebyPath(const PointsArray& controls, int32 path_offset)
    {
        m_pathRejected = false;
        args.pathOrigin = PathOrigin::Unverified;
        args.pathComplete = true;
        args.pathPointIds.clear();
        args.pathCycleSize = 0;
        args.cyclicPathStart = 1;
        args.path_Idx_offset = path_offset;
        args.path.assign(controls.begin(), controls.end());
    }

    inline void MoveSplineInit::MovebyPath(const PointsArray& controls, PathOrigin origin, bool complete, int32 path_offset)
    {
        MovebyPath(controls, path_offset);
        args.pathOrigin = origin;
        args.pathComplete = complete;
    }

    inline void MoveSplineInit::MoveTo(float x, float y, float z, bool generatePath, bool forceDestination)
    {
        Vector3 v(x, y, z);
        MoveTo(v, generatePath, forceDestination);
    }

    inline void MoveSplineInit::SetFacing(Vector3 const& spot)
    {
        args.facing.f.x = spot.x;
        args.facing.f.y = spot.y;
        args.facing.f.z = spot.z;
        args.flags.EnableFacingPoint();
    }
}
#endif // MANGOSSERVER_MOVESPLINEINIT_H
