from pathlib import Path
import os,sys
os.environ.update(S1_WORKER='70',S1_TIERS97='1')
if sys.argv[1]!='tiers':
 os.environ['S1_HUNTER97']='1'
 if sys.argv[1]=='scorp':os.environ['S1_SCORPID97']='1'
from s1spec93 import plan
from s1central89 import reg
from s1resident90 import *
from s1tier97 import validate
from s1_minibatch import train_batch
from s1_world import snapshot
from f9league42 import update,check
from collections import Counter
head=p/'frozen97.json'
if not head.exists():publish(head,js(p/'central90.json'))
idx=8
row=plan(reg,1)[idx]
q=Resident(70,1,idx,row,491003904,8,head,True)
print(q.log,flush=True)
while q.proc.poll() is None:time.sleep(.5)
items=[]
while a:=q.read():items.append(a)
assert q.finish() is None and len(items)==8
model=snapshot(p,js(head)['last'])
pairs=[];counts=Counter()
for a in items:
 samples=js(p/a['run']/'samples.json')
 r=validate(p,a,samples)
 pairs.append((model,r,samples))
 for k,w,ticket in samples:
  if ticket[2]//2!=r.get('frozen_side'):counts[k]+=1
res=train_batch(model,pairs,update,check)
assert all(res['trained'][k]-model['trained'][k]==counts[k] for k in model['profiles'])
print(Counter(a['tier']['mode']for a in items),counts)
