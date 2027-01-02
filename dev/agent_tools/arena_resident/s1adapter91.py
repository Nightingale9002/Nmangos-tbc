"""Emit both sides' native samples. Only the coordinator updates the bank."""
from pathlib import Path
import sys,os
if not __debug__:raise RuntimeError('native guards required')
adapter87=Path('s1auto87_game.py').read_text()
split87=adapter87.index("if '--probe' in sys.argv:")
exec(adapter87[:split87])
assert 62<=worker<=70
if worker>=63:
 if worker==63:from s1worker63_auth import exclusive
 else:from s1extra_auth import exclusive
 held=exclusive()
 e(" exec(compile(block,'roster37'", """ assert block.count("with ns['admin']()")==1
 block=block.replace("with ns['admin']()", "from s1worker63_auth import db63;"+chr(10)+"with db63()")
 exec(compile(block,'roster37'""".replace('s1worker63_auth','s1extra_auth' if worker>63 else 's1worker63_auth'))
 e(" w.stage62=ns['stage']", """ def stage63(m,folder,script):
  assert m.name=='pvp-cross-63'
  script=script.replace("usr='nmr25_r1'","usr='nmr63_r1'").replace("base/'pvp-cross-62'","base/'pvp-cross-63'")
  assert 'nmx62_' not in script and 'pvp-cross-62' not in script and "usr='nmr63_r1'" in script
  return ns['stage'](m,folder,script)
 w.stage62=stage63""".replace("pvp-cross-63",f"pvp-cross-{worker}").replace("nmr63_r1",f"nmr{worker}_r1"))
assert "assert not series.learn" in s
s=s.replace("  assert not series.learn or all(series.model['profiles'][k]!=bank['profiles'][k]for k in series.learn)","  assert series.model is bank and len(series.used)==1 and len(contributions)==8")
s="from f9league42 import contributions\n"+s
league.contributions=[]
def capture(bank,samples,learn):
 assert len(samples)==8 and not league.contributions
 assert set(x[0]for x in samples)==set(learn)
 for key,weights,ticket in samples:league.check(weights)
 league.contributions.extend(samples)
 return bank
league.update=capture
if '--game' in sys.argv:
 name88=sys.argv[2]
 assert name88.isalnum() and not (root/name88).exists()
exec(adapter87[split87:])
if league.contributions:
 assert js(root/name88/'closed.json')==dict(offline=True,reset=True)
 publish(root/name88/'samples.json',league.contributions)
