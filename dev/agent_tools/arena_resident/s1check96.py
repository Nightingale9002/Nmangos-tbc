"""Verify actual host traces of paired 500 ms vs joint 200 ms decisions."""
from collections import Counter
from pathlib import Path
import json,gzip
from s1joint96 import frames,attribute
from s1reset_runtime import PIN94,PIN96
from s1weights93 import read

p=Path('f9arena/phaseS1-12')
def game(f,new):
    score=read(f)
    assert score['mode']=='train'
    lines=gzip.open(f.parent/'trace.log.gz','rt').read().splitlines()
    rr=[json.loads(x[8:]) for x in lines if x.startswith(('[ARACT] ','[ARKEY] '))]
    c=Counter(games=1,ms=score['ms'],wall=score['wall'])
    pending={};prev={}
    if new:
        action,motion=frames(rr)
        stats=attribute(rr,lines)[1]
        assert score['cast94']==dict(stats,frames=len(action),joint=len(motion))
        c['joint']=len(motion)
        assert motion
    for e in rr:
        t,i,x,_,key=e[:5]
        if len(e)>6:
            c['decisions']+=1
            if i in prev:c['gap'+str(t-prev[i])]+=1
            prev[i]=t
            if key==30:c['cancel']+=1
            if new and (t,i) in motion:
                assert key==action[t,i] and key!=30
        elif new:
            assert (t,i) in motion
            if key<210:
                assert abs(x[3]*x[3]+x[4]*x[4]-1)<1e-4
            else:assert x[5]==float(action[t,i]>=1010)
    for l in lines:
        if not l.startswith('[MXEVENT] '):continue
        v=l.split();k=v[4],v[9]
        if v[2]=='SPELL_CAST_START':
            pending[k]=int(v[1])+int(v[12])+500;c['hard']+=1
        if v[2]=='SPELL_CAST_SUCCESS' and int(v[1])<=pending.pop(k,-1):c['done']+=1
    assert c['gap200' if new else 'gap500']>0
    return c

def audit():
    totals={False:Counter(),True:Counter()}
    for mid in (559,562,572):
        seen={}
        for f in sorted(p.glob('Probe90w70x490000*/result-0.json'),key=lambda x:read(x)['start']):
            j=read(f)
            if j['map']!=mid:continue
            assert j['binary'] in (PIN94,PIN96)
            assert j['source']==read(p/'frozen96.json')['sha']
            assert read(f.parent/'closed.json')==dict(offline=True,reset=True)
            if not (f.parent/'retired.json').exists():continue
            new=j['binary']==PIN96
            if new in seen:
                assert seen[new]==j['row']
                continue
            b=Path('pvp-cross-70')/j['batch']
            assert read(b/'exit.json')['online']==[]
            for idx in (2,3):totals[new].update(game(b/f'fight{idx:04d}/score.json',new))
            seen[new]=j['row']
        assert seen[True]==seen[False]
    for k,c in totals.items():
        assert c['games']==6
        print(k,dict(c))
if __name__=='__main__':audit()
