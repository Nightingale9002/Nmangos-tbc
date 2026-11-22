#ifndef MANGOS_GEM_CONDITIONS_H
#define MANGOS_GEM_CONDITIONS_H

#include "Server/DBCStructure.h"

inline bool GemColorsMeetCondition(SpellItemEnchantmentConditionEntry const& condition, uint8 const* counts)
{
    for (uint8 i = 0; i < 5; ++i)
    {
        if (!condition.Color[i])
            continue;

        uint32 const count = counts[condition.Color[i] - 1];
        uint32 const threshold = condition.CompareColor[i] ? counts[condition.CompareColor[i] - 1] : condition.Value[i];
        switch (condition.Comparator[i])
        {
            case 2: if (count >= threshold) return false; break;
            case 3: if (count <= threshold) return false; break;
            case 5: if (count < threshold) return false; break;
        }
    }
    return true;
}

#endif
