"""Offline Lua 5.1 tests. Requires lupa; does not connect to a game server."""
from pathlib import Path

import pytest
from lupa.lua51 import LuaRuntime


SOURCE = Path(__file__).resolve().parents[1] / "addons" / "KabuTest" / "KabuTest.lua"
MOCK = r'''
world={clock=1000,n=25,host="127.0.0.1",leader=true,inside=true,sent={},members={}}
for i=1,26 do
    world.members[i]={name=i==1 and "Observer" or "Bot"..i,
        guid=string.format("0x%016X",i),level=70,online=true,exists=true,
        visible=true,dead=false,combat=false,hp=100,maxhp=100,mana=100,maxmana=100,ready="ready"}
end
world.target={name="Gruul",guid="0xF130004A64000001",level=73,online=true,
    exists=true,visible=true,dead=false,combat=false,hp=10000,maxhp=10000,mana=100,maxmana=100}
function unit(u)
    if u=="player" then return world.members[1] end
    if u=="target" then return world.target end
    local n=tonumber(string.match(u,"^raid(%d+)$"))
    if n then return world.members[n] end
    n=tonumber(string.match(u,"^party(%d+)$"))
    if n then return world.members[n+1] end
end
function field(u,k,fallback) local m=unit(u); if not m then return fallback end; return m[k] end
function UnitName(u) return field(u,"name") end
function UnitGUID(u) return field(u,"guid") end
function UnitHealth(u) return field(u,"hp",0) end
function UnitHealthMax(u) return field(u,"maxhp",0) end
function UnitMana(u) return field(u,"mana",0) end
function UnitManaMax(u) return field(u,"maxmana",0) end
function UnitLevel(u) return field(u,"level",0) end
function UnitExists(u) return field(u,"exists",false) end
function UnitIsConnected(u) return field(u,"online",false) end
function UnitIsVisible(u) return field(u,"visible",false) end
function UnitIsDeadOrGhost(u) return field(u,"dead",false) end
function UnitAffectingCombat(u) return field(u,"combat",false) end
function UnitPowerType(u) return 0 end
function UnitOnTaxi(u) return world.taxi end
function UnitIsUnit(a,b) return UnitGUID(a)==UnitGUID(b) end
function GetNumRaidMembers() return world.n>=6 and world.n or 0 end
function GetNumPartyMembers() return world.n<6 and math.max(0,world.n-1) or 0 end
function IsRaidLeader() return world.leader end
function IsPartyLeader() return world.leader end
function IsInInstance() return world.inside,"raid" end
function GetReadyCheckStatus(u) return field(u,"ready") end
function GetCVar() return world.host end
function GetRealmName() return "LocalTest" end
function GetRealZoneText() return "GruulsLair" end
function time() return world.clock end
date=os.date
function SendChatMessage(text,channel)
    if world.sendError then error("mock transport failure") end
    table.insert(world.sent,text)
end
function DoReadyCheck() world.readyRequests=(world.readyRequests or 0)+1 end
DEFAULT_CHAT_FRAME={AddMessage=function() end}
SlashCmdList={}
UIParent={}
ChatFontNormal={}
function CreateFrame()
    local f={}
    return setmetatable(f,{__index=function(t,k)
        if k=="CreateFontString" then return function() return CreateFrame() end end
        if k=="GetText" then return function() return "Bot2" end end
        if k=="SetScript" then return function(self,name,callback) self[name]=callback end end
        return function() end
    end})
end
'''


@pytest.fixture
def game():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(MOCK)
    lua.execute(SOURCE.read_text(encoding="utf-8"))
    assert lua.globals().KabuTest.New()
    return lua


def ready(lua):
    t = lua.globals().KabuTest
    assert t.Clearance()
    assert t.Ready()
    t.Chat("格鲁尔职责已锁定")
    t.Poll()
    assert t.run.stage == "READY"
    assert t.SetTank("Bot2")
    return t


def test_level_mismatch_blocks_fill(game):
    w, t = game.globals().world, game.globals().KabuTest
    w.members[1].level = 1
    assert not t.Fill()
    assert len(w.sent) == 0
    assert "实际等级=1" in t.status


@pytest.mark.parametrize("host", ["203.0.113.10", "172.32.0.1", "10.1.1.999", "127.0.0.1.evil"])
def test_public_or_invalid_endpoint_blocks_commands(game, host):
    game.globals().world.host = host
    assert not game.globals().KabuTest.Fill()
    assert len(game.globals().world.sent) == 0


@pytest.mark.parametrize("host", ["127.0.0.1", "172.19.1.2", "192.168.1.2:3724", "localhost"])
def test_local_endpoints(game, host):
    game.globals().world.host = host
    assert game.globals().KabuTest.LocalEndpoint()


def test_25_includes_observer_and_is_full(game):
    t, w = game.globals().KabuTest, game.globals().world
    assert t.Fill()
    t.Poll()
    assert t.run.stage == "FILLED"
    assert len(t.Roster()) == 25
    assert len(w.sent) == 1


def test_candidate_rejection_stops_without_repeated_fill(game):
    t, w = game.globals().KabuTest, game.globals().world
    w.n = 6
    assert t.Fill()
    t.Chat("补位25（当前6人），缺熊德：没有空闲、同阵营、同等级的该职业离线机器人。")
    w.clock += 200
    t.Poll()
    assert t.run.stage == "FILL_BLOCKED"
    assert len(w.sent) == 1


def test_missing_receipt_stops_after_15_seconds(game):
    t, w = game.globals().KabuTest, game.globals().world
    w.n = 1
    assert t.Fill()
    w.clock += 16
    t.Poll()
    assert t.run.stage == "FILL_BLOCKED"
    assert len(w.sent) == 1


def test_new_run_cannot_abandon_pending_recruitment(game):
    t, w = game.globals().KabuTest, game.globals().world
    w.n = 1
    assert t.Fill()
    previous = t.run.id
    assert not t.New()
    assert t.run.id == previous
    assert len(w.sent) == 1


def test_dead_member_named_and_status_still_available(game):
    t, w = game.globals().KabuTest, game.globals().world
    w.members[3].dead = True
    assert not t.Fill()
    assert "Bot3" in t.status
    assert t.RecruitStatus()
    assert w.sent[1] == ".添加 状态"


def test_no_clearance_no_pull(game):
    assert not game.globals().KabuTest.Pull()
    assert len(game.globals().world.sent) == 0


def test_ready_requires_fresh_roles_and_all_25_ready(game):
    t, w = game.globals().KabuTest, game.globals().world
    assert t.Clearance()
    assert t.Ready()
    t.Poll()
    assert t.run.stage == "READY_WAIT"
    w.members[3].ready = "notready"
    t.Chat("格鲁尔职责已锁定")
    t.Poll()
    assert t.run.stage == "READY_WAIT"
    w.members[3].ready = "ready"
    t.Poll()
    assert t.run.stage == "READY"


def test_unseen_member_blocks_clearance(game):
    game.globals().world.members[3].visible = False
    assert not game.globals().KabuTest.Clearance()
    assert "Bot3" in game.globals().KabuTest.status


def test_expired_clearance_blocks_pull(game):
    t = ready(game)
    game.globals().world.clock += 181
    assert not t.Pull()
    assert not t.run.pullIssued


def test_changed_roster_blocks_pull(game):
    t = ready(game)
    game.globals().world.members[3].guid = "0x0000000000000099"
    assert not t.Pull()
    assert not t.run.pullIssued


def test_one_pull_only(game):
    t = ready(game)
    assert t.Pull()
    assert not t.Pull()
    assert list(game.globals().world.sent.values()) == [".bot cmd Bot2 pull"]
    assert t.run.pullIssued


def test_send_error_also_consumes_pull(game):
    t = ready(game)
    game.globals().world.sendError = True
    assert not t.Pull()
    assert t.run.pullIssued
    assert t.run.stage == "INTERRUPTED"
    assert not t.Pull()


def test_not_started_is_not_success(game):
    t = ready(game)
    assert t.Pull()
    game.globals().world.clock += 91
    t.Poll()
    assert t.run.stage == "NOT_STARTED"
    assert t.run.firstCombat is None


def test_target_loss_is_not_kill(game):
    t = ready(game)
    assert t.Pull()
    game.globals().world.target.exists = False
    t.Poll()
    game.globals().world.clock += 11
    t.Poll()
    assert t.run.stage == "INTERRUPTED"


def test_actual_dead_target_after_combat_records_kill(game):
    t, w = ready(game), game.globals().world
    assert t.Pull()
    w.target.combat = True
    t.Poll()
    w.target.hp, w.target.dead = 0, True
    t.Poll()
    assert t.run.stage == "KILL"
    assert "stage=KILL" in t.ReportText()


def test_roster_inspection_cannot_replace_frozen_combat_roster(game):
    t, w = ready(game), game.globals().world
    assert t.Pull()
    w.members[3].guid = "0x0000000000000099"
    t.Inspect()
    t.Poll()
    assert t.run.stage == "INTERRUPTED"


def test_reload_never_replays_pull(game):
    t = ready(game)
    assert t.Pull()
    t.OnEvent("PLAYER_LOGIN")
    assert t.run.stage == "INTERRUPTED"
    assert not t.Pull()
    assert len(game.globals().world.sent) == 1


def test_panel_can_be_constructed_with_legacy_frame_methods(game):
    game.globals().KabuTest.UI()
    assert game.globals().KabuTest.panel is not None
