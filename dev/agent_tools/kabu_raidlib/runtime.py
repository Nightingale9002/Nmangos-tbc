"""Local runtime identity and database access. Never prints credentials."""
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess


class GateError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise GateError(message)


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    db = cfg["mysql"]
    require(db.get("host", "127.0.0.1") == "127.0.0.1" and db.get("port", 3306) == 3306,
            "Only the local development database 127.0.0.1:3306 is allowed")
    require(cfg.get("distro", "Ubuntu-20.04") == "Ubuntu-20.04", "Use Ubuntu-20.04")
    return cfg


class Database:
    def __init__(self, cfg):
        self.cfg = cfg["mysql"]

    def connect(self, name):
        import pymysql
        require(name in {"tbcrealmd", "tbccharacters", "tbcmangos"}, "Unexpected database")
        password = self.cfg.get("password")
        if password is None:
            variable = self.cfg.get("password_env", "KABU_LOCAL_DB_PASSWORD")
            require(variable in os.environ, "Missing local DB credential environment variable: " + variable)
            password = os.environ[variable]
        return pymysql.connect(host="127.0.0.1", port=3306, user=self.cfg["user"],
                               password=password, database=name, charset="utf8mb4", autocommit=True,
                               connect_timeout=4, read_timeout=8, cursorclass=pymysql.cursors.DictCursor)

    def read(self, name, sql, args=()):
        require(sql.lstrip().upper().startswith("SELECT "), "Read API only accepts SELECT")
        with self.connect(name) as conn, conn.cursor() as cursor:
            cursor.execute(sql, args)
            return cursor.fetchall()


def wsl(code, *args, timeout=30):
    result = subprocess.run(["wsl.exe", "-d", "Ubuntu-20.04", "--", "python3", "-c", code, *map(str,args)],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    require(result.returncode == 0, "WSL read-only runtime check failed: " + result.stderr[-500:])
    return result.stdout


IDENTITY = r'''
from pathlib import Path
import hashlib, json, re, subprocess
root=Path('/root/run_local/curator_manual_20261121')
binary=Path('/root/nb-build/src/mangosd/mangosd')
pids=subprocess.run(['pgrep','-x','mangosd'],capture_output=True,text=True).stdout.split()
assert len(pids)==1,'Exactly one existing local mangosd is required; found %d; no server is started'%len(pids)
pid=int(pids[0]); args=Path('/proc/%s/cmdline'%pid).read_bytes().split(b'\0')
assert str(root/'mangosd.conf').encode() in args,'Unexpected local server config'
digest=lambda p:hashlib.md5(Path(p).read_bytes()).hexdigest()
running=digest('/proc/%s/exe'%pid); built=digest(binary)
assert running==built,'Running executable differs from current build; report before restarting'
assert not subprocess.run(['pgrep','-x','make'],capture_output=True).stdout,'Build in progress'
assert not subprocess.run(['pgrep','-x','cc1plus'],capture_output=True).stdout,'Build in progress'
text=(root/'aiplayerbot.conf').read_text(encoding='utf-8-sig')
get=lambda k:re.findall(r'^\s*'+re.escape(k)+r'\s*=\s*([^#\n]*)',text,re.M)[-1].strip().strip('"')
for k,v in {'AiPlayerbot.SimMode':'1','AiPlayerbot.RandomBotAutologin':'0',
 'AiPlayerbot.RandomBotAutoCreate':'0','AiPlayerbot.RandomBotLoginAtStartup':'0',
 'AiPlayerbot.AutoDungeonRun':'0','AiPlayerbot.DungeonRoute':'0'}.items():assert get(k)==v,k
world=(root/'mangosd.conf').read_text(encoding='utf-8-sig')
assert re.search(r'^\s*WorldServerPort\s*=\s*8086\s*$',world,re.M),'Only local8086 supported'
def option(key,default=''):
 values=re.findall(r'^\s*'+re.escape(key)+r'\s*=\s*([^#\n]*)',world,re.M)
 return values[-1].strip().strip('"') if values else default
paths=[]
stdout=Path('/proc/%s/fd/1'%pid).resolve()
if stdout.is_file():paths.append(str(stdout))
if option('LogFile'):
 logs=Path(option('LogsDir') or '.')
 if not logs.is_absolute():logs=Path('/proc/%s/cwd'%pid).resolve()/logs
 logfile=(logs/option('LogFile')).resolve()
 if logfile.is_file():paths.append(str(logfile))
print(json.dumps(dict(pid=pid,md5=running,binary=str(binary),root=str(root),
 log_paths=sorted(set(paths)),
 prefix=get('AiPlayerbot.RandomBotAccountPrefix'),count=int(get('AiPlayerbot.RandomBotAccountCount')),
 addresses=subprocess.check_output(['hostname','-I'],text=True).split())))
'''


def preflight(cfg, expected=None, probe=True):
    runtime = json.loads(wsl(IDENTITY))
    if expected:
        require(bool(re.fullmatch("[0-9a-fA-F]{32}", expected)), "Invalid expected MD5")
        require(runtime["md5"].lower() == expected.lower(), "Unexpected running binary MD5")
    addresses = ["127.0.0.1"] + [ip for ip in runtime["addresses"]
                                    if ipaddress.ip_address(ip).version == 4]
    host = None
    for ip in addresses:
        try:
            if probe:
                with socket.create_connection((ip,8086), timeout=1):
                    pass
            host = ip
            break
        except OSError:
            pass
    require(host is not None, "Existing local world port8086 is unreachable")
    runtime["host"] = host
    db = Database(cfg)
    db.read("tbccharacters", "SELECT 1 AS ready")
    require(0 < runtime["count"] <= 20000, "Invalid public bot account count")
    names = [runtime["prefix"] + str(i) for i in range(runtime["count"])]
    rows = db.read("tbcrealmd", "SELECT id,username FROM account WHERE username IN (" +
                   ",".join(["%s"]*len(names)) + ")", names)
    runtime["accounts"] = [r["id"] for r in rows]
    require(runtime["accounts"], "Runtime public account set is empty")
    repo=Path(__file__).resolve().parents[3]
    runtime["source_commit"]=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    runtime["source_status"]=subprocess.check_output(["git","-C",str(repo),"status","--short"],text=True).splitlines()
    return runtime


def begin_logs(runtime, directory):
    """Mark EOF of existing configured logs; never copy old log history."""
    try:
        code="""from pathlib import Path
import json,sys
rows=[]
for name in json.loads(sys.argv[1]):
 p=Path(name); s=p.stat()
 rows.append(dict(path=name,offset=s.st_size,device=s.st_dev,inode=s.st_ino))
print(json.dumps(rows))
"""
        rows=json.loads(wsl(code,json.dumps(runtime.get("log_paths",[]))))
        receipt=dict(files=rows,limitation=None if rows else "No readable configured log file; protocol evidence only")
    except Exception as error:
        receipt=dict(files=[],limitation=type(error).__name__+": "+str(error))
    (Path(directory)/"server_log_cursor.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")
    return receipt


def _cast_stalls(log, roster, pull):
    """A stall is a rate-limited observation, not one missed spell."""
    from datetime import datetime
    names = {int(p["guid"]): p["name"] for p in roster}
    first = int(pull["engaged_at"])
    last = int(pull["engaged_at"] + pull["combat_s"])
    found = []
    with log.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if "[BOT-CAST-STALL]" not in line:
                continue
            fields = dict(re.findall(r"(\w+)=(\S+)", line))
            guid = int(fields["guid"])
            if guid not in names or int(fields["inst"]) != int(pull["instance"]):
                continue
            at = int(datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").timestamp())
            if first <= at <= last:
                found.append(dict(name=names[guid], second=at - first, **fields))
    return found


def finish_logs(cursor, directory):
    code="""from pathlib import Path
import json,sys
row=json.loads(sys.argv[1]); p=Path(row['path']); s=p.stat()
assert (s.st_dev,s.st_ino)==(row['device'],row['inode']) and s.st_size>=row['offset'],'Log rotated/truncated; slice unavailable'
limit=20*1024*1024
with p.open('rb') as f:
 f.seek(row['offset'])
 if s.st_size-row['offset']<=limit:
  sys.stdout.buffer.write(f.read(s.st_size-row['offset']))
 else:
  # Never pass a filtered file off as the complete slice.
  assert p.name=='Server.log','Log slice exceeds20MiB; retain source log manually'
  size=0
  while f.tell()<s.st_size:
   line=f.readline(s.st_size-f.tell())
   if b'[BOT-CAST-STALL]' in line:
    size+=len(line)
    assert size<=limit,'Stall slice exceeds20MiB'
    sys.stdout.buffer.write(line)
  sys.stderr.write('stall-only')
"""
    for i,row in enumerate(cursor["files"]):
        target=Path(directory)/("server_log_%d.log"%i)
        try:
            with target.open("wb") as out:
                result=subprocess.run(["wsl.exe","-d","Ubuntu-20.04","--","python3","-c",code,json.dumps(row)],
                                      stdout=out,stderr=subprocess.PIPE,timeout=30)
            require(result.returncode==0,result.stderr.decode("utf-8",errors="replace")[-500:])
            if result.stderr == b"stall-only":
                filtered = target.with_suffix(".stalls")
                target.replace(filtered)
                target = filtered
                row.update(stalls=target.name, error="Log slice exceeds20MiB; retained only BOT-CAST-STALL")
            else:
                row.update(output=target.name,bytes=target.stat().st_size)
        except Exception as error:
            row["error"]=type(error).__name__+": "+str(error)
    base = Path(directory)
    if (base / "roster.json").is_file() and (base / "result.json").is_file():
        try:
            row = next((r for r in cursor["files"] if Path(r["path"]).name == "Server.log"), {})
            filename = row.get("stalls") or row.get("output")
            require(filename, "Server.log unavailable")
            roster, pull = (json.loads((base / name).read_text(encoding="utf-8-sig"))
                            for name in ("roster.json", "result.json"))
            records = _cast_stalls(base / filename, roster, pull)
            (base / "cast_stalls.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
            cursor["cast_stalls"] = dict(file="cast_stalls.json", alerts=len(records))
            if records:
                print("BOT-CAST-STALL", len(records), sorted({r["name"] for r in records}), flush=True)
        except Exception as error:
            cursor["cast_stalls"] = dict(unavailable=str(error)[:200])
            print("BOT-CAST-STALL unavailable", str(error)[:200], flush=True)
    (Path(directory)/"server_log_receipt.json").write_text(json.dumps(cursor,indent=2),encoding="utf-8")
