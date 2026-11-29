#!/usr/bin/env python3
"""Compile the native hatcher AI and spell hook against deterministic world stubs."""
from pathlib import Path
import argparse,json,re,subprocess,tempfile
parser=argparse.ArgumentParser();parser.add_argument('--source-ref');args=parser.parse_args()
root=Path(__file__).resolve().parents[2]
rel='src/game/AI/ScriptDevAI/scripts/eastern_kingdoms/zulaman/boss_janalai.cpp'
src=subprocess.check_output(['git','show',args.source_ref+':'+rel],cwd=root,text=True) if args.source_ref else (root/rel).read_text()
def block(name):
 start=src.index('struct '+name+' :'); brace=src.index('{',start);level=1;end=brace+1
 while level:
  level += (src[end]=='{')-(src[end]=='}');end+=1
 return src[start:end+1]
names=['SPELL_HATCH_EGG_1','SPELL_HATCH_EGG_2','SPELL_SUMMON_DRAGONHAWK','PATH_ID_RIGHT','PATH_ID_LEFT','PATH_ID_RIGHT_SHORT','PATH_ID_LEFT_SHORT','RIGHT_LAST_POINT','LEFT_LAST_POINT']
const='enum { '+', '.join(name+'='+re.search(r'\b'+name+r'\s*=\s*(\d+)',src)[1] for name in names)+', NPC_DRAGONHAWK_EGG=23817 };'
# The stopped-short positions and all forty egg coordinates come from attempt9.
eggs=[[-39.7956,1081.47],[-31.6647,1081.88],[-34.0568,1082.02],[-28.4201,1082.09],[-38.8813,1084.2],[-26.5745,1084.44],[-41.177,1084.59],[-30.5146,1084.72],[-35.0347,1084.92],[-37.6035,1085.87],[-42.8135,1085.94],[-33.6638,1087.02],[-27.2051,1087.54],[-38.2802,1088.14],[-36.2434,1088.15],[-31.0391,1088.33],[-40.7069,1088.51],[-33.5926,1090.16],[-29.1757,1090.27],[-40.0005,1090.55],[-34.0586,1207.23],[-38.9577,1207.25],[-29.7244,1208.43],[-39.3636,1209.73],[-33.1212,1209.77],[-36.4398,1209.93],[-29.8651,1211.38],[-27.0043,1211.99],[-37.3368,1212.53],[-32.37,1212.68],[-39.536,1213.3],[-34.4183,1213.35],[-28.0851,1214.22],[-32.7619,1215.33],[-39.7272,1216.09],[-30.4304,1216.39],[-28.0705,1216.81],[-36.2872,1218.11],[-32.0784,1218.55],[-38.5764,1218.68]]
points=', '.join('{'+str(x)+'f,'+str(y)+'f}' for x,y in eggs)
template=Path(__file__).with_suffix('.cpp.in').read_text()
cpp=template.replace('@CONSTANTS@',const).replace('@HATCHER@',block('npc_amanishi_hatcherAI')).replace('@SPELL@',block('HatchEggs')).replace('@EGGS@',points)
with tempfile.TemporaryDirectory(prefix='janalai_hatching_side_') as d:
 p=Path(d);(p/'test.cpp').write_text(cpp)
 subprocess.run(['g++','-std=c++17','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-omit-frame-pointer','-fno-pie','-no-pie',str(p/'test.cpp'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
