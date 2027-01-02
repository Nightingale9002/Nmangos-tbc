"""Same paired 2v2 schedule for native training and blind evaluation."""
from collections import Counter,defaultdict
from itertools import combinations,permutations
from functools import lru_cache
import random
MAPS=(559,562,572)

def label(team):
    return "P"+'Y'.join(k.replace('.','X') for k in team)

def plan(reg,block,evaluation=False):
    if type(block)!=int or not 0<=block<100000:
        raise ValueError('bad block')
    catalog=tuple(sorted((k,p['class_id']) for k,p in reg['profiles'].items()))
    games=_games(catalog,block)
    rows=[]
    for i,(mid,a,b) in enumerate(games):
        row=dict(index=i,block=block,map_id=mid,left=label(a),right=label(b),
                 left_specs=list(a),right_specs=list(b),swaps=[False,True],
                 seed=(800000000 if evaluation else 500000000)+2048*block+32*i,
                 training_ms=300000)
        rows.append(row)
    return rows

@lru_cache(maxsize=8)
def _games(catalog,block):
    classes=dict(catalog)
    groups=defaultdict(list)
    for k,c in catalog:groups[c].append(k)
    if sorted(map(len,groups.values()))!=[1]*6+[2]*3:
        raise ValueError('expected 12 specs across 9 classes')
    rng=random.Random(block+93601)
    doubles=[v[:] for v in groups.values() if len(v)==2]
    singles=[v[0] for v in groups.values() if len(v)==1]
    rng.shuffle(singles)
    for v in doubles:rng.shuffle(v)
    rng.shuffle(doubles)
    # Put the three forbidden class mirrors in round zero, then reconnect
    # their six endpoints in a cycle. A final cross-group matching gives
    # every spec twelve teammates counting repeats.
    pairs=doubles+[singles[i:i+2] for i in range(0,6,2)]
    ring=[a for a,b in pairs]+[b for a,b in reversed(pairs)]
    rounds=[]
    for i in range(11):
        edges=list(zip(ring[:6],reversed(ring[6:])))
        if not i:edges[:3]=[(v[0],doubles[j-1][1]) for j,v in enumerate(doubles)]
        rounds.append(edges)
        ring.insert(1,ring.pop())
    rng.shuffle(singles)
    rounds.append(list(zip(sum(doubles,[]),singles)))
    @lru_cache(None)
    def partition(indices):
        group=[rounds[i] for i in indices]
        # Each side has two appearances per spec on each map, before swaps.
        options=[]
        for edges in group:
            opts=[]
            for a in combinations(edges,3):
                b=[e for e in edges if e not in a]
                rng.shuffle(b)
                for z in permutations(b):
                    if all(len({classes[k] for k in x+y})==4 for x,y in zip(a,z)):
                        opts.append((frozenset(sum(a,())),tuple(zip(a,z))))
                        break
            rng.shuffle(opts)
            options.append(opts)
        def arrange():
            last=dict(options[3])
            for x,a in options[0]:
                for y,b in options[1]:
                    for z,c in options[2]:
                        if x&y&z or len(x|y|z)!=12:continue
                        d=last.get(x^y^z)
                        if d:return a+b+c+d
        return arrange()
    def split(ids):
        if not ids:return ()
        for rest in combinations(ids[1:],3):
            selected=(ids[0],)+rest
            games=partition(tuple(sorted(selected)))
            if games:
                others=split(tuple(i for i in ids if i not in selected))
                if others is not None:return (games,)+others
        return None
    ids=list(range(12))
    rng.shuffle(ids)
    groups=split(tuple(ids))
    if not groups:raise ValueError('unbalanced draw')
    result=[]
    for turn in range(4):
        order=list(zip(MAPS,groups))
        rng.shuffle(order)
        for mid,games in order:
            result.extend((mid,a,b) for a,b in games[turn*3:turn*3+3])
    return tuple(result)

def bind(reg,row):
    teams={}
    for side in ('left','right'):
        team=row[side+'_specs']
        if len(team)!=2 or label(team)!=row[side]:raise ValueError('wrong team')
        teams[row[side]]=team
    if len({reg['profiles'][k]['class_id'] for k in row['left_specs']+row['right_specs']})!=4:
        raise ValueError('mixed fixture needs four distinct classes')
    return teams

def evaluate_seats(row,baseline,candidate,focus=None):
    if baseline['catalog']!=candidate['catalog']:raise ValueError('incompatible catalogs')
    keys=row['left_specs']+row['right_specs']
    if focus is not None and keys[0]!=focus:raise ValueError('focus must occupy first seat')
    return [(candidate if i<(1 if focus else 2) else baseline)['profiles'][k] for i,k in enumerate(keys)]


def specialty(reg,focus,block=0):
    """One frozen 8 x 36 x 3 draw. Native mirrors must have matching talents."""
    by=defaultdict(list)
    for k,v in sorted(reg['profiles'].items()):by[v['class_id']].append(k)
    own=reg['profiles'][focus]['class_id']
    if len(by)!=9 or not 0<=block<10000:raise ValueError('specialty block')
    order=sorted(by)
    choices=Counter()
    rows=[]
    for mid in MAPS:
        for partner in order:
            if partner==own:continue
            for enemy in combinations(order,2):
                taken={own:focus}
                for c in (partner,)+enemy:
                    if c in taken:continue
                    side='partner' if c==partner else 'opponent'
                    taken[c]=by[c][(block+choices[c,side])%len(by[c])]
                    choices[c,side]+=1
                a=[focus,taken[partner]]
                b=[taken[c]for c in enemy]
                i=len(rows)
                seed=710000000+block*12000+sorted(reg['profiles']).index(focus)*900+i
                rows.append(dict(index=i,block=block,focus=focus,map_id=mid,seed=seed,
                    left=label(a),right=label(b),left_specs=a,right_specs=b,swaps=[False,True]))
    return rows
