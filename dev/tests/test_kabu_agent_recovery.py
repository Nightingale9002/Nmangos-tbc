"""Cleanup recovery must preserve combat outcomes and stay inside owned actors."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent_tools"))
from kabu_raidlib import recovery
from kabu_raidlib.runtime import GateError


def fixture(tmp_path, monkeypatch, online=None, combat=False):
    runtime=dict(pid=12,md5="abc",accounts=[100])
    initial=dict(result="TIMEOUT",mode="full25",pull_issued=True,
                 combat_observed=True,cleanup_pending="Actors still in combat")
    for name,value in {
        "runtime.json":runtime,"result.json":initial,"observer.json":dict(guid=1),
        "cleanup_receipt.json":[dict(guid=1),dict(guid=2)],
    }.items():
        (tmp_path/name).write_text(json.dumps(value))
    (tmp_path/"REPORT.md").write_text("Original result: TIMEOUT")
    actions=[]
    class DB:
        def read(self,db,sql,args=()):
            if "WHERE online=1" in sql:
                return online if online is not None else [dict(guid=2,name="Owned",account=100,map=530)]
            if "WHERE memberGuid=%s" in sql:return []
            if "peer.memberGuid" in sql:return [dict(memberGuid=2)]
            if "AND guid<>%s" in sql:
                return [dict(guid=2,name="Owned",account=100,online=bool(online is None or online),map=530)]
            assert "c.guid IN" in sql
            assert set(args)=={1,2}
            return [dict(guid=i,name=str(i),online=0,map=530,groupId=None) for i in args]
    class Attempt:
        def __init__(self,*args):
            self.db=DB()
            self.state=SimpleNamespace(row=lambda guid:dict(visible=True,combat=combat))
        def set_phase(self,*args):pass
        def login(self):actions.append("login")
        def chat(self,text):actions.append(text)
        def wait(self,predicate,*args):assert predicate()
        def pump(self,*args):pass
        def cleanup(self):actions.append("logout")
    monkeypatch.setattr(recovery,"Attempt",Attempt)
    monkeypatch.setattr(recovery,"begin_logs",lambda *args:None)
    monkeypatch.setattr(recovery,"finish_logs",lambda *args:None)
    return runtime,initial,actions


def test_recovery_preserves_timeout_and_only_commands_owned_bot(tmp_path,monkeypatch):
    runtime,initial,actions=fixture(tmp_path,monkeypatch)
    result=recovery.recover_cleanup({},runtime,tmp_path)
    assert result["result"]==initial["result"]=="TIMEOUT"
    assert result["pull_issued"] and result["cleanup_complete"]
    assert "cleanup_pending" not in result
    assert actions==["login",".summon Owned",".summon Owned",".bot cmd Owned leave",".bot remove Owned","logout"]
    before=json.loads(next(tmp_path.glob("cleanup_recovery_*/result_before_cleanup.json")).read_text())
    assert before==initial


def test_recovery_refuses_other_online_session(tmp_path,monkeypatch):
    runtime,initial,actions=fixture(tmp_path,monkeypatch,online=[dict(guid=999)])
    with pytest.raises(GateError,match="Another session"):
        recovery.recover_cleanup({},runtime,tmp_path)
    assert not actions
    assert json.loads((tmp_path/"result.json").read_text())==initial


def test_recovery_summons_offline_owned_actor_twice_before_leave(tmp_path,monkeypatch):
    runtime,_,actions=fixture(tmp_path,monkeypatch,online=[])
    result=recovery.recover_cleanup({},runtime,tmp_path)
    assert result["cleanup_complete"]
    assert actions==["login",".summon Owned",".summon Owned",".bot cmd Owned leave","logout"]


def test_recovery_refuses_changed_process(tmp_path,monkeypatch):
    runtime,_,actions=fixture(tmp_path,monkeypatch)
    with pytest.raises(GateError,match="original local server"):
        recovery.recover_cleanup({},dict(runtime,pid=99),tmp_path)
    assert not actions


def test_recovery_does_not_remove_combatant(tmp_path,monkeypatch):
    runtime,initial,actions=fixture(tmp_path,monkeypatch,combat=True)
    with pytest.raises(GateError,match="remains in combat"):
        recovery.recover_cleanup({},runtime,tmp_path)
    assert actions==["login",".summon Owned","logout"]
    assert json.loads((tmp_path/"result.json").read_text())==initial
