from s1tier97 import *
from s1spec93 import plan
from s1reset_runtime import PIN97
from collections import Counter
import gzip
p=Path('f9arena/phaseS1-12')
def audit():
    reg=read(p/'registry.json')
    assert [k for k,v in reg['profiles'].items() if v['class_id']==3]==['3.5']
    pool=read(p/'pool97.json')
    for b in (1,2):
        for r in plan(reg,b):
            c=Counter()
            for i in range(40):
                t=select(r,i,pool)
                c[t.get('missing',t['mode'])]+=1
                if t['mode']=='hard':assert t['score']>max(t['neutral'],0)
                if t['mode']=='weak':assert t['score']<min(t['neutral'],0)
            assert c==dict(self=20,close=12,weak=2,hard=6)
    for score in (-4,0,4):
        one={k:score for k in reg['profiles']}
        one.update({k+'#':4 for k in reg['profiles']})
        ts=[select(r,i,dict(stats={'only':one},version=1)) for i in range(40)]
        assert Counter(t.get('missing') for t in ts)=={None:32,'weak':2,'hard':6}
    arms={}
    for f in p.glob('Probe90w70x491003904*/result-0.json'):
        j=read(f)
        if j['binary']!=PIN97:continue
        assert read(f.parent/'retired.json')['pairs']==8 and read(f.parent/'closed.json')==dict(offline=True,reset=True)
        jobs=[];c=Counter();pet=set()
        for file in sorted(f.parent.glob('result-*.json')):
            a=read(file)
            validate(p,a,read(p/a['run']/'samples.json'))
            jobs.append((a['tier'],a['source'],a['row']))
            for z in read(p/a['run']/('pair-%d.json'%a['row']['seed'])):
                c['games']+=1;c['wins']+=z['outcome']==-1;c['timeout']+=z['outcome']==0
                with gzip.open(Path('pvp-cross-70')/a['batch']/f"fight{z['k']:04d}/trace.log.gz",'rt') as fp:
                    for l in fp:
                        if l.startswith('[ARBUILD97]'):
                            v=list(map(int,l.split()[1:]));assert v[:6]==[2,1,1,1,1,1] and v[-1]==70
                            pet.add(tuple(v[6:9]));c['build']+=1
                        if l.startswith('[MXEVENT] '):
                            t=l.split()
                            if t[3]=='303' and t[9] in ('27060','25012','19503','27018','14279','14280','3034'):c[t[9]+t[2]]+=1
        assert len(pet)==1 and c['games']==c['build']==16
        m=pet.pop();arms[m]=jobs
        print(m,dict(c))
    assert arms[(21864,1,0)]==arms[(20749,0,1)]
if __name__=='__main__':audit()
