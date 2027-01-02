"""A port lease lasts for the whole map and roster session."""
from contextlib import ExitStack
from pathlib import Path
import os,time,uuid,subprocess,sys
from f9files import r,js,sha
from f9meal23worker import publish,retry
from s1_port import lease
from s1tx_opening_guard import failure_scope
from s1_minibatch import validate_pair
from f9league42 import digest
p=r/'f9arena/phaseS1-12'
from s1reset_runtime import active_build
_,binary=active_build()
class Resident:
 def __init__(self,w,epoch,index,row,seed,count,head,test=False):
  self.stack=ExitStack()
  self.w=w;self.n=0;self.pid=None
  self.name=('Probe90' if test else 'S90')+f'w{w}x{seed}x'+uuid.uuid4().hex[:9]
  self.d=p/self.name
  self.d.mkdir()
  self.log=p/(self.name+'.log')
  self.batch=None
  try:
   port=self.stack.enter_context(lease(r/'f9arena/port-locks',w))
   fp=self.stack.enter_context(self.log.open('xb'))
   state=js(head)
   self.info=dict(run=self.name,worker=w,port=port,map=row['map_id'],index=index,epoch=epoch,row=row,
                  previous=state['last'],source=state['sha'],start=time.time(),seed=seed,pairs=count,head=head.name)
   publish(self.d/'dispatch.json',self.info)
   self.proc=subprocess.Popen([sys.executable,'-B','-u','s1roll90.py','--stream',self.name,row['left'],row['right'],str(count),str(seed),state['last'],'all'],
    stdin=subprocess.DEVNULL,stdout=fp,stderr=fp,env=dict(os.environ,S1_MAP=str(row['map_id']),S1_WORKER=str(w),S1_WORLD_PORT=str(port)),
    creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
   print('launch',self.name,port,row['map_id'],row['left'],row['right'],count,flush=True)
  except BaseException:
   self.stack.close();raise

 def read(self):
  f=self.d/f'result-{self.n}.json'
  if not f.is_file():return None
  a=retry(lambda:js(f));i=self.info;d=p/a['run'];seed=i['seed']+self.n
  assert a['session']==self.name and d.name==self.name+'p'+str(self.n) and d.parent==p
  assert self.n<i['pairs'] and a['binary']==binary and a['row']==dict(i['row'],seed=seed)
  assert all(a[k]==i[k]for k in ('worker','port','map','epoch','index'))
  if self.n==0:
   self.batch=r/f'pvp-cross-{self.w}'/a['batch']
   self.pid=a['pid']
   assert self.batch.parent==r/f'pvp-cross-{self.w}' and self.batch.name.startswith('batch-')
   assert int((self.batch/'server.pid').read_text())==self.pid
   assert js(self.d/'endpoint.json')==dict(worker=self.w,port=i['port'],map=i['map'])
   assert sha(self.d/'terrain.txt')==sha(p/f"mapref{i['map']}.txt")
   self.terrain=sha(self.d/'terrain.txt')
  assert self.pid==a['pid'] and self.batch.name==a['batch']
  st=js(d/'state.json')
  assert st['keys']==i['row']['left_specs']+i['row']['right_specs']
  assert st['initial']==st['sha']==a['source']==js(p/a['previous']/'state.json')['sha']
  assert st['seeds']==[seed] and sha(d/'samples.json')==a['samples']
  rows=js(d/f'pair-{seed}.json')
  assert [(z['seed'],z['swap'],z['source'],z['profiles'])for z in rows]==[(seed,k,a['source'],st['keys'])for k in (0,1)]
  validate_pair(a['row'],js(d/'samples.json'))
  self.n+=1
  return dict(a,terrain=self.terrain)

 def finish(self):
  assert self.proc.poll() is not None
  self.stack.close()
  assert js(self.d/'closed.json')==dict(offline=True,reset=True)
  if self.batch:
   exitdata=js(self.batch/'exit.json')
   assert exitdata['exit']==0 and exitdata['online']==[] and exitdata['binary']==binary
  scope=None
  if self.proc.returncode:
   t=self.info['row']
   scope=failure_scope(self.log.read_text(errors='replace'),js(self.d/'closed.json'),t['map_id'],t['left'],t['right'])
   # This is a wall-clock RPC failure, never an arena draw or a sample.
   if not scope and self.n and self.batch and self.log.read_text(errors='replace').rstrip().endswith('TimeoutError: mailbox: no final reply'):
    publish(self.d/'interrupted.json',dict(reason='mailbox',pairs=self.n,retry=self.info['seed']+self.n))
    print('interrupted',self.name,self.n,flush=True)
    return None
   if not scope:raise RuntimeError(('inspect session',self.name))
  receipt=dict(pid=self.pid,pairs=self.n,scope=scope,elapsed=time.time()-self.info['start'])
  publish(self.d/'retired.json',receipt)
  print('retired',self.name,receipt,flush=True)
  return scope

if __name__=='__main__':
 from s1central89 import fixtures
 head=p/'probe90.json'
 assert not head.exists()
 publish(head,js(p/'central89.json'))
 row=next(t for t in fixtures(10) if t['left']=='RM' and t['map_id']==559)
 q=Resident(63,10,0,row,270000001,4,head,True)
 while True:
  ended=q.proc.poll() is not None
  while (a:=q.read()):print(a['pid'],a['row']['seed'],a['source'][:10],flush=True)
  if ended:break
  time.sleep(.3)
 assert q.finish() is None and q.n==4
 print('PASS',flush=True)
