"""Cleanup must gather twice outdoors before leave and logout."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent_tools"))
from kabu_raidlib.runner import Attempt

@pytest.mark.parametrize("count",[0,3,25])
def test_outdoor_twice_before_leave(tmp_path,count):
 a=Attempt(dict(mysql={}),dict(accounts=[100]),tmp_path,"full25")
 a.observer=1;rows=[dict(guid=1,name="Observer")]+[dict(guid=i+2,name="Owned"+str(i)) for i in range(count)]
 a.roster=list(rows);a.bot_roster=rows[1:];actions=[]
 a.group=lambda:list(rows)
 a.state=SimpleNamespace(row=lambda guid:dict(visible=True,combat=False))
 a.pump=lambda *args:None
 a.wait=lambda predicate,*args:predicate() or pytest.fail("readiness rejected")
 a.client=SimpleNamespace(sock=True,position=(530,-1863.7,5430,-9.7),send=lambda name,*args:actions.append(name),close=lambda:actions.append("logout"))
 def chat(text):
  actions.append(text)
  if text==".bot cmd * leave":rows.clear()
 a.chat=chat
 def teleport(x,y,z,map_id,*,cleanup=False):
  assert cleanup and map_id==530;actions.append("outside")
 a.teleport=teleport
 (tmp_path/"pull_once.json").write_text("{}")
 a.cleanup()
 assert "cleanup_pending" not in a.result
 leave=actions.index(".bot cmd * leave")
 assert actions.index("outside")<leave<actions.index(".bot remove *")<actions.index("logout")
 summons=[x for x in actions[:leave] if x.startswith(".summon ")]
 expected=[".summon Owned"+str(i) for i in range(count)]
 assert summons==expected+expected
 receipt=json.loads((tmp_path/"cleanup_outdoor_summons.json").read_text())
 assert [r["number"] for r in receipt]==[1,2]
 assert all(len(r["members"])==count and r["world"][0]==530 for r in receipt)
