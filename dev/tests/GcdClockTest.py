#!/usr/bin/env python3
"""Compile native GCD methods with independent, deterministic wall/steady clocks."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def block(source, marker):
    start = source.index(marker)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


FIXTURE = r'''
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <map>
using uint32=uint32_t;
using TimePoint=std::chrono::time_point<std::chrono::system_clock,std::chrono::milliseconds>;
TimePoint wall(std::chrono::milliseconds(100000));
struct TestWallClock {
    using duration=std::chrono::milliseconds;
    using time_point=TimePoint;
    static time_point now(){return wall;}
};
struct TestSteadyClock {
    using duration=std::chrono::milliseconds;
    using time_point=std::chrono::time_point<TestSteadyClock,duration>;
    static time_point current;
    static time_point now(){return current;}
};
TestSteadyClock::time_point TestSteadyClock::current(std::chrono::milliseconds(1000));
struct SpellEntry {uint32 StartRecoveryTime=1500,StartRecoveryCategory=133;};
struct Map {TimePoint GetCurrentClockTime()const{return wall;}};
struct Cooldowns {void Update(TimePoint const&) {}};
@MAP@
struct WorldObject {
    GCDMap m_GCDCatMap;std::map<int,TimePoint> m_lockoutMap;Cooldowns m_cooldownMap;Map map;
    Map const* GetMap()const{return &map;}
    void AddGCD(SpellEntry const&,uint32=0,bool=false);
    bool HasGCD(SpellEntry const*=nullptr)const;
    TimePoint GetGCD(SpellEntry const*)const;
    void UpdateCooldowns(TimePoint const&);
    void ResetGCD(SpellEntry const*=nullptr);
};
@SOURCE@
int main(){
 int checks=0,failures=0;
 auto check=[&](bool ok,char const* label){++checks;if(!ok){++failures;std::cout<<"FAIL "<<label<<'\n';}};
 auto advance=[](int ms){TestSteadyClock::current+=std::chrono::milliseconds(ms);wall+=std::chrono::milliseconds(ms);};
 WorldObject actor;SpellEntry spell,other{1500,134};
 check(!actor.HasGCD()&&!actor.HasGCD(&spell),"empty GCD");
 actor.AddGCD(spell);
 check(actor.HasGCD()&&actor.HasGCD(&spell)&&!actor.HasGCD(&other),"category isolation");
 advance(1000);wall-=std::chrono::milliseconds(3000);
 check(actor.HasGCD(&spell),"rollback does not skip remaining GCD");
 check((actor.GetGCD(&spell)-wall).count()==500,"export remaining across wall rollback");
 advance(499);check(actor.HasGCD()&&actor.HasGCD(&spell),"GCD enforced until final millisecond");
 advance(1);check(!actor.HasGCD(&spell),"wall rollback does not extend GCD");
 check(!actor.HasGCD(),"expired entry does not block general gate before cleanup");
 check(actor.GetGCD(&spell)==wall,"expired export clamps to current time");
 actor.UpdateCooldowns(wall);check(actor.m_GCDCatMap.empty(),"cleanup uses elapsed clock after rollback");
 actor.AddGCD(spell);wall+=std::chrono::hours(1);
 check(actor.HasGCD()&&actor.HasGCD(&spell),"forward wall jump does not bypass GCD");
 check((actor.GetGCD(&spell)-wall).count()==1500,"export remains full across forward jump");
 actor.UpdateCooldowns(wall);check(actor.HasGCD(&spell),"cleanup preserves active GCD across forward jump");
 advance(1500);actor.UpdateCooldowns(wall);check(!actor.HasGCD(),"normal exact expiry");
 actor.AddGCD(spell,1000);advance(999);check(actor.HasGCD(&spell),"forced native GCD enforced");
 advance(1);check(!actor.HasGCD(&spell),"forced native GCD expires exactly");
 actor.UpdateCooldowns(wall);actor.AddGCD(spell);actor.AddGCD(other,2500);advance(1500);
 check(!actor.HasGCD(&spell)&&actor.HasGCD(&other)&&actor.HasGCD(),"multiple category expiries");
 actor.ResetGCD(&spell);check(actor.HasGCD(&other),"reset only selected category");
 actor.ResetGCD();check(!actor.HasGCD(),"reset all GCDs");
 SpellEntry instant{0,133};actor.AddGCD(instant);check(!actor.HasGCD(),"zero duration creates no GCD");
 check(actor.GetGCD(nullptr)==wall&&actor.GetGCD(&spell)==wall,"missing exported GCD");
 std::cout<<"checks="<<checks<<" failures="<<failures<<'\n';return failures?1:0;
}
'''.replace('SpellEntry const*=', 'SpellEntry const* =')


def run(root, output, label, source, header):
    names = ('void WorldObject::AddGCD(', 'bool WorldObject::HasGCD(',
             'TimePoint WorldObject::GetGCD(', 'void WorldObject::UpdateCooldowns(',
             'void WorldObject::ResetGCD(')
    actual = '\n'.join(block(source, name) for name in names)
    mapping = re.search(r'typedef std::map<uint32, [^;]+> GCDMap;', header).group()
    text = FIXTURE.replace('@SOURCE@', actual).replace('@MAP@', mapping)
    text = text.replace('std::chrono::steady_clock', 'TestSteadyClock')
    cpp = output / (label + '.cpp')
    cpp.write_text(text, encoding='utf-8')
    binary = output / label
    subprocess.run(['g++', '-std=c++17', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    str(cpp), '-o', str(binary)], check=True)
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
    (output / (label + '.txt')).write_text(result.stdout + result.stderr, encoding='utf-8')
    print(label + ': ' + result.stdout, end='')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    output = args.output_dir or Path(tempfile.mkdtemp(prefix='gcd-clock-'))
    output.mkdir(parents=True, exist_ok=True)
    paths = ['src/game/Entities/Object.cpp', 'src/game/Entities/Object.h']
    current = [(root / p).read_text(encoding='utf-8-sig') for p in paths]
    fixed = run(root, output, 'fixed', *current)
    if fixed.returncode:
        return fixed.returncode
    # Change only the GCD clock, keeping the same methods and assertions. This
    # control remains reproducible after the fix is committed.
    baseline = [s.replace('std::chrono::steady_clock', 'TestWallClock') for s in current]
    old = run(root, output, 'wall_clock_control', *baseline)
    assert old.returncode != 0 and 'FAIL wall rollback does not extend GCD' in old.stdout, 'Negative control failed to reproduce rollback defect'
    print('Wall-clock negative control reproduced the GCD defect')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
