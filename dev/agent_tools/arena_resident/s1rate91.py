"""Measure committed games since a cold start, excluding carried pairs."""
import sys,time,json,collections
from pathlib import Path
def read(path):return json.loads(path.read_bytes())
p=Path('f9arena/phaseS1-12')
if not __debug__:raise RuntimeError('guards required')
if sys.argv[1]=='--mark':
 with Path(sys.argv[2]).open('x') as fp:
  json.dump(dict(read(p/'central90.json'),begin=time.time()),fp)
 sys.exit()
base=read(Path(sys.argv[1]))
h=read(Path(sys.argv[2])) if len(sys.argv)>2 else dict(read(p/'central90.json'),begin=time.time())
start=base['begin']
name=h['last']
jobs=[]
for _ in range(h['version']-base['version']):
 a=read(p/name/'accepted.json')
 assert a['sha']==read(p/name/'state.json')['sha']
 assert read(p/name/'sealed.json')=={'sealed':True}
 assert len(a['jobs'])==read(p/name/'training.json')['pairs'] in (8,16)
 jobs.extend(x for x in a['jobs'] if x['start']>=start)
 name=a['parent']
assert name==base['last']
assert len({x['row']['seed'] for x in jobs})==len(jobs)
elapsed=h['begin']-start
assert elapsed>0
print('version',h['version'],'seconds',round(elapsed,2),'committed',2*len(jobs),'games/s',round(2*len(jobs)/elapsed,4),'expired',2*(h['expired']-base['expired']),'pending',2*len(h['pending']))
print('specs',sorted({s for x in jobs for k in ('left_specs','right_specs') for s in x['row'][k]}))
print('maps',collections.Counter(x['map'] for x in jobs))
for w in sorted({x['worker'] for x in jobs}):
 rows=[x for x in jobs if x['worker']==w]
 print(w,len(rows)*2,'games, seconds/game',round(sum(x['completed']-x['start'] for x in rows)/(2*len(rows)),3))
