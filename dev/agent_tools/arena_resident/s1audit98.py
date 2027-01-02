"""Report only accepted paired samples. Count historical matches from the live side."""
from s1tier97 import *
from s1reset_runtime import PIN97
p=Path('f9arena/phaseS1-12')
def report():
    h=read(p/'central90.json')
    cur=h['last']
    stats=defaultdict(Counter)
    requested=Counter();migrated=Counter()
    while cur!=read(p/'before97.json')['last']:
        a=read(p/cur/'accepted.json')
        c=Counter()
        for j in a['jobs']:
            t=j.get('tier',{});side=t.get('frozen')
            r=j['row']
            for i,k in enumerate(r['left_specs']+r['right_specs']):
                if i//2!=side:c[k]+=2
            if j['binary']!=PIN97:continue
            requested[t.get('missing',t['mode'])]+=1
            if t.get('rule')==98:
                migrated[t['mode']]+=1
                if t['mode']=='hard':assert t['score']>max(t['neutral'],0)
                if t['mode']=='weak':assert t['score']<min(t['neutral'],0)
            z=stats[t['mode']]
            z['pairs']+=1
            z['missing']+=int('missing' in t)
            if side is not None:
                z['score']+=t['score']
                z['wrong_sign']+=int((t['mode']=='weak' and t['score']>=0) or (t['mode']=='hard' and t['score']<=0))
                z['frozen']+=4
                z['left']+=int(side==0)
            for x in read(p/j['run']/('pair-%d.json'%r['seed'])):
                z['timeout']+=int(not x['outcome'])
                if side is not None:z['wins']+=int(x['outcome']==(1 if side else -1))
        before=snapshot(p,a['parent'])
        after=snapshot(p,cur)
        assert all(after['trained'][k]-before['trained'][k]==c[k] for k in before['profiles'])
        cur=a['parent']
    print(h['version'],h['quarantined'],read(p/'pool97.json')['version'])
    print('requested',requested,'rule98',migrated)
    for mode,z in stats.items():print(mode,dict(z))
if __name__=='__main__':report()
