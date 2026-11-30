#!/usr/bin/env python3
"""Exercise the real BotGroundMovement.h with terrain/ray API observations.

Run with local WSL Ubuntu-20.04 Python 3 and g++-10. Geometry observations are
controlled inputs, not real maps, collision traversal, a world, or a game test.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[2]
HEADER = Path('src/game/Movement/BotGroundMovement.h')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--out', type=Path, help='Retain fixture, binary and source manifest here')
    parser.add_argument('--baseline-header', type=Path, help='Use an archived production header for a negative control')
    args = parser.parse_args()
    grid = (REPO / 'src/game/Maps/GridDefines.h').read_text(encoding='utf-8-sig')
    constants = '\n'.join(re.search(r'^#define\s+' + name + r'\s+[^\n]*', grid, re.M)[0]
                          for name in ('INVALID_HEIGHT', 'INVALID_HEIGHT_VALUE', 'MAX_FALL_DISTANCE'))
    source = Path(__file__).with_suffix('.cpp.in').read_text().replace('@CONSTANTS@', constants)
    production = args.baseline_header or REPO / HEADER
    manifest = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in (
        production, REPO / 'src/game/Movement/BotKnockbackCollision.h', REPO / 'src/game/MotionGenerators/MotionMaster.cpp',
        REPO / 'src/game/Maps/GridDefines.h', Path(__file__), Path(__file__).with_suffix('.cpp.in'))}
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='bot-ground-floor-') as temporary:
        base = args.out or Path(temporary)
        (base / 'fixture.cpp').write_text(source)
        for name in ('Entities/Player.h', 'Maps/Map.h', 'MotionGenerators/MotionMaster.h', 'Movement/MoveSpline.h'):
            stub = base / 'stubs' / name
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text('#pragma once\n')
        # Copy byte for byte, including for negative controls. No floor logic
        # is extracted, rewritten, or duplicated by the fixture generator.
        copied = base / 'production' / 'Movement/BotGroundMovement.h'
        copied.parent.mkdir(parents=True, exist_ok=True)
        copied.write_bytes(production.read_bytes())
        copied.with_name('BotKnockbackCollision.h').write_bytes((REPO / 'src/game/Movement/BotKnockbackCollision.h').read_bytes())
        binary = base / 'fixture'
        command = [args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror',
                   '-Wno-unused-parameter',  # The header's disabled PlayerBots branch leaves Unit unused.
                   '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-fno-pie', '-no-pie', '-g',
                   '-I' + str(base / 'stubs'), '-I' + str(base / 'production'),
                   str(base / 'fixture.cpp'), '-o', str(binary)]
        subprocess.run(command, check=True)
        env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1',
                   UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
        result = subprocess.run([str(binary)], env=env)
        (base / 'manifest.json').write_text(json.dumps({'sha256': manifest, 'command': command,
                                                      'exit_code': result.returncode}, indent=2))
        raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
