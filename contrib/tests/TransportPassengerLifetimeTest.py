#!/usr/bin/env python3
"""Execute transport passenger lifetime code against an explicit offline world.

Run with Linux g++ (including WSL), without building or starting the server:
  python3 contrib/tests/TransportPassengerLifetimeTest.py --build-dir /tmp/transport-lifetime

The complete current GenericTransport class and passenger methods, and the real
ObjectGridUnloader::Visit template, are extracted without rewriting their bodies.
World/Unit/Pet/grid storage are mocks. The negative control omits only the new
RemoveFromWorld override, restoring the former inherited GameObject behavior;
the same grid-deletion assertion must then fail. This is an offline lifetime
regression, not a live gameplay, full server, or map unloading integration test.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def cpp_mask(text):
    """Blank comments/literals while retaining source offsets and newlines."""
    pattern = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    return re.sub(pattern, lambda m: re.sub(r'[^\n]', ' ', m.group()), text)


def extract(text, signature, declaration=False):
    """Return one complete, verbatim production function/class plus its line."""
    pattern = r'\r?\n'.join(re.escape(part) for part in signature.split('\n'))
    found = re.search(r'^' + pattern + r'(?=\s|\()', text, re.M)
    if not found:
        raise AssertionError('Missing production symbol: ' + signature)
    mask = cpp_mask(text)
    opening = mask.index('{', found.end())
    depth = 0
    for index in range(opening, len(mask)):
        if mask[index] == '{':
            depth += 1
        elif mask[index] == '}':
            depth -= 1
            if depth == 0:
                end = mask.index(';', index) + 1 if declaration else index + 1
                return text[found.start():end], text.count('\n', 0, found.start()) + 1
    raise AssertionError('Unbalanced production symbol: ' + signature)


ENVIRONMENT = r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <functional>
#include <iostream>
#include <memory>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>
using uint32 = std::uint32_t;
using ObjectGuid = std::uint64_t;
constexpr uint32 MOVEFLAG_ONTRANSPORT = 0x200;
constexpr uint32 CONFIG_BOOL_SAVE_RESPAWN_TIME_IMMEDIATELY = 1;
#define DETAIL_LOG(...) do {} while (false)

struct Position { float x = 0, y = 0, z = 0, o = 0; };
struct MovementInfo
{
    Position pos, t_pos;
    ObjectGuid t_guid = 0;
    uint32 t_time = 0, moveFlags = 0;
    unsigned transportResets = 0;
    void AddMovementFlag(uint32 flags) { moveFlags |= flags; }
    void SetTransportData(ObjectGuid guid, float x, float y, float z, float o, uint32 time)
    {
        t_guid = guid; t_pos = {x, y, z, o}; t_time = time;
        if (!guid) ++transportResets;
    }
};
class GenericTransport;
class GameObject;
class Pet;
struct Map
{
    unsigned activeRemovals = 0;
    void RemoveFromActive(GameObject*) { ++activeRemovals; }
};
struct World
{
    bool saveImmediately = false;
    bool getConfig(uint32) const { return saveImmediately; }
} sWorld;
class WorldObject
{
public:
    virtual ~WorldObject() = default;
    bool IsInWorld() const { return inWorld; }
    float GetPositionX() const { return m_movementInfo.pos.x; }
    float GetPositionY() const { return m_movementInfo.pos.y; }
    float GetPositionZ() const { return m_movementInfo.pos.z; }
    float GetOrientation() const { return m_movementInfo.pos.o; }
    const char* GetName() const { return "mock world object"; }
    GenericTransport* GetTransport() const { return m_transport; }
    void SetTransport(GenericTransport* transport) { m_transport = transport; }
    MovementInfo m_movementInfo;
    bool inWorld = true;
private:
    GenericTransport* m_transport = nullptr;
};
class Unit : public WorldObject
{
public:
    Pet* GetPet() const { return pet; }
    Pet* GetMiniPet() const { return miniPet; }
    Pet* pet = nullptr;
    Pet* miniPet = nullptr;
};
class Player : public Unit {};
class Pet : public Unit
{
public:
    void NearTeleportTo(float x, float y, float z, float o)
    {
        ++teleports; lastTeleport = {x, y, z, o};
        if (onTeleport) onTeleport();
    }
    unsigned teleports = 0;
    Position lastTeleport;
    std::function<void()> onTeleport;
};
class GameObject : public WorldObject
{
public:
    ~GameObject() override { if (onDelete) onDelete(); }
    virtual void RemoveFromWorld()
    {
        ++baseCalls;
        // This models the owner/world callback at the START of the base method.
        if (beforeBaseRemoval) beforeBaseRemoval();
        if (inWorld) { ++worldRemovals; inWorld = false; }
    }
    ObjectGuid GetObjectGuid() const { return 44901; }
    uint32 GetDisplayId() const { return 6320; }
    Map* GetMap() { return &map; }
    bool isActiveObject() const { return active; }
    void SaveRespawnTime() { if (onSave) onSave(); }
    std::function<void()> beforeBaseRemoval, onDelete, onSave;
    unsigned baseCalls = 0, worldRemovals = 0;
    bool active = false;
    Map map;
};
// Grid reference storage is a mock; the unloader loop itself is production code.
template<class T> class GridRefManager
{
public:
    void add(T* object)
    {
        objects.push_back(object);
        object->onDelete = [this, object]()
        { objects.erase(std::find(objects.begin(), objects.end(), object)); };
    }
    bool isEmpty() const { return objects.empty(); }
    GridRefManager* getFirst() { return this; }
    T* getSource() { return objects.front(); }
private:
    std::vector<T*> objects;
};
class ObjectGridUnloader
{
public:
    template<class T> void Visit(GridRefManager<T>& objects);
};
'''


CASES = r'''
namespace
{
unsigned assertions = 0, scenarios = 0;
void expect(bool condition, const std::string& message)
{
    ++assertions;
    if (!condition) throw std::runtime_error(message);
}
bool samePosition(const Position& a, const Position& b)
{ return a.x == b.x && a.y == b.y && a.z == b.z && a.o == b.o; }
void expectDetached(const Unit& passenger)
{
    expect(passenger.GetTransport() == nullptr, "passenger transport pointer cleared");
    expect(passenger.m_movementInfo.t_guid == 0, "passenger transport guid cleared");
    expect(passenger.m_movementInfo.t_time == 0, "passenger transport time cleared");
    expect(samePosition(passenger.m_movementInfo.t_pos, Position{}), "passenger transport offsets cleared");
}
// Only the irrelevant coordinate conversion boundary is mocked. All boarding,
// removal, recursive pet handling, and world-removal methods below are real.
class FixtureTransport : public GenericTransport
{
public:
    void SetTeleportIterator(std::size_t offset)
    {
        m_passengerTeleportIterator = m_passengers.begin();
        std::advance(m_passengerTeleportIterator, offset);
    }
    bool TeleportIteratorAtEnd() const { return m_passengerTeleportIterator == m_passengers.end(); }
    WorldObject* TeleportPassenger() const
    { return TeleportIteratorAtEnd() ? nullptr : *m_passengerTeleportIterator; }
};
void board(GenericTransport& transport, Unit& passenger)
{
    passenger.m_movementInfo.pos = {10, 20, 30, 1};
    expect(transport.AddPassenger(&passenger, false), "production AddPassenger succeeds");
    expect(passenger.GetTransport() == &transport, "boarding establishes backlink");
    expect(passenger.m_movementInfo.t_guid == transport.GetObjectGuid(), "boarding sets guid");
}
void gridDeletionClearsPlayer()
{
    ++scenarios;
    Player player;
    auto* elevator = new FixtureTransport;
    board(*elevator, player);
    GridRefManager<GameObject> grid;
    grid.add(elevator); // Instantiation forces GameObject* virtual dispatch.
    ObjectGridUnloader unloader;
    unloader.Visit(grid); // Current production RemoveFromWorld -> delete sequence.
    expect(grid.isEmpty(), "grid deletion unlinks GameObject reference");
    // The legacy negative control fails here without dereferencing freed memory.
    expect(player.GetTransport() == nullptr, "grid unload left Player::m_transport dangling");
    expectDetached(player);
    expect(player.m_movementInfo.transportResets == 1, "player reset exactly once before delete");
}
void multiplePassengersAndBaseCallback()
{
    for (unsigned count : {0u, 1u, 3u, 32u})
        for (bool saveImmediately : {false, true})
        {
            ++scenarios;
            sWorld.saveImmediately = saveImmediately;
            std::vector<std::unique_ptr<Player>> players;
            auto* elevator = new FixtureTransport;
            elevator->active = true;
            for (unsigned i = 0; i < count; ++i)
            {
                players.emplace_back(new Player);
                board(*elevator, *players.back());
            }
            unsigned callbacks = 0, saves = 0, deletions = 0;
            elevator->beforeBaseRemoval = [&]()
            {
                ++callbacks;
                expect(elevator->IsInWorld(), "cleanup runs before base leaves world");
                expect(elevator->GetPassengers().empty(), "all passengers unlinked before base callback");
                expect(elevator->GetMap()->activeRemovals == 1, "real grid loop removes active object before deletion");
                for (const auto& player : players) expectDetached(*player);
            };
            elevator->onSave = [&]() { ++saves; };
            GridRefManager<GameObject> grid;
            grid.add(elevator);
            auto unlink = elevator->onDelete;
            elevator->onDelete = [&, unlink]() { ++deletions; unlink(); };
            ObjectGridUnloader unloader;
            unloader.Visit(grid);
            expect(callbacks == 1 && deletions == 1, "one base callback and one virtual destruction");
            expect(saves == (saveImmediately ? 0u : 1u), "native grid respawn-save branch retained");
            expect(grid.isEmpty(), "grid emptied after multi-passenger deletion");
            for (const auto& player : players)
            {
                expectDetached(*player);
                expect(player->m_movementInfo.transportResets == 1, "multi-passenger reset exactly once");
            }
        }
}
void recursivePetsAndIterator()
{
    // Assign the three owner/pet/mini-pet roles to every pointer ordering in the
    // std::set. The owner is a mock Unit (a Pet subtype also supports ownership).
    // This guarantees that recursion can erase the next set entry in the loop.
    std::array<unsigned, 3> roles{{0, 1, 2}};
    do
    {
        for (unsigned iteratorOffset : {0u, 1u, 2u, 3u})
        {
            ++scenarios;
            FixtureTransport elevator;
            std::array<Pet, 3> actors;
            std::array<Pet*, 3> ordered{{&actors[0], &actors[1], &actors[2]}};
            std::sort(ordered.begin(), ordered.end(), std::less<WorldObject*>());
            Unit& owner = *ordered[roles[0]];
            Pet& pet = *ordered[roles[1]];
            Pet& miniPet = *ordered[roles[2]];
            owner.pet = &pet; owner.miniPet = &miniPet;
            board(elevator, owner);
            expect(elevator.GetPassengers().size() == 3, "real boarding includes both pets");
            pet.teleports = miniPet.teleports = 0; // Discard boarding teleports.
            elevator.SetTeleportIterator(iteratorOffset);
            unsigned recursiveCallbacks = 0;
            for (Pet* companion : {&pet, &miniPet})
                companion->onTeleport = [&, companion]()
                {
                    ++recursiveCallbacks;
                    expectDetached(owner);
                    expectDetached(*companion);
                    expect(elevator.IsInWorld(), "recursive pet cleanup happens while transport alive/in world");
                };
            GameObject* base = &elevator;
            base->RemoveFromWorld();
            expect(elevator.GetPassengers().empty(), "recursive removals drain passenger set");
            expect(elevator.TeleportIteratorAtEnd(), "recursive erasures advance teleport iterator safely");
            expect(recursiveCallbacks == 2, "pet and mini-pet each teleported once during removal");
            for (const Pet& actor : actors)
            {
                expectDetached(actor);
                expect(actor.m_movementInfo.transportResets == 1, "recursive/outer-loop overlap resets once");
            }
            expect(samePosition(pet.lastTeleport, owner.m_movementInfo.pos), "pet teleported to owner world position");
            expect(samePosition(miniPet.lastTeleport, owner.m_movementInfo.pos), "mini-pet teleported to owner world position");
            unsigned resets = owner.m_movementInfo.transportResets;
            base->RemoveFromWorld();
            expect(recursiveCallbacks == 2 && owner.m_movementInfo.transportResets == resets,
                   "repeat world removal does not repeat passenger or pet effects");
            expect(elevator.worldRemovals == 1, "base world removal remains idempotent");
        }
    } while (std::next_permutation(roles.begin(), roles.end()));
}
void normalPassengerRemoval()
{
    for (unsigned selected : {0u, 1u, 2u})
        for (unsigned iteratorOffset : {0u, 1u, 2u, 3u})
        {
            ++scenarios;
            FixtureTransport boat;
            std::array<Player, 3> passengers;
            for (Player& player : passengers) board(boat, player);
            std::vector<WorldObject*> ordered(boat.GetPassengers().begin(), boat.GetPassengers().end());
            auto* player = static_cast<Unit*>(ordered[selected]);
            boat.SetTeleportIterator(iteratorOffset);
            WorldObject* expectedIterator = iteratorOffset == 3 ? nullptr : ordered[iteratorOffset];
            if (selected == iteratorOffset) expectedIterator = selected == 2 ? nullptr : ordered[selected + 1];
            expect(boat.RemovePassenger(player), "normal production RemovePassenger succeeds");
            expectDetached(*player);
            expect(boat.GetPassengers().size() == 2, "normal removal only erases selected passenger");
            expect(boat.TeleportPassenger() == expectedIterator, "native teleport iterator adjusted only if erased");
            expect(boat.IsInWorld() && boat.baseCalls == 0, "normal removal leaves transport in world");
            expect(boat.RemovePassenger(player), "repeated native RemovePassenger retains return behavior");
            expect(player->m_movementInfo.transportResets == 1, "repeated native removal has no new state writes");
            for (Player& other : passengers)
                if (&other != player) expect(other.GetTransport() == &boat, "other passengers remain aboard");
            GameObject* base = &boat;
            base->RemoveFromWorld();
        }
    // Removing someone absent from this transport must not detach another boat.
    ++scenarios;
    FixtureTransport first, second;
    Player passenger;
    board(second, passenger);
    expect(first.RemovePassenger(&passenger), "absent native removal retains return behavior");
    expect(passenger.GetTransport() == &second, "absent removal preserves other transport backlink");
    expect(passenger.m_movementInfo.transportResets == 0, "absent removal does not reset movement data");
    second.RemoveFromWorld();
}
void inWorldBoatKeepsPassengers()
{
    ++scenarios;
    FixtureTransport boat;
    Player passenger;
    Pet pet, miniPet;
    passenger.pet = &pet; passenger.miniPet = &miniPet;
    board(boat, passenger);
    const auto count = boat.GetPassengers().size();
    const auto petTeleports = pet.teleports;
    expect(boat.AddPassenger(&passenger, false), "duplicate boarding retains native success");
    expect(boat.GetPassengers().size() == count && pet.teleports == petTeleports,
           "duplicate boarding leaves companion state untouched");
    // Ordinary world/pathfinding reads and unloading a different empty grid must
    // not detach passengers from a boat that has received no RemoveFromWorld.
    GridRefManager<GameObject> unrelatedGrid;
    ObjectGridUnloader unloader;
    unloader.Visit(unrelatedGrid);
    for (unsigned tick = 0; tick < 8; ++tick)
    {
        expect(passenger.GetTransport()->GetDisplayId() == 6320, "live boat remains readable by passenger");
        expect(boat.IsInWorld() && boat.GetPassengers().size() == 3, "in-world boat retains family");
        for (Unit* unit : {static_cast<Unit*>(&passenger), static_cast<Unit*>(&pet), static_cast<Unit*>(&miniPet)})
            expect(unit->GetTransport() == &boat && unit->m_movementInfo.transportResets == 0,
                   "no proactive passenger clearing on a live boat");
    }
    boat.RemoveFromWorld();
}
}

// Production AddPassenger contains coordinate conversion in a different branch;
// this identity mock is unused because every explicit boarding disables it.
void GenericTransport::CalculatePassengerOffset(float&, float&, float&, float*, float, float, float, float) {}

int main(int argc, char**)
{
    try
    {
        gridDeletionClearsPlayer();
        if (argc == 1)
        {
            multiplePassengersAndBaseCallback();
            recursivePetsAndIterator();
            normalPassengerRemoval();
            inWorldBoatKeepsPassengers();
        }
        std::cout << "PASS " << assertions << " assertions; " << scenarios << " scenarios\n";
        std::cout << "Production transport methods, class declaration, and GameObject grid-unloader template executed.\n";
        std::cout << "World/Unit/Pet/grid storage and coordinate conversion are explicit mock boundaries.\n";
        return 0;
    }
    catch (const std::exception& failure)
    {
        std::cerr << "FAIL: " << failure.what() << '\n';
        return 1;
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--cxx', default='g++')
    args = parser.parse_args()
    if sys.platform != 'linux':
        parser.error('Run this test under Linux (use local WSL Ubuntu-20.04 for this repository).')
    root = Path(__file__).resolve().parents[2]
    build = args.build_dir.resolve()
    build.mkdir(parents=True, exist_ok=True)
    inputs = {}
    manifest = {
        'extracted_symbols': [],
        'negative_control': 'Omit only GenericTransport::RemoveFromWorld declaration and definition; '
                            'inherit GameObject::RemoveFromWorld, as before the fix.',
        'limits': 'Offline source extraction; world, Unit/Pet state, grid reference storage, '
                  'base GameObject callbacks, and coordinate conversion are mocks. '
                  'No full map/server/gameplay integration or cloud execution.',
        'commands': [],
    }

    def save_manifest():
        (build / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')

    def read(relative):
        if relative not in inputs:
            inputs[relative] = (root / relative).read_bytes()
        return inputs[relative].decode('latin1')

    def chunk(relative, signature, declaration=False):
        body, line = extract(read(relative), signature, declaration)
        manifest['extracted_symbols'].append({
            'file': relative, 'symbol': signature, 'line': line,
            'sha256': hashlib.sha256(body.encode('latin1')).hexdigest(),
        })
        return '\n#line {} "{}"\n{}\n'.format(line, relative, body)

    header = 'src/game/Entities/Transports.h'
    source = 'src/game/Entities/Transports.cpp'
    alias = re.search(r'^typedef std::set<WorldObject\*> PassengerSet;', read(header), re.M)
    if not alias:
        raise AssertionError('Production PassengerSet type changed; update the explicit fixture.')
    declaration = chunk(header, 'class GenericTransport : public GameObject', True)
    override = re.compile(r'^\s*void RemoveFromWorld\(\) override;[^\S\n]*\n', re.M)
    legacy_declaration, removed = override.subn('\n', declaration)
    if removed != 1:
        raise AssertionError('Expected exactly one current RemoveFromWorld override declaration.')
    removal = chunk(source, 'void GenericTransport::RemoveFromWorld')
    methods = [chunk(source, name) for name in (
        'bool GenericTransport::AddPassenger',
        'bool GenericTransport::RemovePassenger',
        'bool GenericTransport::AddPetToTransport',
    )]
    grid = chunk('src/game/Grids/ObjectGridLoader.cpp',
                 'template<class T>\nvoid\nObjectGridUnloader::Visit')
    # Keep every extracted source byte unchanged in the generated current C++.
    # Only the explicitly labelled legacy mutant omits the newly added override.
    for name, class_chunk, unload_chunk in (
            ('transport_passenger_lifetime', declaration, removal),
            ('transport_passenger_lifetime_legacy', legacy_declaration, '')):
        cpp = build / (name + '.cpp')
        cpp.write_bytes('\n'.join([
            ENVIRONMENT, alias.group(), class_chunk, unload_chunk, *methods, grid,
            '\n#line 1 "TransportPassengerLifetimeTest.fixture.cpp"\n' + CASES,
        ]).encode('latin1'))
    manifest['source_sha256'] = {name: hashlib.sha256(data).hexdigest() for name, data in inputs.items()}
    manifest['test_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    manifest['generated_sha256'] = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (build / 'transport_passenger_lifetime.cpp', build / 'transport_passenger_lifetime_legacy.cpp')
    }

    def execute(name, command, env=None):
        started = time.monotonic()
        result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env)
        for stream in ('stdout', 'stderr'):
            (build / (name + '.' + stream + '.log')).write_text(getattr(result, stream), encoding='utf-8')
        manifest['commands'].append({
            'name': name, 'command': command, 'returncode': result.returncode,
            'seconds': round(time.monotonic() - started, 3),
            'stdout': name + '.stdout.log', 'stderr': name + '.stderr.log',
        })
        save_manifest()
        return result

    save_manifest()
    for name in ('transport_passenger_lifetime', 'transport_passenger_lifetime_legacy'):
        command = [args.cxx, '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
                   '-D_GLIBCXX_DEBUG', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                   '-fno-pie', '-no-pie', str(build / (name + '.cpp')), '-o', str(build / name)]
        compiled = execute(name + '.compile', command)
        if compiled.returncode != 0:
            raise RuntimeError('Compilation failed; see ' + str(build / (name + '.compile.stderr.log')))
    env = os.environ.copy()
    env['ASAN_OPTIONS'] = 'detect_leaks=1:halt_on_error=1'
    env['UBSAN_OPTIONS'] = 'halt_on_error=1:print_stacktrace=1'
    manifest['sanitizer_environment'] = {key: env[key] for key in ('ASAN_OPTIONS', 'UBSAN_OPTIONS')}
    current = execute('current.run', [str(build / 'transport_passenger_lifetime')], env)
    legacy = execute('legacy.run', [str(build / 'transport_passenger_lifetime_legacy'), '--grid-detach-only'], env)
    expected_failure = 'FAIL: grid unload left Player::m_transport dangling\n'
    passed = current.returncode == 0 and not current.stderr and legacy.returncode == 1 and legacy.stderr == expected_failure
    manifest['passed'] = passed
    manifest['current_result'] = current.stdout
    manifest['legacy_result'] = legacy.stderr
    save_manifest()
    summary = current.stdout + 'Negative control: ' + legacy.stderr
    (build / 'result.log').write_text(summary, encoding='utf-8')
    print(summary, end='')
    print('Manifest: ' + str(build / 'manifest.json'))
    if not passed:
        raise RuntimeError('Lifetime regression or sanitizer/negative-control check failed; inspect manifest/logs.')


if __name__ == '__main__':
    main()
