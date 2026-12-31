#ifndef MANGOS_GAMEPLAY_CLOCK_H
#define MANGOS_GAMEPLAY_CLOCK_H

#include <atomic>
#include <chrono>
#include <cstdint>
#include <limits>
#include <stdexcept>

// Gameplay reads these clocks; real network/SQL deadlines and benchmarks must not.
// Live mode is the default. An isolated runner may own one Simulation per process
// for its entire lifetime; start/stop it only with gameplay threads quiescent.
namespace GameplayClock
{
using Milliseconds = std::chrono::milliseconds;
using Steady = std::chrono::steady_clock;
using Calendar = std::chrono::system_clock;
using CalendarTime = std::chrono::time_point<Calendar, Milliseconds>;

inline constexpr std::int64_t RealTime = -1;
inline std::atomic<std::int64_t> elapsedMs{RealTime};
inline Steady::time_point steadyOrigin;
inline CalendarTime calendarOrigin;

class Simulation
{
public:
    Simulation(Steady::time_point steady, CalendarTime calendar)
    {
        if (elapsedMs.load(std::memory_order_relaxed) != RealTime)
            throw std::logic_error("Gameplay simulation clock already in use");
        steadyOrigin = steady;
        calendarOrigin = calendar;
        elapsedMs.store(0, std::memory_order_release);
    }

    Simulation(Simulation const&) = delete;
    Simulation& operator=(Simulation const&) = delete;

    ~Simulation() { elapsedMs.store(RealTime, std::memory_order_release); }

    // Sole writer is the runner's tick thread. Readers (including map workers)
    // all see a frozen timestamp until the next explicit advance.
    void Advance(Milliseconds diff)
    {
        auto const old = elapsedMs.load(std::memory_order_relaxed);
        if (diff.count() <= 0 || diff.count() > (std::numeric_limits<std::int32_t>::max)() - old)
            throw std::out_of_range("Invalid gameplay simulation advance");
        elapsedMs.store(old + diff.count(), std::memory_order_release);
    }
};

inline Steady::time_point SteadyNow()
{
    auto const ms = elapsedMs.load(std::memory_order_acquire);
    return ms == RealTime ? Steady::now() : steadyOrigin + Milliseconds(ms);
}

inline CalendarTime CalendarNow()
{
    auto const ms = elapsedMs.load(std::memory_order_acquire);
    return ms == RealTime ? std::chrono::time_point_cast<Milliseconds>(Calendar::now())
                          : calendarOrigin + Milliseconds(ms);
}
}
#endif
