#!/usr/bin/env python3
"""Check ground-bot spline flags with the real constructor and spline engine.

Run in local WSL Ubuntu-20.04 with Python 3 and g++-10. Actor APIs are controlled
observations. MoveSpline.cpp/spline.cpp compile unchanged; this is not a map,
wall-collision or game test. --baseline-ref extracts an old constructor verbatim
from Git for a negative control without modifying production sources.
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


REPO = Path(__file__).resolve().parents[2]
TEMPLATE = Path(__file__).with_suffix('.cpp.in')
INIT = Path('src/game/Movement/MoveSplineInit.cpp')


def extract(text, signature, semicolon=False):
    """Extract production text while ignoring braces in comments and strings."""
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda match: ' ' * len(match[0]), text)
    brace = masked.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    if semicolon:
        end = masked.index(';', end) + 1
    return text[start:end]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--g3d-library', type=Path, default=Path('/root/nb-build/dep/g3dlite/libg3dlite.a'))
    parser.add_argument('--out', type=Path, help='Retain generated sources, binary, logs and manifest')
    parser.add_argument('--baseline-ref', help='Use only the constructor from this Git revision; expect old behavior to fail')
    args = parser.parse_args()
    movement = REPO / 'src/game/Movement'
    tracked = [Path(__file__), TEMPLATE, REPO / INIT,
               REPO / 'src/game/Entities/Object.h', movement / 'MovementCollision.h',
               movement / 'MoveSplineInit.h', args.g3d_library]
    tracked += [movement / name for name in ('MoveSpline.cpp', 'spline.cpp', 'MoveSpline.h',
                                            'MoveSplineInitArgs.h', 'MoveSplineFlag.h',
                                            'spline.h', 'spline.impl.h', 'typedefs.h')]
    hashes = {str(path): digest(path) for path in tracked}
    read = lambda path: path.read_text(encoding='utf-8-sig')
    init_source = read(REPO / INIT)
    if args.baseline_ref:
        init_source = subprocess.run(['git', '-C', str(REPO), 'show', '{}:{}'.format(args.baseline_ref, INIT.as_posix())],
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout
    constructor = extract(init_source, 'MoveSplineInit::MoveSplineInit(Unit& m)')
    replacements = {
        '@MOVEMENT_FLAGS@': extract(read(REPO / 'src/game/Entities/Object.h'), 'enum MovementFlags', True),
        '@SERVER_MOVER@': extract(read(movement / 'MovementCollision.h'), 'inline bool IsServerDrivenMover(Unit const& unit)'),
        '@CONSTRUCTOR@': constructor,
        '@SET_FLY@': extract(read(movement / 'MoveSplineInit.h'), 'inline void MoveSplineInit::SetFly()'),
    }
    template = read(TEMPLATE)
    for marker, production in replacements.items():
        template = template.replace(marker, production)
    api, tests = template.split('// @END_OBSERVATION_API@', 1)
    if re.search(r'@[A-Z_]+@', api + tests):
        raise RuntimeError('Unresolved fixture placeholder')
    with tempfile.TemporaryDirectory(prefix='ground-bot-spline-flags-') as temporary:
        out = (args.out or Path(temporary)).resolve()
        out.mkdir(parents=True, exist_ok=True)
        (out / 'observations.h').write_text(api, encoding='utf-8')
        (out / 'fixture.cpp').write_text('#include "observations.h"\n' + tests, encoding='utf-8')
        (out / 'constructor.cpp.txt').write_text(constructor, encoding='utf-8')
        stubs = out / 'stubs'
        stubs.mkdir(exist_ok=True)
        (stubs / 'Common.h').write_text(
            '#pragma once\n#include <algorithm>\n#include <cassert>\n#include <cmath>\n'
            '#include <cstdint>\n#include <cstring>\n#include <limits>\n#include <sstream>\n'
            '#include <stdexcept>\n#include <string>\n#include <vector>\n'
            'using int32=std::int32_t; using uint32=std::uint32_t; using uint8=std::uint8_t;\n'
            'using uint64=std::uint64_t; using uint16=std::uint16_t;\n'
            '#define MANGOS_ASSERT(expr) assert(expr)\n#define M_PI_F 3.14159265358979323846f\n',
            encoding='utf-8')
        unit_header = stubs / 'Entities/Unit.h'
        unit_header.parent.mkdir(parents=True, exist_ok=True)
        unit_header.write_text('#pragma once\n#include "observations.h"\n', encoding='utf-8')
        log_header = stubs / 'Log/Log.h'
        log_header.parent.mkdir(parents=True, exist_ok=True)
        log_header.write_text(
            '#pragma once\n#include <stdexcept>\n'
            'struct FixtureLog { template<class... T> void outError(T const&...) '
            '{ throw std::runtime_error("unexpected spline validation failure"); } };\n'
            'inline FixtureLog sLog;\n', encoding='utf-8')
        library = out / 'libg3dlite.snapshot.a'
        shutil.copyfile(args.g3d_library, library)
        binary = out / 'fixture'
        command = [args.compiler, '-std=c++17', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                   '-Wno-unused-parameter', '-Wno-deprecated-copy', '-Wno-unknown-pragmas',
                   '-Wno-cast-function-type', '-Wno-error=maybe-uninitialized',
                   '-ffunction-sections', '-fdata-sections',
                   '-Wl,--gc-sections', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                   '-fno-pie', '-no-pie', '-DENABLE_PLAYERBOTS', '-I' + str(stubs),
                   '-I' + str(out), '-I' + str(REPO / 'src/game'), '-I' + str(REPO / 'dep/g3dlite'),
                   str(out / 'fixture.cpp'), str(movement / 'MoveSpline.cpp'), str(movement / 'spline.cpp'),
                   str(library), '-lz', '-pthread', '-o', str(binary)]
        with (out / 'compile.log').open('w') as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        env = dict(os.environ, ASAN_OPTIONS='detect_leaks=1:abort_on_error=1',
                   UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
        with (out / 'run.log').open('w') as log:
            result = subprocess.run([str(binary)], env=env, stdout=log, stderr=subprocess.STDOUT)
        changed = [str(path) for path in tracked if hashes[str(path)] != digest(path)]
        manifest = {
            'scope': 'real constructor/SetFly/server-mover extraction + unchanged MoveSpline.cpp/spline.cpp; observed actors, no map/game',
            'source_root': str(REPO), 'source_sha256': hashes,
            'constructor_sha256': hashlib.sha256(constructor.encode()).hexdigest(),
            'constructor_git_ref': args.baseline_ref, 'command': command,
            'exit_code': result.returncode, 'changed_during_run': changed,
        }
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        print((out / 'run.log').read_text(), end='')
        print('source_root={} constructor_ref={}'.format(REPO, args.baseline_ref or 'working-tree'))
        if changed:
            raise SystemExit('Fixture inputs changed during the run: ' + ', '.join(changed))
        raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
