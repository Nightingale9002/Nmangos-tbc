"""Keep the native four-player world alive while its fixture is scheduled."""
import os,sys
from pathlib import Path
import s1adapter91 as base
if not __debug__:raise RuntimeError('native checks required')
assert sys.argv[1]=='--stream'
from s1reset_runtime import active_build,adapt
s=base.s
s=adapt(s,active_build()[0])
meta=base.js(base.root/(sys.argv[2]+'/dispatch.json'))
if 'block' in meta['row']:
 from s1spec93 import bind,plan
 row=meta['row']
 assert row==plan(base.reg,row['block'])[row['index']]
 assert sys.argv[3:5]==[row['left'],row['right']]
 overlay=bind(base.reg,row)
 assert not set(overlay).intersection(base.league.teams)
 base.league.teams={**base.league.teams,**overlay}
i=s.index('  for j in range(n):')
j=s.index(' finally:',i)
s=s[:i]+"""  from f9league42 import contributions
  from s1_minibatch import validate_pair
  from s1_world import snapshot
  schedule=js(d/'dispatch.json')
  assert schedule['seed']==seed and schedule['pairs']==n and schedule['worker']==int(os.environ['S1_WORKER'])
  assert schedule['row']['map_id']==int(os.environ['S1_MAP'])
  assert keys==tuple(schedule['row']['left_specs']+schedule['row']['right_specs']) or list(keys)==schedule['row']['left_specs']+schedule['row']['right_specs']
  pid=int((b/'server.pid').read_text())
  from s1tier97 import select,wrap
  tiers=(root/'tier97.enabled').exists() or (schedule['worker']==70 and os.getenv('S1_TIERS97')=='1')
  archive=js(root/'pool97.json') if tiers else None
  active=None
  for j in range(n):
   if any((root/f).exists() for f in ('MAPS-STOP','OVERNIGHT-STOP')) or (d/'STOP').exists() or free()<3.5:break
   started=time.time()
   h=js(root/schedule['head'])
   if active!=h['sha']:
    bank=snapshot(root,h['last'])
    assert digest(bank)==h['sha']
    active=h['sha']
   assert sv.poll() is None and not (b/'exit.json').exists() and int((b/'server.pid').read_text())==pid
   ticket=seed+j
   sub=root/(name+'p'+str(j))
   sub.mkdir()
   contributions.clear()
   series=Series(sub,registry,match,bank,policy)
   tier=select(schedule['row'],ticket,archive) if tiers else dict(mode='self',frozen=None)
   rows=series.pair(ticket,wrap(play,root,keys,tier))
   assert series.model is bank and series.used=={ticket} and sv.poll() is None
   validate_pair(dict(schedule['row'],seed=ticket),contributions)
   publish(sub/'samples.json',contributions)
   event=dict(tier=tier,run=sub.name,session=name,worker=schedule['worker'],port=schedule['port'],map=schedule['row']['map_id'],
              index=schedule['index'],epoch=schedule['epoch'],row=dict(schedule['row'],seed=ticket),previous=h['last'],
              source=active,start=started,completed=time.time(),samples=sha(sub/'samples.json'),pid=pid,
              batch=b.name,binary=sha(w.folder/'arena.exe') if not j else binary90)
   binary90=event['binary']
   publish(d/f'result-{j}.json',event)
   print('sample',name,pid,ticket,h['version'],round(time.time()-started,3),flush=True)
"""+s[j:]
# The resident sampler reads U90 policy checkpoints; only native session folders carry exit receipts.
s=s.replace("and (parent/'closed.json').exists()","and ((parent/'closed.json').exists() or (parent/'sealed.json').exists())")
s=s.replace(" d=root/name;d.mkdir(exist_ok=True)"," d=root/name;assert (d/'dispatch.json').exists()")
sys.argv.pop(1)
exec(compile(s,'resident90','exec'),{'__name__':'__main__'})
