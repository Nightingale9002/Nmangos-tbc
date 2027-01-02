#!/usr/bin/env python3
"""Versioned PlayerBots data packages. No numbered SQL or implicit database fallback."""
import argparse, base64, datetime, decimal, gzip, hashlib, json, os, re, sys
from pathlib import Path
import pymysql

PREFIX = 'ai_playerbot_'
RUNTIME = {'ahbot','bot_profile','combat_sample','db_store','random_bots','item_info_cache',
           'equip_cache','rarity_cache','rnditem_cache','tele_cache','rpg_tele_cache',
           'jump_obs','lift_obs','priority_obs','pull_log','stats'}
SEEDS = {'names','guild_names','arena_team_names'}

def ident(name):
    if not re.fullmatch(r'[A-Za-z0-9_]+', name): raise ValueError('Invalid identifier: '+name)
    return '`'+name+'`'

def encode(v):
    if isinstance(v,bytes): return {'$bytes':base64.b64encode(v).decode('ascii')}
    if isinstance(v,(decimal.Decimal,datetime.datetime,datetime.date,datetime.timedelta)): return str(v)
    return v

def decode(v):
    return base64.b64decode(v['$bytes']) if isinstance(v,dict) and set(v)=={'$bytes'} else v

def canonical(rows):
    return sorted(json.dumps([encode(x) for x in r],ensure_ascii=False,separators=(',',':')) for r in rows)

def digest(rows):
    return hashlib.sha256(('\n'.join(canonical(rows))+'\n').encode()).hexdigest()

def query(c,sql,args=None):
    with c.cursor() as x: x.execute(sql,args); return x.fetchall()

def tables(c,db): return {r[0] for r in query(c,'SHOW TABLES FROM '+ident(db)) if r[0].startswith(PREFIX)}

def schema(c,db,t):
    ddl=query(c,f'SHOW CREATE TABLE {ident(db)}.{ident(t)}')[0][1]
    ddl=re.sub(r' AUTO_INCREMENT=\d+','',ddl)
    return ddl

def columns(c,db,t): return [r[0] for r in query(c,f'SHOW COLUMNS FROM {ident(db)}.{ident(t)}')]

def schema_compatible(c,db,t,e):
    actual=query(c,f'SHOW COLUMNS FROM {ident(db)}.{ident(t)}')
    expected=dict(re.findall(r'`([A-Za-z0-9_]+)`\s+([A-Za-z]+(?:\([^)]*\))?(?: unsigned)?(?: zerofill)?)',e['ddl']))
    def datatype(value):
        return re.sub(r'\b(tinyint|smallint|mediumint|int|bigint)\(\d+\)',r'\1',value.lower())
    if [r[0] for r in actual]!=e['columns']:return False
    for row in actual:
        if row[0] not in expected or datatype(row[1])!=datatype(expected[row[0]]):return False
        declaration=re.search(r'`'+re.escape(row[0])+r'`\s+'+re.escape(expected[row[0]])+r'([^,\n]*)',e['ddl'])
        if ('NO' if 'NOT NULL' in declaration[1] else 'YES')!=row[2]:return False
    primary=re.search(r'PRIMARY KEY\s*\(([^)]*)\)',e['ddl'])
    expected_key=re.findall(r'`([^`]+)`',primary[1]) if primary else []
    actual_key=[r[4] for r in sorted(query(c,f'SHOW INDEX FROM {ident(db)}.{ident(t)}'),key=lambda r:r[3]) if r[2]=='PRIMARY']
    return actual_key==expected_key

def scope(t,policy):
    # Public strategies are replaced wholesale; private (owner<>0) rows are preserved.
    return ' WHERE owner=0' if t==PREFIX+'custom_strategy' and policy=='replace' else ''

def selected(c,db,t,policy):
    rows=query(c,f'SELECT * FROM {ident(db)}.{ident(t)}'+scope(t,policy))
    # Strategy ids are environment-local surrogate keys; policy identity is name/owner/idx.
    if t==PREFIX+'custom_strategy':
        index=columns(c,db,t).index('id')
        rows=[tuple(0 if i==index else v for i,v in enumerate(r)) for r in rows]
    return rows

def count(c,db,t,policy):
    # An empty result set is zero rows, never a missing table; presence comes from tables().
    return query(c,f'SELECT COUNT(*) FROM {ident(db)}.{ident(t)}'+scope(t,policy))[0][0]

def write_gzip(path,rows):
    # mtime=0 makes package bytes deterministic.
    with path.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,filename='') as stream:
            for row in canonical(rows): stream.write((row+'\n').encode())

def read_gzip(path):
    with gzip.open(path,'rt',encoding='utf8') as f:
        return [tuple(decode(x) for x in json.loads(line)) for line in f]

def policy_for(table):
    suffix=table[len(PREFIX):]
    return 'preserve' if suffix in RUNTIME or suffix.endswith(('_log','_obs','_cache')) else 'seed' if suffix in SEEDS else 'replace'

def layout():
    path=Path(__file__).resolve().parent.parent/'cloud-data'/'layout.json'
    return json.loads(path.read_text(encoding='utf8'))['active']

def resolve_sources(c,world,characters):
    if world==characters: raise ValueError('World and characters must differ')
    plan={}
    for t,kind in layout().items():
        if kind not in ('public','world','characters'): raise ValueError(t)
        plan[t]=(characters,'characters') if kind=='characters' else (world,'world')
    for db in [world,characters]:
        expected={t for t,(src,_) in plan.items() if src==db}
        if db==characters: expected.add(PREFIX+'custom_strategy')
        actual={t for t in tables(c,db) if '_bak' not in t}
        if actual!=expected: raise ValueError(f'{db} inventory mismatch: {sorted(actual ^ expected)}')
    return plan

def export_package(c,out,world,characters,dry_run=False):
    plan=resolve_sources(c,world,characters)
    if not dry_run: out.mkdir(parents=True,exist_ok=True)
    manifest={'format':1,'target':'split','tables':{}}
    for t,(db,source) in sorted(plan.items()):
        policy=policy_for(t)
        entry={'ddl':schema(c,db,t),'columns':columns(c,db,t),'policy':policy,'source':source}
        rows=None
        if policy!='preserve':
            if dry_run:
                rows=count(c,db,t,policy)
            else:
                rows=selected(c,db,t,policy);file=t+'.jsonl.gz';write_gzip(out/file,rows)
                entry.update(file=file,rows=len(rows),sha256=digest(rows),file_sha256=hashlib.sha256((out/file).read_bytes()).hexdigest())
                rows=len(rows)
        manifest['tables'][t]=entry
        print('plan' if dry_run else 'export',t,policy,source,'schema only' if rows is None else rows,flush=True)
    if not dry_run: (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return manifest

def check_boss_rows(table, columns, rows, profiles, bindings):
    """Verify the references and action format consumed by the C++ readers."""
    for row in rows:
        item = dict(zip(columns, row))
        if not item['enabled']:
            continue
        if table == PREFIX + 'boss':
            if item['profile_id']:
                bindings.add(item['profile_id'])
            continue
        params = json.loads(item['params'])
        key = (table, item['kind'], item['map'], item['entry'], item['rule_key'])
        if not isinstance(params, dict):
            raise ValueError(f'Expected object for {key}')
        if table == PREFIX + 'boss_position' and item['kind'] == 'cone' and not item['map']:
            profiles.add(item['entry'])
        if table == PREFIX + 'boss_rule' and item['kind'] == 'trigger':
            match = re.fullmatch(r'boss_(common|[0-9]+)(?:_.+)?', params.get('name', ''))
            if not match or item['entry'] != (0 if match[1] == 'common' else int(match[1])):
                raise ValueError(f'Invalid trigger target for {key}')
            if not isinstance(params.get('idx'), int) or not params.get('condition') or not params.get('actions'):
                raise ValueError(f'Incomplete trigger for {key}')
            for action in params['actions']:
                if not action.get('name') or type(action.get('priority')) not in (int, float):
                    raise ValueError(f'Invalid trigger action for {key}')


def load_package(path):
    profiles, bindings = set(), set()
    m=json.loads((path/'manifest.json').read_text(encoding='utf8'))
    if m.get('format')!=1 or m.get('target') not in ('characters','split'): raise ValueError('Unsupported package')
    for t,e in m['tables'].items():
        ident(t)
        if not t.startswith(PREFIX) or '_bak' in t: raise ValueError('Non-bot table in package')
        if e['policy'] not in {'replace','preserve','seed'}: raise ValueError('Unknown policy')
        if 'file' in e:
            f=path/e['file']
            if f.name!=e['file'] or f.suffix!='.gz': raise ValueError('Invalid data path')
            if hashlib.sha256(f.read_bytes()).hexdigest()!=e['file_sha256']: raise ValueError('Corrupt file: '+t)
            rows=read_gzip(f)
            if len(rows)!=e['rows'] or digest(rows)!=e['sha256']: raise ValueError('Corrupt data: '+t)
            if any(len(r)!=len(e['columns']) for r in rows): raise ValueError('Wrong column count: '+t)
            if t == PREFIX + 'custom_strategy' and any(row[e['columns'].index('owner')] != 0 for row in rows):
                raise ValueError('Private rows in snapshot')
            if t in (PREFIX+'boss', PREFIX+'boss_rule', PREFIX+'boss_position', PREFIX+'boss_hazard'):
                check_boss_rows(t, e['columns'], rows, profiles, bindings)
    if bindings - profiles:
        raise ValueError('Missing active cone profiles: ' + str(sorted(bindings - profiles)))
    return m

def backup(c,db,t,out):
    # External backup, never *_bak_* tables in either live schema.
    out.mkdir(parents=True,exist_ok=True)
    ddl=schema(c,db,t);rows=query(c,f'SELECT * FROM {ident(db)}.{ident(t)}')
    stem=db+'.'+t
    if (out/(stem+'.schema.json')).exists() or (out/(stem+'.jsonl.gz')).exists():
        raise ValueError('Backup already exists; choose a new backup directory: '+str(out))
    (out/(stem+'.schema.json')).write_text(json.dumps({'ddl':ddl,'columns':columns(c,db,t),'rows':len(rows),'sha256':digest(rows)},ensure_ascii=False,indent=2),encoding='utf8')
    write_gzip(out/(stem+'.jsonl.gz'),rows)

def destinations(m,world,characters):
    if world==characters or m['target']!='split' or set(m['tables'])!=set(layout()):
        raise ValueError('Use the current split snapshot with separate databases')
    for t,kind in layout().items():
        e=m['tables'][t]
        expected='characters' if kind=='characters' else 'world'
        if e['source']!=expected or e['policy']!=policy_for(t):
            raise ValueError('Unexpected ownership or policy: '+t)
        if ('file' in e)!=(e['policy']!='preserve'):
            raise ValueError('Unexpected data scope: '+t)
        if kind=='public':
            yield characters,t,e,False
        yield (characters if kind=='characters' else world),t,e,True

def install(c,path,world,characters,apply):
    # Initialisation only. Never overwrite existing data, including live priorities.
    jobs=list(destinations(load_package(path),world,characters))
    if tables(c,world) or tables(c,characters):
        raise ValueError('Initial import requires both schemas free of bot tables')
    for db,t,e,include_rows in jobs:
        print('create',db,t)
        if not apply:continue
        ddl=e['ddl']
        if not ddl.startswith('CREATE TABLE '+ident(t)+' '):raise ValueError(t)
        query(c,ddl.replace(ident(t),ident(db)+'.'+ident(t),1))
        if not include_rows or 'file' not in e:continue
        rows=read_gzip(path/e['file'])
        cols=e['columns']
        if t==PREFIX+'custom_strategy':
            rows=[tuple(v for k,v in zip(cols,r) if k!='id') for r in rows]
            cols=[k for k in cols if k!='id']
        sql=f'INSERT INTO {ident(db)}.{ident(t)} ('+','.join(map(ident,cols))+') VALUES ('+','.join(['%s']*len(cols))+')'
        with c.cursor() as cur:
            for start in range(0,len(rows),500):cur.executemany(sql,rows[start:start+500])
    if apply:verify(c,path,world,characters)

def verify(c,path,world,characters):
    resolve_sources(c,world,characters)
    for db,t,e,include_rows in destinations(load_package(path),world,characters):
        if not schema_compatible(c,db,t,e):raise ValueError('Schema differs: '+db+'.'+t)
        if include_rows and e['policy']=='replace':
            if digest(selected(c,db,t,e['policy']))!=e['sha256']:raise ValueError('Content differs: '+t)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['export','check','import','verify'])
    p.add_argument('--package',type=Path,required=True)
    p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=3306)
    p.add_argument('--user',default='root');p.add_argument('--world',default='tbcmangos');p.add_argument('--characters',default='tbccharacters')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--dry-run',action='store_true',help='export only: print chosen source per table and write nothing')
    args=p.parse_args()
    if args.dry_run and args.action!='export': raise ValueError('--dry-run applies to export only')
    if args.action=='check':
        m=load_package(args.package);print('package valid:',len(m['tables']),'tables');return
    password=os.environ.get('PLAYERBOT_DB_PASSWORD')
    if password is None: raise ValueError('Set PLAYERBOT_DB_PASSWORD; never put a password on the command line')
    c=pymysql.connect(host=args.host,port=args.port,user=args.user,password=password,charset='utf8mb4',autocommit=True,read_timeout=120)
    try:
        if args.action=='export':export_package(c,args.package,args.world,args.characters,args.dry_run)
        elif args.action=='import':install(c,args.package,args.world,args.characters,args.apply)
        elif args.action=='verify':verify(c,args.package,args.world,args.characters)
    finally:c.close()
if __name__=='__main__':
    try:main()
    except Exception as error:print('ERROR:',error,file=sys.stderr);sys.exit(1)
