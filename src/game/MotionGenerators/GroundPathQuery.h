#ifndef MANGOS_GROUND_PATH_QUERY_H
#define MANGOS_GROUND_PATH_QUERY_H

#include <Detour/Include/DetourNavMesh.h>
#include <Detour/Include/DetourNavMeshQuery.h>
#include <Detour/Include/DetourCommon.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <functional>
#include <limits>
#include <map>
#include <mutex>
#include <queue>
#include <tuple>
#include <utility>
#include <vector>

namespace Movement
{
    // Account for synchronous obstacle searches together. Maps can update on
    // different workers, so the allowance follows the map, not the thread.
    class GroundObstacleBudget
    {
    public:
        using Clock = std::chrono::steady_clock;
        using Map = std::pair<std::uint32_t, std::uint32_t>;

        Clock::time_point Begin(std::uint32_t tick, Map map, std::uint32_t mover, Clock::time_point now)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            if (m_tick != tick)
            {
                m_tick = tick;
                m_maps.clear();
                for (auto it = m_retryAfter.begin(); it != m_retryAfter.end();)
                {
                    if (it->second <= now)
                        it = m_retryAfter.erase(it);
                    else
                        ++it;
                }
            }
            auto const retry = m_retryAfter.find({map, mover});
            if (retry != m_retryAfter.end() && retry->second > now)
                return {};
            auto& state = m_maps[map];
            if (state.running || state.used >= Allowance)
                return {};
            state.running = true;
            return now + (Allowance - state.used);
        }

        void Finish(std::uint32_t tick, Map map, std::uint32_t mover, Clock::time_point started,
                    Clock::time_point finished, bool exhausted)
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            // World update waits for its map workers before advancing the tick.
            auto const it = m_maps.find(map);
            if (m_tick != tick || it == m_maps.end())
                return;
            it->second.used += finished - started;
            it->second.running = false;
            if (exhausted)
                m_retryAfter[{map, mover}] = finished + std::chrono::seconds(1);
        }

    private:
        static constexpr std::chrono::milliseconds Allowance{20};
        struct State { Clock::duration used{}; bool running = false; };
        std::mutex m_mutex;
        std::uint32_t m_tick = 0;
        std::map<Map, State> m_maps;
        std::map<std::pair<Map, std::uint32_t>, Clock::time_point> m_retryAfter;
    };

    // Query-local body clearance. The navmesh and every tile/link remain read-only.
    // Coordinates in this helper use Detour's {world Y, world Z, world X} order.
    class GroundPathQuery
    {
    public:
        using Clock = std::chrono::steady_clock;
        using Point = std::array<float, 3>;
        struct Vertex { Point point; dtPolyRef ref; };
        struct Obstacle { Point center; float radius; };
        using Sweep = std::function<float(Point const&, Point const&, float, float, float)>;
        // World XY, from/to. The caller snapshots its allowed area once per search.
        using StepAllowed = std::function<bool(float, float, float, float)>;
        void SetStepAllowed(StepAllowed const& check) { m_stepAllowed = check; }
        using GroundHeight = std::function<bool(Point&, float)>;
        struct Statistics { unsigned traces = 0, expanded = 0; };
        Statistics const& GetStatistics() const { return m_statistics; }

        // A collision sweep already in progress can finish. Keep only the
        // proved prefix when time expires and stop issuing further sweeps.
        void SetBudgetUs(unsigned long long us) const
        {
            SetDeadline(us ? Clock::now() + std::chrono::microseconds(us) : Clock::time_point::max());
        }
        void SetDeadline(Clock::time_point deadline) const
        {
            m_deadline = deadline;
            m_budgetSpent = false;
        }
        bool BudgetExhausted() const
        {
            if (!m_budgetSpent && m_deadline != Clock::time_point::max())
                m_budgetSpent = Clock::now() >= m_deadline;
            return m_budgetSpent;
        }
        bool BudgetWasSpent() const { return m_budgetSpent; }

        GroundPathQuery(dtNavMesh const& mesh, dtNavMeshQuery const& query, dtQueryFilter const& filter,
                        float height, float radius, Sweep dynamicSweep, Sweep staticSweep,
                        std::vector<Obstacle> const* obstacles = nullptr, GroundHeight groundHeight = {})
            : m_mesh(mesh), m_query(query), m_filter(filter), m_height(height), m_radius(radius),
              m_dynamicSweep(dynamicSweep), m_staticSweep(staticSweep), m_obstacles(obstacles),
              m_groundHeight(groundHeight) {}

        // Every accepted edge has a real connected navmesh ray, additional
        // radius clearance, and clearance against currently present obstacles.
        // On obstruction 'end' is the safe contact point, not the requested end.
        // [2026-12-11 修复] 出参必须在**任何** false 之前写成"一步未走"的起点：
        //   以前预算检查在 `end = start` 之前，超时返回 false 时出参完全没写，
        //   `FindRoute()` 与 `PathFinder::ConstrainGroundPath()` 的局部 `Vertex` 没初始化，
        //   读出来是栈垃圾、会被当成路径终点（离线复现：end 仍是调用方的旧值）。
        bool Trace(Vertex const& start, Point const& target, Vertex& end, std::vector<Vertex>* surfacePath = nullptr,
                   std::vector<Vertex>* joinPath = nullptr) const
        {
            end = start;
            if (BudgetExhausted())
                return false;
            ++m_statistics.traces;
            auto const* header = Header(start.ref);
            if (!header)
                return false;
            auto* prefix = surfacePath ? surfacePath : joinPath;
            Vertex raised = start;
            if (!JoinSurface(start, end, prefix ? &raised : nullptr))
                return false;
            if (prefix && raised.point != start.point)
            {
                prefix->push_back(raised);
                if (joinPath && !surfacePath)
                    prefix->push_back(end);
            }
            if (surfacePath && dtVdistSqr(start.point.data(), end.point.data()) > 1e-8f)
                surfacePath->push_back(end);
            Vertex const origin = end;
            float const length = dtVdist2D(origin.point.data(), target.data());
            float const spacing = std::max(header->walkableRadius, m_radius);
            if (!(spacing > 0.f))
                return false;
            int const count = std::max(1, int(std::ceil(length / spacing)));
            // A clear sweep of a fixed straight line also clears its substeps.
            // Surface-following traces bend with the floor and cannot reuse it.
            // Blocked sweeps retain the original per-step contact calculation.
            bool const linear = !surfacePath && count > 1;
            bool const dynamicClear = linear && m_dynamicSweep(origin.point, target, m_height * 0.5f, m_height, m_radius) >= 1.f;
            if (BudgetExhausted())
                return false;
            float const clearBottom = header->walkableHeight;
            bool const staticClear = linear && m_height > clearBottom &&
                m_staticSweep(origin.point, target, clearBottom, m_height, m_radius) >= 1.f;
            for (int i = 1; i <= count; ++i)
            {
                if (BudgetExhausted())
                    return false;
                Point next;
                dtVlerp(next.data(), origin.point.data(), target.data(), float(i) / count);
                dtPolyRef visited[64];
                int visitedCount = 0;
                float hit = 0.f, normal[3];
                dtStatus const status = m_query.raycast(end.ref, end.point.data(), next.data(), &m_filter,
                    &hit, normal, visited, &visitedCount, 64);
                if (dtStatusFailed(status) || (status & DT_BUFFER_TOO_SMALL) || !visitedCount)
                    return false;
                bool const wall = hit < 1.f;
                if (wall)
                    dtVlerp(next.data(), end.point.data(), next.data(), std::max(0.f, hit));
                dtPolyRef const nextRef = visited[visitedCount - 1];
                float surface = next[1];
                if (dtStatusFailed(m_query.getPolyHeight(nextRef, next.data(), &surface)))
                    return false;
                auto const* nextHeader = Header(nextRef);
                if (!nextHeader)
                    return false;
                // The requested line must follow the connected surface. Detour's
                // baked climb, rather than a world-space floor sweep, admits steps.
                float const climb = std::min(header->walkableClimb, nextHeader->walkableClimb);
                // A surface-following detour can bend over stairs, but its
                // last polygon must still support the requested corridor height.
                if ((!surfacePath || i == count) && std::fabs(surface - next[1]) > climb)
                    return false;
                if (surfacePath)
                    next[1] = surface;
                float const bakedRadius = std::min(header->walkableRadius, nextHeader->walkableRadius);
                if (!RadiusClear(end, next, std::max(0.f, m_radius - bakedRadius)))
                    return false;
                float fraction = ObstacleContact(end.point, next);
                if (BudgetExhausted())
                    return false;
                if (fraction > 0.f && !dynamicClear)
                    fraction = std::min(fraction, m_dynamicSweep(end.point, next, m_height * 0.5f, m_height, m_radius));
                if (BudgetExhausted())
                    return false;
                float const bakedHeight = std::min(header->walkableHeight, nextHeader->walkableHeight);
                if (fraction > 0.f && m_height > bakedHeight && !(staticClear && bakedHeight >= clearBottom))
                    fraction = std::min(fraction, m_staticSweep(end.point, next, bakedHeight, m_height, m_radius));
                if (BudgetExhausted())
                    return false;
                fraction = std::clamp(fraction, 0.f, 1.f);
                if (fraction < 1.f)
                {
                    // CapsuleSweep uses radius * .002 as its contact tolerance.
                    // Keep the stored endpoint outside that numerical contact
                    // band so retracing the same prefix remains executable.
                    float const distance = dtVdist(end.point.data(), next.data());
                    if (distance > 0.f)
                        fraction = std::max(0.f, fraction - m_radius * .004f / distance);
                    dtVlerp(end.point.data(), end.point.data(), next.data(), fraction);
                    if (surfacePath && fraction > 0.f)
                        surfacePath->push_back(end);
                    return false;
                }
                end = {next, nextRef};
                if (surfacePath)
                    surfacePath->push_back(end);
                header = nextHeader;
                if (wall)
                    return false;
            }
            return true;
        }

        // Search a local lattice only when the original corridor is blocked.
        // Each expansion uses Trace, so a closed connection is excluded before
        // choosing its successor. This also handles obstacles inside one poly.
        // The bounded search returns its closest reachable prefix if no complete
        // connection is found; it never substitutes an unproved two-point line.
        bool FindRoute(Vertex const& start, Point const& target, std::vector<Vertex>& route) const
        {
            route.clear();
            if (BudgetExhausted())
                return false;
            auto const* header = Header(start.ref);
            if (!header)
                return false;
            Vertex origin;
            Vertex raised = start;
            if (!JoinSurface(start, origin, &raised))
                return false;
            float const step = std::max(header->walkableRadius * 2.f, m_radius);
            if (!(step > 0.f))
                return false;
            // A chain of temporary hazards can require a room-scale detour at
            // the same lattice spacing. Favor progress toward the goal within
            // the shared map deadline while validating each edge as before.
            bool const hasObstacles = m_obstacles && !m_obstacles->empty();
            unsigned const maxNodes = hasObstacles ? 2048 : 512;
            float const goalWeight = hasObstacles ? 2.f : 1.f;
            struct Node { Vertex vertex; int x, y, parent; float cost; bool closed; };
            struct Open
            {
                float score; unsigned index;
                bool operator<(Open const& other) const { return score > other.score; }
            };
            std::vector<Node> nodes;
            nodes.reserve(maxNodes);
            std::map<std::tuple<int, int, dtPolyRef>, unsigned> known;
            std::priority_queue<Open> open;
            nodes.push_back({origin, 0, 0, -1, 0.f, false});
            known[{0, 0, start.ref}] = 0;
            open.push({dtVdist2D(start.point.data(), target.data()), 0});
            unsigned best = 0;
            Vertex bestEnd = origin;
            std::vector<Vertex> bestTail;
            float bestDistance = dtVdist2D(start.point.data(), target.data());
            bool complete = false;
            unsigned obstacleConnections = 0;
            while (!open.empty())
            {
                if (BudgetExhausted())
                    break;
                unsigned const current = open.top().index;
                open.pop();
                if (nodes[current].closed)
                    continue;
                nodes[current].closed = true;
                ++m_statistics.expanded;
                Node const node = nodes[current];
                Vertex reachable = node.vertex;
                std::vector<Vertex> tail;
                // Long visibility tests at every expanded lattice node turn a
                // closed doorway into thousands of redundant long sweeps.
                // Probe once at the start, then connect only near the goal.
                bool tryConnection = current == 0 || dtVdist2D(node.vertex.point.data(), target.data()) <= step * 1.5f;
                if (!tryConnection && hasObstacles && obstacleConnections < 6
                    && ObstacleContact(node.vertex.point, target) >= 1.f)
                {
                    ++obstacleConnections;
                    tryConnection = true;
                }
                bool const connected = tryConnection && Trace(node.vertex, target, reachable, &tail);
                float const distance = dtVdist2D(reachable.point.data(), target.data());
                if (distance < bestDistance || connected)
                {
                    bestDistance = distance;
                    best = current;
                    bestEnd = reachable;
                    bestTail.swap(tail);
                }
                if (connected)
                {
                    complete = true;
                    break;
                }
                if (nodes.size() >= maxNodes)
                    continue;
                for (int x = -1; x <= 1 && !BudgetExhausted(); ++x)
                    for (int y = -1; y <= 1 && !BudgetExhausted(); ++y)
                    {
                        if (!x && !y)
                            continue;
                        Point next = node.vertex.point;
                        int const nx = node.x + x, ny = node.y + y;
                        next[0] = origin.point[0] + nx * step;
                        next[2] = origin.point[2] + ny * step;
                        if (ObstacleContact(node.vertex.point, next) < 1.f)
                            continue;
                        // Use the actual navmesh floor for the next lattice
                        // point; the edge still has to cross connected polygons.
                        dtPolyRef visited[64]; int count = 0; float hit = 0.f, normal[3];
                        dtStatus const status = m_query.raycast(node.vertex.ref, node.vertex.point.data(), next.data(),
                            &m_filter, &hit, normal, visited, &count, 64);
                        if (dtStatusFailed(status) || (status & DT_BUFFER_TOO_SMALL) || hit < 1.f || !count ||
                            dtStatusFailed(m_query.getPolyHeight(visited[count - 1], next.data(), &next[1])))
                            continue;
                        // Skip a dominated endpoint before expensive clearance
                        // checks, unless this edge could yield a closer contact
                        // prefix. Only reuse the same floor and exact position.
                        auto const existing = known.find(std::make_tuple(nx, ny, visited[count - 1]));
                        float const cost = node.cost + dtVdist(node.vertex.point.data(), next.data());
                        if (existing != known.end() && nodes[existing->second].vertex.point == next &&
                            (nodes[existing->second].closed || nodes[existing->second].cost <= cost))
                        {
                            float t;
                            if (dtDistancePtSegSqr2D(target.data(), node.vertex.point.data(), next.data(), t) > bestDistance * bestDistance)
                                continue;
                        }
                        Vertex successor;
                        if (!Trace(node.vertex, next, successor))
                        {
                            float const remaining = dtVdist2D(successor.point.data(), target.data());
                            if (remaining < bestDistance)
                            {
                                bestDistance = remaining;
                                best = current;
                                bestEnd = successor;
                                bestTail.clear();
                            }
                            continue;
                        }
                        auto const key = std::make_tuple(nx, ny, successor.ref);
                        auto found = known.find(key);
                        unsigned index;
                        if (found == known.end())
                        {
                            if (nodes.size() >= maxNodes)
                                continue;
                            index = unsigned(nodes.size());
                            known[key] = index;
                            nodes.push_back({successor, nx, ny, int(current), cost, false});
                        }
                        else
                        {
                            index = found->second;
                            if (nodes[index].closed || nodes[index].cost <= cost)
                                continue;
                            nodes[index].cost = cost;
                            nodes[index].parent = int(current);
                        }
                        open.push({cost + goalWeight * dtVdist2D(next.data(), target.data()), index});
                    }
            }
            for (int index = int(best); index >= 0; index = nodes[index].parent)
                route.push_back(nodes[index].vertex);
            std::reverse(route.begin(), route.end());
            if (raised.point != start.point)
                route.insert(route.begin(), raised);
            if (dtVdistSqr(start.point.data(), origin.point.data()) > 1e-8f)
                route.insert(route.begin(), start);
            if (!bestTail.empty())
                route.insert(route.end(), bestTail.begin(), bestTail.end());
            else if (dtVdistSqr(route.back().point.data(), bestEnd.point.data()) > 1e-8f)
                route.push_back(bestEnd);
            // Smooth only through edges accepted under these same constraints.
            for (size_t i = 0; i + 2 < route.size() && !BudgetExhausted();)
            {
                Vertex end;
                float const length = dtVdist2D(route[i].point.data(), route[i + 2].point.data());
                float const part = length > 0.f ? dtVdist2D(route[i].point.data(), route[i + 1].point.data()) / length : 0.f;
                float const linearHeight = route[i].point[1] + (route[i + 2].point[1] - route[i].point[1]) * part;
                float const precision = std::numeric_limits<float>::epsilon() * 8.f * std::max(1.f, std::fabs(linearHeight));
                if (std::fabs(linearHeight - route[i + 1].point[1]) <= precision && Trace(route[i], route[i + 2].point, end))
                    route.erase(route.begin() + i + 1);
                else
                    ++i;
            }
            return complete;
        }

    private:
        // Obstacles are horizontal circles in the caller's current surface.
        // A mover hit by a newly spawned obstacle can walk out along an edge
        // that never moves it deeper. All other edges stop at first contact.
        float ObstacleContact(Point const& from, Point const& to) const
        {
            // Detour stores world XY in [2], [0]. Apply to the direct trace,
            // lattice edges and smoothing joins, including searches with no circles.
            if (m_stepAllowed && !m_stepAllowed(from[2], from[0], to[2], to[0])) return 0.f;
            if (!m_obstacles || m_obstacles->empty()) return 1.f;
            float const dx = to[0] - from[0], dy = to[2] - from[2];
            float const lengthSquared = dx * dx + dy * dy;
            if (lengthSquared <= 1e-8f) return 1.f;
            float first = 1.f;
            for (Obstacle const& obstacle : *m_obstacles)
            {
                float const x = from[0] - obstacle.center[0], y = from[2] - obstacle.center[2];
                float const outside = x * x + y * y - obstacle.radius * obstacle.radius;
                float const heading = x * dx + y * dy;
                if (heading >= 0.f) continue;
                if (outside <= 0.f) return 0.f;
                float const discriminant = heading * heading - lengthSquared * outside;
                if (discriminant >= 0.f)
                {
                    float const contact = outside / (-heading + std::sqrt(discriminant));
                    if (contact <= 1.f)
                        first = std::min(first, std::min(contact, std::nextafter(1.f, 0.f)));
                }
            }
            return first;
        }

        bool ClearJoin(Point const& from, Point const& to) const
        {
            float const bottom = m_radius * 0.01f;
            return ObstacleContact(from, to) >= 1.f && !BudgetExhausted()
                && m_dynamicSweep(from, to, bottom, m_height, m_radius) >= 1.f && !BudgetExhausted()
                && m_staticSweep(from, to, bottom, m_height, m_radius) >= 1.f && !BudgetExhausted();
        }

        bool JoinSurface(Vertex const& start, Vertex& joined, Vertex* raised) const
        {
            joined = start;
            auto const* header = Header(start.ref);
            bool overPoly = false;
            Point projection;
            if (!header || dtStatusFailed(m_query.closestPointOnPoly(start.ref, start.point.data(), projection.data(), &overPoly)))
                return false;
            if (overPoly)
                return true;
            // The baked margin can be narrower than the mover's collision radius.
            // Keep the real feet position and verify the short join with sweeps;
            // a navmesh raycast needs a starting point inside the polygon.
            float const reach = std::max(header->walkableRadius, m_radius);
            if (dtVdist2D(start.point.data(), projection.data()) > reach
                || std::fabs(start.point[1] - projection[1]) > header->walkableClimb)
                return false;
            // Most off-mesh starts only need to rejoin the same floor.
            projection[1] = start.point[1];
            if (ClearJoin(start.point, projection))
            {
                joined.point = projection;
                return true;
            }
            if (!raised || !m_groundHeight || BudgetExhausted())
                return false;
            // A ledge can block the closest point. Look for supported ground on
            // the same polygon, and check the lift and the crossing separately.
            for (float distance : {reach * 0.5f, reach})
                for (unsigned i = 0; i < 16 && !BudgetExhausted(); ++i)
                {
                    float const angle = float(i) * (6.28318530718f / 16.f);
                    Point landing = start.point;
                    landing[0] += distance * std::sin(angle);
                    landing[2] += distance * std::cos(angle);
                    Point onPoly;
                    bool inside = false;
                    if (dtStatusFailed(m_query.closestPointOnPoly(start.ref, landing.data(), onPoly.data(), &inside))
                        || !inside || !m_groundHeight(landing, header->walkableClimb) || BudgetExhausted())
                        continue;
                    float const rise = landing[1] - start.point[1];
                    if (rise <= 0.f || rise > header->walkableClimb
                        || std::fabs(landing[1] - onPoly[1]) > header->walkableClimb)
                        continue;
                    Vertex lift = start;
                    lift.point[1] = landing[1];
                    if (!ClearJoin(start.point, lift.point) || !ClearJoin(lift.point, landing))
                        continue;
                    *raised = lift;
                    joined.point = landing;
                    return true;
                }
            return false;
        }

        dtMeshHeader const* Header(dtPolyRef ref) const
        {
            dtMeshTile const* tile = nullptr; dtPoly const* poly = nullptr;
            return dtStatusSucceed(m_mesh.getTileAndPolyByRef(ref, &tile, &poly)) ? tile->header : nullptr;
        }

        bool RadiusClear(Vertex const& start, Point const& target, float extra) const
        {
            if (extra <= 0.f)
                return true;
            float center[3]; dtVlerp(center, start.point.data(), target.data(), 0.5f);
            dtPolyRef neighbours[64]; int count = 0;
            dtStatus const status = m_query.findLocalNeighbourhood(start.ref, center,
                extra + dtVdist2D(start.point.data(), target.data()), &m_filter, neighbours, nullptr, &count, 64);
            if (dtStatusFailed(status) || (status & DT_BUFFER_TOO_SMALL))
                return false;
            for (int i = 0; i < count; ++i)
            {
                float segments[64 * 6]; int segmentCount = 0;
                dtStatus const walls = m_query.getPolyWallSegments(neighbours[i], &m_filter, segments, nullptr, &segmentCount, 64);
                if (dtStatusFailed(walls) || (walls & DT_BUFFER_TOO_SMALL))
                    return false;
                for (int j = 0; j < segmentCount; ++j)
                {
                    float const* a = &segments[j * 6]; float const* b = a + 3;
                    float s, t;
                    bool const crosses = dtIntersectSegSeg2D(start.point.data(), target.data(), a, b, s, t) &&
                        s >= 0.f && s <= 1.f && t >= 0.f && t <= 1.f;
                    float const startDistance = dtDistancePtSegSqr2D(start.point.data(), a, b, t);
                    float const endDistance = dtDistancePtSegSqr2D(target.data(), a, b, t);
                    float d = crosses ? 0.f : std::min(startDistance, endDistance);
                    d = std::min(d, dtDistancePtSegSqr2D(a, start.point.data(), target.data(), t));
                    d = std::min(d, dtDistancePtSegSqr2D(b, start.point.data(), target.data(), t));
                    if (d < extra * extra)
                    {
                        // An existing overlap can come from the old baked
                        // radius or a changed form. Admit an outward/tangent
                        // edge whose minimum separation never gets worse.
                        float const precision = std::numeric_limits<float>::epsilon() * std::max(1.f, startDistance) * 8.f;
                        if (startDistance >= extra * extra || endDistance + precision < startDistance || d + precision < startDistance)
                            return false;
                    }
                }
            }
            return true;
        }

        dtNavMesh const& m_mesh;
        dtNavMeshQuery const& m_query;
        dtQueryFilter const& m_filter;
        float m_height, m_radius;
        Sweep m_dynamicSweep, m_staticSweep;
        std::vector<Obstacle> const* m_obstacles;
        GroundHeight m_groundHeight;
        StepAllowed m_stepAllowed;
        mutable Statistics m_statistics;
        mutable Clock::time_point m_deadline = Clock::time_point::max();
        mutable bool m_budgetSpent = false;
    };
}
#endif
