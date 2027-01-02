"""Dispatch repeated native sessions while settling only committed pairs."""
from collections import Counter
from s1spec93 import plan

N=32
def slot(block,index):
    return f'{block}-{index}'

def migrate(state):
    if 'spec93' not in state:
        state['spec93']=dict(start=state['version'],block=0,filled={},attempts={},completed=0)
        state['previous_rotation']={k:state[k] for k in ('epoch','done','ahead','progress')}
        state.update(epoch=0,done=[],ahead=[],progress={})
    return state

def count(items):
    return Counter(slot(x['epoch'],x['index']) for x in items if 'block' in x['row'])

def settle(state,items):
    q=state['spec93']
    for key,n in count(items).items():
        total=q['filled'].get(key,0)+n
        if total>N:raise ValueError('duplicate quota')
        q['filled'][key]=total
    while all(q['filled'].get(slot(q['block'],i))==N for i in range(36)):
        for i in range(36):
            k=slot(q['block'],i)
            q['filled'].pop(k)
            q['attempts'].pop(k)
        q['block']+=1
        q['completed']+=N
        state['epoch']=q['block']

def next_job(state,active,reg,excluded):
    q=state['spec93']
    pending=count(state['pending'])
    busy={slot(a.info['epoch'],a.info['index']) for a in active.values()}
    quarantine={tuple(x) for x in state['quarantined']}
    for b in (q['block'],q['block']+1):
        for row in plan(reg,b):
            i=row['index']
            key=slot(b,i)
            left=N-q['filled'].get(key,0)-pending[key]
            if left<=0 or key in busy or excluded(quarantine,row):continue
            offset=q['attempts'].get(key,0)
            if offset+left>4096:raise RuntimeError('seed range exhausted')
            # 36 disjoint ranges per draw, including replacements for expired pairs.
            seed=900000000+(36*b+i)*4096+offset
            if seed+left>2147483647:raise RuntimeError('new seed range required')
            return b,i,row,seed,left
