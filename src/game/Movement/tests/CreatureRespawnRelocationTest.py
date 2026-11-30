#!/usr/bin/env python3
"""Execute production respawn relocation/cleanup with a small offline world.

Run in WSL with g++-10. The harness extracts current production bodies, supplies
grid/spline/world doubles, and runs under ASan/UBSan. --negative-control restores
the old Clear() call; it must fail with the bounded recursion diagnostic.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def extract(source, marker):
    start = source.index(marker)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end], source.count('\n', 0, start) + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--negative-control', action='store_true')
    args = parser.parse_args()
    root = args.source_root.resolve()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    sources = {
        'map': 'src/game/Maps/Map.cpp',
        'motion': 'src/game/MotionGenerators/MotionMaster.cpp',
        'motion_header': 'src/game/MotionGenerators/MotionMaster.h',
        'point': 'src/game/MotionGenerators/PointMovementGenerator.cpp',
        'path': 'src/game/MotionGenerators/PathMovementGenerator.cpp',
        'unit': 'src/game/Entities/Unit.cpp',
    }
    bodies = {
        'map': ['bool Map::CreatureRespawnRelocation(', 'void Map::CreatureRelocation(',
                'bool Map::CreatureCellRelocation('],
        'motion': ['void MotionMaster::DirectClean(', 'void MotionMaster::DelayedClean(',
                   'void MotionMaster::MoveIdle(', 'void MotionMaster::Initialize()'],
        'motion_header': ['        void Clear(bool reset = true, bool all = false)'],
        'point': ['void PointMovementGenerator::Initialize(', 'void PointMovementGenerator::Reset(',
                  'void PointMovementGenerator::Finalize('],
        'path': ['void AbstractPathMovementGenerator::Initialize(',
                 'void AbstractPathMovementGenerator::Reset(',
                 'void AbstractPathMovementGenerator::Finalize(',
                 'void FixedPathMovementGenerator::Initialize(',
                 'void FixedPathMovementGenerator::Reset(',
                 'void FixedPathMovementGenerator::Finalize('],
        'unit': ['void Unit::UpdateSplinePosition(', 'void Unit::InterruptMoving(', 'void Unit::StopMoving('],
    }
    manifest = []
    definitions = []
    for key, markers in bodies.items():
        source = (root / sources[key]).read_text(encoding='utf-8-sig')
        for marker in markers:
            body, line = extract(source, marker)
            manifest.append({'file': sources[key], 'symbol': marker.strip(), 'line': line,
                             'sha256': hashlib.sha256(body.encode()).hexdigest()})
            if key == 'motion_header':
                body = body.strip().replace('void Clear(bool reset = true, bool all = false)',
                                           'void MotionMaster::Clear(bool reset, bool all)', 1)
            if marker == 'bool Map::CreatureRespawnRelocation(':
                # Instrumentation bounds the historical stack overflow without changing
                # the production call graph. The negative mutation is only this call.
                body = body.replace('{', '{\n    RespawnCallGuard test_call(*this);', 1)
                if args.negative_control:
                    old = 'c->GetMotionMaster()->Clear(false);'
                    if body.count(old) != 1:
                        raise RuntimeError('Cannot restore historical Clear() call uniquely')
                    body = body.replace(old, 'c->GetMotionMaster()->Clear();', 1)
            definitions.append(body)
    template = Path(__file__).with_name('CreatureRespawnRelocation.cpp.in').read_text(encoding='utf-8')
    cpp = output / 'generated.cpp'
    cpp.write_text(template.replace('// INSERT_PRODUCTION', '\n\n'.join(definitions)), encoding='utf-8')
    (output / 'extraction.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    # Avoid PIE/ASan loader faults on the supported Ubuntu-20.04 WSL runtime.
    command = [args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O0', '-g',
               '-fno-omit-frame-pointer', '-no-pie', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
               str(cpp), '-o', str(output / 'test')]
    (output / 'command.json').write_text(json.dumps(command, indent=2) + '\n', encoding='utf-8')
    build = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (output / 'compile.log').write_text(build.stdout, encoding='utf-8')
    if build.returncode:
        print(build.stdout[:6000])
        return build.returncode
    with (output / 'results.txt').open('w', encoding='utf-8') as results:
        try:
            result = subprocess.run([str(output / 'test')], text=True, stdout=results,
                                    stderr=subprocess.STDOUT, timeout=15)
        except subprocess.TimeoutExpired:
            print('Test timed out after 15 seconds; inspect results.txt')
            return 124
    with (output / 'results.txt').open(encoding='utf-8') as results:
        summary = results.read()
    print(summary if len(summary) <= 6000 else summary[:5000] + '\n...\n' + summary[-1000:], end='')
    print(f'Extracted {len(manifest)} production bodies; ASan/UBSan; negative_control={args.negative_control}')
    return result.returncode


if __name__ == '__main__':
    sys.exit(main())
