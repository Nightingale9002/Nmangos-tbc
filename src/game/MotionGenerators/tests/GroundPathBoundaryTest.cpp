#include "MotionGenerators/GroundPathQuery.h"
#include <Detour/Include/DetourNavMeshBuilder.h>
#include <Detour/Include/DetourAlloc.h>
#include <cstdio>
#include <stdexcept>
#include <thread>

int main()
{
    unsigned checks = 0;
    auto check = [&](bool ok, char const* why) { ++checks; if (!ok) throw std::runtime_error(why); };
    unsigned short vertices[] = {0,0,0, 0,0,20, 20,0,20, 20,0,0};
    unsigned short polygons[12];
    std::fill(std::begin(polygons), std::end(polygons), 0xffff);
    for (unsigned i = 0; i < 4; ++i) polygons[i] = i;
    unsigned short flags[] = {1}; unsigned char areas[] = {1};
    dtNavMeshCreateParams params{};
    params.verts = vertices; params.vertCount = 4; params.polys = polygons;
    params.polyFlags = flags; params.polyAreas = areas; params.polyCount = 1; params.nvp = 6;
    params.bmax[0] = params.bmax[2] = 20; params.bmax[1] = 2;
    params.cs = 1; params.ch = .2f; params.walkableHeight = 2;
    params.walkableRadius = .5f; params.walkableClimb = 1; params.buildBvTree = true;
    unsigned char* data = nullptr; int size = 0;
    check(dtCreateNavMeshData(&params, &data, &size), "tile construction");
    dtNavMesh* mesh = dtAllocNavMesh();
    check(dtStatusSucceed(mesh->init(data, size, DT_TILE_FREE_DATA)), "tile initialization");
    dtNavMeshQuery query; check(dtStatusSucceed(query.init(mesh, 128)), "query initialization");
    dtQueryFilter filter; filter.setIncludeFlags(1);
    using Q = Movement::GroundPathQuery;
    Q::Vertex start{{{-.17f,.34f,10}}, 0}; float extent[] = {2,2,2}, nearest[3];
    query.findNearestPoly(start.point.data(), extent, &filter, &start.ref, nearest);
    check(start.ref != 0, "nearest polygon at knockback landing");
    bool staticClear = true, dynamicClear = true;
    Q ground(*mesh, query, filter, 1.95f, .3f,
        [&](auto const&, auto const&, float, float, float) { return dynamicClear ? 1.f : 0.f; },
        [&](auto const&, auto const&, float, float, float) { return staticClear ? 1.f : 0.f; });
    Q::Point target{{5,0,10}}; Q::Vertex end;
    check(ground.Trace(start, target, end), "walk off-margin landing back onto connected surface");
    check(dtVdist2D(end.point.data(), target.data()) < .001f, "trace reaches target");
    std::vector<Q::Vertex> route;
    check(ground.FindRoute(start, target, route), "route reconnects same landing");
    check(route.size() >= 3 && route.front().point == start.point, "route preserves real start and join");
    check(route[1].point[0] == 0 && route[1].point[1] == start.point[1], "join preserves physical feet height");
    staticClear = false;
    check(!ground.Trace(start, target, end), "wall blocks outside join");
    check(!ground.FindRoute(start, target, route) && route.empty(), "route cannot bypass join wall");
    staticClear = true; dynamicClear = false;
    check(!ground.Trace(start, target, end), "closed dynamic obstacle blocks join");
    dynamicClear = true;
    start.point[0] = -.51f;
    check(!ground.Trace(start, target, end), "no unchecked bridge beyond baked navmesh margin");
    start.point = {{-.17f,1.1f,10}};
    check(!ground.Trace(start, target, end), "no cross-floor join beyond baked climb");
    start.point = {{1,0,10}};
    check(ground.Trace(start, target, end), "ordinary inside-poly movement remains executable");

    // A blocked connection must retain its closest executable contact, while
    // a finite obstacle must still allow the search to find a route around it.
    bool closedDoor = true, finiteWall = false;
    Q blocked(*mesh, query, filter, 1.95f, .3f,
        [&](Q::Point const& a, Q::Point const& b, float, float, float radius)
        {
            if (!closedDoor || b[0] <= a[0]) return 1.f;
            float const t = (7.f - radius - a[0]) / (b[0] - a[0]);
            if (t < 0.f || t >= 1.f) return 1.f;
            float const z = a[2] + (b[2] - a[2]) * t;
            return finiteWall && (z < 8.f || z > 12.f) ? 1.f : t;
        },
        [](auto const&, auto const&, float, float, float) { return 1.f; });
    target = {{12,0,10}};
    check(!blocked.FindRoute(start, target, route), "closed door remains impassable");
    check(route.size() > 1 && route.back().point[0] > 6.69f && route.back().point[0] < 6.7f,
        "blocked search retains closest safe contact prefix");
    for (size_t i = 1; i < route.size(); ++i)
        check(blocked.Trace(route[i - 1], route[i].point, end), "blocked prefix is executable");
    check(blocked.GetStatistics().traces < 2000, "closed search avoids redundant clearance checks");
    finiteWall = true;
    check(blocked.FindRoute(start, target, route), "finite obstacle permits detour");
    for (size_t i = 1; i < route.size(); ++i)
        check(blocked.Trace(route[i - 1], route[i].point, end), "detour edges are executable");
    closedDoor = false;
    check(blocked.FindRoute(start, target, route), "opening obstacle is visible to next search");

    unsigned dynamicSweeps = 0, staticSweeps = 0;
    Q tallClear(*mesh, query, filter, 3.f, .3f,
        [&](auto const&, auto const&, float, float, float) { ++dynamicSweeps; return 1.f; },
        [&](auto const&, auto const&, float, float, float) { ++staticSweeps; return 1.f; });
    check(tallClear.Trace(start, target, end) && end.point == target, "clear tall-body straight trace reaches target");
    check(dynamicSweeps == 1 && staticSweeps == 1, "clear straight trace combines repeated body sweeps");
    dynamicSweeps = staticSweeps = 0;
    std::vector<Q::Vertex> surface;
    check(tallClear.Trace(start, target, end, &surface), "surface-following trace remains executable");
    check(surface.size() > 2 && dynamicSweeps > 1 && staticSweeps > 1,
        "surface-following trace retains per-step sweeps");

    std::vector<Q::Obstacle> fire{{{{7, 0, 10}}, 2.5f}};
    auto clear = [](auto const&, auto const&, float, float, float) { return 1.f; };
    Q avoiding(*mesh, query, filter, 1.95f, .3f, clear, clear, &fire);
    check(!avoiding.Trace(start, target, end) && end.point[0] < 4.5f, "fire stops a direct trace before contact");
    check(avoiding.FindRoute(start, target, route), "native search routes around fire inside a single polygon");
    check(route.size() >= 3 && route.back().point == target, "fire detour reaches the original destination");
    for (size_t i = 1; i < route.size(); ++i)
        check(avoiding.Trace(route[i - 1], route[i].point, end), "smoothing keeps fire detour edges clear");
    check(ground.Trace(start, target, end), "query-local fire does not alter shared navigation");
    Q::Vertex inFire{{{7.9f, 0, 10}}, start.ref};
    check(!avoiding.Trace(inFire, start.point, end) && end.point == inFire.point, "escape does not go deeper into fire");
    check(avoiding.FindRoute(inFire, target, route), "mover already in fire can leave it");
    Q::Vertex west{{{1, 0, 10}}, start.ref};
    target = {{19.5f, 0, 10}};
    fire[0].center = {{10.25f, 0, 10}};
    fire[0].radius = 9.1f;
    fire.push_back({{{10.25f, 0, 1}}, 8.5f});
    fire.push_back({{{10.25f, 0, 19}}, 8.5f});
    check(!avoiding.FindRoute(west, target, route), "overlapping fire can fully divide a floor");
    for (size_t i = 1; i < route.size(); ++i)
        check(avoiding.Trace(route[i - 1], route[i].point, end), "blocked fire route returns a proved prefix");

    // Simulate one expensive collision sweep consuming the rest of the budget
    // while the query is still tracing a long route toward a sealed passage.
    Q* active = nullptr;
    dynamicSweeps = staticSweeps = 0;
    Q interrupted(*mesh, query, filter, 3.f, .3f,
        [&](auto const&, auto const&, float, float, float)
        {
            if (++dynamicSweeps == 1)
            {
                active->SetBudgetUs(1);
                std::this_thread::sleep_for(std::chrono::milliseconds(2));
            }
            return 1.f;
        },
        [&](auto const&, auto const&, float, float, float) { ++staticSweeps; return 1.f; }, &fire);
    active = &interrupted;
    check(!interrupted.Trace(west, target, end), "timed out trace cannot cross sealed fire");
    check(dynamicSweeps == 1 && staticSweeps == 0 && interrupted.BudgetWasSpent(),
        "sealed route stops the next collision sweep after time expires");
    check(end.point == west.point, "timed out trace does not report unchecked progress");
    check(!interrupted.FindRoute(west, target, route) && route.empty(), "exhausted trace skips further search");

    using Budget = Movement::GroundObstacleBudget;
    using namespace std::chrono_literals;
    Budget budget;
    Budget::Map const room{544, 1}, otherInstance{544, 2};
    auto const time = Budget::Clock::time_point{} + 1ms;
    auto const denied = Budget::Clock::time_point{};
    check(budget.Begin(100, room, 1, time) == time + 20ms, "first search receives the map budget");
    check(budget.Begin(100, room, 2, time) == denied, "map cannot start overlapping searches");
    check(budget.Begin(100, otherInstance, 1, time) == time + 20ms, "separate instance can query independently");
    budget.Finish(100, otherInstance, 1, time, time + 1ms, false);
    budget.Finish(100, room, 1, time, time + 7ms, false);
    check(budget.Begin(100, room, 2, time + 7ms) == time + 20ms, "elapsed time reduces the next query budget");
    budget.Finish(100, room, 2, time + 7ms, time + 20ms, true);
    for (unsigned mover = 3; mover <= 25; ++mover)
        check(budget.Begin(100, room, mover, time + 20ms) == denied, "sealed fight defers remaining raid members");
    check(budget.Begin(150, room, 2, time + 50ms) == denied, "timed out bot cannot repeat the search next tick");
    check(budget.Begin(150, room, 3, time + 50ms) == time + 70ms, "next tick can serve waiting raid members");
    budget.Finish(150, room, 3, time + 50ms, time + 50ms, false);
    check(budget.Begin(200, otherInstance, 2, time + 100ms) == time + 120ms, "retry delay follows the instance");
    budget.Finish(200, otherInstance, 2, time + 100ms, time + 101ms, false);
    check(budget.Begin(1150, room, 2, time + 1050ms) == time + 1070ms, "failed query can retry after the delay");
    budget.Finish(1150, room, 2, time + 1050ms, time + 1051ms, false);
    dtFreeNavMesh(mesh);
    std::printf("GroundPathBoundary checks=%u\n", checks);
}
