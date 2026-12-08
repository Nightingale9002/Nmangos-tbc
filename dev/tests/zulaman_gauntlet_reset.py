#!/usr/bin/env python3
"""Exercise extracted native gauntlet lifecycle/trigger/spawner code, without a server.

Run with WSL Ubuntu-20.04. --negative verifies behavioral mutations are detected.
The mock counts GUID lookups; it does not measure game-server CPU or navigation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def block(text, signature):
    start = text.index(signature)
    masked = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"',
                    lambda m: ' ' * len(m[0]), text)
    brace = masked.index('{', start)
    depth, end = 1, brace + 1
    while depth:
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    return text[start:end]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--negative', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    native = root / 'src/game/AI/ScriptDevAI/scripts/eastern_kingdoms/zulaman'
    sources = {p.name: p.read_text(encoding='utf-8-sig') for p in
               (native / 'zulaman.h', native / 'zulaman.cpp', native / 'zulamanScripts.cpp')}
    header, source, scripts = (sources[n] for n in ('zulaman.h', 'zulaman.cpp', 'zulamanScripts.cpp'))
    names = ['TYPE_AKILZON_GAUNTLET', 'NPC_LOOKOUT', 'NPC_TEMPEST', 'NPC_PROTECTOR',
             'NPC_WIND_WALKER', 'NPC_REINFORCEMENT', 'NPC_MEDICINE_MAN', 'NPC_TRIBES_MAN',
             'NPC_WARBRINGER', 'NPC_AXETHROWER', 'MAX_BEAR_WAVES']
    constants = 'enum { ' + ', '.join(n + '=' + re.search(r'\b' + n + r'\s*=\s*(\d+)', header)[1]
                                    for n in names) + ' };'
    constants += '\nenum { ' + ', '.join(n + '=' + re.search(r'\b' + n + r'\s*=\s*(-?\d+)', scripts)[1]
                                            for n in ('SAY_GAUNTLET_START', 'SPELL_THUNDERCLAP',
                                                      'SPELL_SUMMON_EAGLE', 'SPELL_SUMMON_WARRIOR')) + ' };'
    methods = '\n'.join(block(source, 'void instance_zulaman::' + name + '(') for name in
                        ('ResetAkilzonGauntlet', 'CheckAkilzonGauntletEvade', 'OnCreatureDespawn', 'OnCreatureEvade'))
    data = block(source, 'void instance_zulaman::SetData(')
    data = data[data.index('        case TYPE_AKILZON_GAUNTLET:'):data.index('        case TYPE_RAND_VENDOR_1:')]
    methods += '\nvoid instance_zulaman::SetData(uint32 type,uint32 data){switch(type){' + data + '}}'
    death = block(source, 'void instance_zulaman::OnCreatureDeath(')
    methods += '\n' + death[:death.index('        case NPC_MEDICINE_MAN:')] + '}}'
    update = block(source, 'void instance_zulaman::Update(')
    # Execute the actual update prefix, before the independent bear/timed-run machinery.
    methods += '\n' + update[:update.index('    // [2026-11-23]')] + '(void)diff;}'
    classes = '\n'.join(block(scripts, 'struct ' + n + ' :') + ';' for n in
                        ('npc_amanishi_lookoutAI', 'npc_amanishi_tempestAI', 'npc_eagle_trash_aggro_triggerAI'))
    instance_helpers = '\n'.join(block(header, signature) for signature in
                                 ('bool IsAkilzonGauntletSpawning(', 'bool IsAkilzonGauntletInProgress(',
                                  'void RegisterAkilzonGauntletSummon('))
    cpp = Path(__file__).with_suffix('.cpp.in').read_text()
    for marker, value in [('CONSTANTS', constants), ('METHODS', methods), ('CLASSES', classes), ('HELPERS', instance_helpers)]:
        cpp = cpp.replace('@' + marker + '@', value)
    variants = {'positive': cpp}
    if args.negative:
        mutations = {
            'missing_summon_evade': (' || m_akilzonGauntletSummons.count(creature->GetObjectGuid())', ''),
            'spawning_left_enabled': ('m_auiEncounter[TYPE_AKILZON_GAUNTLET] = NOT_STARTED;',
                                     'm_auiEncounter[TYPE_AKILZON_GAUNTLET] = IN_PROGRESS;'),
            'reset_during_combat': ('creature->IsAlive() && creature->IsInCombat()', 'creature->IsAlive() && false'),
            'dead_player_restart': ('if (!who->IsAlive())', 'if (false)'),
            'skip_remaining_road': ('if (!creature)\n            continue;', 'if (!creature)\n            break;'),
        }
        for name, (old, new) in mutations.items():
            assert old in cpp, name
            variants[name] = cpp.replace(old, new)
    with tempfile.TemporaryDirectory(prefix='za_gauntlet_') as tmp:
        out = args.output_dir or Path(tmp)
        out.mkdir(parents=True, exist_ok=True)
        results = {}
        for name, generated in variants.items():
            path = out / (name + '.cpp')
            path.write_text(generated)
            exe = out / name
            compile_result = subprocess.run(['g++', '-std=c++17', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                                            '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                                            '-fno-pie', '-no-pie', str(path), '-o', str(exe)],
                                           capture_output=True, text=True)
            (out / (name + '.build.log')).write_text(compile_result.stdout + compile_result.stderr)
            if compile_result.returncode:
                raise RuntimeError(f'{name}: compile failed; see {out}/{name}.build.log')
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            (out / (name + '.run.log')).write_text(run.stdout + run.stderr)
            results[name] = {'returncode': run.returncode, 'output': run.stdout.strip()}
            if (name == 'positive') != (run.returncode == 0):
                raise RuntimeError(f'{name}: unexpected result; see {out}/{name}.run.log')
        report = {'results': results, 'source_sha256': {n: hashlib.sha256(t.encode()).hexdigest()
                                                       for n, t in sources.items()}}
        (out / 'results.json').write_text(json.dumps(report, indent=2))
        print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
