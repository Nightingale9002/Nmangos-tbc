#include "MotionGenerators/GroundPathQuery.h"
#include <Detour/Include/DetourNavMeshBuilder.h>
#include <Detour/Include/DetourAlloc.h>
#include <cstdio>
#include <stdexcept>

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
    dtFreeNavMesh(mesh);
    std::printf("GroundPathBoundary checks=%u\n", checks);
}
