"""Offline gate/decoder/one-pull tests. No WSL, database or game connection."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

import pytest

TOOLS=Path(__file__).resolve().parents[1]/"agent_tools"
sys.path.insert(0,str(TOOLS))
from kabu_raidlib import runtime
from kabu_raidlib.runner import Attempt, active_trash_spawns, classify_fill, member_problems
from kabu_raidlib.runtime import GateError, load_config
from kabu_raidlib.state import State, entry
from kabu_raidlib.transport import Client

spec=importlib.util.spec_from_file_location("kabu_raid_cli",TOOLS/"kabu_raid.py")
cli=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def test_group_cleanup_restarts_with_windows_metadata(tmp_path,monkeypatch):
    from contextlib import nullcontext
    from kabu_raidlib import group_cleanup as cleanup
    process=dict(pid=123,md5="abc",root="/root/local",binary="/root/build/mangosd")
    runtime=dict(**process,accounts=[7],log_paths=[r"D:\Game\cmangos\_agent_tmp\console.log"])
    current=dict(runtime,pid=124)
    saved=dict(args=[process["binary"]],cwd=process["root"],audit_env={})
    seen=[]
    def call(code,*args):
        if code==cleanup.STOP:
            assert json.loads(args[0])==process
            seen.append("stop")
            return json.dumps(saved)
        if code==cleanup.PIDS:return "[]"
        if code==cleanup.START:
            assert json.loads(args[0])==process and json.loads(args[1])==saved
            seen.append("start")
            return json.dumps(dict(pid=124,console="/root/local/console.fifo"))
        assert code==cleanup.PROBE
        return json.dumps(dict(pids=["124"],ready=True))
    checks=iter([True,False])
    monkeypatch.setattr(cleanup,"has_bot_groups",lambda *a:next(checks))
    monkeypatch.setattr(cleanup,"Database",lambda cfg:SimpleNamespace(read=lambda *a:[]))
    monkeypatch.setattr(cleanup,"cleanup_lock",nullcontext)
    monkeypatch.setattr(cleanup,"clean_offline_groups",lambda *a:dict(committed=True))
    monkeypatch.setattr(cleanup,"wsl",call)
    monkeypatch.setattr(cleanup,"wsl_output_path",lambda path:"/mnt/d/receipt")
    monkeypatch.setattr(cleanup,"preflight",lambda *a:current)
    assert cleanup.prepare_bot_groups({},runtime,tmp_path,lambda s:None)==current
    assert seen==["stop","start"]
    assert json.loads((tmp_path/"group_cleanup_runtime.json").read_text())["ready"]


def packed(guid):
    mask=0
    body=bytearray()
    for i in range(8):
        byte=(guid>>(8*i))&255
        if byte:
            mask|=1<<i
            body.append(byte)
    return bytes([mask])+body


def update(guid,fields,create=False):
    n=max(fields)//32+1 if fields else 1
    mask=bytearray(n*4)
    for i in fields:
        mask[i//8]|=1<<(i%8)
    values=b"".join(struct.pack("<I",fields[i]) for i in sorted(fields))
    header=bytes([2 if create else 0])+packed(guid)
    if create:
        header+=b"\x03\x40"+struct.pack("<ffff",0,0,0,0)
    return struct.pack("<IB",1,0)+header+bytes([n])+mask+values


def test_create_resets_omitted_zero_health():
    s=State()
    s.feed("SMSG_UPDATE_OBJECT",update(12,{22:100,28:100,34:70},True),1)
    assert s.row(12)["hp"]==100
    s.feed("SMSG_UPDATE_OBJECT",update(12,{28:100,34:70},True),2)
    assert not s.errors
    assert s.row(12)["hp"]==0
    assert s.row(12)["dead"]


def trash_conditions():
    trash=[dict(guid=i,id=19389 if i%3==0 else 0) for i in range(1,13)]
    groups=[dict(Guid=i,Id=i,WorldState=1 if i<=3 else 2,WorldStateExpression=0) for i in range(1,13)]
    conditions={i:dict(type=42,value1=variable,value2=1,value3=0,value4=0,flags=0)
                for i,variable in [(1,2778),(2,4804)]}
    return trash,groups,conditions


@pytest.mark.parametrize("maulgar,expected",[(0,12),(1,9)])
def test_active_trash_uses_observed_native_spawn_conditions(maulgar,expected):
    trash,groups,conditions=trash_conditions()
    active,inactive=active_trash_spawns(trash,groups,conditions,{2778:maulgar,4804:0})
    assert len(active)==expected
    assert {r["guid"] for r in active+inactive}==set(range(1,13))
    assert len(inactive)==12-expected


@pytest.mark.parametrize("problem",["missing_worldstate","missing_condition","unknown_type","unknown_operation","expression","flags","missing_group","duplicate_group"])
def test_active_trash_refuses_unknown_condition_evidence(problem):
    trash,groups,conditions=trash_conditions()
    values={2778:1,4804:0}
    if problem=="missing_worldstate":values.pop(2778)
    if problem=="missing_condition":conditions.pop(1)
    if problem=="unknown_type":conditions[1]["type"]=43
    if problem=="unknown_operation":conditions[1]["value2"]=2
    if problem=="expression":groups[0]["WorldStateExpression"]=7
    if problem=="flags":conditions[1]["flags"]=1
    if problem=="missing_group":groups.pop(0)
    if problem=="duplicate_group":groups.append(groups[0])
    with pytest.raises(GateError):active_trash_spawns(trash,groups,conditions,values)


def test_active_trash_requires_live_read_reply_and_saves_evidence(tmp_path):
    a=attempt(tmp_path)
    trash,groups,conditions=trash_conditions()
    a.current_instance=7
    a.runtime["pid"]=18923
    a.db=SimpleNamespace(read=lambda database,sql,*args:groups if "spawn_group_spawn" in sql else
                         [dict(condition_entry=i,**r) for i,r in conditions.items()])
    a.chats=[(1,"Id: 2778 Val: 0")]
    commands=[]
    def command(text):
        commands.append(text)
        a.chats.append((2,"Id: 2778 Val: 1\nName:Maulgar\nId: 4804 Val: 0\nName:Gruul"))
    a.chat=command
    active,inactive=a.active_trash(trash)
    assert commands==[".worldstate variables"]
    assert len(active)==9 and len(inactive)==3
    evidence=json.loads((tmp_path/"active_trash_manifest.json").read_text())
    assert evidence["worldstates"]=={"2778":1,"4804":0} and evidence["instance"]==7


def test_active_trash_rejects_stale_worldstate_reply(tmp_path):
    a=attempt(tmp_path)
    trash,groups,conditions=trash_conditions()
    a.current_instance=7
    a.db=SimpleNamespace(read=lambda database,sql,*args:groups if "spawn_group_spawn" in sql else
                         [dict(condition_entry=i,**r) for i,r in conditions.items()])
    a.chats=[(1,"Id: 2778 Val: 1\nId: 4804 Val: 0")]
    a.chat=lambda text:None
    def wait(predicate,*args):
        assert predicate() is None
        raise GateError("No fresh native worldstate reply")
    a.wait=wait
    with pytest.raises(GateError):a.active_trash(trash)
    assert not (tmp_path/"active_trash_manifest.json").exists()


@pytest.mark.parametrize("inactive_corpses",[0,3])
def test_clear_sweeps_inactive_locations_and_checks_all_active_respawns(tmp_path,monkeypatch,inactive_corpses):
    from kabu_raidlib import runner
    class ClearanceComplete(Exception):pass
    a=attempt(tmp_path)
    a.runtime.update(pid=18923,md5="test")
    a.instance=lambda:dict(id=7)
    trash=[dict(guid=i,id=19389,position_x=i,position_y=0,position_z=0) for i in range(1,13)]
    a.manifest=lambda:([],trash)
    a.active_trash=lambda rows:(rows[3:],rows[:3])
    visited=[]
    a.teleport=lambda x,y,z:visited.append(x)
    a.chat=lambda text:None
    def phase(name):
        if name=="native_prerequisite":raise ClearanceComplete()
    a.set_phase=phase
    ledger=[]
    a.db=SimpleNamespace(read=lambda database,sql,args:ledger.append(args) or
        [dict(guid=i,respawntime=10**12) for i in range(4,13)])
    for i in list(range(4,13))+list(range(1,inactive_corpses+1)):
        guid=0xF130000000000000|(19389<<24)|i
        a.state.feed("SMSG_UPDATE_OBJECT",update(guid,{28:100,34:70},True))
    a.state.visible.clear()
    real_path=runner.Path
    monkeypatch.setattr(runner,"Path",lambda *args:real_path(tmp_path/"tool"/"a"/"b"/"c"/"runner.py")
                        if args==(runner.__file__,) else real_path(*args))
    with pytest.raises(ClearanceComplete):a.clear()
    assert visited==[95,*range(1,13)]
    assert ledger==[[7,*range(4,13)]]
    receipt=json.loads((tmp_path/"clearance.json").read_text())
    assert len(receipt["cleared"])==9+inactive_corpses
    assert receipt["db_spawn_guids"]==list(range(4,13))
    assert receipt["inactive_db_spawn_guids"]==[1,2,3]
    assert receipt["static_db_spawn_guids"]==list(range(1,13))


def test_out_of_range_and_teleport_clear_visibility():
    s=State()
    s.feed("SMSG_UPDATE_OBJECT",update(12,{22:100,28:100},True))
    packet=struct.pack("<IBBI",1,0,4,1)+packed(12)
    s.feed("SMSG_UPDATE_OBJECT",packet)
    assert not s.row(12)["visible"]
    s.visible.add(12)
    s.feed("SMSG_NEW_WORLD",struct.pack("<Iffff",565,1,2,3,0))
    assert not s.visible
    assert 12 in s.objects


def test_decode_failure_is_explicit():
    s=State()
    s.feed("SMSG_UPDATE_OBJECT",b"\x01")
    assert s.errors


def test_ready_ack_has_identity_and_timestamp():
    s=State()
    s.feed("MSG_RAID_READY_CHECK_CONFIRM",struct.pack("<QB",123,1),50)
    assert s.ready[123]==(True,50)


def test_native_group_list_and_disband():
    s=State()
    packet=(struct.pack("<BBBBQI",1,0,5,0,10,1)+b"Tank\0"
            +struct.pack("<QBBBQ BQBB",123,1,2,0,456,3,0,2,0))
    s.feed("SMSG_GROUP_LIST",packet,50)
    assert not s.errors
    assert s.group["leader"]==456
    assert s.group["members"]=={123:dict(name="Tank",status=1,subgroup=2,flags=0)}
    assert s.group["observed_at"]==50
    s.feed("SMSG_GROUP_LIST",bytes(24),60)
    assert s.group is None


def test_truncated_group_list_is_decode_error():
    s=State()
    s.feed("SMSG_GROUP_LIST",struct.pack("<BBBBQI",1,0,5,0,10,1)+b"Tank")
    assert s.errors
    assert s.group is None


def test_entry_decode_matches_native_guid():
    assert entry(0xF130004A64000001)==19044


@pytest.mark.parametrize("text,expected",[
    ("补位25（当前6人），缺熊德：没有空闲、同阵营、同等级的该职业离线机器人。","rejected"),
    ("补位暂停：现有团员须全部在线、存活、脱战且未传送；保留现有成员。","rejected"),
    ("25p 阵容已就绪。前5个小队各有5个机器人。","complete"),
    ("已补齐25人，分队及常规职责已在团队频道公布。","complete"),
    ("已有招募等待中，请使用 .添加 状态","pending"),
])
def test_fill_receipt_classification(text,expected):
    assert classify_fill(text)==expected


def test_member_check_requires_native_level_not_roster_level():
    row=dict(online=1,level=70)
    native=dict(visible=True,level=1,dead=False,maxhp=100,hp=100,mana=100,maxmana=100,combat=False)
    assert "native_level=1" in member_problems(row,native)
    native["level"]=70
    assert not member_problems(row,native,True)


@pytest.mark.parametrize("host,port",[("203.0.113.10",3306),("127.0.0.1",3307),("localhost",16306)])
def test_config_rejects_nonlocal_development_database(tmp_path,host,port):
    p=tmp_path/"config.json"
    p.write_text(json.dumps(dict(mysql=dict(host=host,port=port))),encoding="utf-8")
    with pytest.raises(GateError):
        load_config(p)


def test_turn_guard_blocks_same_turn_across_output_directories(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"WORKSPACE",tmp_path)
    first=cli.reserve("chat_turn_1")
    assert (first/"attempt.json").exists()
    with pytest.raises(GateError,match="already reserved"):
        cli.reserve("chat_turn_1",tmp_path/"_agent_tmp"/"another")


def test_turn_guard_resumes_clean_preparation_failure_and_keeps_history(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"WORKSPACE",tmp_path)
    first=cli.reserve("turn")
    (first/"result.json").write_text(json.dumps(dict(result="PREPARATION_FAILED",pull_issued=False,combat_observed=False)))
    (first/"observer.json").write_text('{"guid":1}')
    (first/"cleanup_receipt.json").write_text('[{"guid":1,"online":0,"groupId":null}]')
    second=cli.reserve("turn",tmp_path/"_agent_tmp"/"resumed")
    assert first.exists() and second!=first
    assert json.loads((second/"attempt.json").read_text())["preparation_history"]==[str(first)]


@pytest.mark.parametrize("problem",["pull","combat","reservation","cleanup_pending","online","grouped","missing_receipt"])
def test_turn_guard_does_not_repeat_pull_or_resume_unclean_preparation(tmp_path,monkeypatch,problem):
    monkeypatch.setattr(cli,"WORKSPACE",tmp_path)
    first=cli.reserve("turn")
    result=dict(result="PREPARATION_FAILED",pull_issued=False,combat_observed=False)
    if problem=="pull":result["pull_issued"]=True
    if problem=="combat":result["combat_observed"]=True
    if problem=="reservation":(first/"pull_once.json").write_text('{}')
    if problem=="cleanup_pending":result["cleanup_pending"]="pending"
    (first/"result.json").write_text(json.dumps(result))
    (first/"observer.json").write_text('{"guid":1}')
    if problem!="missing_receipt":
        (first/"cleanup_receipt.json").write_text(json.dumps([dict(guid=1,online=int(problem=="online"),groupId=2 if problem=="grouped" else None)]))
    with pytest.raises(GateError):cli.reserve("turn",tmp_path/"_agent_tmp"/"resumed")
    assert not (tmp_path/"_agent_tmp"/"resumed").exists()


def test_output_must_stay_in_agent_tmp(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"WORKSPACE",tmp_path)
    with pytest.raises(GateError,match="fresh child"):
        cli.reserve("chat_turn",tmp_path/"other")


class FakeDB:
    def __init__(self,rows):
        self.rows=rows
    def read(self,*args):
        return self.rows


def attempt(tmp_path,mode="full25"):
    a=Attempt(dict(mysql={}),dict(accounts=list(range(1,40))),tmp_path,mode)
    a.observer=1
    a.roster=[dict(guid=i,name="Actor"+str(i),account=i,level=70,online=1,map=565,subgroup=(i-2)//5)
              for i in range(1,27)]
    a.bot_roster=a.roster[1:]
    a.db=FakeDB(a.roster)
    a.client=SimpleNamespace(action=lambda _:None,send=lambda *args:None,close=lambda:None)
    a.boss=0xF130004A64000001
    a.tank=a.bot_roster[0]
    a.state.group=dict(guid=10,members={r["guid"]:{} for r in a.bot_roster})
    for row in a.roster:
        a.state.feed("SMSG_UPDATE_OBJECT",update(row["guid"],{22:100,28:100,34:70},True))
    a.state.feed("SMSG_UPDATE_OBJECT",update(a.boss,{22:10000,28:10000,34:73},True))
    a.pump=lambda *_:None
    return a


def test_recruit_accepts25_including_human(tmp_path):
    a=attempt(tmp_path,"fill25")
    rows=a.roster[:25]
    a.db=FakeDB(rows)
    a.pool_diagnostic=lambda:None
    a.wait=lambda fn,*args:fn()
    def chat(text):
        a.chats.append((1e20,"已补齐25人，分队及常规职责已在团队频道公布。"))
    a.chat=chat
    a.recruit()
    assert len(a.roster)==25 and len(a.bot_roster)==24


def test_recruit_full_requires26_total_and25bots(tmp_path):
    a=attempt(tmp_path)
    a.pool_diagnostic=lambda:None
    a.wait=lambda fn,*args:fn()
    a.chat=lambda text:a.chats.append((1e20,"25p 阵容已就绪。"))
    a.recruit()
    assert len(a.roster)==26 and len(a.bot_roster)==25


def test_prepare_aggro_consumes_attempt_before_pull(tmp_path):
    a=attempt(tmp_path)
    a.state.damage.append((1,2,a.boss,1,10))
    with pytest.raises(GateError,match="Preparation already engaged"):
        a.require_boss_idle()


def test_send_failure_reserves_pull_before_command(tmp_path):
    a=attempt(tmp_path)
    a.chat=lambda _:(_ for _ in ()).throw(OSError("simulated socket failure"))
    with pytest.raises(OSError):
        a.fight()
    assert (tmp_path/"pull_once.json").exists()
    assert a.result["pull_issued"]
    with pytest.raises(FileExistsError):
        a.fight()


def test_no_combat_not_started_instead_of_success(tmp_path,monkeypatch):
    a=attempt(tmp_path)
    clock=[1000]
    monkeypatch.setattr("kabu_raidlib.runner.time.time",lambda:clock[0])
    def pump(*args):
        clock[0]+=31
    a.pump=pump
    a.chat=lambda _:None
    assert a.fight()=="NOT_STARTED"
    assert not a.result["combat_observed"]


def test_dead_boss_after_combat_is_kill(tmp_path):
    a=attempt(tmp_path)
    a.chat=lambda _:None
    def pump(*args):
        a.state.objects[a.boss]["fields"].update({22:0,46:0x80000})
    a.pump=pump
    assert a.fight()=="KILL"


def test_target_loss_is_explicit_failure(tmp_path):
    a=attempt(tmp_path)
    a.chat=lambda _:None
    a.pump=lambda *_:a.state.visible.discard(a.boss)
    with pytest.raises(GateError,match="Boss lost"):
        a.fight()


def test_constructor_failure_cleanup_closes_initialized_resources():
    closed=[]
    c=Client.__new__(Client)
    c.db=SimpleNamespace(close=lambda:closed.append("db"))
    c.close()
    c.close()
    assert closed==["db"]


def test_preflight_failure_writes_report_and_reserves_turn(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"WORKSPACE",tmp_path)
    cfg=tmp_path/"cfg.json"
    cfg.write_text(json.dumps(dict(mysql=dict(host="127.0.0.1",port=3306))),encoding="utf-8")
    monkeypatch.setattr(cli,"preflight",lambda *args:(_ for _ in ()).throw(GateError("server offline")))
    output=tmp_path/"_agent_tmp"/"failed"
    assert cli.main(["run","--config",str(cfg),"--turn-id","one","--output",str(output)])==2
    result=json.loads((output/"result.json").read_text())
    assert result["phase"]=="preflight" and not result["pull_issued"]
    assert (output/"REPORT.md").exists()


def test_partial_login_failure_always_yields_preparation_report(tmp_path):
    a=attempt(tmp_path)
    a.observer=None
    a.login=lambda:(_ for _ in ()).throw(GateError("auth rejected"))
    result=a.execute()
    assert result["result"]=="PREPARATION_FAILED"
    assert not result["pull_issued"]
    assert (tmp_path/"REPORT.md").exists()


def test_keyboard_interrupt_closes_session_and_writes_report(tmp_path):
    a=attempt(tmp_path)
    a.observer=None
    closed=[]
    a.client.close=lambda:closed.append(True)
    a.login=lambda:(_ for _ in ()).throw(KeyboardInterrupt())
    result=a.execute()
    assert closed==[True]
    assert result["result"]=="PREPARATION_FAILED"
    assert "KeyboardInterrupt" in result["error"]
    assert (tmp_path/"REPORT.md").exists()


def test_log_collection_failure_is_recorded_without_claiming_evidence(tmp_path,monkeypatch):
    monkeypatch.setattr(runtime,"wsl",lambda *args:(_ for _ in ()).throw(GateError("log inaccessible")))
    cursor=runtime.begin_logs(dict(log_paths=["/root/local.log"]),tmp_path)
    runtime.finish_logs(cursor,tmp_path)
    receipt=json.loads((tmp_path/"server_log_receipt.json").read_text())
    assert receipt["files"]==[]
    assert "log inaccessible" in receipt["limitation"]


def test_group_cleanup_failure_prevents_observer_login_and_records_phase(tmp_path,monkeypatch):
    monkeypatch.setattr(cli,"WORKSPACE",tmp_path)
    cfg=tmp_path/"cfg.json"
    cfg.write_text(json.dumps(dict(mysql={})),encoding="utf-8")
    monkeypatch.setattr(cli,"preflight",lambda *args:dict(accounts=[10]))
    monkeypatch.setattr(cli,"prepare_bot_groups",lambda *args:(_ for _ in ()).throw(GateError("occupied local world")))
    monkeypatch.setattr(cli,"Attempt",lambda *args:pytest.fail("No login before group cleanup succeeds"))
    output=tmp_path/"_agent_tmp"/"cleanup_failed"
    assert cli.main(["run","--config",str(cfg),"--turn-id","one","--output",str(output)])==2
    result=json.loads((output/"result.json").read_text())
    assert result["phase"]=="group_cleanup" and not result["pull_issued"]
