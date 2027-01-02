"""Offline regression and paired native fixture audit."""
from s1champion94 import compare,draw,reg,read,p,PIN,base,initial,bank
from s1feedback94 import attribute
from pathlib import Path
from collections import Counter
import gzip,json

def test():
    a=[(False,False,[])]*1728
    b=[(True,False,[])]*1728
    assert compare(a,b)['promote'] and not compare(b,a)['promote'] and not compare(a,a)['promote']
    assert not compare(a,b[:-1]+[(False,True,[])])['promote']
    for key in reg['profiles']:
        rows=draw(0,key)
        assert len(rows)==864 and len(set(x['seed'] for x in rows))==864
        assert all(x['left_specs'][0]==key for x in rows)
    rr=[[50,0,[],[],11002,True,0,0],[550,1,[],[],11003,True,0,0]]
    lines=['[MXEVENT] 50 SPELL_CAST_START 301 301 0 303 303 0 1000 0 0 1500',
           '[MXEVENT] 550 SPELL_CAST_SUCCESS 302 600 1 304 304 0 1000 0 0 0',
           '[MXEVENT] 1550 SPELL_CAST_SUCCESS 301 301 0 303 303 0 1000 0 0 0',
           '[MXEVENT] 1750 SPELL_DAMAGE 301 301 0 303 303 0 1000 123 0 0']
    assert attribute(rr,lines[:2])[0]=={}
    assert attribute(rr,lines[:3])[0]=={(50,0):1}
    assert attribute(rr,lines)[0]=={(50,0):2}
    print('unit ok')

def audit():
    weights=read(p/'frozen94.json')['sha']
    for mid in [559,562,572]:
        seen={}
        for f in p.glob('Probe90w71x480000*/result-0.json'):
            j=read(f)
            if j['map']!=mid or j['source']!=weights:continue
            d=Path('pvp-cross-71')/j['batch']
            scores=[x for x in sorted(d.glob('fight*/score.json')) if read(x)['mode']=='train']
            new=j['binary']==PIN
            if len(scores)!=4 or (new and not all('cast94' in read(z) for z in scores)):continue
            assert read(f.parent/'closed.json')==dict(offline=True,reset=True)
            c=Counter()
            for z in scores:
                lines=gzip.open(z.parent/'trace.log.gz','rt').read().splitlines()
                rr=[json.loads(x[8:]) for x in lines if x.startswith('[ARACT] ')]
                c['noise']+=sum(any(y//10-100 in (2154,7267,6603) for y in x[3]) for x in rr)
                c['cancel']+=sum(x[4]==30 for x in rr)
                if new:
                    _,counts=attribute(rr,lines)
                    assert counts==read(z)['cast94'] and not c['noise']
                    c.update(counts)
                pending={}
                for l in lines:
                    if not l.startswith('[MXEVENT] '):continue
                    v=l.split();k=v[4],v[9]
                    if v[2]=='SPELL_CAST_START':
                        pending[k]=int(v[1])+int(v[12])+500;c['hard']+=1
                    if v[2]=='SPELL_CAST_SUCCESS' and int(v[1])<=pending.pop(k,-1):c['done']+=1
            seen[new]=(j['row'],[read(z)['seed'] for z in scores])
            print(mid,new,f.parent.name,dict(c))
        assert seen[True]==seen[False]
if __name__=='__main__':
    test()
    audit()
