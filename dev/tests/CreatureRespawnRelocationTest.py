#!/usr/bin/env python3
"""Exercise production respawn relocation and Stop with a real MoveSpline.

Grid loading and motion-generator selection are test doubles. The relocation,
StopMoving, InterruptMoving, DisableSpline and stop-packet functions are extracted from production.
The negative control removes only the respawn spline invalidation.
"""
import argparse
from pathlib import Path
import subprocess
import sys


def extract(text, marker):
    start = text.index(marker)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--negative-control', action='store_true')
    args = parser.parse_args()
    root, out = args.source_root.resolve(), args.output_dir.resolve()
    base = out / 'protocol'
    out.mkdir(parents=True, exist_ok=True)
    protocol = root / 'src/modules/PlayerBots/tests/TankStrafeProtocolTest.py'
    # The wire fixture omits Launch's optional trace lambda. Supply its disabled
    # equivalent outside the extracted dispatch block in this local driver.
    driver = protocol.read_text().replace(
        "'int32 Movement::MoveSplineInit::LaunchWire() {\\n'",
        "'int32 Movement::MoveSplineInit::LaunchWire() {\\n auto trace=[](char const*) {}; (void)trace;\\n'")
    driver = driver.replace("Path(__file__).with_name('TankStrafeProtocol.in.cpp')",
                            'Path(' + repr(str(protocol.with_name('TankStrafeProtocol.in.cpp'))) + ')')
    driver_path = out / 'protocol_driver.py'
    driver_path.write_text(driver)
    baseline = subprocess.run([sys.executable, str(driver_path), '--source-root', str(root),
                               '--output-dir', str(base)], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
    (out / 'protocol.log').write_text(baseline.stdout)
    if baseline.returncode:
        print(baseline.stdout[-4000:])
        return baseline.returncode
    source = (base / 'generated.cpp').read_text()
    source = source.replace('struct MotionMaster\n{', '''class Unit;
struct MotionMaster
{
    Unit* owner = nullptr;
    int initialized = 0, idled = 0;
    bool CanChangeMovement() const { return true; }
    void Clear();
    void Initialize();
    void MoveIdle();''', 1)
    source = source.replace('class Unit; class Creature;', '''class Unit; class Creature;
struct CellPair { int x; };
struct Cell { int x; explicit Cell(CellPair p): x(p.x) {} };
namespace MaNGOS { CellPair ComputeCellPair(float x, float) { return {int(x / 10.f)}; } }
#define DEBUG_FILTER_LOG(...)
enum { UNIT_STAT_MOVING = 1 };''', 1)
    source = source.replace('void CreatureRelocation(Creature*, float, float, float, float) {}', '''
    bool allowRespawn = true;
    bool CreatureCellRelocation(Creature*, Cell const&);
    bool CreatureRespawnRelocation(Creature*);
    void CreatureRelocation(Creature*, float, float, float, float);''', 1)
    source = source.replace('class Unit\n{\npublic:\n    Position pos;', '''class Unit
{
public:
    bool moving = true;
    bool IsStopped() const { return !moving; }
    void clearUnitState(int) { moving = false; }
    MotionMaster* GetMotionMaster() { return &i_motionMaster; }
    void StopMoving(bool forceSendStop = false);
    void InterruptMoving(bool forceSendStop = false);
    Position pos;''', 1)
    old = '        SetPosition(p.x,p.y,p.z,p.orientation);'
    source = source.replace('void UpdateSplinePosition()', 'void UpdateSplinePosition(bool relocateOnly=false)', 1)
    source = source.replace(old, '''        if (player || relocateOnly) SetPosition(p.x,p.y,p.z,p.orientation);
        else map.CreatureRelocation((Creature*)this,p.x,p.y,p.z,p.orientation);''', 1)
    source = source.replace('class Creature : public Unit {};', '''class Creature : public Unit
{
public:
    bool alive = true;
    int respawnCalls = 0, relocated = 0;
    Creature() { player = false; i_motionMaster.owner = this; }
    bool IsAlive() const { return alive; }
    void CombatStopWithPets() {}
    void GetRespawnCoord(float& x,float& y,float& z,float* o)
    {
        if (++respawnCalls > 6) throw std::runtime_error("recursive respawn relocation");
        x=1000; y=20; z=3; *o=0.7f;
    }
    void Relocate(float x,float y,float z,float o) { SetPosition(x,y,z,o); }
    void OnRelocated() { ++relocated; }
};''', 1)
    # Existing protocol coverage is run unchanged first; this executable exercises
    # only the added grid/respawn scenarios with its modified map test double.
    source = source[:source.index('int main()')]
    map_source = (root / 'src/game/Maps/Map.cpp').read_text(encoding='utf-8-sig')
    respawn = extract(map_source, 'bool Map::CreatureRespawnRelocation(')
    if args.negative_control:
        if respawn.count('c->InterruptMoving();') != 1:
            raise RuntimeError('negative control requires exactly one production invalidation')
        respawn = respawn.replace('c->InterruptMoving();', '')
    unit_source = (root / 'src/game/Entities/Unit.cpp').read_text(encoding='utf-8-sig')
    source += '\n' + extract(unit_source, 'void Unit::StopMoving(') + '\n'
    source += extract(unit_source, 'void Unit::InterruptMoving(') + '\n'
    source += '''
bool Map::CreatureCellRelocation(Creature*, Cell const& cell)
{ return allowRespawn && cell.x == 100; }
void MotionMaster::Clear() { owner->moving = true; }
void MotionMaster::MoveIdle() { ++idled; }
void MotionMaster::Initialize()
{
    ++initialized;
    owner->StopMoving();
    Movement::MoveSplineInitArgs args;
    args.path = {{1000,20,3},{1005,20,3}};
    args.velocity = 5;
    args.splineId = 900 + initialized;
    owner->movespline->Initialize(args);
}
'''
    source += extract(map_source, 'void Map::CreatureRelocation(') + '\n' + respawn
    source += '''
void oldSpline(Creature& creature)
{
    Movement::MoveSplineInitArgs args;
    args.path = {{0,20,3},{40,20,3}};
    args.velocity = 5;
    args.splineId = 12;
    creature.movespline->Initialize(args);
    creature.movespline->updateState(3000);
}
int main()
{
    try
    {
        Creature alive;
        oldSpline(alive);
        alive.map.CreatureRelocation(&alive,15,20,3,0);
        check(alive.respawnCalls==1,"unloaded destination causes one respawn relocation");
        check(near(alive.GetPositionX(),1000),"alive creature stays at respawn, not stale spline position");
        check(alive.i_motionMaster.initialized==1,"default motion initializes exactly once");
        check(!alive.movespline->Finalized() && alive.movespline->GetId()==901,
              "new default spline survives after old spline is discarded");
        check(near(alive.movespline->ComputePosition().x,1000),"new motion begins at respawn");
        check(alive.relocated==1,"respawn visibility notification occurs once");
        Creature corpse;
        corpse.alive=false;
        oldSpline(corpse);
        check(corpse.map.CreatureRespawnRelocation(&corpse),"corpse relocation succeeds");
        check(corpse.movespline->Finalized(),"corpse cannot retain old live spline");
        check(corpse.i_motionMaster.idled==1 && corpse.i_motionMaster.initialized==0,
              "corpse retains idle movement policy");
        check(near(corpse.GetPositionX(),1000),"corpse stays at respawn");
        Creature failed;
        oldSpline(failed);
        failed.map.allowRespawn=false;
        check(!failed.map.CreatureRespawnRelocation(&failed),"unavailable respawn grid still fails");
        check(!failed.movespline->Finalized() && near(failed.GetPositionX(),0),
              "failed relocation preserves prior spline and position");
    }
    catch (std::exception const& error)
    {
        std::cout << "FAIL " << error.what() << '\\n';
        return 1;
    }
    std::cout << checks << " checks, " << failures << " failures\\n";
    return failures ? 1 : 0;
}
'''
    cpp = out / 'generated.cpp'
    cpp.write_text(source)
    cmd = ['g++-10', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-Wno-unknown-pragmas',
           '-Wno-cast-function-type', '-Wno-deprecated-copy', '-ffunction-sections',
           '-fdata-sections', '-O0', '-include', 'stdexcept', '-I', str(base),
           '-I', str(root / 'src/shared'), '-I', str(root / 'src/game'),
           '-I', str(root / 'dep/g3dlite'), '-I', str(root / 'dep/include/utf8cpp'),
           str(cpp), str(root / 'src/game/Movement/spline.cpp'),
           '/root/nb-build/dep/g3dlite/libg3dlite.a', '-Wl,--gc-sections',
           '-lpthread', '-ldl', '-lz', '-o', str(out / 'test')]
    build = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / 'compile.log').write_text(build.stdout)
    if build.returncode:
        print(build.stdout[-4000:])
        return build.returncode
    result = subprocess.run([str(out / 'test')], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / 'results.txt').write_text(result.stdout)
    print(result.stdout, end='')
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
