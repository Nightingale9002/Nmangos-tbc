"""Continuous 2v2 sampling. The native process is bound to its map and roster."""
from concurrent.futures import ThreadPoolExecutor
import os,msvcrt,uuid,time,traceback
import s1central89 as prev
from s1central89 import p,js,publish,digest,stop,eligible,PAIRS,free
from s1resident90 import Resident
import s1quota93 as quota
from s1_world import snapshot
if not __debug__:raise RuntimeError('guards required')
head=p/'central90.json'
GROUPS=32
WORKERS=tuple(range(62,62+int(os.environ.get('S1_CONCURRENCY','2'))))
assert 1<=len(WORKERS)<=8
if len(WORKERS)>=5:PAIRS*=2

def initialize():
 if head.exists():return js(head)
 h=js(p/'central89.json')
 h.update(origin=h['last'],started=time.time(),batches=0,expired=0,progress={},accepted={'62':0,'63':0},sessions=0,groups_per_session=GROUPS,carried=len(h['pending']))
 publish(head,h)
 return h

def commit(state,items,nxt):
 assert items==state['pending'][:PAIRS]
 h=digest(nxt)
 name='U90v'+str(nxt['version'])+'x'+uuid.uuid4().hex[:10]
 d=p/name;d.mkdir()
 publish(d/'bank-00001.json',nxt)
 publish(d/'state.json',dict(initial=state['sha'],model='bank-00001.json',sha=h,seeds=[a['row']['seed']for a in items]))
 publish(d/'training.json',dict(model=h,version=nxt['version'],pairs=PAIRS,trained=nxt['trained']))
 publish(d/'accepted.json',dict(parent=state['last'],sha=h,jobs=items,completed=time.time()))
 publish(d/'sealed.json',dict(sealed=True))
 if 'spec93' in state:quota.settle(state,items)
 state.update(last=name,sha=h,version=nxt['version'],parent_sha=state['sha'],
              batches=state['batches']+1,pending=state['pending'][PAIRS:])
 publish(head,state)
 if (p/'tier97.enabled').exists() and state['version']%16==0:
  from s1tier97 import pool
  pool(p,state)
 print('published',nxt['version'],name,'lag1',sum(a['source']!=state['parent_sha']for a in items),flush=True)

def slot(epoch,i):return f'{epoch}-{i}'
def seed0(epoch,i):return 300000000+2048*epoch+32*i
def poll(q,state):
 ended=q.proc.poll() is not None
 a=q.info
 i=a['index'];epoch=a['epoch']
 key=slot(epoch,i)
 while True:
  item=q.read()
  if not item:break
  progress=state['spec93']['attempts'] if 'spec93' in state else state['progress']
  n=progress.get(key,0)
  if 'spec93' in state:
   assert item['row']['seed']==900000000+(36*epoch+i)*4096+n
  else:assert n<GROUPS and item['row']['seed']==seed0(epoch,i)+n
  state['pending'].append(item)
  progress[key]=n+1
  state['accepted'][str(q.w)]+=1
  publish(head,state)
  print('pair',q.w,q.pid,key,n+1,round(item['completed']-item['start'],3),flush=True)
  if not ended:break
 if not ended:return False
 scope=q.finish()
 state['sessions']+=1
 if scope:state['quarantined'].append(list(scope))
 if 'spec93' in state:
  if not scope and not stop() and not q.n:raise RuntimeError('empty session')
 elif scope or state['progress'].get(key)==GROUPS:
  assert epoch-state['epoch'] in (0,1)
  state['done' if epoch==state['epoch'] else 'ahead'].append(i)
  state['progress'].pop(key,None)
 elif not stop() and q.n==0:raise RuntimeError('empty session')
 publish(head,state)
 return True

def dispatch(w,state,active):
 if 'spec93' in state:
  choice=quota.next_job(state,active,prev.reg,prev.excluded)
  if choice:active[w]=Resident(w,*choice,head)
  return
 taken={w:(q.info,) for w,q in active.items()}
 choice=prev.take(state,taken)
 if not choice:return
 epoch,i,t=choice
 offset=state['progress'].get(slot(epoch,i),0)
 assert 0<=offset<GROUPS
 active[w]=Resident(w,epoch,i,t,seed0(epoch,i)+offset,GROUPS-offset,head)

def run():
 lock=(p/'maps.lock').open('a+b')
 lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
 prev.head=head
 prev.bank=lambda name:snapshot(p,name)
 state=initialize()
 if (p/'spec93.enabled').exists() and 'spec93' not in state:
  publish(p/'before-spec93.json',state)
  quota.migrate(state)
  publish(head,state)
 model=snapshot(p,state['last'])
 if state['groups_per_session']==16:
  # The existing seed stride reserves 32 paired games per fixture.
  state['groups_per_session']=GROUPS
 assert state['groups_per_session']==GROUPS and state['version']==model['version'] and digest(model)==state['sha']
 for w in WORKERS:state['accepted'].setdefault(str(w),0)
 active={};future=None;status=None
 try:
  with ThreadPoolExecutor(max_workers=1)as pool:
   while True:
    for w,q in list(active.items()):
     if poll(q,state):del active[w]
    if future and future.done():
     nxt=future.result();commit(state,items,nxt)
     model=nxt;future=None
    if future is None:
     valid=[a for a in state['pending'] if eligible(a['source'],state['sha'],state['parent_sha'])]
     if len(valid)!=len(state['pending']):
      state['expired']+=len(state['pending'])-len(valid)
      state['pending']=valid;publish(head,state)
     if len(valid)>=PAIRS:
      items=valid[:PAIRS]
      future=pool.submit(prev.compute,model,state['sha'],state['parent_sha'],items,PAIRS)
    if stop():
     if not active and not future:return
    else:
     for w in WORKERS:
      if w not in active and free()>=(7.5 if active else 4.4):dispatch(w,state,active)
    change=(state['version'],len(state['pending']),tuple((x.name,x.n)for x in active.values()),bool(future))
    if change!=status:
     info=[dict(q.info,pid=q.pid,finished_pairs=q.n)for q in active.values()]
     primary=info[0] if info else dict(run=state['last'],previous=state['last'])
     publish(p/'maps-live.json',dict(primary,quarantined=state['quarantined'],active=info,learner=state['last'],version=state['version'],pending_pairs=len(state['pending']),learning=bool(future)))
     status=change
    time.sleep(.15)
 finally:
  for q in active.values():(q.d/'STOP').touch()
  for q in active.values():
   q.proc.wait()
   q.stack.close()
if __name__=='__main__':run()
