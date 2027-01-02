"""Run paired evaluation on isolated worker 70; never publish learner updates."""
import argparse,os,sys,time,subprocess
from pathlib import Path
from s1_port import lease
from s1spec93 import plan,evaluate_seats,specialty,label
from s1weights93 import atomic,read,digest
from s1reset_runtime import legacy_build as active_build,BUILD,PIN
from s1_world import snapshot

p=Path('f9arena/phaseS1-12')
reg=read(p/'registry.json')
def bank(name):
    model=snapshot(p,name)
    return dict(directory=name,version=model['version'],digest=digest(model),
                weight_file=read(p/name/'state.json')['model'],catalog=model['catalog'])

def adapter():
    src=Path('s1benchmark68.py').read_text(encoding='utf8')
    def edit(a,b):
        nonlocal src
        if src.count(a)!=1:raise RuntimeError(a)
        src=src.replace(a,b)
    edit('base.worker==68','base.worker==70')
    edit('s=base.s',"""from s1reset_runtime import adapt
s=adapt(base.s,BUILD)
cfg=base.js(base.root/os.environ['BENCH_JOB']/'plan.json')
entry=cfg['holdout'][int(os.environ['BENCH_INDEX'])]
assert entry==draw(cfg['block'],cfg.get('focus'))[entry['index']]
base.league.teams={**base.league.teams,**{entry[t]:entry[t+'_specs'] for t in ('left','right')}}""")
    edit("candidate_composition=side,map=", "candidate_composition=side,focus=group.get('focus'),candidate_seats=([0] if group.get('focus') else [0,1]),map=")
    edit('nmx68_actors','nmx70_actors')
    edit('pvp-cross-68','pvp-cross-70')
    edit('assert n==4 and seed','assert n==2 and seed')
    edit("   params=[models[who[i//2]]['profiles'][k] for i,k in enumerate(keys)]",
         "   from s1spec93 import evaluate_seats\\n   params=evaluate_seats(group,models['baseline'],models['candidate'],group.get('focus'))")
    return compile(src,'evaluation93','exec')

def draw(block,focus=None):
    rows=specialty(reg,focus,block) if focus else plan(reg,block,True)
    return [dict(x,legs=[dict(native_swap=i,candidate_composition='left') for i in (0,1)])
            for x in rows]

def run(args):
    if args.limit<0:raise ValueError('invalid limit')
    cfg=dict(baseline=bank(args.baseline),candidate=bank(args.candidate),
             block=args.block,focus=args.focus,holdout=draw(args.block,args.focus),binary=PIN)
    if cfg['baseline']['digest']==cfg['candidate']['digest']:raise ValueError('identical policies')
    dest=p/('Eval93v%dx%db%d'%(cfg['candidate']['version'],cfg['baseline']['version'],args.block))
    if args.focus:dest=dest.with_name(dest.name+'-focus-'+args.focus)
    dest.mkdir(exist_ok=True)
    f=dest/'plan.json'
    if f.exists():
        previous=read(f)
        previous.setdefault('focus',None)
        if previous!=cfg:raise ValueError('frozen plan changed')

    if not f.exists():atomic(f,cfg)
    if args.limit==0:
        print(f)
        return
    models=[snapshot(p,name) for name in (args.baseline,args.candidate)]
    with lease(p.parent/'port-locks',70) as port:
        made=0
        for i,g in enumerate(cfg['holdout']):
            if args.map and g['map_id']!=args.map:continue
            result=dest/f'pair-{i}.json'
            if result.exists():continue
            run='Eval93x'+str(time.time_ns())
            env=dict(os.environ,S1_WORKER='70',S1_WORLD_PORT=str(port),S1_MAP=str(g['map_id']),
                     BENCH_JOB=dest.name,BENCH_INDEX=str(i))
            with (dest/(run+'.log')).open('xb') as log:
                subprocess.run([sys.executable,'-B','-u',__file__,'--benchmark',run,g['left'],g['right'],
                    '2',str(g['seed']),args.candidate,'eval'],env=env,check=True,stdout=log,stderr=log,
                    creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS|subprocess.CREATE_NO_WINDOW)
            d=p/run
            assert read(d/'closed.json')==dict(offline=True,reset=True)
            rows=read(d/'benchmark-legs.json')
            assert [x['native_swap']for x in rows]==[0,1]
            seats=[digest(x) for x in evaluate_seats(g,*models,focus=args.focus)]
            for x in rows:
                assert x['binary']==PIN and x['map']==g['map_id'] and x['seed']==g['seed']
                assert x['weights_before']==x['weights_after']==seats and x['valid_native']
            atomic(result,dict(session=run,legs=rows))
            made+=1
            print('verified',i,run,flush=True)
            if made==args.limit:break

if __name__=='__main__':
    if not __debug__ or active_build()!=(BUILD,PIN):raise RuntimeError('verified reset92 required')
    if sys.argv[1:2]==['--benchmark']:exec(adapter())
    else:
        parser=argparse.ArgumentParser()
        parser.add_argument('candidate')
        parser.add_argument('baseline')
        parser.add_argument('--block',type=int,default=0)
        parser.add_argument('--focus',choices=sorted(reg['profiles']))
        parser.add_argument('--map',type=int,choices=[559,562,572])
        parser.add_argument('--limit',type=int,default=0)
        run(parser.parse_args())
