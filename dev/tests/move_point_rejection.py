#!/usr/bin/env python3
"""Exercise the production MovePoint body with counted terrain/motion APIs.

No world, map geometry, pathfinder or game encounter is simulated here.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++-10')
    parser.add_argument('--source', type=Path, help='Archived MotionMaster.cpp for a negative control')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    path = args.source or repo / 'src/game/MotionGenerators/MotionMaster.cpp'
    text = path.read_text(encoding='utf-8-sig')
    start = text.index('void MotionMaster::MovePoint(uint32 id, Position const& position,')
    end = text.index('\nvoid MotionMaster::MovePoint(uint32 id, float x,', start)
    function = text[start:end]
    template = Path(__file__).with_suffix('.cpp.in').read_text()
    with tempfile.TemporaryDirectory(prefix='move-point-rejection-') as directory:
        source = Path(directory) / 'test.cpp'
        source.write_text(template.replace('@MOVE_POINT@', function))
        binary = Path(directory) / 'test'
        subprocess.run([args.compiler, '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                        '-fno-pie', '-no-pie', str(source), '-o', str(binary)], check=True)
        print('production_sha256=' + hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
