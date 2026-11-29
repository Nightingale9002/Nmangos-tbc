#ifndef VMAP_CAPSULE_SWEEP_H
#define VMAP_CAPSULE_SWEEP_H

#include <G3D/AABox.h>
#include <G3D/Matrix3.h>
#include <algorithm>
#include <array>
#include <cmath>

namespace VMAP
{
    struct CapsuleSweep
    {
        G3D::Vector3 lowerCenter;
        G3D::Vector3 upperCenter;
        G3D::Vector3 displacement;
        float radius;
        // Optional axial compression. Ordinary movement checks the upper body
        // without extending a wide model's collider below its waist or above
        // its head. Ballistic callers retain the spherical caps by default.
        float axialScale = 1.f;
        G3D::Vector3 axis = G3D::Vector3::unitZ();

        G3D::AABox Bounds(float fraction) const
        {
            auto const movement = displacement * fraction;
            float const compression = axialScale * axialScale - 1.f;
            auto const padding = G3D::Vector3(
                radius * std::sqrt(1.f + compression * axis.x * axis.x),
                radius * std::sqrt(1.f + compression * axis.y * axis.y),
                radius * std::sqrt(1.f + compression * axis.z * axis.z));
            return G3D::AABox(lowerCenter.min(upperCenter) + movement.min(G3D::Vector3::zero()) - padding,
                lowerCenter.max(upperCenter) + movement.max(G3D::Vector3::zero()) + padding);
        }

        CapsuleSweep ToLocal(G3D::Vector3 const& origin, G3D::Matrix3 const& inverseRotation, float inverseScale) const
        {
            return {inverseRotation * (lowerCenter - origin) * inverseScale,
                inverseRotation * (upperCenter - origin) * inverseScale,
                inverseRotation * displacement * inverseScale, radius * inverseScale,
                axialScale, inverseRotation * axis};
        }
    };

    namespace CapsuleDetail
    {
        using G3D::Vector3;

        // Difference between closest points on two finite segments.
        inline Vector3 SegmentSeparation(Vector3 const& p, Vector3 const& d, Vector3 const& a, Vector3 const& e)
        {
            Vector3 const offset = p - a;
            float const dd = d.dot(d), ee = e.dot(e);
            float const de = d.dot(e), dp = d.dot(offset), ep = e.dot(offset);
            float const denominator = dd * ee - de * de;
            float t = denominator > 1e-10f * dd * ee ? std::clamp((de * ep - dp * ee) / denominator, 0.f, 1.f) : 0.f;
            float const u = ee > 0.f ? std::clamp((de * t + ep) / ee, 0.f, 1.f) : 0.f;
            if (dd > 0.f)
                t = std::clamp((de * u - dp) / dd, 0.f, 1.f);
            return offset + d * t - e * u;
        }

        inline bool InTriangle(Vector3 const& point, std::array<Vector3, 3> const& triangle, Vector3 const& normal)
        {
            for (unsigned i = 0; i < 3; ++i)
                if (normal.dot((triangle[(i + 1) % 3] - triangle[i]).cross(point - triangle[i])) < 0.f)
                    return false;
            return true;
        }

        inline Vector3 TriangleSeparation(Vector3 const& p, Vector3 const& q,
            std::array<Vector3, 3> const& triangle, Vector3 const& normal)
        {
            Vector3 const axis = q - p;
            float const low = normal.dot(p - triangle[0]), high = normal.dot(q - triangle[0]);
            if ((low < 0.f) != (high < 0.f) &&
                InTriangle(p + axis * (low / (low - high)), triangle, normal))
                return Vector3::zero();

            Vector3 separation = p - triangle[0];
            auto consider = [&separation](Vector3 const& candidate)
            {
                if (candidate.squaredMagnitude() < separation.squaredMagnitude())
                    separation = candidate;
            };
            if (InTriangle(p - normal * low, triangle, normal))
                consider(normal * low);
            if (InTriangle(q - normal * high, triangle, normal))
                consider(normal * high);
            for (unsigned i = 0; i < 3; ++i)
                consider(SegmentSeparation(p, axis, triangle[i], triangle[(i + 1) % 3] - triangle[i]));
            return separation;
        }
    }

    inline void SweepCapsuleTriangle(CapsuleSweep const& sweep, std::array<G3D::Vector3, 3> const& triangle, float& firstContact)
    {
        if (sweep.axialScale != 1.f)
        {
            // An invertible axial stretch maps both the moving body and the
            // triangle into the existing spherical-capsule query. Fractional
            // time is unchanged. Use the start as origin to retain precision.
            auto const stretch = [&](G3D::Vector3 const& v)
            { return v + sweep.axis * (v.dot(sweep.axis) * (1.f / sweep.axialScale - 1.f)); };
            CapsuleSweep const spherical{G3D::Vector3::zero(),
                stretch(sweep.upperCenter - sweep.lowerCenter), stretch(sweep.displacement), sweep.radius};
            SweepCapsuleTriangle(spherical, {stretch(triangle[0] - sweep.lowerCenter),
                stretch(triangle[1] - sweep.lowerCenter), stretch(triangle[2] - sweep.lowerCenter)}, firstContact);
            return;
        }
        using namespace CapsuleDetail;
        Vector3 const edgeNormal = (triangle[1] - triangle[0]).cross(triangle[2] - triangle[0]);
        float const area = edgeNormal.magnitude();
        if (area == 0.f)
            return;

        Vector3 const normal = edgeNormal / area;
        float const tolerance = sweep.radius * 0.002f;
        float fraction = 0.f;
        // The distance between the translated capsule axis and a triangle is
        // convex. Its current separating plane bounds the next safe advance.
        for (unsigned iteration = 0; iteration < 32 && fraction < firstContact; ++iteration)
        {
            Vector3 const offset = sweep.displacement * fraction;
            Vector3 const lower = sweep.lowerCenter + offset, upper = sweep.upperCenter + offset;
            Vector3 const separation = TriangleSeparation(lower, upper, triangle, normal);
            float const distance = separation.magnitude();
            float const side = normal.dot((lower + upper) * 0.5f - triangle[0]);
            Vector3 const direction = distance > tolerance ? separation / distance : (side >= 0.f ? normal : -normal);
            float const closingSpeed = -sweep.displacement.dot(direction);
            // Let a capsule move away from a surface it already touches, such
            // as a Bot taking off from a floor slightly above its navmesh feet.
            if (closingSpeed <= 0.f)
                return;
            float const gap = distance - sweep.radius;
            if (gap <= tolerance)
            {
                firstContact = fraction;
                return;
            }
            fraction += gap / closingSpeed;
        }
    }
}

#endif
