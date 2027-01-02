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
bots = pb.load_package(root / 'bots')['tables']
checks = read('world/sha256.json')
expected = {t + '.sql.gz' for t, db in sources.items() if db == 'tbcmangos'}
if set(checks) != expected or set(bots) != set(read('proposed.json')) or set(bots) != set(sources) - {f[:-7] for f in expected}:
    raise ValueError('Inventory mismatch')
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
