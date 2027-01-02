"""Single writer. Promote individual seats after a complete matched comparison."""
from pathlib import Path
import sys,time,subprocess,msvcrt
from s1eval94 import p,reg,bank,draw,PIN,version
from s1weights93 import read,atomic,load_one,save,digest
from s1_world import snapshot
root=p/'by-spec'
base='U90v974xd117e1c989'
initial='U90v1014xf173259d59' if version=='94' else read(p/f'before{version}.json')['last']
state=root/f'champions{version}.json'
def pointer(name,key):
    folder=save(root,snapshot(p,name))
    row=load_one(folder,key)
    return dict(source=name,folder=folder.name,spec=key,sha=digest(row))
def result(name,key,block):
    a,b=bank(name),bank(base)
    d=p/(f'Eval{version}v%dx%db%d-focus-%s'%(a['version'],b['version'],block,key))
    plan=read(d/'plan.json')
    assert plan==dict(candidate=a,baseline=b,block=block,focus=key,binary=PIN,holdout=draw(block,key))
    out=[]
    for g in plan['holdout']:
        rows=read(d/('pair-%d.json'%g['index']))['legs']
        assert [x['native_swap'] for x in rows]==[0,1]
        for x in rows:
            assert x['candidate_snapshot']==a['digest'] and x['baseline_snapshot']==b['digest']
            assert x['weights_before']==x['weights_after'] and x['binary']==PIN and x['valid_native']
            assert x['seed']==g['seed'] and x['map']==g['map_id'] and x['candidate_seats']==[0]
            assert x['side_mapping_verified'] and x['candidate_composition']=='left'
            assert x['reason'] in ('win','timeout')
            out.append((x['reason']=='win' and x['side_to_composition'][x['native_winner']]=='left',x['reason']=='timeout',x['weights_before'][1:]))
    return out
def compare(old,new):
    assert len(old)==len(new)==1728 and all(x[2]==y[2] for x,y in zip(old,new))
    delta=[int(y[0])-int(x[0]) for x,y in zip(old,new)]
    pairs=[a+b for a,b in zip(delta[::2],delta[1::2])]
    gain=sum(pairs)
    se=((sum(v*v for v in pairs)-gain*gain/864)*864/863)**.5
    timeouts=sum(y[1]-x[1] for x,y in zip(old,new))
    return dict(promote=gain>2*se and timeouts<=0,extra_wins=gain,extra_timeouts=timeouts,se=se)
def main():
    assert __debug__
    lock=(root/'champion94.lock').open('a+b')
    lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    if not state.exists():
        atomic(state,dict(baseline=base,best={k:pointer(initial,k) for k in reg['profiles']},block=0,done={}))
    h=read(state)
    assert h['baseline']==base
    while not (root/f'STOP{version}').exists():
        if 'candidate' not in h:
            latest=read(root/'current.json')
            if latest['version']<=read(p/f'before{version}.json')['version']:time.sleep(15);continue
            h['candidate']=latest['source'];atomic(state,h)
        # Interleave specializations and maps, reusing verified receipts after restart.
        turn=h.get('turn',0)
        for key in sorted(h['best']):
            if key in h['done']:continue
            old=h['best'][key]['source'];new=h['candidate']
            for name in [old,new]:
                if (root/f'STOP{version}').exists():return
                dest=p/(f'Eval{version}v%dx%db%d-focus-%s'%(bank(name)['version'],bank(base)['version'],h['block'],key))
                i=(turn%3)*288+turn//3
                if not (dest/f'pair-{i}.json').exists():
                    mid=draw(h['block'],key)[i]['map_id']
                    subprocess.run([sys.executable,'-B','s1eval94.py',name,base,'--focus',key,'--block',str(h['block']),'--map',str(mid),'--limit','1'],check=True)
                    assert (dest/f'pair-{i}.json').exists()
            if turn<863:continue
            report=compare(*(result(n,key,h['block']) for n in (old,new)))
            if report['promote']:h['best'][key]=pointer(new,key)
            h['done'][key]=dict(report,control=old)
            atomic(state,h)
        if turn<863:
            h['turn']=turn+1
            atomic(state,h)
            continue
        h['turn']=0
        atomic(root/(f'cycle{version}-%d.json'%h['block']),h)
        del h['candidate']
        h.update(block=h['block']+1,done={});atomic(state,h)
if __name__=='__main__':main()
