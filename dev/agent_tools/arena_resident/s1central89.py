"""Two independent rollouts, one asynchronous 16-game learner."""
from concurrent.futures import ThreadPoolExecutor
from s1central88 import (p,r,js,sha,digest,reg,stop,bank,binary,launch,free,
                         failure_scope,excluded,plan,publish,update)
from f9league42 import check
from s1_minibatch import PAIRS,eligible,validate_pair,train_batch
import msvcrt,time,uuid,traceback
if not __debug__:raise RuntimeError('guards required')
head=p/'central89.json'

def initialize():
 if head.exists():return js(head)
 old=js(p/'central88.json')
 assert digest(bank(old['last']))==old['sha']
 state=dict(last=old['last'],version=old['version'],sha=old['sha'],epoch=old['epoch'],
            done=old['done'],ahead=[],quarantined=old['quarantined'],pending=[],
            parent_sha=None,origin=old['last'],expired=0,batches=0,started=time.time())
 publish(head,state)
 return state

def fixtures(epoch):
 return [dict(t,seed=t['seed']+50000000) for t in plan(reg,[559,562,572],epoch)]

def take(state,active):
 busy={(x[0]['epoch'],x[0]['index']) for x in active.values()}
 q={tuple(x) for x in state['quarantined']}
 for offset,field in enumerate(('done','ahead')):
  epoch=state['epoch']+offset
  choices=[(i,t)for i,t in enumerate(fixtures(epoch)) if i not in state[field] and not excluded(q,t)]
  if not choices and not offset:
   if any(e==epoch for e,_ in busy):continue
   if not state['done']:raise RuntimeError('no eligible fixture')
   state.update(epoch=epoch+1,done=state['ahead'],ahead=[])
   publish(head,state)
   return take(state,active)
  for i,t in choices:
   if (epoch,i) not in busy:return epoch,i,t

def admit(job,state):
 a,proc,_,source=job
 w=a['worker'];d=p/a['run'];t=a['row'];seed=t['seed']
 assert js(d/'closed.json')==dict(offline=True,reset=True)
 if proc.returncode:
  scope=failure_scope((p/(d.name+'.log')).read_text(errors='replace'),js(d/'closed.json'),a['map'],t['left'],t['right'])
  if not scope:raise RuntimeError(('worker failed',d.name,proc.returncode))
  state['quarantined'].append(list(scope))
  publish(d/'rejected.json',dict(row=t,scope=scope))
  print('rejected',d.name,scope,flush=True)
  return
 assert js(d/'endpoint.json')==dict(worker=w,port=a['port'],map=a['map'])
 st=js(d/'state.json');tr=js(d/'training.json')
 assert digest(source)==a['source']==st['sha']==st['initial']==tr['model']
 assert tr['pairs']==1 and st['seeds']==[seed] and st['keys']==t['left_specs']+t['right_specs']
 assert sha(d/'terrain.txt')==sha(p/f"mapref{a['map']}.txt")
 rows=js(d/f'pair-{seed}.json')
 assert [(z['seed'],z['swap'],z['source'],z['profiles']) for z in rows]==[(seed,k,a['source'],st['keys']) for k in (0,1)]
 exitdata=js(r/f'pvp-cross-{w}'/tr['batch']/'exit.json')
 assert exitdata['exit']==0 and exitdata['online']==[] and exitdata['binary']==binary
 assert t==fixtures(a['epoch'])[a['index']]
 validate_pair(t,js(d/'samples.json'))
 state['pending'].append(dict(a,samples=sha(d/'samples.json'),completed=time.time()))
 print('queued',w,seed,'from',source['version'],flush=True)

def compute(model,current,parent,items,expected=PAIRS):
 assert digest(model)==current
 cached={current:model}
 pairs=[]
 for a in items:
  source=a['source']
  assert eligible(source,current,parent)
  if source not in cached:
   cached[source]=bank(a['previous'])
   assert digest(cached[source])==source
  f=p/a['run']/'samples.json'
  assert sha(f)==a['samples']
  from s1tier97 import validate
  samples=js(f)
  pairs.append((cached[source],validate(p,a,samples),samples))
 return train_batch(model,pairs,update,check,expected=expected)

def commit(state,items,nxt):
 assert items==state['pending'][:PAIRS]
 h=digest(nxt)
 name='U89v'+str(nxt['version'])+'x'+uuid.uuid4().hex[:10]
 d=p/name;d.mkdir()
 publish(d/'bank-00001.json',nxt)
 publish(d/'state.json',dict(initial=state['sha'],model='bank-00001.json',sha=h,seeds=[a['row']['seed']for a in items]))
 publish(d/'training.json',dict(model=h,version=nxt['version'],pairs=PAIRS,trained=nxt['trained']))
 publish(d/'closed.json',dict(offline=True,reset=True))
 publish(d/'accepted.json',dict(parent=state['last'],sha=h,jobs=items,completed=time.time()))
 state.update(last=name,sha=h,version=nxt['version'],parent_sha=state['sha'],
              batches=state['batches']+1,pending=state['pending'][PAIRS:])
 publish(head,state)
 print('published',nxt['version'],name,'previous-version pairs',sum(a['source']!=state['parent_sha'] for a in items),flush=True)

def run():
 lock=(p/'maps.lock').open('a+b')
 lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
 state=initialize()
 model=bank(state['last'])
 assert digest(model)==state['sha'] and state['version']==model['version']
 active={};future=None;failure=None;status=None
 with ThreadPoolExecutor(max_workers=1) as pool:
  while True:
   for w,job in list(active.items()):
    if job[1].poll() is None:continue
    del active[w]
    job[2].close()
    if failure:continue
    try:
     a=job[0]
     admit(job,state)
     assert a['epoch']-state['epoch'] in (0,1)
     state['done' if a['epoch']==state['epoch'] else 'ahead'].append(a['index'])
     publish(head,state)
    except Exception as exc:
     traceback.print_exc();failure=exc
   if failure:
    if not active:raise failure
    time.sleep(.25);continue
   try:
    if future and future.done():
     nxt=future.result()
     commit(state,items,nxt)
     model=nxt;future=None
    if not future:
     valid=[a for a in state['pending'] if eligible(a['source'],state['sha'],state['parent_sha'])]
     if len(valid)!=len(state['pending']):
      state['expired']+=len(state['pending'])-len(valid)
      state['pending']=valid;publish(head,state)
     if len(valid)>=PAIRS:
      items=valid[:PAIRS]
      future=pool.submit(compute,model,state['sha'],state['parent_sha'],items)
    stopping=stop()
    if stopping and not active and not future:return
    if not stopping:
     for w in (62,63):
      if w in active or free()<(7.5 if active else 4.4):continue
      choice=take(state,active)
      if not choice:continue
      epoch,i,t=choice
      active[w]=launch(w,i,t,state,model)
      active[w][0]['epoch']=epoch
    change=(state['version'],len(state['pending']),tuple(x[0]['run']for x in active.values()),bool(future))
    if status!=change:
     info=[x[0]for x in active.values()]
     primary=info[0] if info else dict(run=state['last'],previous=state['last'])
     publish(p/'maps-live.json',dict(primary,quarantined=state['quarantined'],active=info,learner=state['last'],
              version=state['version'],pending_pairs=len(state['pending']),learning=bool(future)))
     status=change
   except Exception as exc:
    traceback.print_exc();failure=exc
   time.sleep(.2)
if __name__=='__main__':run()
