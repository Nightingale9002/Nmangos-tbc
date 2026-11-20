#!/usr/bin/env python3
"""Exercise production facing entry points and Launch admission with API stubs.

Reads the real C++ method bodies. The fixture implements only spline lifecycle
and move-lock admission, not a map, pathfinder, or server movement simulation.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]


def method(text, signature):
    start = text.index(signature)
    brace = text.index('{', start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


unit = (root / 'src/game/Entities/Unit.cpp').read_text(encoding='utf-8-sig')
spline = (root / 'src/game/Movement/MoveSplineInit.cpp').read_text(encoding='utf-8-sig')
facing = '\n'.join(method(unit, 'void Unit::' + name)
                   for name in ('SetFacingTo(float ori)', 'SetFacingToObject(WorldObject* object)'))
launch = method(spline, 'int32 MoveSplineInit::Launch()')
# Preserve the actual admission block. The remaining Launch implementation
# needs the real map; its success/failed-initialization outcomes are controlled
# by this fixture to test the callers' lifecycle requirements.
admission = launch[launch.index('{') + 1:launch.index('        if (m_pathRejected)')]
source = r'''
#include <cassert>
#include <iostream>
#include <vector>
using int32 = int;
struct WorldObject {};
struct GenericTransport { void CalculatePassengerOrientation(float&) {} };
struct MotionMaster {
    bool locked = false, native = false;
    bool IsNativeMovementRequest() const { return native; }
    bool IsBotMovementLocked() const { return locked; }
};
struct Unit {
    MotionMaster motion;
    bool stopped = true, launchSucceeds = true, initialized = false;
    unsigned updates = 0, ends = 0;
    MotionMaster* GetMotionMaster() { return &motion; }
    GenericTransport* GetTransport() { return nullptr; }
    bool IsStopped() const { return stopped; }
    void UpdateSplinePosition() { assert(initialized); ++updates; }
    void EndSpline() { assert(initialized); ++ends; }
    void SetFacingTo(float);
    void SetFacingToObject(WorldObject*);
};
namespace Movement {
struct Flags { bool facing = false; bool isFacing() const { return facing; } };
struct Args { std::vector<int> path; Flags flags; };
struct MoveSplineInit {
    Unit& unit;
    Args args;
    explicit MoveSplineInit(Unit& unit) : unit(unit) {}
    void SetFacing(float) { args.flags.facing = true; }
    void SetFacing(WorldObject*) { args.flags.facing = true; }
    int32 Launch();
};
int32 MoveSplineInit::Launch() {
@ADMISSION@
    if (!unit.launchSucceeds) return 0;
    unit.initialized = true;
    return 1;
}
}
@FACING@
int main() {
    unsigned checks = 0;
    WorldObject target;
    for (bool locked : {false, true})
        for (bool success : {false, true})
            for (bool priorSpline : {false, true})
                for (bool objectTarget : {false, true}) {
                    Unit u;
                    u.motion.locked = locked;
                    u.launchSucceeds = success;
                    u.initialized = priorSpline;
                    if (objectTarget) u.SetFacingToObject(&target); else u.SetFacingTo(1.f);
                    assert(u.updates == unsigned(success) && u.ends == unsigned(success));
                    checks += 2;
                }
    // Facing flags must never make a real path bypass an active movement lock.
    for (bool native : {false, true})
        for (bool locked : {false, true})
            for (bool path : {false, true})
                for (bool facing : {false, true}) {
                    Unit u;
                    u.motion.native = native; u.motion.locked = locked;
                    Movement::MoveSplineInit request(u);
                    if (path) request.args.path = {0, 1};
                    request.args.flags.facing = facing;
                    bool allowed = request.Launch() != 0;
                    assert(allowed == (native || !locked || (!path && facing)));
                    ++checks;
                }
    Unit moving; moving.stopped = false;
    moving.SetFacingToObject(&target);
    assert(!moving.initialized && !moving.updates && !moving.ends); ++checks;
    std::cout << "FacingMovementLock: " << checks << " checks passed\n";
}
'''.replace('@ADMISSION@', admission).replace('@FACING@', facing)

with tempfile.TemporaryDirectory(prefix='facing-move-lock-') as d:
    base = Path(d)
    (base / 'fixture.cpp').write_text(source)
    binary = base / 'fixture'
    subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-g', str(base / 'fixture.cpp'),
                    '-o', str(binary)], check=True)
    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1')
    subprocess.run([str(binary)], env=env, check=True)
