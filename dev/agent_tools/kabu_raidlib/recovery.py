"""Finish only a recorded attempt's owned cleanup, without another boss pull."""
from datetime import datetime
import json
from pathlib import Path
import time

from .runner import Attempt, write_json
from .runtime import begin_logs, finish_logs, require


def recover_cleanup(cfg, runtime, directory):
    base=Path(directory)
    result=json.loads((base/"result.json").read_text(encoding="utf-8"))
    original=json.loads((base/"runtime.json").read_text(encoding="utf-8"))
    require(result["result"]!="RUNNING","Attempt is still running")
    require((runtime["pid"],runtime["md5"])==(original["pid"],original["md5"]),
            "Cleanup recovery requires the original local server process and binary")
    owned=json.loads((base/"cleanup_receipt.json").read_text(encoding="utf-8"))
    ids={r["guid"] for r in owned}
    observer=json.loads((base/"observer.json").read_text(encoding="utf-8"))["guid"]
    require(observer in ids and len(ids)==len(owned),"Invalid recorded ownership receipt")
    recorded=json.loads((base/"roster.json").read_text(encoding="utf-8"))
    active={r["guid"] for r in recorded}-{observer}
    baseline=base/"exit_before_events.json"
    if baseline.exists():
        require((base/"exit_after_events.json").exists(), "Missing previous exit event receipt")
        prior=json.loads(baseline.read_text(encoding="utf-8"))
        after=json.loads((base/"exit_after_events.json").read_text(encoding="utf-8"))
        groups_by_bot={r["guid"]:r.get("groupId") for r in recorded}
        expected=[r for r in prior if not (r["event"]=="recruitedGroup"
                  and r["value"]==groups_by_bot.get(r["bot"]) and r not in after)]
        require(after==expected,"Previous exit changed events; preserve pending status")
    require(active <= ids and all(not (r["online"] or r.get("groupId")) for r in owned
                                  if r["guid"] not in active | {observer}), "Unrecorded pending member")
    recovery=base/("cleanup_recovery_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    recovery.mkdir(exist_ok=False)
    a=Attempt(cfg,runtime,recovery,result["mode"])
    deadline=time.monotonic()+180
    a.set_phase("await_natural_cleanup")
    while True:
        online=a.db.read("tbccharacters","SELECT guid,name,account,map FROM characters WHERE online=1")
        require(all(r["guid"] in active | {observer} for r in online),"Another session is online; cleanup recovery stopped")
        member=a.db.read("tbccharacters","SELECT groupId FROM group_member WHERE memberGuid=%s",(observer,))
        pending=[r for r in online if r["guid"]==observer or r["map"]!=530]
        if not pending and not member:
            break
        require(time.monotonic()<deadline,"Owned actors have not naturally left the encounter/observer group")
        a.note("progress",waiting="native logout/encounter exit",online=len(online),
               pending=[r["name"] for r in pending],observer_group=member)
        time.sleep(10)
    require(all(r["account"] in runtime["accounts"] for r in online),"Owned actor is outside public bot accounts")
    groups=a.db.read("tbccharacters","SELECT peer.memberGuid FROM group_member peer JOIN group_member own "
                     "ON own.groupId=peer.groupId WHERE own.memberGuid IN ("+
                     ",".join(["%s"]*len(ids))+")",list(ids))
    require(all(r["memberGuid"] in active for r in groups),"Owned group contains an unowned actor")
    targets=a.db.read("tbccharacters","SELECT guid,name,account,online,map FROM characters WHERE guid IN ("+
                     ",".join(["%s"]*len(ids))+ ") AND guid<>%s",[*ids,observer])
    require({r["guid"] for r in targets}==ids-{observer}
            and all(r["account"] in runtime["accounts"] for r in targets),
            "Owned cleanup target identity changed")
    targets=[r for r in targets if r["guid"] in active]
    cursor=begin_logs(runtime,recovery)
    try:
        if targets:
            a.login()
            require(a.observer == observer, "Unexpected recovery observer")
            a.extra_owned.update(active)
            a.set_phase("owned_cleanup")
            for number in (1,2):
                for row in targets:
                    a.chat(".summon "+row["name"])
                    if row["online"]:
                        a.wait(lambda:a.state.row(row["guid"])["visible"],"owned outdoor visibility")
                        require(not a.state.row(row["guid"])["combat"],"Owned actor remains in combat")
                    a.pump(.15)
                a.pump(1)
                write_json(recovery/("outdoor_summon_"+str(number)+".json"),dict(
                    number=number,members=[row["guid"] for row in targets],time=time.time()))
            a.exit_owned(targets, recovery=True)
    finally:
        if a.client:
            a.client.close()
        finish_logs(cursor,recovery)
    deadline=time.monotonic()+30
    while True:
        rows=a.db.read("tbccharacters","SELECT c.guid,c.name,c.online,c.map,g.groupId FROM characters c "
            "LEFT JOIN group_member g ON g.memberGuid=c.guid WHERE c.guid IN ("+
            ",".join(["%s"]*len(ids))+")",list(ids))
        if not any(r["online"] or r["groupId"] for r in rows) or time.monotonic()>=deadline:
            break
        time.sleep(1)
    write_json(recovery/"cleanup_receipt.json",rows)
    require({r["guid"] for r in rows}==ids
            and not any(r["online"] or r["groupId"] or r["map"]!=530 for r in rows),
            "Owned cleanup still pending; inspect recovery receipt")
    write_json(recovery/"result_before_cleanup.json",result)
    result.pop("cleanup_pending",None)
    result["cleanup_complete"]=True
    result["cleanup_recovery"]=dict(directory=str(recovery),time=time.time(),owned=len(rows))
    write_json(base/"result.json",result)
    write_json(base/"status.json",result)
    with (base/"REPORT.md").open("a",encoding="utf-8") as report:
        report.write("\n\nOwned cleanup completed; original combat result unchanged.\n"+
                     json.dumps(result["cleanup_recovery"],ensure_ascii=False)+"\n")
    return result
