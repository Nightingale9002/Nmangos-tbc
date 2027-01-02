"""Replay published updates and count actual server launches and rollouts."""
import sys,json,collections
import s1central90 as c
from s1central90 import p,js,digest,snapshot,prev,head
prev.bank=lambda name:snapshot(p,name)
h=js(head)
count=int(sys.argv[1])if len(sys.argv)>1 else h['batches']
assert 0<count<=h['batches']
items=[];name=h['last'];seen=set()
for i in range(count):
 d=p/name
 a=js(d/'accepted.json')
 base=a['parent']
 model=snapshot(p,base)
 parent=js(p/base/'state.json')['initial']
 out=prev.compute(model,digest(model),parent,a['jobs'],js(d/'training.json')['pairs'])
 assert digest(out)==digest(snapshot(p,name))==a['sha']
 items[:0]=a['jobs']
 name=base
sessions=collections.defaultdict(list)
for a in items:
 assert a['row']['seed'] not in seen
 seen.add(a['row']['seed'])
 if 'session' not in a:continue
 sessions[a['session']].append(a)
for label,aa in sessions.items():
 d=p/label;info=js(d/'dispatch.json')
 pid=aa[0]['pid'];batch=aa[0]['batch']
 assert all((a['pid'],a['batch'],a['terrain'])==(pid,batch,aa[0]['terrain'])for a in aa)
 b=prev.r/('pvp-cross-'+str(info['worker']))/batch
 assert int((b/'server.pid').read_text())==pid
 n=len(aa)
 if (d/'retired.json').is_file():
  retired=js(d/'retired.json')
  assert retired['pairs']>=n
  assert js(d/'closed.json')==dict(offline=True,reset=True)
  assert js(b/'exit.json')['online']==[]
  assert len((d/'opening.jsonl').read_text().splitlines())>=2+2*n
 print(label,info['map'],pid,n*2,'games',len(set(a['source']for a in aa)),'versions',round(sum(a['completed']-a['start']for a in aa)/2/n,3),'active seconds/game')
print('replay OK',h['version'],count,'updates',len(seen)*2,'games incl. carryover')
