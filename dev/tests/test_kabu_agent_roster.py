"""Exercise roster normalization against relational state and native command replies."""
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent_tools"))
from kabu_raidlib.runner import Attempt
from kabu_raidlib.runtime import GateError


class RosterDB:
    def __init__(self):
        self.conn=sqlite3.connect(":memory:")
        self.conn.row_factory=sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE characters(guid INTEGER PRIMARY KEY,name TEXT,account INTEGER,
                class INTEGER,race INTEGER,level INTEGER,online INTEGER,map INTEGER);
            CREATE TABLE group_member(groupId INTEGER,memberGuid INTEGER,subgroup INTEGER);
            CREATE TABLE ai_playerbot_random_bots(bot INTEGER,owner INTEGER,event TEXT,value INTEGER);
        """)

    def read(self,database,sql,args=()):
        assert database=="tbccharacters"
        return [dict(row) for row in self.conn.execute(sql.replace("%s","?"),args)]

    def character(self,name):
        return dict(self.conn.execute("SELECT * FROM characters WHERE name=?",(name,)).fetchone())


def roster_attempt(tmp_path,duplicates=(),candidates=True):
    a=Attempt(dict(mysql={}),dict(accounts=list(range(2,100))),tmp_path,"full25")
    a.observer=1
    a.db=RosterDB()
    a.commands=[]
    a.selected=None
    visible=set()
    profiles={2:(1,"武器战"),3:(1,"狂暴战"),4:(4,"战斗贼"),
              5:(7,"增强萨"),6:(7,"奶萨")}
    for guid in range(1,27):
        cls,profile=profiles.get(guid,(8,"奥法"))
        a.db.conn.execute("INSERT INTO characters VALUES(?,?,?,?,8,70,1,530)",
                          (guid,"Actor"+str(guid),guid,cls))
        a.db.conn.execute("INSERT INTO group_member VALUES(9000,?,?)",(guid,5 if guid==1 else (guid-2)//5))
        if guid!=1:
            a.chats.append((0,"招募成功：Actor%d（%s）已入队。"%(guid,profile)))
    for guid,account in duplicates:
        a.db.conn.execute("UPDATE characters SET account=? WHERE guid=?",(account,guid))
    if candidates:
        for guid,account,cls in [(100,30,8),(101,30,8),(102,31,8),(103,32,8),
                                 (104,33,8),(105,34,8),(106,35,7),(107,36,7)]:
            a.db.conn.execute("INSERT INTO characters VALUES(?,?,?,?,8,70,0,530)",
                              (guid,"Actor"+str(guid),account,cls))
    a.state=SimpleNamespace(row=lambda guid:dict(visible=guid in visible))

    def send(opcode,data):
        a.commands.append((opcode,data))
        name=data.split(b"\0")[0].decode()
        actor=a.db.character(name)
        if opcode=="CMSG_GROUP_UNINVITE":
            a.db.conn.execute("DELETE FROM group_member WHERE memberGuid=?",(actor["guid"],))
        elif opcode=="CMSG_GROUP_INVITE":
            a.db.conn.execute("INSERT INTO group_member VALUES(9000,?,0)",(actor["guid"],))
        elif opcode=="CMSG_GROUP_CHANGE_SUB_GROUP":
            a.db.conn.execute("UPDATE group_member SET subgroup=? WHERE memberGuid=?",(data[-1],actor["guid"]))
        else:
            raise AssertionError(opcode)

    def action(value):
        a.selected=value["select"]

    def chat(text):
        a.commands.append(("chat",text))
        if text==".添加 25p":
            a.chats.append((1e20,"25p 阵容已就绪。"))
        elif text.startswith(".bot remove "):
            a.db.conn.execute("UPDATE characters SET online=0 WHERE name=?",(text.removeprefix(".bot remove "),))
        elif text.startswith(".bot add "):
            a.db.conn.execute("UPDATE characters SET online=1 WHERE name=?",(text.removeprefix(".bot add "),))
        elif text.startswith(".summon "):
            visible.add(a.db.character(text.removeprefix(".summon "))["guid"])
        elif text.startswith(".切天赋 "):
            actor=a.db.conn.execute("SELECT name FROM characters WHERE guid=?",(a.selected,)).fetchone()[0]
            a.chats.append((1e20,actor+"已完整切换为"+text.removeprefix(".切天赋 ")))
        else:
            raise AssertionError(text)

    def wait(predicate,label,*args):
        value=predicate()
        if not value:
            raise GateError("No acknowledgement: "+label)
        return value

    a.client=SimpleNamespace(send=send,action=action)
    a.chat=chat
    a.wait=wait
    a.pool_diagnostic=lambda:None
    return a


def test_duplicate_accounts_in_removed_melee_do_not_block_final_roster(tmp_path):
    a=roster_attempt(tmp_path,[(2,8),(4,9)])
    a.recruit()
    assert len({r["account"] for r in a.roster})==24
    a.ranged_profiles()
    assert len(a.roster)==26 and len({r["account"] for r in a.roster})==26
    changes=json.loads((tmp_path/"ranged_profile_receipts.json").read_text(encoding="utf-8"))
    assert [r["new"]["account"] for r in changes[:3]]==[30,31,32]
    assert all(guid in a.extra_owned for guid in [2,3,4,100,102,103])
    assert not any(command==("CMSG_GROUP_UNINVITE",b"Actor1\0") for command in a.commands)


def test_remaining_duplicates_preserve_actual_class_profile_and_subgroup(tmp_path):
    a=roster_attempt(tmp_path,[(5,6),(10,9)])
    a.recruit()
    original={r["guid"]:r for r in a.roster}
    a.ranged_profiles()
    changes=json.loads((tmp_path/"ranged_profile_receipts.json").read_text(encoding="utf-8"))
    repairs={r["old"]["guid"]:r for r in changes if "old" in r and r["old"]["guid"] in (6,10)}
    assert repairs[6]["profile"]=="奶萨" and repairs[6]["new"]["class"]==7
    assert repairs[10]["profile"]=="奥法" and repairs[10]["new"]["class"]==8
    assert all(repair["new"]["subgroup"]==original[guid]["subgroup"] for guid,repair in repairs.items())
    assert len({r["account"] for r in a.roster})==26
    assert len([r for r in a.commands if r==("chat",".切天赋 元素萨")])==1


def test_no_replacement_candidate_stops_before_removing_current_member(tmp_path):
    a=roster_attempt(tmp_path,candidates=False)
    a.recruit()
    with pytest.raises(GateError,match="No unused public70 Horde account"):
        a.ranged_profiles()
    assert len(a.group())==26
    assert not any(opcode=="CMSG_GROUP_UNINVITE" for opcode,_ in a.commands)
    assert not (tmp_path/"pull_once.json").exists()


def test_failed_invite_tracks_original_and_replacement_for_cleanup(tmp_path):
    a=roster_attempt(tmp_path)
    a.recruit()
    original_send=a.client.send
    def send(opcode,data):
        if opcode=="CMSG_GROUP_INVITE":
            raise OSError("invite failed")
        original_send(opcode,data)
    a.client.send=send
    with pytest.raises(OSError,match="invite failed"):
        a.ranged_profiles()
    assert {2,100}.issubset(a.extra_owned)
    assert a.db.character("Actor2")["online"]==0
    assert a.db.character("Actor100")["online"]==1
    assert not (tmp_path/"pull_once.json").exists()


def test_fill25_retains_account_mutual_exclusion_gate(tmp_path):
    a=roster_attempt(tmp_path,[(2,8)])
    a.mode="fill25"
    a.db.conn.execute("DELETE FROM group_member WHERE memberGuid=26")
    a.chat=lambda text:a.chats.append((1e20,"已补齐25人，分队及常规职责已在团队频道公布。"))
    with pytest.raises(GateError,match="Accounts overlap"):
        a.recruit()


def test_partial_recruitment_failure_keeps_every_joined_guid_for_cleanup(tmp_path):
    a=roster_attempt(tmp_path)
    a.db.conn.execute("DELETE FROM group_member WHERE memberGuid>8")
    a.chat=lambda text:a.chats.append((1e20,"招募已停止：目标专精姿态或形态未准备完成。"))
    with pytest.raises(GateError,match="招募已停止"):
        a.recruit()
    assert len(a.roster)==8 and len(a.bot_roster)==7
    assert set(range(2,9)).issubset(a.extra_owned)
    assert len(json.loads((tmp_path/"recruit_failure_members.json").read_text(encoding="utf-8")))==8


def test_profile_waits_after_native_admission_rejection_then_sends_once(tmp_path):
    a=roster_attempt(tmp_path)
    actor=a.db.character("Actor2")
    sent=[]
    def chat(text):
        sent.append(text)
        reply=("切换失败：请在机器人存活、脱战且未传送或施法时切换专精"
               if len(sent)==1 else "Actor2已完整切换为防战")
        a.chats.append((1e20,reply))
    a.chat=chat
    waited=[]
    a.pump=lambda seconds:waited.append(seconds)
    a.specialize_member(actor,"防战")
    assert sent==[".切天赋 防战"]*2 and waited==[1]


def test_profile_permanent_failure_is_not_retried(tmp_path):
    a=roster_attempt(tmp_path)
    sent=[]
    def chat(text):
        sent.append(text)
        a.chats.append((1e20,"切换失败：该机器人已隔离，需管理员完成恢复后才能使用"))
    a.chat=chat
    with pytest.raises(GateError,match="已隔离"):
        a.specialize_member(a.db.character("Actor2"),"防战")
    assert sent==[".切天赋 防战"]


def test_profile_unknown_outcome_does_not_resend(tmp_path):
    a=roster_attempt(tmp_path)
    sent=[]
    a.chat=sent.append
    with pytest.raises(GateError,match="No acknowledgement"):
        a.specialize_member(a.db.character("Actor2"),"防战")
    assert sent==[".切天赋 防战"]


def test_profile_admission_retries_are_bounded(tmp_path,monkeypatch):
    a=roster_attempt(tmp_path)
    sent=[]
    def chat(text):
        sent.append(text)
        a.chats.append((1e20,"切换失败：请在机器人存活、脱战且未传送或施法时切换专精"))
    a.chat=chat
    a.pump=lambda seconds:None
    ticks=iter([0,0,31])
    monkeypatch.setattr("kabu_raidlib.runner.time.monotonic",lambda:next(ticks))
    with pytest.raises(GateError,match="admission still not ready"):
        a.specialize_member(a.db.character("Actor2"),"防战")
    assert len(sent)==2


def test_outdoor_gather_waits_for_native_arrival_before_instance_preparation(tmp_path):
    a=roster_attempt(tmp_path)
    a.roster=a.group()
    a.bot_roster=[r for r in a.roster if r["guid"]!=a.observer]
    positions={1:(0,0,0,0)}
    commands=[]
    def chat(text):
        commands.append(text)
        if text.startswith(".summon "):
            actor=a.db.character(text.removeprefix(".summon "))
            positions[actor["guid"]]=(18,0,0,0)
    a.chat=chat
    a.client.position=(530,0,0,0,0)
    a.state=SimpleNamespace(row=lambda guid:dict(guid=guid,visible=guid in positions,pos=positions.get(guid)))
    a.gather_outside()
    receipt=json.loads((tmp_path/"outdoor_gather.json").read_text(encoding="utf-8"))
    assert len(receipt["members"])==26 and all(r["visible"] for r in receipt["members"])
    assert commands[0]==".bot cmd * stay" and len(commands)==26


def test_outdoor_gather_does_not_run_from_an_instance(tmp_path):
    a=roster_attempt(tmp_path)
    a.client.position=(565,0,0,0,0)
    with pytest.raises(GateError,match="original staging map"):
        a.gather_outside()
    assert not a.commands


@pytest.mark.parametrize("enabled",[False,True])
def test_main_tank_pull_strategy_is_confirmed_before_opening(tmp_path,enabled):
    a=roster_attempt(tmp_path)
    a.tank=a.db.character("Actor2")
    commands=[]
    def chat(text):
        commands.append(text)
        strategies="tank feral, pull gate, pull" if enabled or "+pull" in text else "tank feral, pull gate"
        a.chats.append((1e20,"Combat Strategies: "+strategies))
    a.chat=chat
    a.prepare_pull_strategy()
    receipt=json.loads((tmp_path/"pull_strategy.json").read_text(encoding="utf-8"))
    assert receipt["added"]==(not enabled)
    assert commands==([".bot cmd Actor2 co ?"] if enabled else
                      [".bot cmd Actor2 co ?",".bot cmd Actor2 co +pull,?"])
    assert not (tmp_path/"pull_once.json").exists()


def test_recruit_state_pause_checks_request_and_members_before_resuming(tmp_path):
    a=roster_attempt(tmp_path)
    a.db.conn.execute("DELETE FROM group_member WHERE memberGuid=26")
    commands=[]
    gathered=[]
    def chat(text):
        commands.append(text)
        if text==".添加 状态":
            a.chats.append((1e20,"当前没有等待中的招募。"))
        elif commands.count(".添加 25p")==1:
            a.chats.append((1e20,"25p 要求现有团员为在线、存活、脱战的同等级公共机器人，真人队长除外。"))
        else:
            a.db.conn.execute("INSERT INTO group_member VALUES(9000,26,4)")
            a.chats.append((1e20+1,"25p 阵容已就绪。"))
    def gather():
        gathered.append(len(a.roster))
        a.state=SimpleNamespace(row=lambda guid:dict(visible=True,level=70,dead=False,maxhp=1,combat=False))
    a.chat=chat
    a.gather_outside=gather
    a.wait=lambda predicate,label,*args:next((v for _ in range(3) if (v:=predicate())),None)
    a.recruit()
    assert commands==[".添加 25p",".添加 状态",".添加 25p"]
    assert gathered==[25] and len(a.roster)==26
