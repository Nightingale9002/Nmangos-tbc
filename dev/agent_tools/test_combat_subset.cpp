#include "Spells/CombatCooldowns.h"
#include "Spells/CombatMath.h"
#include <vector>
#include <stdexcept>

struct Entry
{
    int DRGroup, stack = 0;
    unsigned hitTime, hitCount;
    Entry(int group, unsigned time, unsigned count) : DRGroup(group), hitTime(time), hitCount(count) {}
};

void check(bool valid)
{
    if (!valid) throw std::logic_error("combat subset regression");
}

int main()
{
    using namespace GameplayClock;
    for (int episode = 0; episode != 2; ++episode)
    {
        Simulation sim(Steady::time_point{}, CalendarTime{Milliseconds{100000}});
        CooldownContainer cd;
        GCDMap gcd;
        auto now = CalendarNow();
        check(cd.IsGlobalCooldownExpired(now) && cd.IsEmpty());
        Combat::StartGCD(gcd, 1, 100);
        cd.AddCooldownWithCategoryRule(now, 10, 150, 5, 100, 0, false, false);
        sim.Advance(Milliseconds{50});
        check(Combat::HasGCD(gcd, 1) && !Combat::HasGCD(gcd, 2));
        check(!Combat::Ready(cd, CalendarNow(), 11, 5));
        sim.Advance(Milliseconds{50});
        Combat::UpdateGCD(gcd);
        cd.Update(CalendarNow());
        check(gcd.empty() && Combat::Ready(cd, CalendarNow(), 11, 5));
        check(!Combat::Ready(cd, CalendarNow(), 10, 0));
        sim.Advance(Milliseconds{50});
        cd.Update(CalendarNow());
        check(cd.IsEmpty());
        now = CalendarNow();
        cd.AddCooldownWithCategoryRule(now, 11, 0, 7, 60000, 0, false, true);
        check(!cd.IsGlobalCooldownExpired(now));
        std::vector<Entry> dr;
        unsigned ms = 1;
        auto clock = [&] { return ms; };
        auto level = [&] { return Combat::Level(dr, 1, true, [&](unsigned t) { return ms-t; }); };
        for (int expected : {8000, 4000, 2000})
        {
            check(Combat::Diminish(8000, level()) == expected);
            Combat::Increment(dr, 1, true, clock);
            Combat::AuraStack(dr, 1, true, clock);
            ms += 16000;
            check(level() != DIMINISHING_LEVEL_1);
            Combat::AuraStack(dr, 1, false, clock);
        }
        ms += 15000;
        check(Combat::Diminish(8000, level()) == 0);
        ms += 50;
        check(level() == DIMINISHING_LEVEL_1);
        int remaining = 25;
        Combat::TickAura(remaining, 50);
        check(remaining == 0);
    }
}
