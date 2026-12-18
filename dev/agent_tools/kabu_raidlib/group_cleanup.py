"""Clear local public bots' persistent groups before the test observer logs in."""
from contextlib import contextmanager
import json
from pathlib import Path, PureWindowsPath
import time

from .runtime import Database, preflight, require, wsl


LOCK = Path(__file__).resolve().parents[4]/"_agent_tmp/kabu_raid_group_cleanup.lock"


def save(path, value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding="utf-8")


def wsl_output_path(directory):
    path=PureWindowsPath(directory)
    require(len(path.drive)==2 and path.drive[1]==":" and path.is_absolute(),"Expected local Windows output path")
    return "/mnt/"+path.drive[0].lower()+path.as_posix()[2:]


@contextmanager
def cleanup_lock():
    with LOCK.open("x",encoding="utf-8") as out:
        out.write(str(time.time()))
    try:
        yield
    finally:
        LOCK.unlink()


def has_bot_groups(db, accounts):
    marks=",".join(["%s"]*len(accounts))
    return bool(db.read("tbccharacters",
        "SELECT m.groupId FROM group_member m JOIN characters c ON c.guid=m.memberGuid "
        "WHERE c.account IN ("+marks+") UNION SELECT g.groupId FROM `groups` g "
        "JOIN characters c ON c.guid=g.leaderGuid WHERE c.account IN ("+marks+") LIMIT 1",
        accounts+accounts))


def plan_groups(groups, members, bot_guids):
    by_id={g["groupId"]:g for g in groups}
    ids=set(by_id)|{r["groupId"] for r in members}
    plans=[]
    for group_id in sorted(ids):
        rows=[r for r in members if r["groupId"]==group_id]
        removed=[r["memberGuid"] for r in rows if r["memberGuid"] in bot_guids]
        kept=sorted(r["memberGuid"] for r in rows if r["memberGuid"] not in bot_guids)
        group=by_id.get(group_id)
        disband=group is not None and len(kept)<2
        leader=None if group is None or disband else (
            group["leaderGuid"] if group["leaderGuid"] in kept else kept[0])
        plans.append(dict(group=group_id,removed=removed,kept=kept,disband=disband,
                          old_leader=group["leaderGuid"] if group else None,new_leader=leader))
    return plans


def clean_offline_groups(db, accounts, directory, assert_stopped):
    """One transaction; the existing local world must stay stopped throughout."""
    assert_stopped()
    with db.connect("tbccharacters") as conn:
        conn.begin()
        try:
            with conn.cursor() as q:
                q.execute("SELECT TABLE_NAME,ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA='tbccharacters' "
                          "AND TABLE_NAME IN ('characters','groups','group_member','group_instance')")
                engines=q.fetchall()
                require(len(engines)==4 and all(r["ENGINE"]=="InnoDB" for r in engines),
                        "Group cleanup needs transactional InnoDB tables")
                marks=",".join(["%s"]*len(accounts))
                q.execute("SELECT guid,account,online FROM characters WHERE account IN ("+marks+") FOR UPDATE",accounts)
                bots=q.fetchall()
                require(all(r["online"]==0 for r in bots),"Public bot still online; no group SQL written")
                bot_ids={r["guid"] for r in bots}
                if not bot_ids:
                    conn.rollback()
                    return dict(removed_bots=0,disbanded_groups=0,remaining_bot_members=0)
                bot_marks=",".join(["%s"]*len(bot_ids))
                q.execute("SELECT groupId FROM group_member WHERE memberGuid IN ("+bot_marks+") FOR UPDATE",list(bot_ids))
                ids={r["groupId"] for r in q.fetchall()}
                q.execute("SELECT * FROM `groups` WHERE leaderGuid IN ("+bot_marks+") FOR UPDATE",list(bot_ids))
                ids.update(r["groupId"] for r in q.fetchall())
                groups,members,binds=[],[],[]
                if ids:
                    group_marks=",".join(["%s"]*len(ids))
                    q.execute("SELECT * FROM `groups` WHERE groupId IN ("+group_marks+") FOR UPDATE",list(ids))
                    groups=q.fetchall()
                    q.execute("SELECT m.*,c.account,c.online FROM group_member m LEFT JOIN characters c "
                              "ON c.guid=m.memberGuid WHERE m.groupId IN ("+group_marks+") FOR UPDATE",list(ids))
                    members=q.fetchall()
                    require(all(r["online"]==0 for r in members),"Affected group has online/unknown member")
                    leaders=sorted({g["leaderGuid"] for g in groups})
                    if leaders:
                        q.execute("SELECT * FROM group_instance WHERE leaderGuid IN ("+
                                  ",".join(["%s"]*len(leaders))+") FOR UPDATE",leaders)
                        binds=q.fetchall()
                plans=plan_groups(groups,members,bot_ids)
                save(Path(directory)/"group_cleanup_before.json",dict(accounts=accounts,bots=bots,
                     groups=groups,members=members,group_instance=binds,plan=plans))
                assert_stopped()
                removed=0
                release_leaders=set()
                for p in plans:
                    if p["removed"]:
                        q.execute("DELETE FROM group_member WHERE groupId=%s AND memberGuid IN ("+
                                  ",".join(["%s"]*len(p["removed"]))+")",[p["group"],*p["removed"]])
                        require(q.rowcount==len(p["removed"]),"Group membership changed; rollback")
                        removed+=q.rowcount
                    if p["disband"]:
                        # Native Group::RemoveMember also disbands when fewer than two remain.
                        q.execute("DELETE FROM group_member WHERE groupId=%s",(p["group"],))
                        q.execute("DELETE FROM `groups` WHERE groupId=%s",(p["group"],))
                    elif p["new_leader"] is not None:
                        group=next(g for g in groups if g["groupId"]==p["group"])
                        tank=group["mainTank"] if group["mainTank"] in p["kept"] else 0
                        assistant=group["mainAssistant"] if group["mainAssistant"] in p["kept"] else 0
                        looter=group["looterGuid"] if group["looterGuid"] in p["kept"] else p["new_leader"]
                        q.execute("UPDATE `groups` SET leaderGuid=%s,mainTank=%s,mainAssistant=%s,looterGuid=%s WHERE groupId=%s",
                                  (p["new_leader"],tank,assistant,looter,p["group"]))
                    if p["old_leader"] is not None and (p["disband"] or p["old_leader"]!=p["new_leader"]):
                        release_leaders.add(p["old_leader"])
                for leader in sorted(release_leaders):
                    q.execute("SELECT groupId FROM `groups` WHERE leaderGuid=%s LIMIT 1",(leader,))
                    if not q.fetchall():
                        q.execute("DELETE FROM group_instance WHERE leaderGuid=%s",(leader,))
                q.execute("SELECT memberGuid FROM group_member WHERE memberGuid IN ("+bot_marks+")",list(bot_ids))
                require(not q.fetchall(),"Public bot group membership remains; rollback")
                q.execute("SELECT groupId FROM `groups` WHERE leaderGuid IN ("+bot_marks+")",list(bot_ids))
                require(not q.fetchall(),"Public bot still leads a group; rollback")
                assert_stopped()
                conn.commit()
                result=dict(removed_bots=removed,disbanded_groups=sum(p["disband"] for p in plans),
                            remaining_bot_members=0,groups_processed=len(plans),committed=True)
                save(Path(directory)/"group_cleanup_after.json",result)
                return result
        except BaseException:
            conn.rollback()
            raise


PIDS = "import json,subprocess; print(json.dumps(subprocess.run(['pgrep','-x','mangosd'],capture_output=True,text=True).stdout.split()))"


def assert_world_stopped():
    require(not json.loads(wsl(PIDS)),"World must be stopped before editing offline group rows")


STOP = r'''
from pathlib import Path
import hashlib,json,os,stat,subprocess,sys
r=json.loads(sys.argv[1]); pid=r['pid']
assert subprocess.run(['pgrep','-x','mangosd'],capture_output=True,text=True).stdout.split()==[str(pid)]
assert hashlib.md5(Path('/proc/%s/exe'%pid).read_bytes()).hexdigest()==r['md5']
args=[v.decode() for v in Path('/proc/%s/cmdline'%pid).read_bytes().split(b'\0') if v]
root=Path(r['root'])
assert args==[r['binary'],'-c',str(root/'mangosd.conf'),'-p',str(root/'aiplayerbot.conf'),'-a',str(root/'ahbot.conf')]
fifo=Path('/proc/%s/fd/0'%pid).resolve()
assert stat.S_ISFIFO(fifo.stat().st_mode) and root in fifo.parents,'A current local console FIFO is required'
keys={'BOT_METRICS','BOT_KARA_AUDIT','BOT_MOVE_TRACE','BOT_BEHAVIOR_AUDIT','PB_PULL_ADMISSION_TRACE'}
env=dict(v.decode().split('=',1) for v in Path('/proc/%s/environ'%pid).read_bytes().split(b'\0') if b'=' in v)
saved={k:v for k,v in env.items() if k in keys}
fd=os.open(fifo,os.O_WRONLY|os.O_NONBLOCK)
os.write(fd,b'server shutdown 1\n'); os.close(fd)
print(json.dumps(dict(args=args,cwd=str(root),audit_env=saved,old_pid=pid)))
'''


START = r'''
from pathlib import Path
import hashlib,json,os,socket,subprocess,sys,time
r,saved=json.loads(sys.argv[1]),json.loads(sys.argv[2])
assert not subprocess.run(['pgrep','-x','mangosd'],capture_output=True).stdout
assert hashlib.md5(Path(r['binary']).read_bytes()).hexdigest()==r['md5']
with socket.socket() as s:assert s.connect_ex(('127.0.0.1',8086))!=0
folder=Path(r['root'])/('agent_group_cleanup_'+str(time.time_ns())); folder.mkdir()
fifo=folder/'console.fifo'; os.mkfifo(fifo); fd=os.open(fifo,os.O_RDWR|os.O_NONBLOCK)
env=os.environ.copy(); env.update(saved['audit_env'])
# The world thread writes its diagnostics synchronously. Archive the native log
# through runtime.begin_logs()/finish_logs() after the test.
console_log=folder/'console.log'
with console_log.open('ab',buffering=0) as out:
 p=subprocess.Popen(saved['args'],cwd=saved['cwd'],env=env,stdin=fd,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
os.close(fd)
print(json.dumps(dict(pid=p.pid,console=str(fifo),console_log=str(console_log))))
'''


PROBE = r'''
import json,socket,subprocess
pids=subprocess.run(['pgrep','-x','mangosd'],capture_output=True,text=True).stdout.split()
with socket.socket() as s:
 s.settimeout(.3); ready=s.connect_ex(('127.0.0.1',8086))==0
print(json.dumps(dict(pids=pids,ready=ready)))
'''


def prepare_bot_groups(cfg, runtime, directory, notify=print):
    db=Database(cfg)
    directory=Path(directory)
    if not has_bot_groups(db,runtime["accounts"]):
        save(directory/"group_cleanup_after.json",dict(removed_bots=0,remaining_bot_members=0,world_restarted=False))
        return runtime
    receipt=dict(phase="group_cleanup",old_pid=runtime["pid"],restarted=False)
    def update(**values):
        receipt.update(values)
        save(directory/"group_cleanup_runtime.json",receipt)
    def progress(message):
        notify(json.dumps(dict(phase="group_cleanup",waiting=message),ensure_ascii=True))
    with cleanup_lock():
        online=db.read("tbccharacters","SELECT guid,name,account FROM characters WHERE online<>0")
        require(all(r["account"] in runtime["accounts"] for r in online),
                "Local world has active characters outside the public bot pool; wait before bot group cleanup")
        save(directory/"group_cleanup_online_bots.json",online)
        progress("graceful local shutdown before offline bot group cleanup")
        # Pass only the Linux process identity; unrelated metadata may contain
        # Windows paths whose backslashes are reinterpreted by wsl.exe.
        process={key:runtime[key] for key in ("pid","md5","root","binary")}
        saved=json.loads(wsl(STOP,json.dumps(process)))
        try:
            update(shutdown_requested=True)
            deadline=time.monotonic()+45
            while json.loads(wsl(PIDS)):
                require(time.monotonic()<deadline,"Local graceful shutdown timed out; no forced kill or group SQL")
                time.sleep(1)
            update(stopped=True)
            update(cleanup=clean_offline_groups(db,runtime["accounts"],directory,assert_world_stopped))
        finally:
            require(not json.loads(wsl(PIDS)),"Local world still running; no second world is started")
            progress("starting the same local executable after group cleanup")
            started=json.loads(wsl(START,json.dumps(process),json.dumps(saved)))
            update(restarted=True,new_pid=started["pid"],console=started["console"],console_log=started["console_log"])
            deadline=time.monotonic()+300
            last=0
            while True:
                probe=json.loads(wsl(PROBE))
                require(probe["pids"]==[str(started["pid"])],"Restarted local world exited or another world appeared")
                if probe["ready"]:
                    break
                require(time.monotonic()<deadline,"Local world still initializing; no second restart")
                if time.monotonic()-last>=10:
                    progress("local world initialization")
                    last=time.monotonic()
                time.sleep(1)
            current=preflight(cfg,runtime["md5"])
            require(set(current["accounts"])==set(runtime["accounts"]),"Runtime bot account scope changed during cleanup")
            update(ready=True)
        require(not has_bot_groups(db,current["accounts"]),"Bot group membership reappeared after startup")
        return current
