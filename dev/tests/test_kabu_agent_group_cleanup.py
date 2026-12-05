"""Relational cleanup tests with SQLite; no live world or MySQL writes."""
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"agent_tools"))
from kabu_raidlib import group_cleanup as gc
from kabu_raidlib.runtime import GateError


class Cursor:
    def __init__(self, connection):
        self.cursor=connection.cursor()
        self.special=None
    def __enter__(self):return self
    def __exit__(self,*args):self.cursor.close()
    def execute(self,sql,args=()):
        self.special=None
        if "information_schema.TABLES" in sql:
            self.special=[dict(TABLE_NAME=k,ENGINE="InnoDB") for k in ("characters","groups","group_member","group_instance")]
        else:
            self.cursor.execute(sql.replace(" FOR UPDATE","").replace("%s","?"),tuple(args))
    def fetchall(self):
        return self.special if self.special is not None else [dict(r) for r in self.cursor.fetchall()]
    @property
    def rowcount(self):return self.cursor.rowcount


class Connection:
    def __init__(self,path):
        self.conn=sqlite3.connect(path)
        self.conn.row_factory=sqlite3.Row
    def __enter__(self):return self
    def __exit__(self,*args):self.conn.close()
    def cursor(self):return Cursor(self.conn)
    def begin(self):self.conn.execute("BEGIN")
    def commit(self):self.conn.commit()
    def rollback(self):self.conn.rollback()


class DB:
    def __init__(self,path):self.path=path
    def connect(self,name):
        assert name=="tbccharacters"
        return Connection(self.path)
    def read(self,name,sql,args=()):
        with self.connect(name) as c,c.cursor() as q:
            q.execute(sql,args)
            return q.fetchall()


@pytest.fixture
def database(tmp_path):
    path=tmp_path/"groups.sqlite"
    with sqlite3.connect(path) as c:
        c.executescript('''
        CREATE TABLE characters(guid INTEGER PRIMARY KEY,account INTEGER,online INTEGER DEFAULT 0,name TEXT);
        CREATE TABLE groups(groupId INTEGER PRIMARY KEY,leaderGuid INTEGER,mainTank INTEGER DEFAULT 0,mainAssistant INTEGER DEFAULT 0,looterGuid INTEGER DEFAULT 0);
        CREATE TABLE group_member(groupId INTEGER,memberGuid INTEGER UNIQUE,subgroup INTEGER DEFAULT 0,assistant INTEGER DEFAULT 0);
        CREATE TABLE group_instance(leaderGuid INTEGER,instance INTEGER);
        CREATE TABLE character_instance(guid INTEGER,instance INTEGER,permanent INTEGER);
        CREATE TABLE ai_playerbot_random_bots(bot INTEGER,owner INTEGER,event TEXT,value INTEGER);
        INSERT INTO characters VALUES(1,10,0,'BotOne'),(2,11,0,'BotTwo'),(3,99,0,'HumanOne'),(4,98,0,'HumanTwo'),(5,97,0,'HumanThree');
        INSERT INTO character_instance VALUES(1,565,1);
        INSERT INTO ai_playerbot_random_bots VALUES(1,0,'add',1);
        ''')
    return DB(path)


def seed(database,leader,members,group=7):
    with sqlite3.connect(database.path) as c:
        c.execute("INSERT INTO groups(groupId,leaderGuid,mainTank,mainAssistant,looterGuid) VALUES(?,?,?,?,?)",
                  (group,leader,leader,leader,leader))
        c.executemany("INSERT INTO group_member(groupId,memberGuid) VALUES(?,?)",[(group,g) for g in members])
        c.execute("INSERT INTO group_instance VALUES(?,565)",(leader,))


def rows(db,table):return db.read("tbccharacters","SELECT * FROM "+table)


def test_removes_all_offline_bot_members_and_empty_groups(database,tmp_path):
    seed(database,1,[1,2])
    result=gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert result["removed_bots"]==2 and result["disbanded_groups"]==1
    assert not rows(database,"groups") and not rows(database,"group_member")
    assert not rows(database,"group_instance")
    assert len(rows(database,"characters"))==5
    assert rows(database,"ai_playerbot_random_bots")[0]["value"]==1
    assert rows(database,"character_instance")[0]["permanent"]==1
    assert len(json.loads((tmp_path/"group_cleanup_before.json").read_text())["members"])==2


def test_mixed_group_retains_other_members_and_reassigns_bot_leader(database,tmp_path):
    seed(database,1,[1,3,4])
    gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    group=rows(database,"groups")[0]
    assert group["leaderGuid"]==3 and group["looterGuid"]==3
    assert group["mainTank"]==group["mainAssistant"]==0
    assert {r["memberGuid"] for r in rows(database,"group_member")}=={3,4}
    assert not rows(database,"group_instance")


def test_mixed_group_keeps_existing_human_leader_and_bind(database,tmp_path):
    seed(database,3,[1,3,4])
    gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert rows(database,"groups")[0]["leaderGuid"]==3
    assert rows(database,"group_instance")==[dict(leaderGuid=3,instance=565)]


def test_fewer_than_two_remaining_disbands_as_native_group_removal(database,tmp_path):
    seed(database,3,[1,3])
    gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert not rows(database,"groups") and not rows(database,"group_member")
    assert len(rows(database,"characters"))==5


def test_unrelated_groups_and_shared_leader_binding_remain(database,tmp_path):
    seed(database,3,[1,3])
    seed(database,3,[4,5],group=8)
    gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert [r["groupId"] for r in rows(database,"groups")]==[8]
    assert {r["memberGuid"] for r in rows(database,"group_member")}=={4,5}
    assert rows(database,"group_instance")


def test_bot_led_empty_group_and_orphan_membership_are_cleared(database,tmp_path):
    seed(database,1,[])
    with sqlite3.connect(database.path) as c:c.execute("INSERT INTO group_member(groupId,memberGuid) VALUES(90,2)")
    gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert not rows(database,"groups") and not rows(database,"group_member")


def test_repeated_cleanup_is_idempotent(database,tmp_path):
    seed(database,1,[1,2])
    gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    again=gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert again["removed_bots"]==0 and again["groups_processed"]==0


@pytest.mark.parametrize("online_guid",[1,3])
def test_online_bot_or_other_group_member_prevents_writes(database,tmp_path,online_guid):
    seed(database,3,[1,3,4])
    with sqlite3.connect(database.path) as c:c.execute("UPDATE characters SET online=1 WHERE guid=?",(online_guid,))
    with pytest.raises(GateError,match="online"):
        gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert len(rows(database,"group_member"))==3


def test_server_reappearing_before_commit_rolls_back_all_deletes(database,tmp_path):
    seed(database,1,[1,2])
    calls=[]
    def stopped():
        calls.append(1)
        if len(calls)==3:raise GateError("world restarted externally")
    with pytest.raises(GateError,match="externally"):
        gc.clean_offline_groups(database,[10,11],tmp_path,stopped)
    assert len(rows(database,"group_member"))==2
    assert rows(database,"groups")[0]["leaderGuid"]==1
    assert rows(database,"group_instance")


def test_backup_failure_prevents_all_deletes(database,tmp_path,monkeypatch):
    seed(database,1,[1,2])
    monkeypatch.setattr(gc,"save",lambda *args:(_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):gc.clean_offline_groups(database,[10,11],tmp_path,lambda:None)
    assert len(rows(database,"group_member"))==2


def test_no_groups_needs_no_service_restart(database,tmp_path,monkeypatch):
    monkeypatch.setattr(gc,"Database",lambda cfg:database)
    monkeypatch.setattr(gc,"wsl",lambda *args:pytest.fail("Unexpected service operation"))
    runtime=dict(accounts=[10,11])
    assert gc.prepare_bot_groups({},runtime,tmp_path)==runtime


def test_live_characters_prevent_local_shutdown(database,tmp_path,monkeypatch):
    seed(database,1,[1,2])
    with sqlite3.connect(database.path) as c:c.execute("UPDATE characters SET online=1 WHERE guid=3")
    monkeypatch.setattr(gc,"Database",lambda cfg:database)
    monkeypatch.setattr(gc,"LOCK",tmp_path/"cleanup.lock")
    monkeypatch.setattr(gc,"wsl",lambda *args:pytest.fail("Do not stop an occupied world"))
    with pytest.raises(GateError,match="active characters"):
        gc.prepare_bot_groups({},dict(accounts=[10,11],pid=1,md5="a"*32,root="/root/run_local/curator_manual_20261121",binary="/root/nb-build/src/mangosd/mangosd"),tmp_path)
    assert not (tmp_path/"cleanup.lock").exists()


def test_cleanup_failure_still_starts_original_local_world(tmp_path,monkeypatch):
    db=SimpleNamespace(read=lambda *args:[])
    runtime=dict(accounts=[10],pid=1,md5="a"*32,root="/root/run_local/curator_manual_20261121",binary="/root/nb-build/src/mangosd/mangosd")
    restarted=[]
    monkeypatch.setattr(gc,"Database",lambda cfg:db)
    monkeypatch.setattr(gc,"has_bot_groups",lambda *args:True)
    monkeypatch.setattr(gc,"LOCK",tmp_path/"cleanup.lock")
    monkeypatch.setattr(gc,"clean_offline_groups",lambda *args:(_ for _ in ()).throw(GateError("SQL rolled back")))
    monkeypatch.setattr(gc,"preflight",lambda *args:dict(runtime,pid=2))
    monkeypatch.setattr(gc,"wsl_output_path",lambda *args:"/mnt/d/evidence")
    def wsl(code,*args):
        if code==gc.STOP:return json.dumps(dict(args=[],cwd="/root",audit_env={}))
        if code==gc.PIDS:return "[]"
        if code==gc.START:
            restarted.append(True)
            return json.dumps(dict(pid=2,console="/root/test.fifo"))
        if code==gc.PROBE:return json.dumps(dict(pids=["2"],ready=True))
        pytest.fail("Unexpected WSL operation")
    monkeypatch.setattr(gc,"wsl",wsl)
    with pytest.raises(GateError,match="SQL rolled back"):
        gc.prepare_bot_groups({},runtime,tmp_path,lambda _:None)
    assert restarted==[True]
    assert json.loads((tmp_path/"group_cleanup_runtime.json").read_text())["ready"]


def test_output_conversion_and_rejection_of_network_paths():
    assert gc.wsl_output_path(r"D:\Game\cmangos\_agent_tmp\run")=="/mnt/d/Game/cmangos/_agent_tmp/run"
    with pytest.raises(GateError):gc.wsl_output_path(r"\\host\share\run")


def test_existing_cleanup_owner_is_not_removed(tmp_path,monkeypatch):
    lock=tmp_path/"cleanup.lock"
    lock.write_text("other task")
    monkeypatch.setattr(gc,"LOCK",lock)
    with pytest.raises(FileExistsError):
        with gc.cleanup_lock():pytest.fail("Must not enter another cleanup")
    assert lock.read_text()=="other task"


@pytest.mark.parametrize("code",[gc.STOP,gc.START,gc.PROBE,gc.PIDS])
def test_embedded_runtime_commands_are_valid_python(code):
    compile(code,"local_world_command","exec")


def test_shutdown_timeout_never_edits_groups_or_starts_second_world(tmp_path,monkeypatch):
    monkeypatch.setattr(gc,"Database",lambda cfg:SimpleNamespace(read=lambda *args:[]))
    monkeypatch.setattr(gc,"has_bot_groups",lambda *args:True)
    monkeypatch.setattr(gc,"LOCK",tmp_path/"cleanup.lock")
    monkeypatch.setattr(gc,"clean_offline_groups",lambda *args:pytest.fail("World still running; no SQL"))
    times=iter([0,46])
    monkeypatch.setattr(gc.time,"monotonic",lambda:next(times))
    def wsl(code,*args):
        if code==gc.STOP:return "{}"
        if code==gc.PIDS:return '["1"]'
        pytest.fail("Must not start another world")
    monkeypatch.setattr(gc,"wsl",wsl)
    with pytest.raises(GateError,match="still running"):
        gc.prepare_bot_groups({},dict(accounts=[10],pid=1,md5="a"*32,root="/root/run_local/curator_manual_20261121",binary="/root/nb-build/src/mangosd/mangosd"),tmp_path,lambda _:None)


def test_online_public_bots_take_graceful_shutdown_path(database,tmp_path,monkeypatch):
    seed(database,1,[1,2])
    with sqlite3.connect(database.path) as c:c.execute("UPDATE characters SET online=1 WHERE guid=1")
    monkeypatch.setattr(gc,"Database",lambda cfg:database)
    monkeypatch.setattr(gc,"LOCK",tmp_path/"cleanup.lock")
    calls=[]
    def wsl(code,*args):
        assert code==gc.STOP
        calls.append("normal shutdown")
        raise GateError("simulated console unavailable")
    monkeypatch.setattr(gc,"wsl",wsl)
    with pytest.raises(GateError,match="console unavailable"):
        gc.prepare_bot_groups({},dict(accounts=[10,11],pid=1,md5="a"*32,root="/root/run_local/curator_manual_20261121",binary="/root/nb-build/src/mangosd/mangosd"),tmp_path,lambda _:None)
    assert calls==["normal shutdown"]
    assert json.loads((tmp_path/"group_cleanup_online_bots.json").read_text())[0]["guid"]==1
