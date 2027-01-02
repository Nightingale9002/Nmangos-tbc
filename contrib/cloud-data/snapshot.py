"""Read only from the local cloud replica. Publish only the reviewed table list."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re

import subprocess
import sys
import tempfile

import pymysql

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'playerbot-data'))
import playerbot_data as pb

WORLD = 'tbcmangos'
CHAR = 'tbccharacters'


def healthy(db):
    with db.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute('SHOW REPLICA STATUS')
        row = cur.fetchone()
        if not row or row['Replica_IO_Running'] != 'Yes' or row['Replica_SQL_Running'] != 'Yes' or row['Seconds_Behind_Source'] not in range(6):
            raise RuntimeError('Replica not caught up')


def snapshot(out):
    sources = json.loads((ROOT / 'source.json').read_text())
    password = os.environ['PLAYERBOT_DB_PASSWORD']
    with pymysql.connect(host='127.0.0.1', port=3307, user='root', password=password,
                         charset='utf8mb4', autocommit=True) as db:
        healthy(db)
        world = sorted(t for t in sources if not t.startswith(pb.PREFIX))
        bots = set(sources) - set(world)
        if any(sources[t] != WORLD for t in world) or any(sources[t] != CHAR for t in bots):
            raise ValueError('Update export routing before migrating tables')
        if pb.tables(db, CHAR) != bots or pb.tables(db, WORLD) - bots:
            raise ValueError('Review changed bot inventory')
        for t in world:
            pb.ident(t)
        cmd = [os.getenv('MYSQLDUMP', 'mysqldump'), '--no-defaults', '-h127.0.0.1', '-P3307',
               '-uroot', '--set-gtid-purged=OFF', '--single-transaction', '--skip-lock-tables',
               '--hex-blob', '--skip-dump-date', '--skip-triggers', '--default-character-set=utf8mb4',
               WORLD, *world]
        raw = out / 'dump.tmp'
        with raw.open('wb') as f:
            subprocess.run(cmd, stdout=f, env=dict(os.environ, MYSQL_PWD=password), check=True)
        data = raw.read_bytes()
        raw.unlink()
        chunks = re.split(rb'(?m)(?=^-- Table structure for table `)', data)
        header = chunks.pop(0)
        if len(chunks) != len(world) or b'-- Dump completed' not in chunks[-1]:
            raise ValueError('Incomplete world dump')
        folder = out / 'world'
        folder.mkdir()
        for name, chunk in zip(world, chunks):
            if not chunk.startswith(f'-- Table structure for table `{name}`'.encode()) or b'CREATE TABLE ' not in chunk:
                raise ValueError(name)
            with gzip.GzipFile(str(folder / (name + '.sql.gz')), 'wb', mtime=0) as f:
                f.write((header if name == world[0] else b'') + chunk)
        del data, chunks
        pb.query(db, 'START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        # Navigation marks can contain private player names and GUIDs.
        pb.RUNTIME.add('nav_trans')
        pb.export_package(db, out / 'bots', WORLD, CHAR)
        db.rollback()
        healthy(db)
    entries = pb.load_package(out / 'bots')['tables']
    if set(entries) != bots or any(e['source'] != 'characters' for e in entries.values()):
        raise ValueError('Unexpected bot source')
    checks = {}
    for f in sorted(out.glob('world/*.gz')):
        gzip.decompress(f.read_bytes())
        checks[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    (out / 'world' / 'sha256.json').write_text(json.dumps(checks, indent=2) + '\n')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=ROOT.parent.parent.parent / '_agent_tmp') as tmp:
        stage = Path(tmp)
        snapshot(stage)
        for folder in ('bots', 'world'):
            extra = {p.name for p in (ROOT / folder).glob('*')} - {p.name for p in (stage / folder).glob('*')}
            if extra:
                raise ValueError(f'Review obsolete files: {extra}')
        for f in stage.glob('*/*'):
            dest = ROOT / f.relative_to(stage)
            dest.parent.mkdir(exist_ok=True)
            if not dest.exists() or dest.read_bytes() != f.read_bytes():
                os.replace(f, dest)
