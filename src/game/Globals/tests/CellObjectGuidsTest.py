#!/usr/bin/env python3
"""Run production cell-index mutations/lookups against native containers.

No server or database is needed. World data is replaced by coordinates and IDs;
the actual index types, cell computation, locks and method bodies are extracted.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


def extract(source, marker):
    start = source.index(marker)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def generate(root, output):
    headers = {name: (root / ('src/game/' + name)).read_text(encoding='utf-8-sig')
               for name in ['Globals/ObjectMgr.h', 'Maps/MapPersistentStateMgr.h', 'Maps/GridDefines.h']}
    object_header = headers['Globals/ObjectMgr.h']
    persistent_header = headers['Maps/MapPersistentStateMgr.h']
    grid = headers['Maps/GridDefines.h']
    objects = (root / 'src/game/Globals/ObjectMgr.cpp').read_text(encoding='utf-8-sig')
    persistent = (root / 'src/game/Maps/MapPersistentStateMgr.cpp').read_text(encoding='utf-8-sig')
    definitions = [re.search(r'typedef [^\n]+ CellGuidSet;', persistent_header).group(),
                   extract(persistent_header, 'struct MapCellObjectGuids') + ';',
                   re.search(r'typedef [^\n]+ MapCellObjectGuidsMap;', persistent_header).group(),
                   re.search(r'typedef [^\n]+ CellCorpseSet;', object_header).group(),
                   extract(object_header, 'struct CellObjectGuids') + ';',
                   re.search(r'typedef [^\n]+ CellObjectGuidsMap;', object_header).group(),
                   re.search(r'typedef [^\n]+ MapObjectGuids;', object_header).group()]
    for name in ['MAX_NUMBER_OF_GRIDS', 'SIZE_OF_GRIDS', 'MAX_NUMBER_OF_CELLS',
                 'SIZE_OF_GRID_CELL', 'CENTER_GRID_CELL_ID', 'CENTER_GRID_CELL_OFFSET',
                 'TOTAL_NUMBER_OF_CELLS_PER_MAP']:
        definitions.append(re.search(r'^#define ' + name + r'\s+[^\n]+', grid, re.M).group())
    definitions += [extract(grid, 'template<const unsigned int LIMIT>') + ';',
                    'typedef CoordPair<TOTAL_NUMBER_OF_CELLS_PER_MAP> CellPair;',
                    'namespace MaNGOS {', extract(grid, 'template<class RET_TYPE, int CENTER_VAL>'),
                    extract(grid, 'inline CellPair ComputeCellPair('), '}']
    for cls, source, member in [
            ('ObjectMgr', object_header, 'MapObjectGuids mMapObjectGuids; std::mutex m_mapObjectGuidsMutex;'),
            ('MapPersistentState', persistent_header, 'MapCellObjectGuidsMap m_gridObjectGuids;')]:
        marker = 'CellObjectGuids GetCellObjectGuids(' if cls == 'ObjectMgr' else 'MapCellObjectGuids const& GetCellObjectGuids('
        definitions += ['class ' + cls + ' { public:', member, extract(source, marker)]
        for kind in ['Creature', 'Gameobject']:
            data = 'CreatureData' if kind == 'Creature' else 'GameObjectData'
            for verb in ['Add', 'Remove']:
                suffix = 'ToGrid' if verb == 'Add' else 'FromGrid'
                definitions.append('void ' + verb + kind + suffix + '(uint32 guid, ' + data + ' const* data);')
        definitions += ['};']
    for cls, source in [('ObjectMgr', objects), ('MapPersistentState', persistent)]:
        for kind in ['Creature', 'Gameobject']:
            for verb in ['Add', 'Remove']:
                suffix = 'ToGrid' if verb == 'Add' else 'FromGrid'
                definitions.append(extract(source, 'void ' + cls + '::' + verb + kind + suffix + '('))
    body = '\n\n'.join(definitions)
    template = Path(__file__).with_suffix('.cpp.in').read_text(encoding='utf-8')
    target = output / 'generated.cpp'
    target.write_text(template.replace('// INSERT_PRODUCTION', body), encoding='utf-8')
    (output / 'extraction.json').write_text(json.dumps({'production_sha256': hashlib.sha256(body.encode()).hexdigest()}, indent=2))
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--compiler', default='g++-10')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    cpp = generate(args.source_root, args.output_dir)
    command = [args.compiler, '-std=c++17', '-O1', '-g', '-pthread', '-Wall', '-Wextra', '-Werror',
               '-fno-omit-frame-pointer', '-no-pie', '-fsanitize=address,undefined',
               '-fno-sanitize-recover=all', str(cpp), '-o', str(args.output_dir / 'test')]
    p = subprocess.run(command, capture_output=True, text=True)
    (args.output_dir / 'compile.log').write_text(p.stdout + p.stderr)
    if p.returncode:
        print((p.stdout + p.stderr)[:5000])
        return p.returncode
    p = subprocess.run([str(args.output_dir / 'test')], capture_output=True, text=True, timeout=30)
    (args.output_dir / 'results.txt').write_text(p.stdout + p.stderr)
    print(p.stdout + p.stderr)
    return p.returncode


if __name__ == '__main__':
    raise SystemExit(main())
