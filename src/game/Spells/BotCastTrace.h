#ifndef MANGOS_BOT_CAST_TRACE_H
#define MANGOS_BOT_CAST_TRACE_H

#include "Platform/Define.h"

class Unit;

namespace botcasttrace
{
    void Record(Unit* caster, uint32 spellId, uint32 target, char const* stage,
        int32 result = -1, void const* cast = nullptr);
}

#endif
