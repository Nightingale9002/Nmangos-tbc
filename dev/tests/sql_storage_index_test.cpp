// Standalone: g++ -std=c++17 -Isrc/shared dev/tests/sql_storage_index_test.cpp -o sql-storage-index-test
// Optional argument: fixtures containing table-name max-exclusive count, followed by IDs.
#include "Database/SQLStorageIndex.h"
#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <random>
#include <string>
#ifdef __GLIBC__
#include <malloc.h>
#endif

static std::uint64_t checks = 0;
static void Check(bool value)
{
    ++checks;
    if (!value)
    {
        std::cerr << "check failed: " << checks << '\n';
        std::exit(1);
    }
}

static std::uint64_t HeapBytes()
{
#ifdef __GLIBC__
    auto const info = mallinfo();
    return std::uint64_t(info.uordblks) + info.hblkhd;
#else
    return 0;
#endif
}

template<class Lookup>
static std::pair<double, std::uintptr_t> Benchmark(Lookup lookup, std::vector<std::uint32_t> const& queries)
{
    auto const start = std::chrono::steady_clock::now();
    std::uintptr_t sum = 0;
    for (int repeat = 0; repeat < 4; ++repeat)
        for (auto id : queries)
            sum += reinterpret_cast<std::uintptr_t>(lookup(id));
    return {std::chrono::duration<double, std::nano>(std::chrono::steady_clock::now() - start).count() / (queries.size() * 4), sum};
}

static void Fixture(std::string const& label, std::uint32_t limit, std::vector<std::uint32_t> const& ids, bool benchmark)
{
    SQLStorageIndex index;
    std::vector<char> records(ids.size());
    auto const before = HeapBytes();
    index.Reset(limit, ids.size());
    for (std::size_t i = 0; i < ids.size(); ++i)
        index.Set(ids[i], &records[i]);
    auto const indexBytes = HeapBytes() - before;
    std::vector<char*> flat(limit, nullptr);
    for (std::size_t i = 0; i < ids.size(); ++i)
        flat[ids[i]] = &records[i];

    // Compare every ID, including absent IDs and unallocated pages, with the old index.
    for (std::uint32_t id = 0; id < limit; ++id)
        Check(index.Lookup(id) == flat[id]);
    Check(!index.Lookup(limit));
    Check(!index.Lookup(std::numeric_limits<std::uint32_t>::max()));

    if (benchmark && !ids.empty())
    {
        std::mt19937 random(90125);
        std::vector<std::uint32_t> queries(1 << 20);
        for (auto& id : queries)
            id = random() % 5 ? ids[random() % ids.size()] : random() % (std::uint64_t(limit) + 2);
        std::vector<double> oldTimes, newTimes;
        for (int run = 0; run < 7; ++run)
        {
            auto oldLookup = [&](std::uint32_t id) { return id < limit ? flat[id] : nullptr; };
            auto newLookup = [&](std::uint32_t id) { return index.Lookup(id); };
            auto oldResult = run % 2 ? Benchmark(oldLookup, queries) : Benchmark(newLookup, queries);
            auto newResult = run % 2 ? Benchmark(newLookup, queries) : Benchmark(oldLookup, queries);
            if (!(run % 2))
                std::swap(oldResult, newResult);
            Check(oldResult.second == newResult.second);
            oldTimes.push_back(oldResult.first);
            newTimes.push_back(newResult.first);
        }
        std::sort(oldTimes.begin(), oldTimes.end());
        std::sort(newTimes.begin(), newTimes.end());
        std::cout << label << " old_bytes=" << std::uint64_t(limit) * sizeof(char*)
                  << " new_heap_bytes=" << indexBytes << " old_ns=" << oldTimes[3]
                  << " new_ns=" << newTimes[3] << '\n';
    }

    for (std::size_t i = 0; i < ids.size(); i += 7)
    {
        index.Erase(ids[i]);
        flat[ids[i]] = nullptr;
    }
    index.Erase(limit);
    for (std::uint32_t id = 0; id < limit; ++id)
        Check(index.Lookup(id) == flat[id]);
    index.Clear();
    Check(!index.Lookup(0));
    Check(!index.Lookup(limit / 2));
    index.Reset(2, 2);
    char replacement = 'x';
    index.Set(1, &replacement);
    Check(index.Lookup(1) == &replacement);
    Check(!index.Lookup(0));
    index.Reset(limit, ids.size());
    for (auto id : ids)
        Check(!index.Lookup(id));
}

int main(int argc, char** argv)
{
    Fixture("empty", 0, {}, false);
    Fixture("small", 1024, {0, 1, 1023}, false);
    Fixture("pages", 8193, {0, 1023, 1024, 2047, 4096, 8192}, false);
    std::vector<std::uint32_t> dense;
    for (std::uint32_t id = 0; id < 16000; ++id)
        if (id % 3)
            dense.push_back(id);
    Fixture("dense", 16000, dense, false);
    // Replacing a record must preserve the latest pointer without moving either record.
    SQLStorageIndex replacement;
    char oldRecord = 1, newRecord = 2;
    replacement.Reset(5800003, 2);
    replacement.Set(5800002, &oldRecord);
    replacement.Set(5800002, &newRecord);
    Check(replacement.Lookup(5800002) == &newRecord);
    Check(oldRecord == 1);
    replacement.Erase(5000000); // Missing page: no allocation or new record.
    Check(!replacement.Lookup(5000000));
    replacement.Reset(std::numeric_limits<std::uint32_t>::max(), 1);
    replacement.Set(std::numeric_limits<std::uint32_t>::max() - 1, &newRecord);
    Check(replacement.Lookup(std::numeric_limits<std::uint32_t>::max() - 1) == &newRecord);
    Check(!replacement.Lookup(std::numeric_limits<std::uint32_t>::max()));
    if (argc > 1)
    {
        std::ifstream input(argv[1]);
        Check(input.good());
        std::string label;
        std::uint32_t limit, count;
        while (input >> label >> limit >> count)
        {
            std::vector<std::uint32_t> ids(count);
            for (auto& id : ids)
                Check(bool(input >> id));
            Fixture(label, limit, ids, argc <= 2);
        }
        Check(input.eof());
    }
    std::cout << "PASS checks=" << checks << '\n';
}
