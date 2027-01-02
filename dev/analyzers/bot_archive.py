"""Read archived public bot inputs without requiring retired server tables."""
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / 'contrib/cloud-data/offline'


def rows(name):
    meta = json.loads((ROOT / 'manifest.json').read_text(encoding='utf8'))['ai_playerbot_' + name]
    path = ROOT / meta['file']
    if hashlib.sha256(path.read_bytes()).hexdigest() != meta['file_sha256']:
        raise ValueError('Archive checksum failed: ' + name)
    with gzip.open(path, 'rt', encoding='utf8') as stream:
        for line in stream:
            yield dict(zip(meta['columns'], json.loads(line)))


def spawn_maps():
    result = {}
    for row in rows('boss_spawn'):
        result.setdefault(row['entry'], set()).add(row['map'])
    return result


def route_orders():
    result = {}
    for row in rows('dungeon_route'):
        if row['ord'] > 0:
            result.setdefault(row['map'], set()).add(row['ord'])
    return {m: sorted(values) for m, values in result.items()}
