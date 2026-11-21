/*
 * This file is part of the CMaNGOS Project. See AUTHORS file for Copyright information
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 */

#include "WorldModel.h"
#include "CapsuleSweep.h"
// [2026-10-17] <unistd.h>/sysconf 只有 POSIX 有 —— MSVC（本地 Windows 构建）不提供，
// 因此诊断打点里这唯一的两处 Linux 依赖必须显式守卫；Linux 行为逐字不变。
#if defined(__linux__)
#include <unistd.h>
#endif
#include "Log/Log.h"
#include <cstdio>
#include <cstdlib>
#include "VMapDefinitions.h"
#include "MapTree.h"
#include "ModelInstance.h"
#include <string.h>

using G3D::Vector3;
using G3D::Ray;

template<> struct BoundsTrait<VMAP::GroupModel>
{
    static void getBounds(const VMAP::GroupModel& obj, G3D::AABox& out) { out = obj.GetBound(); }
};

namespace VMAP
{
    bool IntersectTriangle(const MeshTriangle& tri, std::vector<Vector3>::const_iterator points, const G3D::Ray& ray, float& distance)
    {
        static const float EPS = 1e-5f;

        // See RTR2 ch. 13.7 for the algorithm.

        const Vector3 e1 = points[tri.idx1] - points[tri.idx0];
        const Vector3 e2 = points[tri.idx2] - points[tri.idx0];
        const Vector3 p(ray.direction().cross(e2));
        const float a = e1.dot(p);

        if (fabs(a) < EPS)
        {
            // Determinant is ill-conditioned; abort early
            return false;
        }

        const float f = 1.0f / a;
        const Vector3 s(ray.origin() - points[tri.idx0]);
        const float u = f * s.dot(p);

        if ((u < 0.0f) || (u > 1.0f))
        {
            // We hit the plane of the m_geometry, but outside the m_geometry
            return false;
        }

        const Vector3 q(s.cross(e1));
        const float v = f * ray.direction().dot(q);

        if ((v < 0.0f) || ((u + v) > 1.0f))
        {
            // We hit the plane of the triangle, but outside the triangle
            return false;
        }

        const float t = f * e2.dot(q);

        if ((t > 0.0f) && (t < distance))
        {
            // This is a new hit, closer than the previous one
            distance = t;

            /* baryCoord[0] = 1.0 - u - v;
            baryCoord[1] = u;
            baryCoord[2] = v; */

            return true;
        }
        // This hit is after the previous hit, so ignore it
        return false;
    }

    class TriBoundFunc
    {
        public:
            TriBoundFunc(std::vector<Vector3>& vert): vertices(vert.begin()) {}
            void operator()(const MeshTriangle& tri, G3D::AABox& out) const
            {
                G3D::Vector3 lo = vertices[tri.idx0];
                G3D::Vector3 hi = lo;

                lo = (lo.min(vertices[tri.idx1])).min(vertices[tri.idx2]);
                hi = (hi.max(vertices[tri.idx1])).max(vertices[tri.idx2]);

                out = G3D::AABox(lo, hi);
            }
        protected:
            const std::vector<Vector3>::const_iterator vertices;
    };

    // ===================== WmoLiquid ==================================

    WmoLiquid::WmoLiquid(uint32 width, uint32 height, const Vector3& corner, uint32 type):
        iTilesX(width), iTilesY(height), iCorner(corner), iType(type)
    {
        iHeight = new float[(width + 1) * (height + 1)];
        iFlags = new uint8[width * height];
    }

    WmoLiquid::WmoLiquid(const WmoLiquid& other): iHeight(nullptr), iFlags(nullptr)
    {
        *this = other;                                      // use assignment operator defined below
    }

    WmoLiquid::~WmoLiquid()
    {
        delete[] iHeight;
        delete[] iFlags;
    }

    WmoLiquid& WmoLiquid::operator=(const WmoLiquid& other)
    {
        if (this == &other)
            return *this;

        iTilesX = other.iTilesX;
        iTilesY = other.iTilesY;
        iCorner = other.iCorner;
        iType = other.iType;
        delete[] iHeight;
        delete[] iFlags;

        if (other.iHeight)
        {
            iHeight = new float[(iTilesX + 1) * (iTilesY + 1)];
            memcpy(iHeight, other.iHeight, (iTilesX + 1) * (iTilesY + 1) * sizeof(float));
        }
        else
            iHeight = nullptr;
        if (other.iFlags)
        {
            iFlags = new uint8[iTilesX * iTilesY];
            memcpy(iFlags, other.iFlags, iTilesX * iTilesY * sizeof(uint8));
        }
        else
            iFlags = nullptr;

        return *this;
    }

    bool WmoLiquid::GetLiquidHeight(const Vector3& pos, float& liqHeight) const
    {
        float tx_f = (pos.x - iCorner.x) / LIQUID_TILE_SIZE;
        uint32 tx = uint32(tx_f);
        if (tx_f < 0.0f || tx >= iTilesX)
            return false;
        float ty_f = (pos.y - iCorner.y) / LIQUID_TILE_SIZE;
        uint32 ty = uint32(ty_f);
        if (ty_f < 0.0f || ty >= iTilesY)
            return false;

        // check if tile shall be used for liquid level
        // checking for 0x08 *might* be enough, but disabled tiles always are 0x?F:
        if ((iFlags[tx + ty * iTilesX] & 0x0F) == 0x0F)
            return false;

        // (dx, dy) coordinates inside tile, in [0,1]^2
        float dx = tx_f - (float)tx;
        float dy = ty_f - (float)ty;

        /* Tesselate tile to two triangles (not sure if client does it exactly like this)

            ^ dy
            |
          1 x---------x (1,1)
            | (b)   / |
            |     /   |
            |   /     |
            | /   (a) |
            x---------x---> dx
          0           1
        */
        const uint32 rowOffset = iTilesX + 1;
        if (dx > dy) // case (a)
        {
            float sx = iHeight[tx + 1 +  ty    * rowOffset] - iHeight[tx   + ty * rowOffset];
            float sy = iHeight[tx + 1 + (ty + 1) * rowOffset] - iHeight[tx + 1 + ty * rowOffset];
            liqHeight = iHeight[tx + ty * rowOffset] + dx * sx + dy * sy;
        }
        else // case (b)
        {
            float sx = iHeight[tx + 1 + (ty + 1) * rowOffset] - iHeight[tx + (ty + 1) * rowOffset];
            float sy = iHeight[tx   + (ty + 1) * rowOffset] - iHeight[tx +  ty    * rowOffset];
            liqHeight = iHeight[tx + ty * rowOffset] + dx * sx + dy * sy;
        }
        return true;
    }

    uint32 WmoLiquid::GetFileSize() const
    {
        return 2 * sizeof(uint32) +
               sizeof(Vector3) +
               (iTilesX + 1) * (iTilesY + 1) * sizeof(float) +
               iTilesX * iTilesY;
    }

    bool WmoLiquid::writeToFile(FILE* wf)
    {
        bool result = true;
        if (result && fwrite(&iTilesX, sizeof(uint32), 1, wf) != 1) result = false;
        if (result && fwrite(&iTilesY, sizeof(uint32), 1, wf) != 1) result = false;
        if (result && fwrite(&iCorner, sizeof(Vector3), 1, wf) != 1) result = false;
        if (result && fwrite(&iType, sizeof(uint32), 1, wf) != 1) result = false;
        uint32 size = (iTilesX + 1) * (iTilesY + 1);
        if (result && fwrite(iHeight, sizeof(float), size, wf) != size) result = false;
        size = iTilesX * iTilesY;
        if (result && fwrite(iFlags, sizeof(uint8), size, wf) != size) result = false;
        return result;
    }

    bool WmoLiquid::readFromFile(FILE* rf, WmoLiquid*& out)
    {
        bool result = true;
        WmoLiquid* liquid = new WmoLiquid();
        if (result && fread(&liquid->iTilesX, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && fread(&liquid->iTilesY, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && fread(&liquid->iCorner, sizeof(Vector3), 1, rf) != 1) result = false;
        if (result && fread(&liquid->iType, sizeof(uint32), 1, rf) != 1) result = false;
        uint32 size = (liquid->iTilesX + 1) * (liquid->iTilesY + 1);
        liquid->iHeight = new float[size];
        if (result && fread(liquid->iHeight, sizeof(float), size, rf) != size) result = false;
        size = liquid->iTilesX * liquid->iTilesY;
        liquid->iFlags = new uint8[size];
        if (result && fread(liquid->iFlags, sizeof(uint8), size, rf) != size) result = false;
        if (!result)
        {
            delete liquid;
            liquid = nullptr;
        }
        out = liquid;
        return result;
    }

    // ===================== GroupModel ==================================

    GroupModel::GroupModel(const GroupModel& other):
        iBound(other.iBound), iMogpFlags(other.iMogpFlags), iGroupWMOID(other.iGroupWMOID),
        vertices(other.vertices), triangles(other.triangles), meshTree(other.meshTree), iLiquid(nullptr)
    {
        if (other.iLiquid)
            iLiquid = new WmoLiquid(*other.iLiquid);
    }

    void GroupModel::setMeshData(std::vector<Vector3>& vert, std::vector<MeshTriangle>& tri)
    {
        vertices.swap(vert);
        triangles.swap(tri);
        TriBoundFunc bFunc(vertices);
        meshTree.build(triangles, bFunc);
    }

    bool GroupModel::writeToFile(FILE* wf)
    {
        bool result = true;
        uint32 chunkSize, count;

        if (result && fwrite(&iBound, sizeof(G3D::AABox), 1, wf) != 1) result = false;
        if (result && fwrite(&iMogpFlags, sizeof(uint32), 1, wf) != 1) result = false;
        if (result && fwrite(&iGroupWMOID, sizeof(uint32), 1, wf) != 1) result = false;

        // write vertices
        if (result && fwrite("VERT", 1, 4, wf) != 4) result = false;
        count = vertices.size();
        chunkSize = sizeof(uint32) + sizeof(Vector3) * count;
        if (result && fwrite(&chunkSize, sizeof(uint32), 1, wf) != 1) result = false;
        if (result && fwrite(&count, sizeof(uint32), 1, wf) != 1) result = false;
        if (!count) // models without (collision) geometry end here, unsure if they are useful
            return result;
        if (result && fwrite(&vertices[0], sizeof(Vector3), count, wf) != count) result = false;

        // write triangle mesh
        if (result && fwrite("TRIM", 1, 4, wf) != 4) result = false;
        count = triangles.size();
        chunkSize = sizeof(uint32) + sizeof(MeshTriangle) * count;
        if (result && fwrite(&chunkSize, sizeof(uint32), 1, wf) != 1) result = false;
        if (result && fwrite(&count, sizeof(uint32), 1, wf) != 1) result = false;
        if (count)
            if (result && fwrite(&triangles[0], sizeof(MeshTriangle), count, wf) != count) result = false;

        // write mesh BIH
        if (result && fwrite("MBIH", 1, 4, wf) != 4) result = false;
        if (result) result = meshTree.writeToFile(wf);

        // write liquid data
        if (result && fwrite("LIQU", 1, 4, wf) != 4) result = false;
        chunkSize = iLiquid ? iLiquid->GetFileSize() : 0;
        if (result && fwrite(&chunkSize, sizeof(uint32), 1, wf) != 1) result = false;
        if (chunkSize)
            if (result) result = iLiquid->writeToFile(wf);

        return result;
    }

    bool GroupModel::readFromFile(FILE* rf)
    {
        char chunk[8];
        bool result = true;
        uint32 chunkSize = 0;
        uint32 count = 0;
        triangles.clear();
        vertices.clear();
        delete iLiquid;
        iLiquid = nullptr;

        if (result && fread(&iBound, sizeof(G3D::AABox), 1, rf) != 1) result = false;
        if (result && fread(&iMogpFlags, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && fread(&iGroupWMOID, sizeof(uint32), 1, rf) != 1) result = false;

        // read vertices
        if (result && !readChunk(rf, chunk, "VERT", 4)) result = false;
        if (result && fread(&chunkSize, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && fread(&count, sizeof(uint32), 1, rf) != 1) result = false;
        if (!count) // models without (collision) geometry end here, unsure if they are useful
            return result;
        if (result) vertices.resize(count);
        if (result && fread(&vertices[0], sizeof(Vector3), count, rf) != count) result = false;

        // read triangle mesh
        if (result && !readChunk(rf, chunk, "TRIM", 4)) result = false;
        if (result && fread(&chunkSize, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && fread(&count, sizeof(uint32), 1, rf) != 1) result = false;
        if (count)
        {
            if (result) triangles.resize(count);
            if (result && fread(&triangles[0], sizeof(MeshTriangle), count, rf) != count) result = false;
        }

        // read mesh BIH
        if (result && !readChunk(rf, chunk, "MBIH", 4)) result = false;
        if (result) result = meshTree.readFromFile(rf);

        // read liquid data
        if (result && !readChunk(rf, chunk, "LIQU", 4)) result = false;
        if (result && fread(&chunkSize, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && chunkSize > 0)
            result = WmoLiquid::readFromFile(rf, iLiquid);
        return result;
    }

    // Floor candidate test for HEIGHT queries only (frontFacesOnly == true): a surface can
    // only be reported as "ground" when it is roughly HORIZONTAL. Thin collision planes (M2)
    // may have their normal pointing either way, so this test must NOT use the signed dot
    // product with the ray direction - a plane whose normal faces away from the ray is still
    // a perfectly valid floor. Real counter-example: the Wetlands bridge deck is the M2 thin
    // plane Excavationbarrier04_Pvpcollision.m2, world Z 23.80974 with world normal
    // (-0.0212, -0.0279, -0.9994) - that normal points DOWN, so n.dot(rayDir) = +0.9994 and
    // every signed test throws the deck away (HEAD used "> -0.0f", the first version of this
    // fix used "> -0.5f", both fail). The mmap baker eats the raw vmap triangles and never
    // applies this filter, which is why the navigation mesh has always contained the deck
    // (polyH = 23.9647) while the server side height query could not see it.
    // So only the horizontal-ness of the surface is tested, independent of direction:
    //     |n.z| >= FRONT_FACE_MAX_COS_ABS (0.5) -> slope <= 60 deg -> floor candidate
    //     |n.z| <  FRONT_FACE_MAX_COS_ABS       -> near-vertical     -> wall -> skipped
    // Examples (the same rule is used for the downward and for the upward height ray):
    //     up facing floor    n=(0,0,1)            -> |n.z| = 1.0    -> kept
    //     thin M2 plane      n=(-.02,-.03,-.9994) -> |n.z| = .9994   -> kept
    //     horizontal ceiling n=(0,0,-1)           -> |n.z| = 1.0    -> kept (it is the topmost
    //                              surface of that column - e.g. a roof top - and that is what
    //                              a column height query is asking for)
    //     60 deg slope       n=(.87,0,.5)         -> |n.z| = 0.5    -> kept (boundary)
    //     vertical wall      n=(1,0,0)            -> |n.z| = 0.0    -> skipped
    // A skipped triangle does not stop the ray (the callback returns false without shrinking
    // the hit distance), so the search keeps going downwards and still finds the real floor
    // below a wall. frontFacesOnly stays false for every other use (line of sight, object hit
    // tests), so those are completely unaffected.
    float const FRONT_FACE_MAX_ANGLE_DEG = 60.0f;
    float const FRONT_FACE_MAX_COS_ABS = 0.5f;          // cos(FRONT_FACE_MAX_ANGLE_DEG)

    struct GModelRayCallback
    {
        GModelRayCallback(const std::vector<MeshTriangle>& tris, const std::vector<Vector3>& vert, bool frontFacesOnly = false):
            vertices(vert.begin()), triangles(tris.begin()), hit(false), frontFacesOnly(frontFacesOnly) {}
        bool operator()(const G3D::Ray& ray, uint32 entry, float& distance, bool /*pStopAtFirstHit*/, bool /*ignoreM2Model*/)
        {
            // Height queries only accept floor candidates, see FRONT_FACE_MAX_COS_ABS /
            // FRONT_FACE_MAX_ANGLE_DEG above: faces that are near-perpendicular to the ray
            // (walls) are skipped, faces within 60 degrees of the ray axis are accepted no
            // matter which way their normal points, because thin collision planes (e.g. the
            // Wetlands bridge deck, an M2 plane whose normal points DOWN) are still floors.
            //
            // IMPORTANT: the test must use the UNSIGNED dot product with the ray direction,
            // NOT n.z. Both n and ray are in MODEL space here (ModelInstance already
            // transformed the ray), and a rotated instance would turn a world-horizontal
            // plane into a model-space normal with an arbitrary z component - the Wetlands
            // bridge instance is rotated (about 92/52/2.5 degrees), which is exactly why a
            // |n.z| test kept rejecting its deck while the same plane is horizontal in world
            // space. The dot product of two vectors in the SAME space is rotation invariant,
            // so |n . rayDir| gives the true angle between the face and the ray axis.
            if (frontFacesOnly)
            {
                const MeshTriangle& tri = triangles[entry];
                Vector3 n = (vertices[tri.idx1] - vertices[tri.idx0]).cross(vertices[tri.idx2] - vertices[tri.idx0]).direction();
                if (fabs(n.dot(ray.direction())) < FRONT_FACE_MAX_COS_ABS)
                    return false;
            }
            bool result = IntersectTriangle(triangles[entry], vertices, ray, distance);
            if (result)  hit = true;
            return hit;
        }
        std::vector<Vector3>::const_iterator vertices;
        std::vector<MeshTriangle>::const_iterator triangles;
        bool hit;
        bool frontFacesOnly;
    };

    bool GroupModel::IntersectRay(const G3D::Ray& ray, float& distance, bool stopAtFirstHit, bool ignoreM2Model, bool frontFacesOnly) const
    {
        if (triangles.empty())
            return false;
        GModelRayCallback callback(triangles, vertices, frontFacesOnly);
        meshTree.intersectRay(ray, callback, distance, stopAtFirstHit, ignoreM2Model);
        return callback.hit;
    }

    void GroupModel::SweepCapsule(CapsuleSweep const& sweep, float& fraction) const
    {
        meshTree.intersectBox(sweep.Bounds(fraction), [&](uint32 index)
        {
            MeshTriangle const& triangle = triangles[index];
            SweepCapsuleTriangle(sweep, {vertices[triangle.idx0], vertices[triangle.idx1], vertices[triangle.idx2]}, fraction);
        });
    }

    bool GroupModel::IsInsideObject(const Vector3& pos, const Vector3& down, float& z_dist) const
    {
        if (triangles.empty() || !iBound.contains(pos))
            return false;
        GModelRayCallback callback(triangles, vertices);
        Vector3 rPos = pos - 0.1f * down;
        float dist = G3D::inf();
        G3D::Ray ray(rPos, down);
        bool hit = IntersectRay(ray, dist, false);
        if (hit)
            z_dist = dist - 0.1f;
        return hit;
    }

    bool GroupModel::GetLiquidLevel(const Vector3& pos, float& liqHeight) const
    {
        if (iLiquid)
            return iLiquid->GetLiquidHeight(pos, liqHeight);
        return false;
    }

    uint32 GroupModel::GetLiquidType() const
    {
        if (iLiquid)
            return iLiquid->GetType();
        return 0;
    }

    // ===================== WorldModel ==================================

    void WorldModel::setGroupModels(std::vector<GroupModel>& models)
    {
        groupModels.swap(models);
        groupTree.build(groupModels, BoundsTrait<GroupModel>::getBounds, 1);
    }

    struct WModelRayCallBack
    {
        WModelRayCallBack(const std::vector<GroupModel>& mod, bool frontFacesOnly = false): models(mod.begin()), hit(false), frontFacesOnly(frontFacesOnly) {}
        bool operator()(const G3D::Ray& ray, uint32 entry, float& distance, bool pStopAtFirstHit, bool ignoreM2Model)
        {
            bool result = models[entry].IntersectRay(ray, distance, pStopAtFirstHit, ignoreM2Model, frontFacesOnly);
            if (result)  hit = true;
            return hit;
        }
        std::vector<GroupModel>::const_iterator models;
        bool hit;
        bool frontFacesOnly;
    };

    bool WorldModel::IntersectRay(const G3D::Ray& ray, float& distance, bool stopAtFirstHit, bool ignoreM2Model, bool frontFacesOnly) const
    {
        if (ignoreM2Model && (modelFlags & MOD_M2))
            return false;

        // small M2 workaround, maybe better make separate class with virtual intersection funcs
        // in any case, there's no need to use a bound tree if we only have one submodel
        if (groupModels.size() == 1)
            return groupModels[0].IntersectRay(ray, distance, stopAtFirstHit, ignoreM2Model, frontFacesOnly);

        WModelRayCallBack isc(groupModels, frontFacesOnly);
        groupTree.intersectRay(ray, isc, distance, stopAtFirstHit, ignoreM2Model);
        return isc.hit;
    }

    void WorldModel::SweepCapsule(CapsuleSweep const& sweep, float& fraction) const
    {
        if (groupModels.size() == 1)
            groupModels.front().SweepCapsule(sweep, fraction);
        else
            groupTree.intersectBox(sweep.Bounds(fraction), [&](uint32 index)
            {
                groupModels[index].SweepCapsule(sweep, fraction);
            });
    }

    class WModelAreaCallback
    {
        public:
            WModelAreaCallback(const std::vector<GroupModel>& vals, const Vector3& down):
                prims(vals.begin()), hit(vals.end()), minVol(G3D::inf()), zDist(G3D::inf()), zVec(down) {}
            std::vector<GroupModel>::const_iterator prims;
            std::vector<GroupModel>::const_iterator hit;
            float minVol;
            float zDist;
            Vector3 zVec;
            void operator()(const Vector3& point, uint32 entry)
            {
                float group_Z;
                // float pVol = prims[entry].GetBound().volume();
                // if(pVol < minVol)
                //{
                /* if (prims[entry].iBound.contains(point)) */
                if (prims[entry].IsInsideObject(point, zVec, group_Z))
                {
                    // minVol = pVol;
                    // hit = prims + entry;
                    if (group_Z < zDist)
                    {
                        zDist = group_Z;
                        hit = prims + entry;
                    }
#ifdef VMAP_DEBUG
                    const GroupModel& gm = prims[entry];
                    printf("%10u %8X %7.3f,%7.3f,%7.3f | %7.3f,%7.3f,%7.3f | z=%f, p_z=%f\n", gm.GetWmoID(), gm.GetMogpFlags(),
                           gm.GetBound().low().x, gm.GetBound().low().y, gm.GetBound().low().z,
                           gm.GetBound().high().x, gm.GetBound().high().y, gm.GetBound().high().z, group_Z, point.z);
#endif
                }
                //}
                // std::cout << "trying to intersect '" << prims[entry].name << "'\n";
            }
    };

    bool WorldModel::IntersectPoint(const G3D::Vector3& p, const G3D::Vector3& down, float& dist, AreaInfo& info) const
    {
        if (groupModels.empty())
            return false;
        WModelAreaCallback callback(groupModels, down);
        groupTree.intersectPoint(p, callback);
        if (callback.hit != groupModels.end())
        {
            info.rootId = RootWMOID;
            info.groupId = callback.hit->GetWmoID();
            info.flags = callback.hit->GetMogpFlags();
            info.result = true;
            dist = callback.zDist;
            return true;
        }
        return false;
    }

    bool WorldModel::GetLocationInfo(const G3D::Vector3& p, const G3D::Vector3& down, float& dist, GroupLocationInfo& info) const
    {
        if (groupModels.empty())
            return false;
        WModelAreaCallback callback(groupModels, down);
        groupTree.intersectPoint(p, callback);
        if (callback.hit != groupModels.end())
        {
            info.rootId = RootWMOID;
            info.hitModel = &(*callback.hit);
            dist = callback.zDist;
            return true;
        }
        return false;
    }

    bool WorldModel::writeFile(const std::string& filename)
    {
        FILE* wf = fopen(filename.c_str(), "wb");
        if (!wf)
            return false;

        uint32 chunkSize, count;
        bool result = fwrite(VMAP_MAGIC, 1, 8, wf) == 8;
        if (result && fwrite("WMOD", 1, 4, wf) != 4) result = false;
        chunkSize = sizeof(uint32) + sizeof(uint32);
        if (result && fwrite(&chunkSize, sizeof(uint32), 1, wf) != 1) result = false;
        if (result && fwrite(&RootWMOID, sizeof(uint32), 1, wf) != 1) result = false;

        // write group models
        count = groupModels.size();
        if (count)
        {
            if (result && fwrite("GMOD", 1, 4, wf) != 4) result = false;
            // chunkSize = sizeof(uint32)+ sizeof(GroupModel)*count;
            // if (result && fwrite(&chunkSize, sizeof(uint32), 1, wf) != 1) result = false;
            if (result && fwrite(&count, sizeof(uint32), 1, wf) != 1) result = false;
            for (uint32 i = 0; i < groupModels.size() && result; ++i)
                result = groupModels[i].writeToFile(wf);

            // write group BIH
            if (result && fwrite("GBIH", 1, 4, wf) != 4) result = false;
            if (result) result = groupTree.writeToFile(wf);
        }

        fclose(wf);
        return result;
    }

    // [VMAP-DIAG 2026-10-16] 数 vmap 瓦片的读取次数与字节数（env VMAP_TRACE=1）
    static uint32 g_vmapTraceCount = 0;
    static uint64 g_vmapTraceBytes = 0;

    bool WorldModel::readFile(const std::string& filename)
    {
        static bool const vmapTrace = (std::getenv("VMAP_TRACE") != nullptr);
        FILE* rf = fopen(filename.c_str(), "rb");
        if (!rf)
            return false;
        if (vmapTrace)
        {
            fseek(rf, 0, SEEK_END);
            uint64 sz = (uint64)ftell(rf);
            fseek(rf, 0, SEEK_SET);
            ++g_vmapTraceCount;
            g_vmapTraceBytes += sz;
            if ((g_vmapTraceCount % 25) == 1 || g_vmapTraceCount <= 3)
            {
                uint32 rssMb = 0;
#if defined(__linux__)
                if (FILE* f = fopen("/proc/self/statm", "r"))
                {
                    unsigned long total = 0, resident = 0;
                    if (fscanf(f, "%lu %lu", &total, &resident) == 2)
                        rssMb = (uint32)((resident * (unsigned long)sysconf(_SC_PAGESIZE)) / (1024 * 1024));
                    fclose(f);
                }
#endif
                sLog.outString("[VMAP#%u] rss=%uMB this=%.2fMB total=%.1fMB file=%s",
                    g_vmapTraceCount, rssMb, double(sz) / 1048576.0, double(g_vmapTraceBytes) / 1048576.0, filename.c_str());
            }
        }

        bool result = true;
        uint32 chunkSize = 0;
        uint32 count = 0;
        char chunk[8];                          // Ignore the added magic header
        if (!readChunk(rf, chunk, VMAP_MAGIC, 8)) result = false;

        if (result && !readChunk(rf, chunk, "WMOD", 4)) result = false;
        if (result && fread(&chunkSize, sizeof(uint32), 1, rf) != 1) result = false;
        if (result && fread(&RootWMOID, sizeof(uint32), 1, rf) != 1) result = false;

        // read group models
        if (result && readChunk(rf, chunk, "GMOD", 4))
        {
            // if (fread(&chunkSize, sizeof(uint32), 1, rf) != 1) result = false;

            if (result && fread(&count, sizeof(uint32), 1, rf) != 1) result = false;
            if (result) groupModels.resize(count);
            // if (result && fread(&groupModels[0], sizeof(GroupModel), count, rf) != count) result = false;
            for (uint32 i = 0; i < count && result; ++i)
                result = groupModels[i].readFromFile(rf);

            // read group BIH
            if (result && !readChunk(rf, chunk, "GBIH", 4)) result = false;
            if (result) result = groupTree.readFromFile(rf);
        }

        fclose(rf);
        return result;
    }
}
