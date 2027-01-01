#pragma once

#include "Movement/MoveSplineInitArgs.h"

namespace Movement
{
    // Returns true if only a prefix of the requested swim path is usable.
    bool RefineWaterPath(Unit const& owner, PointsArray& path, bool pureSwimmer);
}
