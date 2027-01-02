"""Select an installed arena binary without changing the frozen auto87 baseline."""
import json
from f9files import r,sha
from s1tx_opening_guard import inspect_opening

BUILD = 'phaseS1-reset92'
PIN = 'f0c1f9461e68296ab9ae02f5291b1d1f4f1c2f9a14efe1080f8cfe725c5356f2'
def active_build():
    root = r / 'f9arena'
    marker = root / 'phaseS1-12' / 'reset92.enabled'
    name = BUILD if marker.exists() else 'phaseS1-auto87'
    folder = root / name
    info = json.loads((folder / 'status.json').read_bytes())
    if name == BUILD:
        if not (info['state'] == 'built' and info['binary'] == PIN == marker.read_text().strip()
                and (folder/'binary.sha').read_text().strip() == PIN == sha(folder/'arena.exe')):
            raise RuntimeError('reset92 artifact mismatch')
    return name, info['binary']

def strict_opening(expected, live):
    differences = inspect_opening(expected, live)
    if differences:
        raise ValueError(('opening snapshot mismatch', differences))
    return differences

def adapt(source, name):
    if name == 'phaseS1-auto87':
        return source
    marker = "w.folder=r/'f9arena/phaseS1-auto87'"
    guard = 'from s1tx_opening_guard import inspect_opening'
    if name != BUILD or source.count(marker)!=1 or source.count(guard)!=1:
        raise ValueError('unexpected arena adapter')
    return source.replace(marker, f"w.folder=r/'f9arena/{name}'").replace(
        guard, 'from s1reset_runtime import strict_opening as inspect_opening')
