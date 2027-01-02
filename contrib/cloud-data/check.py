"""Validate the snapshot and optionally assemble a new SQL file for an empty world DB."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / 'playerbot-data'))
import playerbot_data as pb


def read(name):
    return json.loads((root / name).read_text(encoding='utf8'))


sources = read('source.json')
manifest = pb.load_package(root / 'bots')
bots = manifest['tables']
checks = read('world/sha256.json')
expected = {t + '.sql.gz' for t, db in sources.items() if db == 'tbcmangos' and not t.startswith(pb.PREFIX)}
if set(checks) != expected or set(bots) != set(pb.layout()) or set(bots) != set(sources) - {f[:-7] for f in expected}:
    raise ValueError('Inventory mismatch')
for db, name, entry, include_rows in pb.destinations(manifest, 'tbcmangos', 'tbccharacters'):
    if include_rows and sources[name] != db:
        raise ValueError('Wrong source for ' + name)
archived = set(read('layout.json')['archived'])
if archived & set(bots):
    raise ValueError('Active table also listed as retired')
if set(read('offline/manifest.json')) - archived:
    raise ValueError('Unclassified offline data')
for table, entry in read('offline/manifest.json').items():
    data = root / 'offline' / entry['file']
    if hashlib.sha256(data.read_bytes()).hexdigest() != entry['file_sha256']:
        raise ValueError(table)
for name, digest in checks.items():
    raw = (root / 'world' / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(name)
    gzip.decompress(raw)
if len(sys.argv) == 2:
    with Path(sys.argv[1]).open('xb') as out:
        for name in sorted(checks):
            out.write(gzip.decompress((root / 'world' / name).read_bytes()))
print(f'Validated {len(checks)} world tables and {len(bots)} bot definitions')
