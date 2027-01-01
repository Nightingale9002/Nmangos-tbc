"""Isolated Nmangos-TBC PvP lab. No match or benchmark is fabricated."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[2]
LOCAL_TMP = REPO.parent / "_agent_tmp"
DEFAULT_RUNTIME = LOCAL_TMP / "pvp_lab_v1"
DEFAULT_DATA = REPO.parent / "x64_Debug"
DEFAULT_BUILD = REPO.parent / "build1/bin/x64_Release"
LAB_SCHEMA = {"Login": "nmpvp_realmd_v1", "World": "nmpvp_world_v1",
              "Character": "nmpvp_characters_v1", "Logs": "nmpvp_logs_v1"}
REALM_PORT, WORLD_PORT = 13724, 18086
MAPS = (
    ("nagrand", 559, 4, (929, 936)),
    ("blades_edge", 562, 5, (939, 940)),
    ("lordaeron", 572, 8, (1258, 1259)),
    ("gurubashi_open", 0, None, ()),
)
SERVER_VERSION = {"Login": "realmd_db_version", "World": "db_version",
                  "Character": "character_db_version", "Logs": "logs_db_version"}


def safe_id(name):
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError("Invalid database identifier")
    return "`" + name + "`"


def dbc_rows(path):
    data = path.read_bytes()
    tag, rows, fields, stride, strings = struct.unpack_from("<4sIIII", data)
    if tag != b"WDBC" or stride < fields * 4 or len(data) != 20 + rows * stride + strings:
        raise ValueError(f"Invalid DBC format: {path.name}")
    return [memoryview(data)[20 + i * stride:20 + (i + 1) * stride]
            for i in range(rows)]


def preflight(data):
    maps = {struct.unpack_from("<I", b)[0] for b in dbc_rows(data / "dbc/Map.dbc")}
    safe = {idx: {"map_id": mid, "xyz": [x, y, z]}
            for idx, mid, x, y, z in (struct.unpack_from("<IIfff", b)
                                      for b in dbc_rows(data / "dbc/WorldSafeLocs.dbc"))}
    result = []
    for name, mid, kind, safe_ids in MAPS:
        if mid not in maps:
            raise ValueError(f"Map absent from client DBC: {mid}")
        datafiles = dict(maps=len(list((data/"maps").glob(f"{mid:03d}*.map"))),
                         mmaps=len(list((data/"mmaps").glob(f"{mid:03d}*.mmtile"))),
                         vmaps=(data/"vmaps"/f"{mid:03d}.vmtree").is_file(),
                         mmap_header=(data/"mmaps"/f"{mid:03d}.mmap").is_file())
        if not all(datafiles.values()):
            raise ValueError(f"Incomplete terrain resources for {name}: {datafiles}")
        points = [safe[i] for i in safe_ids]
        if any(p["map_id"] != mid for p in points):
            raise ValueError(f"Wrong map for arena start points: {name}")
        result.append(dict(key=name, map_id=mid, arena_type=kind, controls=name == "gurubashi_open",
                           starts=points, assets=datafiles))
    return result


def read_source(root):
    conf = (root/"mangosd.conf").read_text(encoding="utf-8-sig", errors="strict")
    out = {}
    for label in LAB_SCHEMA:
        found = re.findall(rf'^\s*{label}DatabaseInfo\s*=\s*"([^"\r\n]+)"', conf, re.M)
        if len(found) != 1:
            raise ValueError(f"Expected exactly one {label}DatabaseInfo")
        row = found[0].split(";")
        if len(row) < 5 or row[0] not in ("127.0.0.1", "localhost") or row[4] in LAB_SCHEMA.values():
            raise ValueError(f"{label} database must be a separate local source")
        safe_id(row[4])
        out[label] = row
    return out


def apply_conf(src, changes):
    text = src.read_text(encoding="utf-8-sig")
    lines = []
    for line in text.splitlines():
        key = line.partition("=")[0].strip()
        if key not in changes:
            lines.append(line)
    # Keep overrides within the existing ConfigParser section.
    lines.extend(f"{key} = {val}" for key, val in changes.items())
    return "\n".join(lines) + "\n"


def check_runtime(runtime):
    runtime = runtime.resolve()
    if runtime.parent != LOCAL_TMP.resolve() or not re.fullmatch(r"pvp_lab_[A-Za-z0-9_-]+", runtime.name):
        raise ValueError("Runtime must be a pvp_lab_* directory directly under the local _agent_tmp")
    return runtime


def quote(value):
    if any(c in value for c in '\"\r\n'):
        raise ValueError("Unsafe configuration value")
    return '"' + value + '"'


def setup(data, build, runtime):
    import pymysql
    runtime = check_runtime(runtime)
    maps = preflight(data)
    for f in ("mangosd.exe", "realmd.exe", "aiplayerbot.conf.dist", "ahbot.conf.dist",
              "anticheat.conf.dist"):
        if not (build / f).is_file():
            raise ValueError(f"Missing Release build asset: {f}")
    if runtime.exists():
        raise ValueError("Runtime already exists; will not overwrite")
    src = read_source(data)
    # All source schemas must be on the same-local instance used by this experiment.
    if len({(row[0],row[1]) for row in src.values()}) != 1:
        raise ValueError("Source schema endpoints differ")
    plans = {}
    for label, row in src.items():
        host, port, user, password, schema = row[:5]
        with pymysql.connect(host=host, port=int(port), user=user, password=password,
                             database=schema, autocommit=True, connect_timeout=4) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s",
                            (LAB_SCHEMA[label],))
                if cur.fetchone()[0]:
                    raise ValueError(f"Lab schema already exists: {LAB_SCHEMA[label]}")
                cur.execute("SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=%s",
                            (schema,))
                if cur.fetchone()[0]:
                    raise ValueError(f"{label} foreign-key schema needs manual clone review")
                cur.execute("SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=%s", (schema,))
                if cur.fetchone()[0]:
                    raise ValueError(f"{label} has triggers; stop instead of silently dropping them")
                cur.execute("SHOW FULL TABLES")
                rows = list(cur.fetchall())
                if any(kind != "BASE TABLE" for _, kind in rows):
                    raise ValueError(f"{label} has non-table objects")
                cur.execute("SELECT DEFAULT_CHARACTER_SET_NAME,DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s", (schema,))
                charset, collation = cur.fetchone()
                plans[label] = ([name for name, _ in rows], charset, collation)
    for label, row in src.items():
        host, port, user, password, schema = row[:5]
        target = safe_id(LAB_SCHEMA[label])
        source = safe_id(schema)
        tables, charset, collation = plans[label]
        with pymysql.connect(host=host, port=int(port), user=user, password=password,
                             database=schema, autocommit=True, connect_timeout=4) as conn:
            with conn.cursor() as cur:
                cur.execute(f"CREATE DATABASE {target} CHARACTER SET {safe_id(charset)} COLLATE {safe_id(collation)}")
                for n, name in enumerate(tables, 1):
                    table = safe_id(name)
                    cur.execute(f"CREATE TABLE {target}.{table} LIKE {source}.{table}")
                    if label == "World" or name == SERVER_VERSION[label]:
                        cur.execute(f"INSERT INTO {target}.{table} SELECT * FROM {source}.{table}")
                    if n % 64 == 0 or n == len(tables):
                        print(f"{label}: {n}/{len(tables)} tables", flush=True)
                if label == "Login":
                    cur.execute(f"INSERT INTO {target}.realmlist SELECT * FROM {source}.realmlist WHERE id=1")
                    if cur.rowcount != 1:
                        raise ValueError("Missing source realm 1")
                    cur.execute(f"UPDATE {target}.realmlist SET name=%s,address=%s,port=%s,population=0 WHERE id=1",
                                ("Nmangos Local PvP Lab", "127.0.0.1", WORLD_PORT))
                if label == "World":
                    cur.execute(f"SELECT id,AllianceStartLoc,HordeStartLoc FROM {target}.battleground_template WHERE id IN (4,5,8)")
                    actual = {i:(a,b) for i,a,b in cur.fetchall()}
                    if actual != {k:s for _,_,k,s in MAPS if k is not None}:
                        raise ValueError("Arena DBC positions disagree with copied world DB")
                    cur.execute(f"SELECT position_x,position_y,position_z FROM {target}.game_tele WHERE name=%s",("GurubashiArena",))
                    loc = cur.fetchone()
                    if not loc:
                        raise ValueError("Gurubashi reference location not present")
                    maps[-1]["reference_xyz_not_spawn"] = [float(v) for v in loc]
    runtime.mkdir()
    logs = runtime/"logs"
    logs.mkdir()
    for name in ("mangosd.exe","realmd.exe"):
        shutil.copy2(build/name, runtime/name)
    for dll in build.glob("*.dll"):
        shutil.copy2(dll, runtime/dll.name)
    if (build/"warden_modules").is_dir():
        shutil.copytree(build/"warden_modules", runtime/"warden_modules")
    db = {label+"DatabaseInfo": quote(";".join(row[:4]+[LAB_SCHEMA[label]]+row[5:]))
          for label,row in src.items()}
    common = {"BindIP":quote("127.0.0.1"),"LogsDir":quote(logs.as_posix()+"/")}
    for file, values in {
        "mangosd.conf": dict(common, **db, RealmID=1, WorldServerPort=WORLD_PORT,
                            DataDir=quote(data.resolve().as_posix()), PlayerLimit=16,
                            **{"Ra.Enable":0, "SOAP.Enabled":0, "Console.Enable":0}),
        "realmd.conf": dict(common, LoginDatabaseInfo=db["LoginDatabaseInfo"], RealmServerPort=REALM_PORT),
    }.items():
        (runtime/file).write_text(apply_conf(data/file, values), encoding="utf-8")
    for file in ("ahbot.conf","anticheat.conf"):
        shutil.copy2(build/(file+".dist"),runtime/file)
    options = {f"AiPlayerbot.{k}":v for k,v in dict(Enabled=1,RandomBotAutologin=0,RandomBotAutoCreate=0,
                     AutoDoQuests=0,RandomBotAutoJoinBG=0,RandomBotJoinBG=0,RandomBotJoinLfg=0,
                     MinRandomBots=0,MaxRandomBots=0,RandomBotAccountPrefix=quote("PVPLAB")).items()}
    (runtime/"aiplayerbot.conf").write_text(apply_conf(build/"aiplayerbot.conf.dist", options),encoding="utf-8")
    state = dict(ports=dict(auth=REALM_PORT,world=WORLD_PORT), db=LAB_SCHEMA, maps=maps,
                 build_sha256={f:hashlib.file_digest((runtime/f).open("rb"),"sha256").hexdigest()
                               for f in ("mangosd.exe","realmd.exe")},
                 stage="runtime_provisioned_not_live_match")
    (runtime/"lab.json").write_text(json.dumps(state,indent=2)+"\n",encoding="utf-8")
    return state


# Derived or public static tables only. Never include bot accounts, character rows,
# per-bot configuration, observed paths, chat, sessions, or combat logs.
STATIC_BOT_TABLES = (
    "zone_level", "equip_cache", "item_info_cache", "rarity_cache", "rnditem_cache",
    "weightscales", "weightscale_data", "weightscale_caps", "enchants",
    "names", "guild_names", "arena_team_names", "texts", "texts_chance", "help_texts",
)
def seed_static(data, runtime):
    import pymysql
    runtime = check_runtime(runtime)
    if port_live(WORLD_PORT):
        raise ValueError("Stop the lab world before seeding static tables")
    source_row = read_source(data)["Character"]
    host,port,user,password,db=source_row[:5]
    with pymysql.connect(host=host,port=int(port),user=user,password=password,
                          database=db,connect_timeout=4,autocommit=True) as conn:
        with conn.cursor() as cur:
            for suffix in STATIC_BOT_TABLES:
                name = "ai_playerbot_" + suffix
                cur.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                            (db,name))
                if not cur.fetchone()[0]:
                    continue
                source=f"{safe_id(db)}.{safe_id(name)}"
                target=f"{safe_id(LAB_SCHEMA['Character'])}.{safe_id(name)}"
                cur.execute(f"CREATE TABLE IF NOT EXISTS {target} LIKE {source}")
                cur.execute(f"SELECT COUNT(*) FROM {target}")
                if cur.fetchone()[0]:
                    continue
                cur.execute(f"INSERT INTO {target} SELECT * FROM {source}")
                print(f"{name}: {cur.rowcount} static rows",flush=True)

def port_live(port):
    try:
        with socket.create_connection(("127.0.0.1",port),timeout=.2):
            return True
    except OSError:
        return False


def start(runtime):
    runtime = check_runtime(runtime)
    spec = json.loads((runtime/"lab.json").read_text(encoding="utf-8"))
    if spec["ports"] != {"auth":REALM_PORT,"world":WORLD_PORT} or spec["db"] != LAB_SCHEMA:
        raise ValueError("Unexpected runtime manifest")
    for file, labels, portkey, port in (("mangosd.conf", tuple(LAB_SCHEMA), "WorldServerPort", WORLD_PORT),
                                        ("realmd.conf", ("Login",), "RealmServerPort", REALM_PORT)):
        text = (runtime/file).read_text(encoding="utf-8")
        def values(key):
            return [x.strip().strip('"') for x in re.findall(r"^\s*"+re.escape(key)+r"\s*=\s*([^\r\n]+)",text,re.M)]
        if values("BindIP") != ["127.0.0.1"] or values(portkey) != [str(port)]:
            raise ValueError("Refusing non-lab bind or port")
        for label in labels:
            a = values(label+"DatabaseInfo")
            if len(a)!=1 or a[0].split(";")[0] not in ("localhost","127.0.0.1") or a[0].split(";")[4] != LAB_SCHEMA[label]:
                raise ValueError("Refusing non-lab database")
        if port_live(port):
            raise ValueError(f"Port {port} already in use")
    procs = []
    try:
        for exe,port in (("realmd",REALM_PORT),("mangosd",WORLD_PORT)):
            with (runtime/"logs"/(exe+".stdout")).open("ab") as log:
                p = subprocess.Popen([str(runtime/(exe+".exe")),"-c",str(runtime/(exe+".conf"))],
                                     cwd=runtime, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            procs.append(p)
            deadline=time.monotonic()+240
            while not port_live(port):
                if p.poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError(f"{exe} did not listen; inspect its private lab logs")
                time.sleep(.5)
            print(f"{exe}: PID {p.pid}, loopback port {port}, listening",flush=True)
    except BaseException:
        for p in reversed(procs):
            if p.poll() is None:
                p.terminate()
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("preflight","provision","seed-static","start"))
    p.add_argument("--data",type=Path,default=DEFAULT_DATA)
    p.add_argument("--build",type=Path,default=DEFAULT_BUILD)
    p.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME)
    a=p.parse_args()
    if a.command=="preflight": print(json.dumps(preflight(a.data),indent=2))
    elif a.command=="provision": print(json.dumps(setup(a.data,a.build,a.runtime),indent=2))
    elif a.command=="seed-static": seed_static(a.data,a.runtime)
    else: start(a.runtime)
    return 0


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as e:
        sys.exit(str(e))
    except Exception as e:
        # Driver exceptions can include credentials or query values; keep output private and minimal.
        sys.exit(f"{type(e).__name__}: code={e.args[0] if e.args and isinstance(e.args[0],int) else 'unknown'}")
