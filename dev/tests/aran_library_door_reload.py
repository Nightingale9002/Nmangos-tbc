#!/usr/bin/env python3
"""Run extracted Karazhan door creation/reset code in local WSL Ubuntu-20.04.

  python3 dev/tests/aran_library_door_reload.py
  python3 dev/tests/aran_library_door_reload.py --source /path/to/karazhan.before.cpp

The old source is a negative control: it must fail the same assertions. The
complete production OnObjectCreate, TYPE_ARAN SetData case, storage lookup and
actual state/flag constants run against explicit map and GameObject fixtures.
The fixture models Create's callback before map insertion and an unloaded door
with a stale storage GUID. It does not run grids, the server, DB persistence,
post-Create addon-state overrides, a client, or a real encounter. A passing
regression does not establish that a reload occurred in the reported encounter.

Source is decoded/encoded with Latin-1 as a reversible byte mapping because
karazhan.cpp contains non-UTF8 bytes; extracted C++ is not transcoded.
"""
from pathlib import Path
import argparse
import hashlib
import os
import re
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[2]
KARAZHAN = 'src/game/AI/ScriptDevAI/scripts/eastern_kingdoms/karazhan/'


def read_source(path):
    return path.read_bytes().decode('latin-1')


def extract(text, signature, semicolon=False):
    """Extract verbatim bytes, ignoring comment/string braces when balancing."""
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


def generate(source_path):
    instance = read_source(source_path)
    on_create = extract(instance, 'void instance_karazhan::OnObjectCreate(')
    set_data = extract(instance, 'void instance_karazhan::SetData(')
    start = set_data.index('case TYPE_ARAN:')
    aran_case = set_data[start:set_data.index('case TYPE_NETHERSPITE:', start)]
    lookup = extract(read_source(REPO / 'src/game/AI/ScriptDevAI/include/sc_instance.cpp'),
                     'GameObject* ScriptedInstance::GetSingleGameObjectFromStorage(')
    enums = '\n'.join([
        extract(read_source(REPO / 'src/game/Entities/GameObject.h'), 'enum GOState', True),
        extract(read_source(REPO / 'src/game/Entities/GameObject.h'), 'enum LootState', True),
        extract(read_source(REPO / 'src/game/Globals/SharedDefines.h'), 'enum GameObjectFlags', True),
        extract(read_source(REPO / 'src/game/AI/ScriptDevAI/include/sc_instance.h'),
                'enum EncounterState', True),
    ])
    header = read_source(REPO / KARAZHAN / 'karazhan.h')
    required = set(re.findall(r'\b(?:GO_[A-Z0-9_]+|TYPE_[A-Z0-9_]+|MAX_ENCOUNTER)\b',
                              on_create + aran_case))
    required.add('MAX_ENCOUNTER')
    constants = []
    for name in sorted(required):
        match = re.search(r'\b' + name + r'\s*=\s*(0x[0-9a-fA-F]+|\d+)\b', header)
        if match:
            constants.append('constexpr uint32 {} = {};'.format(name, match[1]))
        elif not re.search(r'\b' + name + r'\b', enums):
            raise RuntimeError('No production constant definition for ' + name)
    pieces = {'enums': enums, 'constants': '\n'.join(constants),
              'create': on_create, 'aran': aran_case, 'lookup': lookup}
    boss = read_source(REPO / KARAZHAN / 'boss_shade_of_aran.cpp')
    pieces['evade'] = extract(boss, 'void EnterEvadeMode() override')
    pieces['home'] = extract(boss, 'void JustReachedHome() override')
    cpp = HARNESS
    for name, value in pieces.items():
        cpp = cpp.replace('// @' + name.upper() + '@', value)
    if re.search(r'// @[A-Z]+@', cpp):
        raise RuntimeError('Unreplaced production source placeholder')
    return cpp.encode('latin-1'), pieces


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=REPO / KARAZHAN / 'karazhan.cpp',
                        help='Instance source under test; use an old file for a negative control.')
    parser.add_argument('--output-dir', type=Path,
                        help='Keep the generated C++, executable and run log in this directory.')
    args = parser.parse_args()
    if os.name != 'posix':
        parser.error('Run with Python 3 inside local WSL Ubuntu-20.04.')
    cpp, pieces = generate(args.source)
    print('Instance source: {} (sha256 {})'.format(
        args.source, hashlib.sha256(args.source.read_bytes()).hexdigest()), flush=True)
    print('Production extraction: complete OnObjectCreate; TYPE_ARAN SetData case; '
          'GetSingleGameObjectFromStorage; GOState/LootState/GameObjectFlags/EncounterState '
          'and Karazhan constants.', flush=True)

    def run(directory):
        directory.mkdir(parents=True, exist_ok=True)
        cpp_path, binary = directory / 'test.cpp', directory / 'test'
        cpp_path.write_bytes(cpp)
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O0', '-g',
                        str(cpp_path), '-o', str(binary)], check=True)
        result = subprocess.run([str(binary)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, check=False)
        print(result.stdout, end='', flush=True)
        if args.output_dir:
            (directory / 'run.log').write_text(result.stdout, encoding='utf-8')
            manifest = '\n'.join(name + ' sha256=' + hashlib.sha256(
                body.encode('latin-1')).hexdigest() for name, body in pieces.items())
            (directory / 'extracted.sha256').write_text(manifest + '\n', encoding='ascii')
            print('Artifacts: ' + str(directory), flush=True)
        return result.returncode

    if args.output_dir:
        return run(args.output_dir.resolve())
    with tempfile.TemporaryDirectory(prefix='aran-library-door-') as directory:
        return run(Path(directory))


HARNESS = r'''
#include <cstdint>
#include <iostream>
#include <map>
#include <string>
#include <tuple>
#include <vector>
using uint32 = uint32_t;
using ObjectGuid = uint32;
// @ENUMS@
// @CONSTANTS@
// Fixture field selector only: no update-field serialization is under test.
enum FixtureField { GAMEOBJECT_FLAGS };
#define script_error_log(...) ((void)0)

struct GameObject {
    uint32 entry = GO_PRIVATE_LIBRARY_DOOR;
    ObjectGuid guid;
    GOState state = GO_STATE_READY;
    LootState loot = GO_READY;
    uint32 flags = GO_FLAG_NODESPAWN;
    explicit GameObject(ObjectGuid value) : guid(value) {}
    uint32 GetEntry() const { return entry; }
    ObjectGuid GetObjectGuid() const { return guid; }
    void SetGoState(GOState value) { state = value; }
    void SetLootState(LootState value) { loot = value; }
    void RemoveFlag(FixtureField, uint32 value) { flags &= ~value; }
    void SetFlag(FixtureField, uint32 value) { flags |= value; }
    auto snapshot() const { return std::make_tuple(state, loot, flags); }
};
struct Map {
    std::map<ObjectGuid, GameObject*> objects;
    GameObject* GetGameObject(ObjectGuid guid) const {
        auto found = objects.find(guid);
        return found == objects.end() ? nullptr : found->second;
    }
    uint32 GetId() const { return 532; }
};
struct ScriptedInstance {
    Map* instance;
    std::map<uint32, ObjectGuid> m_goEntryGuidStore;
    explicit ScriptedInstance(Map* map) : instance(map) {}
    GameObject* GetSingleGameObjectFromStorage(uint32 entry, bool skipDebugLog = false) const;
};
struct instance_karazhan : ScriptedInstance {
    uint32 m_auiEncounter[MAX_ENCOUNTER] = {};
    std::vector<ObjectGuid> m_lOperaHayGuidList, m_lOperaTreeGuidList;
    explicit instance_karazhan(Map* map) : ScriptedInstance(map) {}
    void OnObjectCreate(GameObject* pGo);
    uint32 GetData(uint32 type) const { return m_auiEncounter[type]; }
    void SetData(uint32 uiType, uint32 uiData) {
        // Only this production encounter branch is extracted. DB saving after
        // the full switch and the other encounters are outside this fixture.
        switch (uiType) {
        // @ARAN@
        default: break;
        }
    }
};
// @LOOKUP@
// @CREATE@

struct Checks {
    uint32 count = 0, failed = 0, groupFailed = 0;
    std::string group;
    void begin(std::string const& name) { group = name; groupFailed = 0; }
    void check(bool value, std::string const& message) {
        ++count;
        if (!value) {
            ++failed;
            if (++groupFailed <= 4) std::cout << "FAIL " << group << ": " << message << '\n';
        }
    }
};
struct Fixture {
    Map map;
    instance_karazhan instance{&map};
    void load(GameObject& go) {
        // GameObject::Create calls OnObjectCreate before LoadFromDB adds it to
        // the map. No addon-state override is modeled here.
        instance.OnObjectCreate(&go);
        map.objects[go.guid] = &go;
    }
};

void expectDoor(Checks& c, GameObject const& go, uint32 encounter) {
    bool const fighting = encounter == IN_PROGRESS;
    c.check(go.state == (fighting ? GO_STATE_READY : GO_STATE_ACTIVE),
            fighting ? "combat door closed" : "finished/reset door open");
    c.check(go.loot == GO_READY, "loot state GO_READY");
    c.check(!(go.flags & GO_FLAG_IN_USE), "IN_USE cleared");
    c.check(bool(go.flags & GO_FLAG_LOCKED) == fighting,
            fighting ? "combat door locked" : "finished/reset door unlocked");
    c.check(bool(go.flags & GO_FLAG_NODESPAWN), "template NODESPAWN preserved");
}

struct CombatAI {
    virtual void EnterEvadeMode() {}
    virtual void JustReachedHome() {}
};
struct Aran : CombatAI {
    instance_karazhan* m_instance;
    Aran* m_creature = this;
    void RemoveGuardians() {}
    // @EVADE@
    // @HOME@
};

int main() {
    Checks c;
    c.begin("evade releases door before home, late home cannot reset next pull");
    {
        Fixture f;
        GameObject go(151);
        f.load(go);
        Aran boss;
        boss.m_instance = &f.instance;
        f.instance.SetData(TYPE_ARAN, IN_PROGRESS);
        go.flags |= GO_FLAG_IN_USE;
        boss.EnterEvadeMode();
        c.check(f.instance.GetData(TYPE_ARAN) == FAIL, "evade ends encounter");
        expectDoor(c, go, FAIL);
        f.instance.SetData(TYPE_ARAN, IN_PROGRESS);
        boss.JustReachedHome();
        expectDoor(c, go, IN_PROGRESS);
        f.instance.SetData(TYPE_ARAN, DONE);
        boss.EnterEvadeMode();
        c.check(f.instance.GetData(TYPE_ARAN) == DONE, "preserve kill");
    }
    c.begin("unloaded door receives FAIL/DONE, then reloads");
    for (uint32 outcome : {uint32(FAIL), uint32(DONE)}) {
        for (bool newGuid : {false, true}) {
            Fixture f;
            GameObject oldDoor(100), reloaded(newGuid ? 101 : 100);
            f.load(oldDoor);
            f.instance.SetData(TYPE_ARAN, IN_PROGRESS);
            expectDoor(c, oldDoor, IN_PROGRESS);
            f.map.objects.erase(oldDoor.guid);
            c.check(f.instance.GetSingleGameObjectFromStorage(GO_PRIVATE_LIBRARY_DOOR) == nullptr,
                    "production GUID lookup returns null after unload");
            f.instance.SetData(TYPE_ARAN, outcome);
            c.check(f.instance.m_auiEncounter[TYPE_ARAN] == outcome,
                    "encounter outcome recorded while door absent");
            c.check(oldDoor.state == GO_STATE_READY && bool(oldDoor.flags & GO_FLAG_LOCKED),
                    "absent old door was not mutated through a stale pointer");
            f.instance.OnObjectCreate(&reloaded);
            c.check(f.instance.m_goEntryGuidStore.at(GO_PRIVATE_LIBRARY_DOOR) == reloaded.guid,
                    "creation refreshed storage GUID");
            c.check(f.instance.GetSingleGameObjectFromStorage(GO_PRIVATE_LIBRARY_DOOR) == nullptr,
                    "creation callback does not fabricate map presence");
            f.map.objects[reloaded.guid] = &reloaded;
            c.check(f.instance.GetSingleGameObjectFromStorage(GO_PRIVATE_LIBRARY_DOOR) == &reloaded,
                    "production lookup resolves newly loaded door");
            expectDoor(c, reloaded, outcome);
            auto once = reloaded.snapshot();
            f.instance.OnObjectCreate(&reloaded);
            c.check(reloaded.snapshot() == once, "repeated creation normalization is idempotent");
            f.instance.SetData(TYPE_ARAN, IN_PROGRESS);
            expectDoor(c, reloaded, IN_PROGRESS);
        }
    }

    c.begin("no door has ever loaded");
    for (uint32 outcome : {uint32(FAIL), uint32(DONE)}) {
        Fixture f;
        f.instance.SetData(TYPE_ARAN, outcome);
        c.check(f.instance.m_auiEncounter[TYPE_ARAN] == outcome,
                "outcome stored without any GUID cache entry");
        GameObject firstDoor(120);
        f.load(firstDoor);
        expectDoor(c, firstDoor, outcome);
    }

    c.begin("creation normalizes prior animation/loot/flag combinations");
    for (uint32 encounter : {uint32(IN_PROGRESS), uint32(FAIL), uint32(DONE)}) {
        for (GOState state : {GO_STATE_READY, GO_STATE_ACTIVE, GO_STATE_ACTIVE_ALTERNATIVE}) {
            for (LootState loot : {GO_NOT_READY, GO_READY, GO_ACTIVATED, GO_JUST_DEACTIVATED}) {
                for (uint32 pollution : {0u, uint32(GO_FLAG_IN_USE), uint32(GO_FLAG_LOCKED),
                                         uint32(GO_FLAG_IN_USE | GO_FLAG_LOCKED)}) {
                    Fixture f;
                    f.instance.m_auiEncounter[TYPE_ARAN] = encounter;
                    GameObject go(130);
                    go.state = state;
                    go.loot = loot;
                    go.flags |= pollution;
                    f.load(go);
                    expectDoor(c, go, encounter);
                    c.check(f.instance.GetSingleGameObjectFromStorage(GO_PRIVATE_LIBRARY_DOOR) == &go,
                            "library GUID registered for every normalized state");
                    auto once = go.snapshot();
                    f.instance.OnObjectCreate(&go);
                    c.check(go.snapshot() == once, "normalization idempotent for every prior state");
                }
            }
        }
    }

    c.begin("NOT_STARTED preserves template-closed initial door");
    for (bool operaDone : {false, true}) {
        Fixture f;
        f.instance.m_auiEncounter[TYPE_OPERA] = operaDone ? DONE : NOT_STARTED;
        GameObject go(140);
        auto initial = go.snapshot();
        f.load(go);
        c.check(go.snapshot() == initial, "unstarted door keeps template state/loot/flags");
        c.check(go.state == GO_STATE_READY && go.loot == GO_READY && go.flags == GO_FLAG_NODESPAWN,
                "default door remains closed, ready and unlocked");
        c.check(f.instance.m_auiEncounter[TYPE_ARAN] == NOT_STARTED,
                "creation does not start or finish Aran");
        c.check(f.instance.GetSingleGameObjectFromStorage(GO_PRIVATE_LIBRARY_DOOR) == &go,
                "unstarted library door still registered");
    }

    c.begin("existing door SetData reset/kill and combat remain idempotent");
    for (uint32 encounter : {uint32(FAIL), uint32(DONE), uint32(IN_PROGRESS)}) {
        Fixture f;
        GameObject go(150);
        f.load(go);
        go.state = GO_STATE_ACTIVE_ALTERNATIVE;
        go.loot = GO_ACTIVATED;
        go.flags |= GO_FLAG_IN_USE | GO_FLAG_LOCKED;
        f.instance.SetData(TYPE_ARAN, encounter);
        expectDoor(c, go, encounter);
        c.check(f.instance.m_auiEncounter[TYPE_ARAN] == encounter, "SetData stores requested state");
        auto once = go.snapshot();
        f.instance.SetData(TYPE_ARAN, encounter);
        c.check(go.snapshot() == once, "repeated SetData does not toggle door");
    }

    std::cout << c.count << " checks, " << c.failed << " failures\n";
    std::cout << "Boundary: production callbacks and storage lookup exercised; map presence, "
                 "GameObject fields and callback order are fixtures. No grid unload, addon override, "
                 "database save, client, live encounter, or proof of the reported reload.\n";
    return c.failed ? 1 : 0;
}
'''


if __name__ == '__main__':
    raise SystemExit(main())
