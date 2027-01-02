"""Stratify by archived opponents within the existing balanced map/roster schedule."""
from collections import Counter,defaultdict
from s1weights93 import read,atomic,digest
from s1_world import snapshot
from pathlib import Path

def pool(p,head):
    # Limit the rolling window. Count only seats that really used the named version.
    source=head['last'];stats=defaultdict(Counter)
    stop=read(p/'before96.json')['last']
    for _ in range(48):
        if source==stop:break
        receipt=read(p/source/'accepted.json')
        for j in receipt['jobs']:
            r=j['row']
            if j['previous']==stop:continue
            frozen=j.get('tier',{}).get('frozen')
            for z in read(p/j['run']/('pair-%d.json'%r['seed'])):
                assert z['source']==j['source']
                for side in (0,1):
                    name=j['tier']['archive'] if side==frozen else j['previous']
                    point=z['outcome']*(1-2*side)
                    for k in z['profiles'][2*side:2*side+2]:
                        stats[name][k]+=point
                        stats[name][k+'#']+=1
                        for opp in z['profiles'][2-2*side:4-2*side]:
                            stats[name][k+'/'+opp]+=point
        source=receipt['parent']
    if not stats:raise ValueError('no historical results')
    atomic(p/'pool97.json',dict(version=head['version'],stats=stats))

def select(row,seed,archive):
    # Rotate both the phase and the frozen side across lineups.
    n=seed%4096
    step=(n+7*row['index']+row['block'])%40
    if step%2==0:return dict(mode='self',frozen=None,rule=98)
    side=(step//2+step//20+row['index'])%2
    mode=('close','hard','close','close','hard','close','weak','close','hard','close')[step%20//2]
    teams=(row['left_specs'],row['right_specs'])
    ranks=[]
    for name,s in archive['stats'].items():
        a,b=teams[side]
        if not s.get(a+'#') or not s.get(b+'#'):continue
        n=s[a+'#']+s[b+'#']
        direct=sum(s.get(k+'/'+o,0) for k in (a,b) for o in teams[1-side])
        strength=(s.get(a,0)+s.get(b,0)+direct/2)/(n+12)
        ranks.append((strength,name,n))
    fallback=dict(mode='self',frozen=None,missing=mode,pool=archive['version'],rule=98)
    if not ranks:return fallback
    ranks.sort()
    mid=min(ranks,key=lambda r:(abs(r[0]),-r[2],r[1]))
    score,name,count={'hard':ranks[-1],'weak':ranks[0],'close':mid}[mode]
    # Tied or one-sided pools must not label the neutral candidate a stronger/weaker opponent.
    if mode=='hard' and score<=max(0,mid[0]):return fallback
    if mode=='weak' and score>=min(0,mid[0]):return fallback
    return dict(mode=mode,frozen=side,archive=name,score=score,count=count,
                pool=archive['version'],neutral=mid[0],rule=98)

def wrap(play,p,keys,plan):
    side=plan['frozen']
    if side is None:return play
    history=snapshot(p,plan['archive'])
    plan['sha']=digest(history)
    def run(seed,swap,w,level):
        actual=[history['profiles'][k] if i//2==side else w[i] for i,k in enumerate(keys)]
        row,after=play(seed,swap,actual,level)
        for i in range(side*2,side*2+2):
            assert actual[i]==history['profiles'][keys[i]]
            after[i]=actual[i]
        return row,after
    return run

def validate(p,job,samples):
    t=job.get('tier',{})
    f=t.get('frozen')
    if t.get('rule')==98:
        if (t['mode']=='self')!=(f is None):raise ValueError('tier side')
        if t['mode']=='hard' and t['score']<=max(0,t['neutral']):raise ValueError('hard score')
        if t['mode']=='weak' and t['score']>=min(0,t['neutral']):raise ValueError('weak score')
    if f is None:return job['row']
    assert f in (0,1) and t['mode'] in ('close','hard','weak')
    old=snapshot(p,t['archive'])
    assert digest(old)==t['sha']
    for k,w,ticket in samples:
        if ticket[2]//2==f:assert w==old['profiles'][k]
    return dict(job['row'],frozen_side=f)
if __name__=='__main__':
    p=Path('f9arena/phaseS1-12')
    pool(p,read(p/'central90.json'))
