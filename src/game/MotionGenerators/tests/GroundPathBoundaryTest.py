#!/usr/bin/env python3
"""Compile the production ground query with a synthetic Detour boundary tile.

No server or mmap writes. The synthetic tile uses Detour's default reference
width; the runtime's map568 replay is a separate test using its build flags.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir', type=Path)
parser.add_argument('--cxx', default='g++')
args = parser.parse_args()
root = Path(__file__).resolve().parents[4]
out = args.output_dir or Path(tempfile.mkdtemp(prefix='ground-boundary-'))
out.mkdir(parents=True, exist_ok=True)
detour = root / 'dep/recastnavigation'
command = [args.cxx, '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined',
           '-fno-pie', '-no-pie', '-I' + str(detour),
           '-I' + str(detour / 'Detour/Include'), '-I' + str(root / 'src/game'),
           str(Path(__file__).with_suffix('.cpp'))]
command += [str(p) for p in sorted((detour / 'Detour/Source').glob('*.cpp'))]
command += ['-o', str(out / 'boundary')]
subprocess.run(command, check=True)
subprocess.run([str(out / 'boundary')], check=True)
