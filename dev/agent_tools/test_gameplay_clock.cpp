#include "Util/GameplayClock.h"
#include <cassert>
#include <thread>

int main()
{
    using namespace GameplayClock;
    auto const steady = Steady::now();
    assert(SteadyNow() >= steady);
    CalendarTime const calendar{Milliseconds{1700000000000LL}};
    {
        Simulation clock(steady, calendar);
        auto const gcdExpiry = SteadyNow() + Milliseconds{1500};
        auto const categoryExpiry = CalendarNow() + Milliseconds{15000};
        for (int i = 0; i < 29; ++i)
            clock.Advance(Milliseconds{50});
        assert(SteadyNow() < gcdExpiry);
        std::thread mapReader([&] {
            assert(SteadyNow() == steady + Milliseconds{1450});
            assert(CalendarNow() == calendar + Milliseconds{1450});
        });
        mapReader.join();
        clock.Advance(Milliseconds{50});
        assert(SteadyNow() == gcdExpiry);
        assert(CalendarNow() < categoryExpiry);
        for (int i = 0; i < 270; ++i)
            clock.Advance(Milliseconds{50});
        assert(CalendarNow() == categoryExpiry);
        try { clock.Advance(Milliseconds{-50}); assert(false); }
        catch (std::out_of_range const&) {}
        try { Simulation second(steady, calendar); assert(false); }
        catch (std::logic_error const&) {}
    }
    assert(SteadyNow() >= steady);
    assert(elapsedMs.load() == RealTime);
}
