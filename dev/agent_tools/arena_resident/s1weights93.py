"""Sealed per-spec snapshots; no access to world or character databases."""
import hashlib,json,os,time,uuid
from pathlib import Path
def encode(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(x):return hashlib.sha256(encode(x)).hexdigest()
def read(f):return json.loads(f.read_bytes())
def atomic(path,value):
    part=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    part.write_bytes(encode(value))
    os.replace(part,path)
def save(root,model):
    key=digest(model)
    folder=root/('v%d-'%model['version']+key[:16])
    folder.mkdir(parents=True,exist_ok=True)
    if not (folder/'manifest.json').exists():
        files={}
        if len(model['profiles'])!=12 or model['profiles'].keys()!=model['trained'].keys():
            raise ValueError('unexpected catalog')
        for spec,weights in model['profiles'].items():
            parts=spec.split('.')
            if len(parts)!=2 or not all(x.isdecimal() for x in parts):raise ValueError('bad spec')
            row=dict(spec=spec,version=model['version'],catalog=model['catalog'],
                     trained=model['trained'][spec],weights=weights)
            atomic(folder/(spec+'.json'),row)
            files[spec]=digest(row)
        atomic(folder/'manifest.json',dict(sha=key,files=files,version=model['version'],catalog=model['catalog']))
    if digest(restore(folder))!=key:raise ValueError('inconsistent snapshot')
    return folder
def load_one(folder,spec):
    meta=read(folder/'manifest.json')
    expected=meta['files'][spec]
    row=read(folder/(spec+'.json'))
    if row['spec']!=spec or row['catalog']!=meta['catalog'] or row['version']!=meta['version'] or digest(row)!=expected:
        raise ValueError('wrong spec snapshot')
    return row
def restore(folder):
    meta=read(folder/'manifest.json')
    out=dict(version=meta['version'],catalog=meta['catalog'],profiles={},trained={})
    for spec in meta['files']:
        row=load_one(folder,spec)
        out['profiles'][spec]=row['weights']
        out['trained'][spec]=row['trained']
    if digest(out)!=meta['sha']:raise ValueError('bank digest mismatch')
    return out
def export(root):
    head=read(root/'central90.json')
    dest=root/'by-spec'
    cursor=dest/'current.json'
    prior=read(cursor) if cursor.exists() else None
    if prior and head['sha']==prior['sha']:return
    todo=[]
    name=head['last']
    while not prior or name!=prior['source']:
        d=root/name
        if read(d/'sealed.json')!={'sealed':True}:raise ValueError('not sealed')
        receipt=read(d/'accepted.json')
        todo.append((d,receipt['sha']))
        if not prior:break
        name=receipt['parent']
    for d,key in reversed(todo):
        model=read(d/read(d/'state.json')['model'])
        if digest(model)!=key or (d.name==head['last'] and key!=head['sha']):raise ValueError('wrong bank')
        f=save(dest,model)
        atomic(cursor,dict(folder=f.name,source=d.name,sha=key,version=model['version']))
        print('verified',f.name,flush=True)
if __name__=='__main__':
    import sys
    p=Path('f9arena/phaseS1-12')
    if '--watch' in sys.argv:
        import msvcrt
        lock=(p/'spec-export.lock').open('a+b')
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        while not (p/'SPEC-EXPORT-STOP').exists():
            try:export(p)
            except PermissionError:time.sleep(1)
            time.sleep(4)
    else:export(p)
