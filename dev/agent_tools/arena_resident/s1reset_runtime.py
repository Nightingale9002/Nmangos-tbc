"""Select an installed arena binary without changing the frozen auto87 baseline."""
import json
from f9files import r,sha
from s1tx_opening_guard import inspect_opening

BUILD = 'phaseS1-reset92'
PIN = 'f0c1f9461e68296ab9ae02f5291b1d1f4f1c2f9a14efe1080f8cfe725c5356f2'
BUILD94='phaseS1-reset94'
PIN94='8af419489fc90ca214b5020e9926cfcea50b62816114a3497eb265d1ff3cfb27'
def verify94():
    folder=r/'f9arena'/BUILD94
    info=json.loads((folder/'status.json').read_bytes())
    if not (info['state']=='built' and info['binary']==PIN94==(folder/'binary.sha').read_text().strip()==sha(folder/'arena.exe')):
        raise RuntimeError('reset94 artifact mismatch')
    return BUILD94,PIN94

BUILD96='phaseS1-reset96'
PIN96='6d79c9e0afbb1972ffadca4f9ed1abfbe64f869dad13b1675d55d484b68d7996'
def verify96():
    folder=r/'f9arena'/BUILD96
    info=json.loads((folder/'status.json').read_bytes())
    if not (info['state']=='built' and info['binary']==PIN96==(folder/'binary.sha').read_text().strip()==sha(folder/'arena.exe')):
        raise RuntimeError('reset96 artifact mismatch')
    return BUILD96,PIN96

BUILD97='phaseS1-reset97'
PIN97='f9a140d44a7d7da14c38dbfd16b1dbf880b668a0202fd4c7720fd4666dc7ae70'
def verify97():
    folder=r/'f9arena'/BUILD97
    info=json.loads((folder/'status.json').read_bytes())
    if not (info['state']=='built' and info['binary']==PIN97==(folder/'binary.sha').read_text().strip()==sha(folder/'arena.exe')):
        raise RuntimeError('reset97 artifact mismatch')
    return BUILD97,PIN97

def active_build():
    import os
    if os.getenv('S1_HUNTER97')=='1' and os.getenv('S1_WORKER')=='70':return verify97()
    marker=r/'f9arena/phaseS1-12/reset97.enabled'
    if marker.exists():
        if marker.read_text().strip()!=PIN97:raise RuntimeError('wrong reset97 marker')
        os.environ['S1_SCORPID97']='1'
        return verify97()
    marker=r/'f9arena/phaseS1-12/reset96.enabled'
    if marker.exists():
        if marker.read_text().strip()!=PIN96:raise RuntimeError('wrong reset96 marker')
        return verify96()
    if os.getenv('S1_PROBE96')=='joint' and os.getenv('S1_WORKER')=='70':return verify96()
    marker=r/'f9arena/phaseS1-12/reset94.enabled'
    if marker.exists():
        if marker.read_text().strip()!=PIN94:raise RuntimeError('wrong reset94 marker')
        return verify94()
    if os.getenv('S1_PROBE94')=='new' and os.getenv('S1_WORKER')=='71':return verify94()
    return legacy_build()

def legacy_build():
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

def adapt(source,name,training=True):
    if name in (BUILD96,BUILD97) and training:
        from s1joint96 import adapt96
        source=adapt96(source)
    if name==BUILD94 and training:
        from s1feedback94 import adapt94
        source=adapt94(source)
    if name == 'phaseS1-auto87':
        return source
    marker = "w.folder=r/'f9arena/phaseS1-auto87'"
    guard = 'from s1tx_opening_guard import inspect_opening'
    if name not in (BUILD,BUILD94,BUILD96,BUILD97) or source.count(marker)!=1 or source.count(guard)!=1:
        raise ValueError('unexpected arena adapter')
    return source.replace(marker, f"w.folder=r/'f9arena/{name}'").replace(
        guard, 'from s1reset_runtime import strict_opening as inspect_opening')
