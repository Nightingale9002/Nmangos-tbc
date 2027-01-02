from pathlib import Path
import os,sys
os.environ.update(S1_WORKER='70',S1_PROBE96=sys.argv[1])
from s1spec93 import plan
from s1central89 import reg
from s1resident90 import *
from s1reset_runtime import PIN96,PIN94
assert sys.argv[1] in ('old','joint')
assert binary==(PIN96 if sys.argv[1]=='joint' else PIN94)
head=p/'frozen96.json'
if not head.exists():publish(head,js(p/'central90.json'))
for idx in map(int,sys.argv[2:]):
 row=plan(reg,0)[idx]
 q=Resident(70,0,idx,row,490000001+idx*100,int(os.getenv("PAIRS","1")),head,True)
 print(q.log,flush=True)
 while q.proc.poll() is None:time.sleep(.5)
 while q.read():pass
 print(q.n,q.proc.returncode,flush=True)
 assert q.finish() is None and q.n==int(os.getenv("PAIRS","1"))
