#ifndef NAMREEB_PERIODIC_ACTION_HPP
#define NAMREEB_PERIODIC_ACTION_HPP

#include <algorithm>
#include <array>
#include <cstdint>

namespace NamreebAnticheat
{
// Tracks input timing, not spell completion/cooldowns. A hit is evidence for review only.
class PeriodicActionTracker
{
public:
    struct Key
    {
        std::uint16_t opcode;
        std::uint64_t subject;
        std::uint32_t menu = 0, option = 0;
        bool operator==(Key const& other) const
        {
            return opcode == other.opcode && subject == other.subject && menu == other.menu && option == other.option;
        }
    };
    struct Evidence
    {
        std::uint32_t count, elapsed, minimum, maximum;
    };

    bool Observe(Key const& key, std::uint32_t now, Evidence& evidence)
    {
        Entry* entry = nullptr;
        for (auto& candidate : _entries)
            if (candidate.count && candidate.key == key)
            {
                entry = &candidate;
                break;
            }
        if (!entry)
        {
            entry = &_entries.front();
            for (auto& candidate : _entries)
                if (!candidate.count)
                {
                    entry = &candidate;
                    break;
                }
                else if (now - candidate.last > now - entry->last)
                    entry = &candidate;
            *entry = {};
        }

        std::uint32_t const interval = now - entry->last;
        std::uint32_t const minimum = entry->count == 1 ? interval : std::min(entry->minimum, interval);
        std::uint32_t const maximum = entry->count == 1 ? interval : std::max(entry->maximum, interval);
        // Ignore bursts and long gaps. Require five minutes of tightly periodic requests.
        if (!entry->count || interval < 50 || interval > 300000 || maximum - minimum > 50)
        {
            *entry = {};
            entry->key = key;
            entry->first = now;
        }
        else
        {
            entry->minimum = minimum;
            entry->maximum = maximum;
        }
        entry->last = now;
        ++entry->count;
        if (entry->count < 48 || now - entry->first < 300000 || entry->reported)
            return false;
        evidence = { entry->count, now - entry->first, entry->minimum, entry->maximum };
        entry->reported = true;
        return true;
    }

    void Clear() { _entries = {}; }

private:
    struct Entry
    {
        Key key{};
        std::uint32_t first = 0, last = 0, count = 0, minimum = 0, maximum = 0;
        bool reported = false;
    };
    std::array<Entry, 16> _entries{};
};
}
#endif
