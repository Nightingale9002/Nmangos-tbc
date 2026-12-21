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

#ifndef MANGOSSERVER_MOVESPLINEINIT_ARGS_H
#define MANGOSSERVER_MOVESPLINEINIT_ARGS_H

#include "MoveSplineFlag.h"
#include <G3D/Vector3.h>

class Unit;

namespace Movement
{
    typedef std::vector<Vector3> PointsArray;

    // Only paths produced by a successful navigation query may carry Navmesh.
    // Hand-authored paths and direct/shortcut fallbacks remain Unverified.
    // Knockback segments have already been traced against the collision world.
    enum class PathOrigin { Unverified, Navmesh, Knockback };

    union FacingInfo
    {
        struct
        {
            float x, y, z;
        } f;
        uint64  target;
        float   angle;

        FacingInfo(float o) : angle(o) {}
        FacingInfo(uint64 t) : target(t) {}
        FacingInfo() : target(0) {}
    };

    struct MoveSplineInitArgs
    {
            MoveSplineInitArgs(size_t path_capacity = 16) : path_Idx_offset(0),
                velocity(0), splineId(0), slowed(0.f), playerMovement(false), nativeMovement(false),
                pathOrigin(PathOrigin::Unverified), pathComplete(true)
            {
                path.reserve(path_capacity);
            }

            PointsArray path;
            // Absolute milliseconds for collision-tested ballistic samples.
            std::vector<int32> knockbackTimes;
            // Optional original-waypoint progress for routes expanded by navigation.
            std::vector<int32> pathPointIds;
            uint32 pathCycleSize = 0;
            uint32 cyclicPathStart = 1;
            FacingInfo facing;
            MoveSplineFlag flags;
            int32 path_Idx_offset;
            float velocity;
            uint32 splineId;
            float slowed;
            bool playerMovement;
            bool nativeMovement;
            PathOrigin pathOrigin;
            bool pathComplete;

            /** Returns true to show that the arguments were configured correctly and MoveSpline initialization will succeed. */
            bool Validate(Unit* unit) const;
            bool _checkPathBounds() const;
    };
}

#endif // MANGOSSERVER_MOVESPLINEINIT_ARGS_H
