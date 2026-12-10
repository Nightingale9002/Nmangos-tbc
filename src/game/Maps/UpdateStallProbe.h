#pragma once

// [STALL 2026-12-10 站长口径] **一次性停顿探针的共享上下文**（只读诊断，不改任何行为）。
//
// 病根：`[SLOW-WORLD]` 只在"一次 World::Update 自身耗时 >= 500ms"时打印，而且是事后汇总；
//   玩家感知的"卡一下"有时落在 tick 之间的空档（DB 查询、线程切换、GC 式批量释放），
//   这时 `[SLOW-WORLD]` 不打印，光看日志查不出"卡在哪张图/哪个 bot 的哪一段"。
//
// 做法：地图线程在进入每个阶段前把"当前上下文"写进这里（4 个 uint32 + 1 个指针，无锁原子写），
//   世界线程在 loop 间隔超阈值时读一次并打印 `[STALL]`。正常运行时不打印、不分配、不加锁；
//   同一进程 60 秒最多一条，避免刷屏。

#include <atomic>

class Player;

namespace stallprobe
{
    struct Context
    {
        std::atomic<uint32> mapId{0};
        std::atomic<uint32> instanceId{0};
        std::atomic<uint32> playerGuid{0};
        std::atomic<uint32> playerClass{0};
        std::atomic<unsigned long long> phaseStartMs{0};
        std::atomic<char const*> phase{nullptr};
    };

    inline Context& Get()
    {
        static Context ctx;
        return ctx;
    }

    inline void SetMap(uint32 mapId, uint32 instanceId)
    {
        Context& c = Get();
        c.mapId.store(mapId, std::memory_order_relaxed);
        c.instanceId.store(instanceId, std::memory_order_relaxed);
        c.playerGuid.store(0, std::memory_order_relaxed);
        c.playerClass.store(0, std::memory_order_relaxed);
        c.phase.store("map", std::memory_order_relaxed);
        c.phaseStartMs.store(0, std::memory_order_relaxed);
    }

    inline void SetPhase(char const* phase, uint32 playerGuid, uint32 playerClass, unsigned long long startMs)
    {
        Context& c = Get();
        c.phase.store(phase, std::memory_order_relaxed);
        c.playerGuid.store(playerGuid, std::memory_order_relaxed);
        c.playerClass.store(playerClass, std::memory_order_relaxed);
        c.phaseStartMs.store(startMs, std::memory_order_relaxed);
    }
}
