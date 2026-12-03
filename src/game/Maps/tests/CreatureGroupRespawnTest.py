#!/usr/bin/env python3
"""Exercise native group HOME/RESPAWN dispatch and timer/corpse reset with doubles.

Map storage, corpse removal and persistent state are interface doubles; the two
production method bodies and event/flag enums are extracted without rewriting.
This does not execute a map update, real spawning, loot, or a game encounter.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def block(source, marker):
    start = source.index(marker)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--compile-only', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source_path = root / 'SpawnGroup.cpp'
    source = source_path.read_text(encoding='utf-8-sig')
    defines = (root / 'SpawnGroupDefines.h').read_text(encoding='utf-8-sig')
    methods = '\n'.join(block(source, marker) for marker in [
        'void CreatureGroup::TriggerLinkingEvent(', 'void CreatureGroup::ClearRespawnTimes('])
    enums = '\n'.join(block(defines, marker) + ';' for marker in [
        'enum CreatureGroupFlags', 'enum CreatureGroupEvent'])
    fixture = r'''
#include <cassert>
#include <cstdint>
#include <ctime>
#include <iostream>
#include <map>
#include <set>
#include <vector>
using uint32 = std::uint32_t;
// ENUMS
struct CreatureGroup;
struct Unit { uint32 guid = 0; bool HasCharmer() const { return false; } uint32 GetDbGuid() const { return guid; } };
struct Brain { void EnterEvadeMode() {} void CreatureGroupMemberDied(Unit*) {} };
struct Combat { bool IsEvadingHome() const { return false; } };
struct Creature : Unit {
    bool corpse = false, removed = false;
    uint32 removals = 0;
    Brain brain; Combat combat;
    bool IsCorpse() const { return corpse; }
    void RemoveCorpse() { assert(corpse); corpse = false; removed = true; ++removals; }
    void SetNoCallAssistance(bool) {}
    void EngageInCombatWith(Unit*) {}
    Brain* AI() { return &brain; }
    Combat& GetCombatManager() { return combat; }
};
struct FormationData { void OnHome() {} };
struct Persistent {
    std::map<uint32, time_t> timers;
    void SaveObjectRespawnTime(uint32 type, uint32 guid, time_t when) { assert(type == 3); timers[guid] = when; }
};
struct Manager { CreatureGroup* GetSpawnGroup(uint32) { return nullptr; } };
struct Map {
    Persistent state; Manager manager; std::map<uint32, Creature*> creatures;
    Creature* GetCreature(uint32 guid) { auto i=creatures.find(guid); return i==creatures.end()?nullptr:i->second; }
    Persistent* GetPersistentState() { return &state; }
    Manager& GetSpawnManager() { return manager; }
};
struct Spawn { uint32 DbGuid; };
struct Entry { uint32 Flags = 7; std::vector<Spawn> DbGuids; std::vector<uint32> LinkedGroups; };
struct CreatureGroup {
    Map m_map; Entry m_entry; std::map<uint32,uint32> m_objects; std::set<Unit*> m_linkageTargets;
    uint32 GetObjectTypeId() const { return 3; }
    FormationData* GetFormationData() { return nullptr; }
    bool IsEvading() const { return false; }
    void TriggerLinkingEvent(uint32, Unit*);
    void ClearRespawnTimes();
};
// METHODS
int main() {
    unsigned cases = 0;
    for (uint32 event : {uint32(CREATURE_GROUP_EVENT_HOME), uint32(CREATURE_GROUP_EVENT_RESPAWN)})
    for (uint32 mask=0; mask<32; ++mask) {
        CreatureGroup group;
        std::vector<Creature> council(5);
        for (uint32 i=0; i<5; ++i) {
            uint32 guid=5650001+i;
            council[i].guid=guid; council[i].corpse=(mask & (1u<<i))!=0;
            group.m_entry.DbGuids.push_back({guid});
            group.m_map.creatures.emplace(guid,&council[i]);
            group.m_map.state.timers[guid]=time(nullptr)+7200;
            if (!council[i].corpse) group.m_objects[guid]=18831+i;
        }
        Creature unrelated; unrelated.corpse=true;
        group.m_map.creatures.emplace(1,&unrelated);
        time_t before=time(nullptr);
        group.TriggerLinkingEvent(event,nullptr);
        for (uint32 i=0; i<5; ++i) {
            assert(council[i].removals==((mask>>i)&1));
            assert(!council[i].corpse);
            assert(group.m_map.state.timers.at(5650001+i)>=before);
            assert(group.m_map.state.timers.at(5650001+i)<=time(nullptr));
        }
        assert(unrelated.corpse && unrelated.removals==0);
        group.TriggerLinkingEvent(event,nullptr);
        for (uint32 i=0; i<5; ++i) assert(council[i].removals==((mask>>i)&1));
        ++cases;
    }
    for (uint32 flags : {0u, 1u, 4u, 5u}) {
        CreatureGroup group; Creature corpse; corpse.corpse=true;
        group.m_entry.Flags=flags; group.m_entry.DbGuids.push_back({42});
        group.m_map.creatures[42]=&corpse;
        group.m_map.state.timers[42]=time(nullptr)+7200;
        group.TriggerLinkingEvent(CREATURE_GROUP_EVENT_HOME,nullptr);
        assert(corpse.corpse && corpse.removals==0);
        assert(group.m_map.state.timers[42]>time(nullptr)); ++cases;
    }
    { CreatureGroup group; group.m_entry.DbGuids.push_back({42});
      group.TriggerLinkingEvent(CREATURE_GROUP_EVENT_HOME,nullptr);
      assert(group.m_map.state.timers.at(42)<=time(nullptr)); ++cases; }
    std::cout << "PASS " << cases << " group respawn cases (64 event/death combinations, 4 disabled flags, 1 absent slot)\n";
}
'''.replace('// ENUMS', enums).replace('// METHODS', methods)
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    cpp, binary = out / 'generated.cpp', out / 'test'
    cpp.write_text(fixture, encoding='utf-8')
    (out / 'sources.json').write_text(json.dumps({
        'source': str(source_path), 'methods_sha256': hashlib.sha256(methods.encode()).hexdigest(),
        'enums_sha256': hashlib.sha256(enums.encode()).hexdigest()}, indent=2), encoding='utf-8')
    build = subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
                            '-fsanitize=address,undefined', '-fno-pie', '-no-pie', str(cpp), '-o', str(binary)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / 'compile.log').write_text(build.stdout, encoding='utf-8')
    if build.returncode:
        print(build.stdout)
        return build.returncode
    if args.compile_only:
        print('Compiled fixture: ' + str(binary))
        return 0
    result = subprocess.run([str(binary)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / 'results.txt').write_text(result.stdout, encoding='utf-8')
    print(result.stdout, end='')
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
