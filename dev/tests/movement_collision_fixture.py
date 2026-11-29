#!/usr/bin/env python3
"""Exercise production MovementCollision.h and the real linear MoveSpline engine.

Run with local WSL Ubuntu-20.04, Python 3 and g++-10. Actor/DBC/pathfinder APIs
are controlled observations; collision uses production SweepCapsuleTriangle.
MoveSpline.cpp and spline.cpp are compiled unchanged from the repository. No
server, database, runtime process, source synchronization or full build is used.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

REPO = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).with_suffix('.cpp.in')
HEADER = REPO / 'src/game/Movement/MovementCollision.h'


def definition(text, signature):
    """Copy one production enum, including its semicolon, without rewriting it."""
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda match: ' ' * len(match[0]), text)
    brace = masked.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    return text[start:masked.index(';', end) + 1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def function_definition(text, signature):
    """Extract an unchanged production function through its closing brace."""
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda match: ' ' * len(match[0]), text)
    brace = masked.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    return text[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--g3d-library', type=Path, default=Path('/root/nb-build/dep/g3dlite/libg3dlite.a'))
    parser.add_argument('--out', type=Path, help='Retain generated stubs, binary, logs and manifest')
    parser.add_argument('--no-playerbots', action='store_true', help='Also supports the core-only header branch')
    parser.add_argument('--header', type=Path, default=HEADER, help='Alternate production header for a negative control')
    parser.add_argument('--disable-sweep', action='store_true', help='Negative control: bypass the Map sweep')
    args = parser.parse_args()
    started = time.monotonic()
    movement = REPO / 'src/game/Movement'
    sources = [movement / 'MoveSpline.cpp', movement / 'spline.cpp']
    header = args.header.resolve()
    vmap_source = REPO / 'src/game/vmap/VMapManager2.cpp'
    world_source = REPO / 'src/game/vmap/WorldModel.cpp'
    capsule_header = REPO / 'src/game/vmap/CapsuleSweep.h'
    constants_source = REPO / 'src/game/Entities/ObjectDefines.h'
    tracked = [header, capsule_header, vmap_source, world_source, constants_source, FIXTURE, Path(__file__), *sources]
    tracked += [movement / name for name in ('MoveSpline.h', 'MoveSplineInitArgs.h', 'MoveSplineFlag.h',
                                           'spline.h', 'spline.impl.h', 'typedefs.h')]
    enum_specs = [('src/game/Entities/Object.h', 'enum MovementFlags'),
                  ('src/game/MotionGenerators/MotionMaster.h', 'enum MovementGeneratorType'),
                  ('src/game/Entities/Creature.h', 'enum CreatureFlagsExtra'),
                  ('src/game/MotionGenerators/PathFinder.h', 'enum PathType')]
    enums = []
    for relative, signature in enum_specs:
        path = REPO / relative
        tracked.append(path)
        enums.append(definition(path.read_text(encoding='utf-8-sig'), signature))
    constants = constants_source.read_text(encoding='utf-8-sig')
    enums.append(re.search(r'static constexpr float const DEFAULT_COLLISION_WIDTH[^;]*;', constants)[0])
    vmap = vmap_source.read_text(encoding='utf-8-sig')
    vmap_functions = '\n\n'.join(function_definition(vmap, signature) for signature in
        ('Vector3 VMapManager2::convertPositionToInternalRep', 'void VMapManager2::sweepCapsule'))
    intersect_triangle = function_definition(world_source.read_text(encoding='utf-8-sig'), 'bool IntersectTriangle(')
    tracked.append(REPO / 'src/game/Maps/GridMapDefines.h')
    tracked += [REPO / 'src/game/Combat/HostileRefManager.h', REPO / 'src/game/Combat/ThreatManager.h']
    before = {str(path): digest(path) for path in tracked}
    with tempfile.TemporaryDirectory(prefix='movement-collision-') as temporary:
        out = (args.out or Path(temporary)).resolve()
        out.mkdir(parents=True, exist_ok=True)
        template = FIXTURE.read_text()
        api, tests = template.split('// @END_OBSERVATION_API@', 1)
        (out / 'observations.h').write_text(api.replace('@ENUMS@', '\n\n'.join(enums)).replace('@INTERSECT_TRIANGLE@', intersect_triangle))
        (out / 'fixture.cpp').write_text('#include "observations.h"\n' +
            tests.replace('@HEADER@', str(header)).replace('@VMAP_FUNCTIONS@', vmap_functions))
        stubs = out / 'stubs'
        common = stubs / 'Common.h'
        common.parent.mkdir(parents=True, exist_ok=True)
        common.write_text('#pragma once\n#include <cassert>\n#include <cmath>\n#include <cstdint>\n'
                          '#include <limits>\n#include <string>\n#include <vector>\n'
                          'using int32=std::int32_t; using uint32=std::uint32_t;\n'
                          'using uint8=std::uint8_t; using uint64=std::uint64_t;\n'
                          'using uint16=std::uint16_t;\n'
                          '#define MANGOS_ASSERT(expr) assert(expr)\n')
        for name in ('Entities/Player.h', 'Entities/Unit.h', 'Entities/Creature.h', 'Maps/Map.h', 'Maps/GridMap.h',
                     'Combat/HostileRefManager.h', 'Combat/ThreatManager.h',
                     'MotionGenerators/MotionMaster.h', 'MotionGenerators/PathFinder.h', 'Server/DBCStores.h'):
            stub = stubs / name
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text('#pragma once\n#include "observations.h"\n')
        logger = stubs / 'Log/Log.h'
        logger.parent.mkdir(parents=True, exist_ok=True)
        logger.write_text('#pragma once\n#include <stdexcept>\n'
                          'struct FixtureLog { template<class... T> void outError(T const&...) '
                          '{ throw std::runtime_error("unexpected spline validation error"); } };\n'
                          'inline FixtureLog sLog;\n')
        library = out / 'libg3dlite.snapshot.a'
        shutil.copyfile(args.g3d_library, library)
        before[str(args.g3d_library)] = digest(args.g3d_library)
        binary = out / 'fixture'
        command = [args.compiler, '-std=c++17', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                   '-Wno-unused-parameter', '-Wno-deprecated-copy', '-Wno-unused-function',
                   '-Wno-error=unknown-pragmas', '-Wno-error=cast-function-type', '-Wno-error=maybe-uninitialized',
                   '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections',
                   '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-fno-pie', '-no-pie',
                   '-I' + str(stubs), '-I' + str(out), '-I' + str(REPO / 'src/game'),
                   '-I' + str(REPO / 'dep/g3dlite')]
        if not args.no_playerbots:
            command.append('-DENABLE_PLAYERBOTS')
        if args.disable_sweep:
            command.append('-DFIXTURE_DISABLE_SWEEP')
        command += [str(out / 'fixture.cpp'), *(str(path) for path in sources), str(library), '-lz', '-pthread', '-o', str(binary)]
        with (out / 'compile.log').open('w') as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        compiled = time.monotonic()
        env = dict(os.environ, ASAN_OPTIONS='detect_leaks=1:abort_on_error=1',
                   UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
        with (out / 'run.log').open('w') as log:
            result = subprocess.run([str(binary)], env=env, stdout=log, stderr=subprocess.STDOUT)
        after = {str(path): digest(path) for path in tracked}
        changed = [path for path in after if before[path] != after[path]]
        manifest = {'scope': 'production movement/capsule + real triangle sweeps + extracted VMap conversion + unchanged spline engine; offline, not a game test',
                    'sha256': before, 'command': command, 'exit_code': result.returncode,
                    'playerbots': not args.no_playerbots, 'changed_during_run': changed,
                    'disable_sweep': args.disable_sweep, 'tested_header': str(header),
                    'compile_seconds': compiled - started, 'total_seconds': time.monotonic() - started}
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        print((out / 'run.log').read_text(), end='')
        print('compile_seconds={:.3f} total_seconds={:.3f}'.format(manifest['compile_seconds'], manifest['total_seconds']))
        if changed:
            raise SystemExit('Production input changed during fixture run; rerun for a stable manifest: ' + ', '.join(changed))
        raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
