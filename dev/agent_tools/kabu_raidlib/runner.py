"""One agent-owned attempt through existing server command paths."""
import collections
import json
import math
from pathlib import Path
import re
import struct
import time

from .runtime import Database, GateError, require
from .state import State, entry
from .transport import ACCOUNT, NAME, Client


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def member_problems(row, native, resources=False):
    problems = []
    if not row["online"]:
        problems.append("database_offline")
    if row["level"] != 70:
        problems.append("database_level=" + str(row["level"]))
    if not native["visible"]:
        problems.append("not_visible")
    if native["level"] != 70:
        problems.append("native_level=" + str(native["level"]))
    if native["dead"] or native["maxhp"] <= 0:
        problems.append("dead_or_unknown_health")
    if native["combat"]:
        problems.append("in_combat")
    if resources and (native["hp"] != native["maxhp"] or native["mana"] != native["maxmana"]):
        problems.append("resources_not_full")
    return problems


def classify_fill(text):
    if any(part in text for part in ("没有空闲", "补位暂停", "招募已停止", "无法全部安排",
                                     "账号池为空", "等级过低", "专精人数超额", "核心拒绝", "招募失败")):
        return "rejected"
    if "正在" in text or "等待" in text or "3秒后自动" in text:
        return "pending"
    if "已补齐25人" in text or "25p 阵容已就绪" in text:
        return "complete"
    return "other"


def active_trash_spawns(trash, groups, conditions, worldstates):
    """Only exclude slots whose native worldstate equality condition is false."""
    by_spawn=collections.defaultdict(list)
    for group in groups:
        by_spawn[group["Guid"]].append(group)
    active,disabled=[],[]
    for spawn in trash:
        links=by_spawn[spawn["guid"]]
        require(len(links)==1,"Trash slot must have exactly one native spawn group")
        group=links[0]
        require(not group["WorldStateExpression"],"Unsupported trash worldstate expression")
        condition_id=group["WorldState"]
        enabled=True
        if condition_id:
            condition=conditions.get(condition_id)
            require(condition is not None,"Missing trash spawn condition")
            require(condition["type"]==42 and condition["value2"]==1
                    and condition["value4"]==0 and condition["flags"]==0,
                    "Unsupported trash spawn condition")
            variable=condition["value1"]
            require(variable in worldstates,"Native trash worldstate was not observed")
            enabled=worldstates[variable]==condition["value3"]
        (active if enabled else disabled).append(spawn)
    require(active,"No active trash slots; preserve and inspect encounter state")
    return active,disabled


class Attempt:
    def __init__(self, cfg, runtime, directory, mode, prerequisite_clear=False):
        self.cfg, self.runtime, self.base, self.mode = cfg, runtime, Path(directory), mode
        self.db, self.state, self.client = Database(cfg), State(), None
        self.phase, self.chats, self.events = "created", [], []
        self.roster, self.bot_roster = [], []
        self.extra_owned = set()
        self.prerequisite_clear = prerequisite_clear
        self.last_ping, self.sequence, self.last_progress = 0, 0, 0
        self.boss, self.observer = None, None
        self.result = dict(mode=mode, started=time.time(), pull_issued=False,
                           combat_observed=False, phase=self.phase, result="RUNNING")
        write_json(self.base/"runtime.json",runtime)

    def note(self, kind, **values):
        row = dict(time=time.time(), phase=self.phase, kind=kind)
        row.update(values)
        with (self.base/"agent_events.jsonl").open("a",encoding="utf-8") as out:
            out.write(json.dumps(row,ensure_ascii=False,default=str)+"\n")
        if kind in ("phase", "progress", "result"):
            print(json.dumps(row,ensure_ascii=True,default=str),flush=True)

    def set_phase(self, name):
        self.phase = self.result["phase"] = name
        write_json(self.base/"status.json",self.result)
        self.note("phase")

    def packet(self, name, payload):
        self.state.feed(name,payload)
        if name == "SMSG_MESSAGECHAT":
            fragments = re.findall(rb"[^\x00-\x1f]{5,}",payload)
            for fragment in fragments:
                self.chats.append((time.time(),fragment.decode("utf-8",errors="replace")))
        if name == "MSG_RAID_READY_CHECK":
            # Ordinary human session acknowledges its own ready state.
            self.ready_requested = True

    def pump(self, seconds=.2):
        until = time.monotonic()+seconds
        while time.monotonic() < until:
            self.client.pump(min(.1,max(.001,until-time.monotonic())))
            if getattr(self,"ready_requested",False):
                self.ready_requested=False
                self.client.send("MSG_RAID_READY_CHECK",b"\x01")
            if time.monotonic()-self.last_ping >= 20:
                self.sequence += 1
                self.client.send("CMSG_PING",struct.pack("<II",self.sequence,20))
                self.last_ping=time.monotonic()
        require(not self.state.errors, "Packet decode errors: " + str(dict(self.state.errors)))

    def wait(self, predicate, label, seconds=30):
        until = time.monotonic()+seconds
        while time.monotonic() < until:
            self.pump()
            value=predicate()
            if value:
                return value
            if time.monotonic()-self.last_progress >= 10:
                self.note("progress",waiting=label)
                self.last_progress=time.monotonic()
        raise GateError("Timeout: " + label)

    def chat(self, text):
        self.note("command",text=text)
        self.client.action({"chat":text})

    def teleport(self, x,y,z,map_id=565, *, cleanup=False):
        require(cleanup or not (self.base/"pull_once.json").exists(), "No teleport after pull reservation")
        self.chat(".go xyz %.3f %.3f %.3f %d" % (x,y,z,map_id))
        def arrived():
            p=self.client.position
            return p and p[0]==map_id and math.dist(p[1:4],(x,y,z))<2
        self.wait(arrived,"observer teleport acknowledgement")
        self.pump(1)

    def group(self):
        return self.db.read("tbccharacters",
            "SELECT c.guid,c.name,c.account,c.class,c.race,c.level,c.online,c.map,g.groupId,g.subgroup "
            "FROM group_member g JOIN characters c ON c.guid=g.memberGuid "
            "WHERE g.groupId=(SELECT groupId FROM group_member WHERE memberGuid=%s) ORDER BY c.guid",
            (self.observer,))

    def instance(self):
        rows=self.db.read("tbccharacters",
            "SELECT i.* FROM instance i JOIN group_instance gi ON gi.instance=i.id "
            "JOIN `groups` g ON g.leaderGuid=gi.leaderGuid JOIN group_member m ON m.groupId=g.groupId "
            "WHERE m.memberGuid=%s AND i.map=565",(self.observer,))
        require(len(rows)==1,"Current group must bind exactly one native map565 instance")
        return rows[0]

    def login(self):
        self.set_phase("login")
        # Retain object even on constructor failure so every initialized resource closes.
        self.client=Client.__new__(Client)
        self.client.__init__(self.base,self.runtime["host"],self.db,self.packet)
        self.observer=self.client.guid
        require(not self.group(),"Dedicated observer has a stale/existing group; inspect before a new attempt")
        self.wait(lambda:self.state.row(self.observer)["level"],"native observer fields")
        level=self.state.row(self.observer)["level"]
        self.client.action({"select":self.observer})
        if level != 70:
            self.chat(".levelup " + str(70-level))
        self.wait(lambda:self.state.row(self.observer)["level"]==70,"observer actual level70")
        self.chat(".gm on")
        self.teleport(-1863.7,5430,-9.7,530)
        write_json(self.base/"observer.json",dict(guid=self.observer,name=NAME,account=ACCOUNT,
                   native=self.state.row(self.observer)))

    def pool_diagnostic(self):
        ids=self.runtime["accounts"]
        sql=("SELECT c.guid,c.race,c.level,c.online,c.account,"
             "EXISTS(SELECT 1 FROM group_member g WHERE g.memberGuid=c.guid) AS grouped,"
             "EXISTS(SELECT 1 FROM ai_playerbot_random_bots a WHERE a.bot=c.guid AND a.owner=0 AND a.event='add') AS rotation "
             "FROM characters c WHERE c.class=11 AND c.account IN ("+",".join(["%s"]*len(ids))+")")
        rows=self.db.read("tbccharacters",sql,ids)
        stages=dict(all_druids=len(rows))
        for label, condition in (("level70",lambda r:r["level"]==70),
                                 ("horde",lambda r:r["race"]==6),
                                 ("offline",lambda r:not r["online"]),
                                 ("ungrouped",lambda r:not r["grouped"]),
                                 ("not_rotation",lambda r:not r["rotation"])):
            rows=[r for r in rows if condition(r)]
            stages[label]=len(rows)
        write_json(self.base/"pool_diagnostic.json",dict(stages=stages,remaining=rows,
                   limitation="Database filters only; runtime reservation/quarantine still decided by server"))

    def recruit(self):
        self.set_phase("recruit")
        self.pool_diagnostic()
        command=".补位25" if self.mode=="fill25" else ".添加 25p"
        expected=25 if self.mode=="fill25" else 26
        began=time.time()
        self.chat(command)
        recovered=set()
        def complete():
            nonlocal began
            rows=self.group()
            self.roster=rows
            self.bot_roster=[r for r in rows if r["guid"]!=self.observer]
            self.extra_owned.update(r["guid"] for r in self.bot_roster)
            fresh=[text for at,text in self.chats if at>=began]
            paused=next(((at,text) for at,text in self.chats if at>=began
                         and "25p 要求现有团员为在线、存活、脱战" in text and at not in recovered),None)
            if paused and self.mode=="full25":
                recovered.add(paused[0])
                self.note("recruit_state_pause",reply=paused[1],members=rows)
                cursor=len(self.chats)
                self.chat(".添加 状态")
                self.wait(lambda:any("当前没有等待中的招募" in text for _,text in self.chats[cursor:]),
                          "previous recruitment request finished",10)
                self.gather_outside()
                self.wait(lambda:all(not member_problems(r,self.state.row(r["guid"])) for r in self.roster),
                          "existing recruited members ready",30)
                began=time.time()
                self.chat(command)
                self.set_phase("recruit")
                return None
            rejection=next((text for text in fresh if classify_fill(text)=="rejected"),None)
            if rejection:
                self.pool_diagnostic()
                write_json(self.base/"recruit_failure_members.json",rows)
                raise GateError(rejection)
            require(len(rows)<=expected,"Recruitment exceeded configured actual group size")
            return rows if len(rows)==expected and any(classify_fill(t)=="complete" for t in fresh) else None
        self.roster=self.wait(complete,"actual members + fresh recruitment completion receipt",240)
        self.bot_roster=[r for r in self.roster if r["guid"]!=self.observer]
        # The native preset permits socketless bots on the same account. Full25
        # still replaces its melee seats before validating the final test roster.
        if self.mode=="fill25":
            require(len({r["account"] for r in self.roster})==len(self.roster),"Accounts overlap")
        require(all(r["level"]==70 and r["online"] for r in self.roster),"Recruitment left offline/non70 members")
        require(all(r["account"] in self.runtime["accounts"] for r in self.bot_roster),"Non-public actor")
        write_json(self.base/"roster.json",self.roster)
        self.note("progress",actual_group=len(self.roster),bots=len(self.bot_roster),observer=1)

    def manifest(self):
        spawns=self.db.read("tbcmangos","SELECT c.guid,c.id,c.position_x,c.position_y,c.position_z,"
            "c.spawntimesecsmin,c.spawntimesecsmax FROM creature c LEFT JOIN creature_template t ON t.Entry=c.id "
            "WHERE c.map=565 ORDER BY c.guid")
        alternatives=self.db.read("tbcmangos","SELECT s.Guid,e.Entry FROM spawn_group_spawn s "
            "JOIN creature c ON c.guid=s.Guid JOIN spawn_group_entry e ON e.Id=s.Id WHERE c.map=565")
        groups=collections.defaultdict(set)
        for row in alternatives:
            groups[row["Guid"]].add(row["Entry"])
        bosses={18831,18832,18834,18835,18836,19044}
        trash=[]
        for row in spawns:
            if row["id"] in bosses:
                continue
            possible=groups[row["guid"]] if row["id"]==0 else {row["id"]}
            require(possible and possible<={19389,21350},"Unknown spawn; preserve and stop: "+str(row["guid"]))
            require(row["spawntimesecsmin"]>=3600,"Trash respawn too short for this attempt")
            row["possible_entries"]=sorted(possible)
            trash.append(row)
        require(len(trash)==12 and sum(r["id"]==0 for r in trash)==9,"Native trash manifest changed")
        write_json(self.base/"spawn_manifest.json",dict(spawns=spawns,alternatives=alternatives,trash=trash))
        return spawns,trash

    def replace_member(self, old, class_id, profile):
        """Use native login/invite and an account absent from the current group."""
        self.roster=self.group()
        require(any(r["guid"]==old["guid"] for r in self.roster),"Replacement seat is no longer in owned group")
        accounts=self.runtime["accounts"]
        candidates=self.db.read("tbccharacters",
            "SELECT c.guid,c.name,c.account,c.class,c.race,c.level FROM characters c WHERE c.class=%s AND c.level=70 "
            "AND c.race IN (2,5,6,8,10) AND c.online=0 AND c.account IN ("+",".join(["%s"]*len(accounts))+") "
            "AND NOT EXISTS (SELECT 1 FROM group_member g WHERE g.memberGuid=c.guid) "
            "AND NOT EXISTS (SELECT 1 FROM characters active WHERE active.account=c.account AND active.online=1) "
            "AND NOT EXISTS (SELECT 1 FROM ai_playerbot_random_bots a WHERE a.bot=c.guid AND "
            "((a.owner=0 AND a.event='add') OR (a.event='specQuarantine' AND a.value<>0))) ORDER BY c.guid",
            [class_id,*accounts])
        used={r["account"] for r in self.roster}
        candidate=next((r for r in candidates if r["account"] not in used),None)
        require(candidate is not None,"No unused public70 Horde account for replacement profile: "+profile)
        require(old["guid"] in self.extra_owned, "Unowned replacement seat")
        self.note("replacement",old=old,new=candidate,profile=profile)
        self.client.send("CMSG_GROUP_UNINVITE",old["name"].encode()+b"\0")
        self.wait(lambda:not any(r["guid"]==old["guid"] for r in self.group()),"old member leaves owned group")
        self.wait(lambda:self.db.read("tbccharacters","SELECT guid FROM characters WHERE guid=%s AND online=0",
                                     (old["guid"],)),"replaced member logout",30)
        self.chat(".bot add "+candidate["name"])
        self.wait(lambda:self.db.read("tbccharacters","SELECT guid FROM characters WHERE guid=%s AND online=1",
                                     (candidate["guid"],)),"single replacement bot login",60)
        self.client.send("CMSG_GROUP_INVITE",candidate["name"].encode()+b"\0"+struct.pack("<I",0))
        self.wait(lambda:any(r["guid"]==candidate["guid"] for r in self.group()),"replacement native invite")
        self.extra_owned.add(candidate["guid"])
        self.client.send("CMSG_GROUP_CHANGE_SUB_GROUP",candidate["name"].encode()+b"\0"+bytes([old["subgroup"]]))
        self.wait(lambda:any(r["guid"]==candidate["guid"] and r["subgroup"]==old["subgroup"] for r in self.group()),
                  "replacement subgroup acknowledgement")
        self.roster=self.group()
        self.bot_roster=[r for r in self.roster if r["guid"]!=self.observer]
        require(len(self.roster)==26 and len(self.bot_roster)==25,"Replacement changed actor count")
        return next(r for r in self.bot_roster if r["guid"]==candidate["guid"])

    def ranged_profiles(self):
        """Reuse the previous Gruul preparation: three melee -> fire, enhance -> elemental.

        The existing25p preset has seven inner-circle actors, exceeding Gruul's
        five slots. Keep the established3T/7H/15ranged test specification.
        """
        self.set_phase("ranged_profiles")
        names={}
        profiles={}
        for _,text in self.chats:
            match=re.search(r"招募成功：([^（]+)（([^）]+)）已入队",text)
            if match:
                names[match[2]]=match[1]
                profiles[match[1]]=match[2]
        changes=[]
        for profile in ("武器战","狂暴战","战斗贼"):
            require(profile in names,"Missing actual preset recruitment receipt: "+profile)
            old=next(r for r in self.bot_roster if r["name"]==names[profile])
            candidate=self.replace_member(old,8,"火法")
            profiles[candidate["name"]]="火法"
            changes.append(dict(old=old,new=candidate,profile="火法"))
        require("增强萨" in names,"Missing actual enhancement shaman recruitment receipt")
        changes.append(dict(new=next(r for r in self.bot_roster if r["name"]==names["增强萨"]),profile="元素萨"))
        profiles[names["增强萨"]]="元素萨"
        # Keep the observer and first remaining bot per account. Replace only
        # surplus seats, preserving their actual recruited class/profile.
        used={next(r["account"] for r in self.roster if r["guid"]==self.observer)}
        for old in list(self.bot_roster):
            if old["account"] not in used:
                used.add(old["account"])
                continue
            require(old["name"] in profiles,"Missing actual profile receipt for duplicate account member: "+old["name"])
            candidate=self.replace_member(old,old["class"],profiles[old["name"]])
            used.add(candidate["account"])
            changes=[c for c in changes if c["new"]["guid"]!=old["guid"]]
            changes.append(dict(old=old,new=candidate,profile=profiles[old["name"]]))
        # Normal summon is needed for selection/respecialization; no scenario or SQL writes.
        for change in changes:
            actor=change["new"]
            for attempt in range(3):
                self.chat(".summon "+actor["name"])
                try:
                    self.wait(lambda:self.state.row(actor["guid"])["visible"],"replacement visible",45)
                    break
                except GateError:
                    if attempt == 2:
                        raise
                    self.note("summon-retry",actor=actor)
            self.specialize_member(actor,change["profile"])
        self.roster=self.group()
        self.bot_roster=[r for r in self.roster if r["guid"]!=self.observer]
        require(len(self.roster)==26 and len(self.bot_roster)==25,"Ranged preparation changed actor count")
        require(len({r["account"] for r in self.roster})==26,"Final accounts overlap after native replacements")
        require(all(r["level"]==70 and r["online"] for r in self.roster),"Final roster left offline/non70 members")
        write_json(self.base/"roster.json",self.roster)
        write_json(self.base/"ranged_profile_receipts.json",changes)

    def specialize_member(self, actor, profile):
        # A visible bot may still be teleporting or casting its normal buffs.
        # These native admission rejections happen before the spec transaction.
        transient=("切换失败：请在机器人存活、脱战且未传送或施法时切换专精",
                   "请等待全队存活、脱战，且不在飞行或传送中后切天赋。")
        deadline=time.monotonic()+30
        while True:
            cursor=len(self.chats)
            self.client.action({"select":actor["guid"]})
            self.chat(".切天赋 "+profile)
            success=actor["name"]+"已完整切换为"+profile
            def response():
                return next((text for _,text in self.chats[cursor:]
                             if success in text or "切换失败：" in text or text in transient),None)
            reply=self.wait(response,"native profile response: "+actor["name"],30)
            if success in reply:
                return
            require(reply in transient,reply)
            self.note("profile_not_ready",actor=actor["name"],reply=reply,native=self.state.row(actor["guid"]))
            require(time.monotonic()<deadline,"Profile admission still not ready: "+actor["name"]+": "+reply)
            self.pump(1)

    def clear(self):
        self.set_phase("clearance")
        spawns,trash=self.manifest()
        self.chat(".bot cmd * stay")
        self.pump(2)
        # Recruited actors stay at their native login locations during GM clearance.
        require(all(self.state.row(r["guid"])["combat"] is False for r in self.roster),"Member already fighting")
        self.teleport(95,192,-10)
        self.current_instance=self.instance()["id"]
        static_trash=trash
        trash,disabled=self.active_trash(trash)
        self.clear_spawn_guids=[r["guid"] for r in trash]
        expected_count=len(trash)
        cache=Path(__file__).resolve().parents[4]/"_agent_tmp"/"kabu_raid_clearance"/(
            str(self.runtime["pid"])+"_"+str(self.current_instance)+".json")
        prior=json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else None
        reuse=bool(prior and prior["server_pid"]==self.runtime["pid"]
                   and prior["server_md5"]==self.runtime["md5"]
                   and prior["instance"]==self.current_instance
                   and set(prior["db_spawn_guids"])==set(self.clear_spawn_guids)
                   and expected_count<=len(prior["cleared"])<=len(static_trash))
        if reuse:
            self.verify_respawns()
        cleared={}
        # Still sweep inactive coordinates: a previously spawned pack may remain
        # in memory after its condition changes when despawn-on-fail is absent.
        for spawn in static_trash:
            self.teleport(*(float(spawn[k]) for k in ("position_x","position_y","position_z")))
            for guid in list(self.state.visible):
                if entry(guid) not in {19389,21350}:
                    continue
                row=self.state.row(guid)
                require(row["maxhp"]>0,"Unknown trash health")
                if row["hp"]>0:
                    self.client.action({"select":guid})
                    self.chat(".die")
                    self.wait(lambda:self.state.row(guid)["hp"]==0,"native trash death",8)
                cleared[guid]=dict(guid=guid,entry=entry(guid),hp=0)
        # Corpses can leave visibility during the point-by-point sweep. Retain
        # this session's native zero-health observations, tied to the DB spawns;
        # the complete future respawn ledger below independently confirms death.
        for guid in self.state.objects:
            if entry(guid) in {19389,21350}:
                row=self.state.row(guid)
                if row["maxhp"]>0 and row["hp"]==0:
                    cleared[guid]=dict(guid=guid,entry=entry(guid),hp=0)
        require(len(cleared)<=len(static_trash),"Unexpected extra native trash; inspect before preparing")
        if len(cleared)<expected_count:
            require(reuse,"Did not observe all%d active native trash corpses and no same-process clearance receipt exists" % expected_count)
            cleared={r["guid"]:r for r in prior["cleared"]}
        self.verify_respawns()
        receipt=dict(instance=self.current_instance,cleared=list(cleared.values()),
                     db_spawn_guids=self.clear_spawn_guids,id0_count=sum(r["id"]==0 for r in trash),time=time.time(),
                     static_db_spawn_guids=[r["guid"] for r in static_trash],
                     inactive_db_spawn_guids=[r["guid"] for r in disabled],
                     server_pid=self.runtime["pid"],server_md5=self.runtime["md5"],
                     previous_receipt=prior.get("source_receipt") if reuse else None,
                     source_receipt=str(self.base/"clearance.json"))
        write_json(self.base/"clearance.json",receipt)
        cache.parent.mkdir(parents=True,exist_ok=True)
        write_json(cache,receipt)
        self.set_phase("native_prerequisite")
        progress=self.instance()
        if (progress.get("data") or "").split()[:1] != ["3"]:
            require(self.prerequisite_clear,"Maulgar not DONE; use an existing completed native instance or explicitly select --gm-clear-prerequisite")
            receipt=[]
            for target in (18832,18834,18835,18836,18831):
                spawn=next(s for s in spawns if s["id"]==target)
                self.teleport(*(float(spawn[k]) for k in ("position_x","position_y","position_z")))
                actors=self.wait(lambda:self.state.actors(target),"native prerequisite actor")
                require(len(actors)==1,"Ambiguous prerequisite actor")
                guid=actors[0]
                self.client.action({"select":guid})
                if self.state.row(guid)["hp"]>0:
                    self.chat(".die")
                    self.wait(lambda:self.state.row(guid)["hp"]==0,"native prerequisite death",8)
                receipt.append(dict(entry=target,guid=guid))
            write_json(self.base/"prerequisite_clear.json",dict(method="Native GM kills, not a Maulgar strategy test",
                       kills=receipt,progress_sql_written=False))
        self.wait(lambda:(self.instance().get("data") or "").split()==["3","0"],"native Maulgar DONE / Gruul not started")
        # Cleared native patrol point previously used by this exact local fixture.
        point=next(s for s in trash if abs(float(s["position_x"])-178.031)<.01
                   and abs(float(s["position_y"])-373.566)<.01)
        self.teleport(*(float(point[k]) for k in ("position_x","position_y","position_z")))
        self.boss=self.wait(lambda:self.state.actors(19044),"Gruul visible")[0]
        self.require_boss_idle()
        # Verify both native gates in the same session, not just saved encounter text.
        for gate in (183817,184662):
            values=[obj for guid,obj in self.state.objects.items() if entry(guid)==gate and obj.get("type")==5]
            require(len(values)==1 and values[0]["fields"].get(14,0)==0,"Native gate not observed open: "+str(gate))

    def gather_outside(self):
        # Native .summon refuses instance-to-instance transfers. Gather on the
        # observer's outdoor map before entering the clean encounter instance.
        self.set_phase("gather_outside")
        require(self.client.position[0]==530,"Outdoor gathering requires the original staging map")
        self.chat(".bot cmd * stay")
        for actor in self.bot_roster:
            self.chat(".summon "+actor["name"])
            def arrived():
                row=self.state.row(actor["guid"])
                # GetClosePoint may place a summoned member beyond ten yards
                # when the raid surrounds the GM. Current visibility confirms
                # the shared outdoor map; no arbitrary proximity gate is needed.
                return row["visible"]
            self.wait(arrived,"outdoor arrival: "+actor["name"],30)
        write_json(self.base/"outdoor_gather.json",dict(world=self.client.position,
                   members=[self.state.row(r["guid"]) for r in self.roster]))

    def active_trash(self, trash):
        groups=self.db.read("tbcmangos","SELECT s.Guid,g.Id,g.WorldState,g.WorldStateExpression "
            "FROM spawn_group_spawn s JOIN spawn_group g ON g.Id=s.Id "
            "JOIN creature c ON c.guid=s.Guid WHERE c.map=565")
        ids=sorted({r["WorldState"] for r in groups if r["WorldState"]})
        conditions=self.db.read("tbcmangos","SELECT * FROM conditions WHERE condition_entry IN ("+
            ",".join(["%s"]*len(ids))+")",ids) if ids else []
        require({r["condition_entry"] for r in conditions}==set(ids),"Missing native spawn conditions")
        needed={r["value1"] for r in conditions}
        cursor=len(self.chats)
        self.chat(".worldstate variables")
        def observed():
            values={int(key):int(value) for _,text in self.chats[cursor:]
                    for key,value in re.findall(r"Id: (\d+) Val: (-?\d+)",text)}
            return values if needed<=values.keys() else None
        values=self.wait(observed,"native map spawn worldstates",10)
        active,disabled=active_trash_spawns(trash,groups,
            {r["condition_entry"]:r for r in conditions},values)
        write_json(self.base/"active_trash_manifest.json",dict(instance=self.current_instance,
            server_pid=self.runtime["pid"],time=time.time(),worldstates=values,
            conditions=conditions,groups=groups,active=active,inactive=disabled))
        return active,disabled

    def verify_respawns(self):
        rows=self.db.read("tbccharacters","SELECT guid,respawntime FROM creature_respawn WHERE instance=%s "
            "AND guid IN ("+",".join(["%s"]*len(self.clear_spawn_guids))+")",
            [self.current_instance,*self.clear_spawn_guids])
        require({r["guid"] for r in rows}==set(self.clear_spawn_guids)
                and all(r["respawntime"]>time.time()+660 for r in rows),"Trash respawn ledger incomplete/too soon")

    def require_boss_idle(self):
        row=self.state.row(self.boss)
        require(row["visible"] and row["hp"]==row["maxhp"] and row["maxhp"]>0
                and not row["combat"] and not row["dead"],"Gruul is not full, visible and idle")
        require(not any(src==self.boss or dst==self.boss for _,src,dst,_,amount in self.state.damage if amount>0),
                "Preparation already engaged Gruul; attempt consumed, no pull allowed")

    def stage(self):
        self.set_phase("stage")
        for row in self.bot_roster:
            self.chat(".summon " + row["name"])
            self.pump(.15)
        self.wait(lambda:all(self.state.row(r["guid"])["visible"] for r in self.roster),"all26 actual members visible",90)
        self.chat(".bot cmd * follow")
        self.chat(".bot prepare *")
        self.resources()
        write_json(self.base/"stage.json",dict(instance=self.current_instance,members=self.roster,
                   states=[self.state.row(r["guid"]) for r in self.roster]))

    def resources(self):
        def good():
            pending={r["name"]:member_problems(r,self.state.row(r["guid"]),True) for r in self.roster}
            pending={name:errors for name,errors in pending.items() if errors}
            self.pending=pending
            return not pending
        try:
            self.wait(good,"full resources/alive/out-of-combat/current visibility",180)
        except GateError:
            write_json(self.base/"pending_members.json",self.pending)
            raise
        self.require_boss_idle()

    def ready(self):
        self.set_phase("ready_check")
        self.verify_respawns()
        self.require_boss_idle()
        deadline=time.monotonic()+90
        while True:
            self.state.ready.clear()
            began=time.time()
            self.client.action({"select":self.boss})
            self.client.send("MSG_RAID_READY_CHECK")
            def locked():
                fresh=[text for at,text in self.chats if at>=began]
                error=next((t for t in fresh if "职责未锁定" in t or "换装未完成" in t),None)
                if error and "固定换装需存活、脱战且未施法/传送" in error:
                    return error
                require(error is None,error or "")
                return True if any("职责已锁定" in t and "共25人" in t for t in fresh) else None
            response=self.wait(locked,"fresh25-combatant ready duties",30)
            if response is True:
                break
            self.note("ready_gear_not_ready",reply=response)
            require(time.monotonic()<deadline,"Fixed gear admission still busy: "+response)
            self.pump(2)
            self.require_boss_idle()
        actors={r["guid"] for r in self.bot_roster}
        self.wait(lambda:all(self.state.ready.get(g,(False,0))[0]
                            and self.state.ready[g][1]>=began for g in actors),"all25bot ready responses",90)
        lines=[t for at,t in self.chats if at>=began]
        tanks=[r for r in self.bot_roster if any(r["name"]+"（bot）：主坦" in t for t in lines)]
        require(len(tanks)==1,"Cannot identify one actual bot main tank from this ready announcement")
        self.tank=tanks[0]
        self.prepare_pull_strategy()
        self.resources()
        self.verify_respawns()
        require(self.instance()["id"]==self.current_instance,"Instance changed during preparation")
        write_json(self.base/"ready.json",dict(time=time.time(),tank=self.tank,instance=self.current_instance,
                   bot_ready=sorted(actors),fresh_announcements=lines))

    def prepare_pull_strategy(self):
        def command(argument):
            cursor=len(self.chats)
            self.chat(".bot cmd "+self.tank["name"]+" co "+argument)
            return self.wait(lambda:next((text for _,text in self.chats[cursor:]
                                         if " Strategies: " in text),None),"main tank combat strategies",30)
        before=command("?")
        def enabled(text):
            return "pull" in {word.strip() for word in text.split(" Strategies: ",1)[1].split(",")}
        added=not enabled(before)
        if added:
            self.pull_strategy_added=self.tank["name"]
            after=command("+pull,?")
            require(enabled(after),"Main tank pull strategy not enabled")
        else:
            after=before
        write_json(self.base/"pull_strategy.json",dict(tank=self.tank,before=before,after=after,added=added))

    def fight(self):
        self.set_phase("pull_once")
        self.require_boss_idle()
        frozen={r["guid"] for r in self.roster}
        require({r["guid"] for r in self.group()}==frozen,"Roster changed before pull")
        require(self.state.group is not None
                and set(self.state.group["members"])|{self.observer}==frozen,
                "Native protocol roster differs before pull")
        with (self.base/"pull_once.json").open("x",encoding="utf-8") as guard:
            json.dump(dict(time=time.time(),tank=self.tank,boss=self.boss,allowed=1),guard)
        self.result["pull_issued"]=True
        write_json(self.base/"status.json",self.result)
        self.client.action({"select":self.boss})
        requested=time.time()
        self.chat(".bot cmd " + self.tank["name"] + " pull")
        first,last_sample,reset=None,0,None
        while True:
            self.pump(1)
            now=time.time()
            rejection=next((text for at,text in self.chats if at>=requested and text.startswith("未执行：")),None)
            if rejection and not first:
                self.result["opening_rejection"]=rejection
                return "NOT_STARTED"
            boss=self.state.row(self.boss)
            actors=[self.state.row(r["guid"]) for r in self.bot_roster]
            require(boss["visible"],"Boss lost from current visibility; result unknown")
            require(all(r["visible"] for r in actors),"A combatant left current visibility; result unknown")
            if boss["combat"] or any((src==self.boss or dst==self.boss) and amount>0
                                      for at,src,dst,spell,amount in self.state.damage if at>=requested):
                first=first or now
                self.result["combat_observed"]=True
            if first:
                self.result.update(engaged_at=first, combat_s=now-first, boss_guid=self.boss)
            if now-last_sample>=5:
                with (self.base/"fight_samples.jsonl").open("a",encoding="utf-8") as out:
                    out.write(json.dumps(dict(time=now,boss=boss,members=actors,
                                              group=self.state.group))+"\n")
                require(self.state.group is not None
                        and set(self.state.group["members"])|{self.observer}==frozen,
                        "Native protocol roster changed during combat")
                last_sample=now
                self.note("progress",boss_hp=boss["hp"],alive=sum(not r["dead"] for r in actors),combat=bool(first))
            if first and boss["hp"]==0 and boss["maxhp"]>0:
                return "KILL"
            if first and all(r["dead"] for r in actors):
                return "WIPE"
            if first and not boss["combat"] and not any(r["combat"] for r in actors) and boss["hp"]==boss["maxhp"]:
                reset=reset or now
                if now-reset>=5:
                    return "RESET"
            else:
                reset=None
            if not first and now-requested>=90:
                return "NOT_STARTED"
            if first and now-first>=480:
                return "TIMEOUT"

    def exit_owned(self, roster, *, recovery=False):
        """After two outdoor gathers, prefer recruitment's normal leave/logout."""
        from .group_cleanup import cleanup_lock
        ids = sorted(r["guid"] for r in roster)
        if not ids:
            return
        require(len(set(ids)) == len(ids) and self.observer not in ids
                and set(ids) <= self.extra_owned, "Unrecorded cleanup member")
        names = {r["guid"]: r["name"] for r in roster}
        group_id = None if recovery else roster[0]["groupId"]

        def rows():
            data = self.db.read("tbccharacters",
                "SELECT c.guid,c.name,c.online,m.groupId FROM characters c LEFT JOIN group_member m "
                "ON m.memberGuid=c.guid WHERE c.guid IN %s", (ids,))
            require({r["guid"]:r["name"] for r in data} == names, "Owned roster changed")
            return {r["guid"]:r for r in data}

        def events(label):
            data = self.db.read("tbccharacters",
                "SELECT * FROM ai_playerbot_random_bots WHERE owner=0 AND bot IN %s ORDER BY bot,event", (ids,))
            write_json(self.base / ("exit_"+label+"_events.json"), data)
            return list(data)

        def members():
            return {r["guid"] for r in self.group()}

        def confirm_idle(guid, *, private=False):
            require(self.client.position[0] == 530, "Observer outside cleanup map")
            if not self.state.row(guid)["visible"]:
                # Only drivers with a live per-GUID world probe may follow an unseen bot.
                probe = getattr(self, "states", None)
                require(callable(probe), "Unseen logout member without live world probe")
                live = probe([guid]).get(guid, {})
                require(live.get("guid") == str(guid) and live.get("map") == "530"
                        and live.get("inst") == "0" and live.get("combat") == "0",
                        "Cannot confirm owned outdoor member idle")
                actor = rows()[guid]
                require(actor["online"] and (members() == {self.observer, guid} if private
                        else not actor["groupId"] and not members()), "Unsafe GM follow party")
                self.chat(".appear " + names[guid])
                self.wait(lambda: self.client.position[0] == 530 and self.state.row(guid)["visible"],
                          "GM at owned outdoor member", 12)
            require(self.state.row(guid)["visible"] and not self.state.row(guid)["combat"],
                    "Cannot confirm outdoor member idle")

        def depart(guid):
            r = rows()[guid]
            if not r["online"]:
                return
            confirm_idle(guid)
            r = rows()[guid]
            if not r["online"]:
                return
            if r["groupId"]:
                # A bot may regroup after leaving. Never break another party.
                peers = self.db.read("tbccharacters",
                    "SELECT memberGuid FROM group_member WHERE groupId=%s", (r["groupId"],))
                party = {p["memberGuid"] for p in peers}
                require(guid in party and party <= set(ids), "Foreign or changed regroup")
                self.chat(".rndbot do "+names[guid]+" leave")
                self.wait(lambda: not rows()[guid]["groupId"], "owned regroup exit", 8)
                self.pump(1)
            r = rows()[guid]
            if not r["online"]:
                return
            require(not r["groupId"] and not members(), "Cannot form private logout party")
            name = names[guid].encode()
            self.client.send("CMSG_GROUP_INVITE", name + bytes(5))
            pair = {self.observer, guid}
            try:
                self.wait(lambda: members() == pair, "owned logout party", 20)
                self.pump(1)
                confirm_idle(guid, private=True)
                current = members()
                group = self.state.group or {}
                require(current == pair and group.get("leader") == self.observer
                        and set(group.get("members", {})) == {guid},
                        f"Invalid logout party target={guid} db={sorted(current)} "
                        f"leader={group.get('leader')} peers={sorted(group.get('members', {}))}")
                self.client.send("CMSG_MESSAGECHAT", struct.pack("<II",7,0)+name+b"\0logout\0")
                self.wait(lambda: not rows()[guid]["online"], "native master logout", 10)
            finally:
                if members() == pair:
                    self.client.send("CMSG_GROUP_DISBAND")
                    self.pump(1)
            self.wait(lambda: not members() and not rows()[guid]["groupId"], "release logout party", 10)

        with cleanup_lock():
            if recovery:
                require(not members(), "Recovery observer is already grouped")
            else:
                require(group_id and members() == set(ids) | {self.observer}
                        and all(r["groupId"] == group_id for r in rows().values()), "Raid changed before leave")
            before = events("before")
            try:
                if not recovery:
                    self.chat(".bot cmd * leave")
                    self.pump(2)
                    for r in self.group():
                        if r["guid"] != self.observer:
                            require(r["guid"] in names, "Foreign member after leave")
                            self.client.send("CMSG_GROUP_UNINVITE", r["name"].encode()+b"\0")
                            self.pump(.1)
                    self.wait(lambda: not members(), "observer raid release", 10)
                for _ in range(10):
                    if not any(r["online"] for r in rows().values()):
                        break
                    self.pump(.5)
                pending = rows()
                for guid in ids:
                    if pending[guid]["online"]:
                        depart(guid)
                final = rows()
                write_json(self.base/"exit_members.json", list(final.values()))
                require(not any(r["online"] or r["groupId"] for r in final.values()), "Owned exit incomplete")
            finally:
                after = events("after")
            # BotRecruitment expires only this raid's temporary membership marker.
            expected = [r for r in before if not (r["event"] == "recruitedGroup" and r["value"] == group_id)]
            require(after == expected, "Unexpected event changes during owned exit")


    def cleanup(self):
        if self.client and getattr(self.client,"sock",None) and self.observer:
            try:
                self.chat(".添加 取消")
                self.pump(1)
                # Never force-reset an ongoing fight or edit database online/group rows.
                if not any(self.state.row(r["guid"])["combat"] for r in self.roster):
                    if getattr(self,"pull_strategy_added",None):
                        self.chat(".bot cmd "+self.pull_strategy_added+" co -pull")
                        self.pump(1)
                    expected = {r["guid"] for r in self.bot_roster}
                    current = self.group()
                    actual = {r["guid"] for r in current if r["guid"] != self.observer}
                    require(actual == expected and actual <= self.extra_owned, "Cleanup roster changed")
                    self.roster=current
                    self.bot_roster=[r for r in current if r["guid"]!=self.observer]
                    self.teleport(-1863.7,5430,-9.7,530,cleanup=True)
                    rounds=[]
                    for number in (1,2):
                        self.gather_outside()
                        rounds.append(dict(number=number,time=time.time(),world=self.client.position,
                                           members=[r["guid"] for r in self.bot_roster]))
                    write_json(self.base/"cleanup_outdoor_summons.json",rounds)
                    self.set_phase("cleanup_owned_exit")
                    self.exit_owned(self.bot_roster)
                else:
                    self.result["cleanup_pending"]="Actors still in combat; no forced reset/disband"
            except Exception as error:
                self.result["cleanup_pending"]=type(error).__name__+": "+str(error)
        if self.client:
            self.client.close()

    def execute(self, prepare_only=False):
        try:
            self.login()
            self.recruit()
            if self.mode=="fill25":
                self.result["result"]="PREPARED_FILL25"
                self.result["limitation"]="24bots+human; GM observer excluded by Gruul duties. Full25 uses existing .添加25p."
            else:
                self.ranged_profiles()
                self.gather_outside()
                self.clear()
                self.stage()
                self.ready()
                self.result["result"]="PREPARED_FULL25" if prepare_only else self.fight()
        except (Exception, KeyboardInterrupt) as error:
            self.result["result"]="INTERRUPTED" if self.result["pull_issued"] else "PREPARATION_FAILED"
            self.result["error"]=type(error).__name__+": "+str(error)
            self.result["failed_phase"]=self.phase
            write_json(self.base/"failure_snapshot.json",dict(decode_errors=dict(self.state.errors),
                       members=[dict(**r,native=self.state.row(r["guid"])) for r in self.roster]))
        finally:
            self.cleanup()
            if self.observer:
                try:
                    owned={self.observer,*self.extra_owned,*[r["guid"] for r in self.roster]}
                    deadline=time.monotonic()+10
                    while True:
                        remaining=self.db.read("tbccharacters","SELECT c.guid,c.name,c.online,c.map,g.groupId "
                            "FROM characters c LEFT JOIN group_member g ON g.memberGuid=c.guid WHERE c.guid IN ("+
                            ",".join(["%s"]*len(owned))+")",list(owned))
                        if not any(r["online"] or r.get("groupId") for r in remaining) or time.monotonic()>=deadline:
                            break
                        time.sleep(.25)
                    write_json(self.base/"cleanup_receipt.json",remaining)
                    if any(r["online"] or r.get("groupId") for r in remaining):
                        self.result["cleanup_pending"]=self.result.get("cleanup_pending","Logout/group cleanup not yet acknowledged; inspect owned rows")
                except Exception as error:
                    self.result["cleanup_pending"]=type(error).__name__+": "+str(error)
            self.result["ended"]=time.time()
            self.result["phase"]=self.phase
            if self.result.get("combat_observed"):
                try:
                    from .dps import report
                    stats = report(self.base, self.result, self.bot_roster)
                    self.result["dps_check"] = dict(source=stats["source"], team_dps=stats["team_dps"],
                                                    report="DPS.md", details="dps.json")
                except Exception as error:
                    # Preserve the actual combat outcome and cleanup receipt on reporting failure.
                    self.result["dps_check"] = dict(pending=True, error=type(error).__name__+": "+str(error))
            write_json(self.base/"result.json",self.result)
            write_json(self.base/"status.json",self.result)
            self.note("result",**self.result)
            summary=["# Agent raid test report", "", "```json",json.dumps(self.result,ensure_ascii=False,indent=2),
                     "```", "", "Evidence: runtime.json, observer.json, roster.json, agent_events.jsonl, events.jsonl, packets.jsonl.",
                     "Full25 additionally: spawn_manifest.json, clearance.json, ready.json, fight_samples.jsonl.",
                     "A prepared result or kill is not proof of the specific AI mechanism under test."]
            (self.base/"REPORT.md").write_text("\n".join(summary),encoding="utf-8")
        return self.result
