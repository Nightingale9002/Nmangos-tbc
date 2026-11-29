#!/usr/bin/env python3
"""Exercise current PathFinder native-result branches and result APIs without a server.

The calculation policy and same-poly swim/flight branches, BuildShortcut and
both result getters are extracted from current production source. World, LOS,
height normalization and points are doubles; this is a result-semantics test.
Requires Python 3 and a C++17 compiler. No game data or built libraries required.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile


def extract(source, marker):
    start = source.index(marker)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--compiler', default='g++')
    args = parser.parse_args()
    root = args.source_root.resolve()
    output = args.output_dir or Path(tempfile.mkdtemp(prefix='pathfinder-native-'))
    output.mkdir(parents=True, exist_ok=True)
    cpp = (root / 'src/game/MotionGenerators/PathFinder.cpp').read_text(encoding='utf-8-sig')
    header = (root / 'src/game/MotionGenerators/PathFinder.h').read_text(encoding='utf-8-sig')
    enum = extract(header, 'enum PathType') + ';'
    getters = '\n'.join(extract(header, marker) for marker in ['bool IsPathExecutable()', 'bool IsPathComplete()'])
    policy = extract(cpp, 'if (ignorePf || ignoreMmap)')
    water = extract(cpp[cpp.index('// start and end are on same polygon'):], 'if (m_sourceUnit && m_sourceUnit->IsInWater())')
    flight = extract(cpp[cpp.index('// start and end are on same polygon'):], 'if (m_sourceUnit && m_sourceUnit->CanFly())')
    missing = cpp[cpp.index('        // 同格 / 非陆地'):cpp.index('    updateFilter();', cpp.index('        // 同格 / 非陆地'))]
    missing = missing[:missing.rfind('    }')]
    shortcut = extract(cpp, 'void PathFinder::BuildShortcut()')
    code = r'''
#include <vector>
#include <cstdio>
#include <stdexcept>
#define DEBUG_FILTER_LOG(...) ((void)0)
#define PFDBG_MSG(...) ((void)0)
struct Vector3 {float x=0,y=0,z=0;};
struct Map {bool clear=true;bool IsInLineOfSight(float,float,float,float,float,float,bool)const{return clear;}};
struct Unit {bool water=false,fly=false;Map map;bool IsInWater()const{return water;}bool CanFly()const{return fly;}
float GetCollisionHeight()const{return 2;}Map const* GetMap()const{return &map;}};
struct PfProbe {static void PfProbeAt(Unit*,float,float,float,char const*){}};
''' + enum + r'''
class PathFinder {public:
 std::vector<Vector3> m_pathPoints;PathType m_type=PATHFIND_BLANK;bool m_pathExecutable=false;
 Unit* m_sourceUnit;void* m_navMesh=nullptr;void* m_navMeshQuery=nullptr;
 Vector3 startPos{1,2,3},endPos{4,5,6};
 Vector3 getStartPosition()const{return startPos;}Vector3 getActualEndPosition()const{return endPos;}
 void clear(){m_pathPoints.clear();}void NormalizePath(){}bool HaveTile(Vector3 const&)const{return false;}
 void BuildShortcut();
''' + getters + r'''
 bool Policy(bool ignorePf,bool ignoreMmap) {
''' + policy + r'''
 return false;}
 bool MissingTile(bool ignorePf=false) {auto dest=endPos;(void)ignorePf;
''' + missing + r'''
 return false;}
 void SamePoly(bool farFromPoly) {
''' + water + '\n' + flight + r'''
 }
};
''' + shortcut + r'''
int main(){unsigned assertions=0;auto check=[&](bool ok,char const*why){++assertions;if(!ok)throw std::runtime_error(why);};
 Unit unit;PathFinder pf;pf.m_sourceUnit=&unit;
 check(pf.Policy(true,false),"ignore pathfinding branch taken");
 check(pf.IsPathComplete()&&!pf.IsPathExecutable(),"explicit native policy completes without nav proof");
 check(pf.Policy(false,true),"ignore mmap branch taken");
 check(pf.IsPathComplete()&&!pf.IsPathExecutable(),"explicit ignored mmap completes without nav proof");
 check(pf.MissingTile(),"missing tile native branch taken");
 check(pf.IsPathComplete()&&!pf.IsPathExecutable(),"native missing tile completes without nav proof");
 unit.water=true;pf.SamePoly(false);
 check(pf.IsPathComplete()&&!pf.IsPathExecutable(),"same-poly native swim completes");
 pf.SamePoly(true);check(!pf.IsPathComplete(),"far native swim remains incomplete");
 unit.water=false;unit.fly=true;pf.SamePoly(false);
 check(pf.IsPathComplete()&&!pf.IsPathExecutable(),"same-poly native flight completes");
 pf.SamePoly(true);check(!pf.IsPathComplete(),"far native flight remains incomplete");
 unit.map.clear=false;pf.SamePoly(false);check(!pf.IsPathComplete(),"blocked native flight cannot complete");
 pf.BuildShortcut();check(!pf.IsPathComplete()&&!pf.IsPathExecutable(),"raw artificial shortcut has neither proof nor completion");
 pf.m_type=PathType(PATHFIND_NORMAL|PATHFIND_SHORTCUT);
 check(pf.IsPathComplete()&&!pf.IsPathExecutable(),"explicit native random fallback can complete but is not navmesh");
 pf.m_type=PATHFIND_NORMAL;pf.m_pathExecutable=true;
 check(pf.IsPathComplete()&&pf.IsPathExecutable(),"normal proved navmesh completes");
 pf.m_type=PATHFIND_INCOMPLETE;
 check(!pf.IsPathComplete()&&pf.IsPathExecutable(),"proved prefix executable but not complete");
 for(auto flag:{PATHFIND_NOPATH,PATHFIND_INCOMPLETE,PATHFIND_SHORT}){
 pf.m_type=PathType(PATHFIND_NORMAL|flag);check(!pf.IsPathComplete(),"negative result cannot complete");}
 pf.m_pathPoints.resize(1);pf.m_type=PATHFIND_NORMAL;
 check(!pf.IsPathComplete()&&!pf.IsPathExecutable(),"one point cannot move or finish");
 std::printf("PathFinder native result semantics: %u assertions passed; production branches and getters extracted; world doubles\n",assertions);
}
'''
    path = output / 'PathFinderNativeResult.cpp'
    path.write_text(code, encoding='utf-8')
    exe = output / 'PathFinderNativeResult'
    subprocess.run([args.compiler, '-std=c++17', '-Wall', '-Wextra', str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main()
