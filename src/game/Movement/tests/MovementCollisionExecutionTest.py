#!/usr/bin/env python3
"""Run production spline advancement, stops and point callbacks without a world server.

Requires the local WSL g++ and already built g3dlite library. Geometry and network
delivery are doubles; interpolation, collision advancement, stop serialization,
Point Update/Finalize and the unverified-waypoint generation loop are production.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile
import sys


def extract(source, marker):
    start = source.index(marker)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--g3d-library', type=Path, default=Path('/root/nb-build/dep/g3dlite/libg3dlite.a'))
    parser.add_argument('--negative-control', action='store_true', help='Discard the traversable fraction at a collision.')
    args = parser.parse_args()
    root = args.source_root.resolve()
    output = args.output_dir or Path(tempfile.mkdtemp(prefix='movement-execution-'))
    output.mkdir(parents=True, exist_ok=True)
    read = lambda name: (root / name).read_text(encoding='utf-8-sig')
    unit = read('src/game/Entities/Unit.cpp')
    obj = read('src/game/Entities/Object.h')
    init = read('src/game/Movement/MoveSplineInit.cpp')
    point = read('src/game/MotionGenerators/PointMovementGenerator.cpp')
    waypoint = read('src/game/MotionGenerators/WaypointMovementGenerator.cpp')
    targeted = read('src/game/MotionGenerators/TargetedMovementGenerator.cpp')
    spline = read('src/game/Movement/MoveSpline.cpp')
    collision = read('src/game/Movement/MovementCollision.h')
    base = read('src/modules/PlayerBots/tests/TankStrafeProtocol.in.cpp').split('void Unit::BuildCreate(')[0]
    # Reuse only the established packet/world doubles; each production function
    # is loaded from its current source and compiled below.
    base = base.replace('    Position pos;', '''    uint32 state = 3;
    bool IsFlying() const { return false; }
    bool IsInWater() const { return false; }
    bool IsStopped() const { return false; }
    bool IsNonMeleeSpellCasted(bool, bool, bool, bool) const { return false; }
    bool hasUnitState(uint32 flags) const { return (state & flags) != 0; }
    void clearUnitState(uint32 flags) { state &= ~flags; }
    void addUnitState(uint32 flags) { state |= flags; }
    void StopMoving(bool) { movespline->_Interrupt(); }
    void InterruptMoving() { movespline->_Interrupt(); }
    Position pos;''')
    base = base.replace('namespace Movement\n{\n    static uint32 splineCounter', 'class PathFinder;\nnamespace Movement\n{\n    static uint32 splineCounter')
    base = base.replace('        Unit& unit;', '''        bool m_pathRejected = false;
        void MovebyPath(PathFinder const&, int32 path_offset = 0);
        void MovebyPath(PointsArray const& path, PathOrigin origin, bool complete, int32 offset = 0)
        { args.path=path; args.pathOrigin=origin; args.pathComplete=complete; args.path_Idx_offset=offset; }
        Unit& unit;''')
    base = base.replace('        void MoveTo(Vector3 const& p)', '        void MoveTo(Vector3 const&, bool, bool);\n        void MoveTo(Vector3 const& p)')
    start = base.index('    float MovementSegmentFraction(')
    end = base.index('    float computeFallTime', start)
    base = base[:start] + '''    bool lastDynamicOnly = false;
    float MovementSegmentFraction(Unit const&, Vector3 const& from, Vector3 const& to, bool dynamicOnly = false)
    {
        lastDynamicOnly = dynamicOnly;
        if (blocked) return 0.f;
        if (to.y <= wall || to.y <= from.y) return 1.f;
        return std::max(0.f, (wall - from.y) / (to.y - from.y));
    }
''' + base[end:]
    ops = extract(read('src/game/Server/Opcodes.h'), 'enum Opcodes') + ';'
    declarations = '\n'.join(extract(obj, marker) + ';' for marker in
        ['struct Position\n', 'enum UnitMoveType\n', 'enum MovementFlags\n', 'class MovementInfo\n'])
    advance = extract(collision, '    template<class SegmentCheck, class CycleHandler>') + '\n' + extract(collision, '    template<class SegmentCheck>')
    if args.negative_control:
        advance = advance.replace('Vector3(safe).lerp(end, fraction)', 'Vector3(safe)')
    definitions = '\n'.join(extract(unit, marker) for marker in [
        'void MovementInfo::Write(', 'void Unit::UpdateSplineMovement(',
        'void Unit::DisableSpline(', 'void Unit::EndSpline('])
    definitions += '\nnamespace Movement {\n' + '\n'.join(extract(init, marker) for marker in [
        'void MoveSplineInit::SendPlayerMovement(', 'void MoveSplineInit::Stop(']) + '\n}\n'
    generated = base.replace('// INSERT_OPCODES', ops).replace('// INSERT_DECLARATIONS', declarations)
    generated = generated.replace('// INSERT_COLLISION', advance)
    packets = read('src/game/Movement/packet_builder.cpp')
    generated = generated.replace('// INSERT_PACKETS', packets[packets.index('namespace Movement'):])
    generated = generated.replace('// INSERT_SPLINE', spline[spline.index('namespace Movement'):])
    generated = generated.replace('// INSERT_PRODUCTION', definitions)
    tests = Path(__file__).with_name('MovementCollisionExecution.cpp.in').read_text(encoding='utf-8')
    tests = tests.replace('// INSERT_POINT_UPDATE', extract(point, 'bool PointMovementGenerator::Update('))
    tests = tests.replace('// INSERT_POINT_FINALIZE', extract(point, 'void PointMovementGenerator::Finalize('))
    tests = tests.replace('// INSERT_WAYPOINT_UPDATE', extract(waypoint, 'bool WaypointMovementGenerator<Creature>::Update('))
    arrival_gate = targeted[targeted.index('    if (owner.movespline->Arrived() && !i_targetReached)'):]
    tests = tests.replace('// INSERT_TARGETED_ARRIVAL', arrival_gate[:arrival_gate.index('HandleFinalizedMovement(owner);') + len('HandleFinalizedMovement(owner);')])
    chase_resume = targeted[targeted.index('    bool const resume = owner.movespline->Finalized()'):]
    tests = tests.replace('// INSERT_CHASE_RESUME', chase_resume[:chase_resume.index(';') + 1])
    follow_resume = targeted[targeted.index('            targetRelocation = targetRelocation || (owner.movespline->Finalized()'):]
    tests = tests.replace('// INSERT_FOLLOW_RESUME', follow_resume[:follow_resume.index(';') + 1])
    route_loop = extract(init, '        if (!pathEmpty && args.pathOrigin == PathOrigin::Unverified &&\n            !args.flags.isSmooth() && !args.flags.falling && GroundBotMaySettle(unit))')
    tests = tests.replace('// INSERT_ROUTE_GENERATION', route_loop.replace('GroundBotMaySettle(unit)', 'true'))
    tests = tests.replace('// INSERT_PREFIX_FLAGS', extract(init, '        if (!args.pathComplete)'))
    tests = tests.replace('// INSERT_PATH_RESULT', 'namespace Movement {\n' + extract(init, '    void MoveSplineInit::MovebyPath(PathFinder const&') + '\n}\n')
    tests = tests.replace('// INSERT_MOVE_TO', 'namespace Movement {\n' + extract(init, '    void MoveSplineInit::MoveTo(const Vector3&') + '\n}\n')
    tests = tests.replace('// INSERT_WAYPOINT_BUILD', extract(waypoint, 'uint32 WaypointMovementGenerator<Creature>::BuildIntPath('))
    generated += tests
    common = '''#pragma once
#include "Platform/Define.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstring>
#include <limits>
#include <list>
#include <map>
#include <sstream>
#include <string>
#include <vector>
#define MANGOS_ASSERT assert
#define M_PI_F 3.14159265358979323846f
struct TestLog { template<class... T> void outError(T...) {} };
inline TestLog sLog;
'''
    (output / 'Common.h').write_text(common, encoding='utf-8')
    cpp = output / 'generated.cpp'
    cpp.write_text(generated, encoding='utf-8')
    command = [args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror', '-Wno-unknown-pragmas',
        '-Wno-cast-function-type', '-Wno-deprecated-copy', '-ffunction-sections', '-fdata-sections', '-O0',
        '-I', str(output), '-I', str(root / 'src/shared'), '-I', str(root / 'src/game'),
        '-I', str(root / 'dep/g3dlite'), '-I', str(root / 'dep/include/utf8cpp'),
        str(cpp), str(root / 'src/game/Movement/spline.cpp'), str(args.g3d_library),
        '-Wl,--gc-sections', '-lpthread', '-ldl', '-lz', '-o', str(output / 'test')]
    build = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (output / 'compile.log').write_text(build.stdout, encoding='utf-8')
    if build.returncode:
        print('\n'.join(line for line in build.stdout.splitlines() if 'error:' in line)[:5000])
        return build.returncode
    result = subprocess.run([str(output / 'test')], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (output / 'results.txt').write_text(result.stdout, encoding='utf-8')
    print(result.stdout, end='')
    return result.returncode


if __name__ == '__main__':
    sys.exit(main())
