#pragma once

namespace Combat
{
    inline float ShatterBonus(int miscValue)
    {
        switch (miscValue)
        {
            case 849: return 10.f;
            case 910: return 20.f;
            case 911: return 30.f;
            case 912: return 40.f;
            case 913: return 50.f;
            default: return 0.f;
        }
    }

    inline unsigned SecondWindProc(unsigned talent)
    {
        switch (talent)
        {
            case 29838: return 29842;
            case 29834: return 29841;
            default: return 0;
        }
    }

    inline unsigned PeriodicHealthPercent(unsigned health, unsigned amount)
    {
        return health * amount / 100;
    }

    inline float DamageBreakChance(unsigned level, unsigned damage)
    {
        unsigned const maxDamage = level > 8 ? 25 * level - 150 : 50;
        return float(damage) / maxDamage * 100.0f;
    }

    // spell_ice_lance applies before the victim's damage taken modifiers.
    inline float IceLanceModifier(unsigned effect, bool frozen)
    {
        return effect == 0 && frozen ? 3.f : 1.f;
    }
}
