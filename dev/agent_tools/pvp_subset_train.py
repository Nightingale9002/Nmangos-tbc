"""Alternating best response over expert action lists. All combat is evaluated by pvp_duel."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False), encoding='utf8')


def candidates(expert):
    # Change a decision threshold or action priority, never item/spell parameters.
    choices = [expert]
    thresholds={'kite':[8,12,20,24], 'guard':[20,50,65], 'heal':[30,70],
                'throw':[5,8,12], 'ranged':[12,16,24], 'counter_stance':[5,10]}
    for index,row in enumerate(expert):
        for value in thresholds.get(row[0],[]):
            policy=[x.copy() for x in expert]
            policy[index][-1]=value
            if policy not in choices: choices.append(policy)
        if row[0] in ('throw','ranged','guard','snare'):
            choices.append(expert[:index]+expert[index+1:])
        if row[0]=='throw':
            policy=[x.copy() for x in expert]
            policy[index][2]=23737
            choices.append(policy)
    return choices


def train(args):
    if os.environ.get('COMPUTERNAME','').upper()!='Z7-RA5':
        raise RuntimeError('This job is assigned to Z7-RA5 only')
    exe,fixture,scenario = (p.resolve(strict=True) for p in (args.binary,args.fixture,args.scenario))
    out=args.output.resolve()
    out.mkdir(exist_ok=False)
    spec=json.loads(scenario.read_bytes())
    snap=json.loads(fixture.read_bytes())
    actors=snap['actors']
    if not snap.get('floor') or any(a['native']['engineering']<375 for a in actors):
        raise ValueError('Incomplete training fixture')
    for a,policy in zip(actors,spec['expert']):
        for action in policy:
            if action[0] not in ('heal','kite','chase','swing','chase_if_empty','cover') and action[2] not in (
                    a['actions']+a.get('stanceOptions',[])+a.get('reserveItems',[])):
                raise ValueError('Untrained action')
    pools=[candidates(p) for p in spec['expert']]
    keys=[a['guid'] for a in actors]
    state=dict(mode='subset-unvalidated',approved=False,host='Z7-RA5',tick_ms=50,
               hashes={p.name:digest(p) for p in (exe,fixture,scenario,Path(__file__))},
               pools=[len(x) for x in pools],rounds=0,simulation_seconds=0,history=[],evaluation=[])
    start=time.monotonic()
    def script(pair):
        # Preserve the fixed script's actor ordering.
        return dict(actors=spec['actors'],script=pools[1][pair[1]]+pools[0][pair[0]])
    def run(pair,seed,n,label=None):
        path=out/((label or 'candidate')+'.json')
        write(path,script(pair))
        argv=[exe,fixture,path,str(n),str(seed)]
        if label: argv.append(out/(label+'.csv'))
        p=subprocess.run(argv,capture_output=True,text=True,timeout=60,check=True)
        rows=[json.loads(line) for line in p.stdout.splitlines()]
        stats=rows.pop()
        if stats['mode']!='subset-unvalidated' or stats['completed']!=n or len(rows)!=n:
            raise ValueError('Incomplete episode batch')
        if any(q['seed']!=seed+i or q['winner_guid'] not in keys or q['ms']%50 for i,q in enumerate(rows)):
            raise ValueError('Malformed episode')
        state['rounds']+=n
        state['simulation_seconds']+=sum(q['ms'] for q in rows)/1000
        wins=[sum(x['winner_guid']==g for x in rows) for g in keys]
        return dict(pair=list(pair),seed=seed,n=n,wins=wins,
                    remaining=[sum(x['hp'][i] for x in rows) for i in range(2)])
    selected=[0,0]
    opponents=[[0],[0]]
    for epoch in range(2):
        for side in [0,1]:
            base=10000+(epoch*2+side)*5000
            scores=[]
            for index in range(len(pools[side])):
                matches=[]
                for opponent in opponents[1-side]:
                    pair=[index,opponent] if not side else [opponent,index]
                    matches.append(run(pair,base,384))
                wins=sum(m['wins'][side] for m in matches)
                margin=sum(m['remaining'][side]-m['remaining'][1-side] for m in matches)
                scores.append((wins,margin,-index))
            selected[side]=-max(scores)[2]
            if selected[side] not in opponents[side]: opponents[side].append(selected[side])
            state['history'].append(dict(epoch=epoch,side=side,seed=base,seeds=384,
                against=list(opponents[1-side]),selected=list(selected),scores=scores))
            write(out/'checkpoint.json',state)
            print('epoch',epoch,'actor',side,'strategy',selected,'rounds',state['rounds'],flush=True)
    state['training_rounds']=state['rounds']
    for label,pair in [('expert',[0,0]),('actor0',[selected[0],0]),('actor1',[0,selected[1]]),('joint',selected)]:
        result=run(pair,1000000,4096,label)
        result['label']=label
        state['evaluation'].append(result)
    state['wall_seconds']=time.monotonic()-start
    state['selected']=selected
    state['status']='candidate_only'
    write(out/'summary.json',state)
    print('candidate only',state['rounds'],round(state['wall_seconds'],2),[x['wins'] for x in state['evaluation']])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ('binary','fixture','scenario','output'):
        parser.add_argument(name,type=Path)
    train(parser.parse_args())
