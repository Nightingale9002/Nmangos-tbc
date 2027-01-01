"""Deterministic benchmark fixture compiler for the local PvP lab.

Does not create characters or run matches. Real results must originate in a lab driver,
never from this schedule generator. Item flags, timing, and nav behavior need live audit.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import re
import struct
import sys

from pvp_lab import REPO, DEFAULT_DATA, DEFAULT_RUNTIME, LAB_SCHEMA, MAPS, check_runtime, dbc_rows

# Class ID, TBC premade build ID, race ID (Horde), and identity-defining spells.
PROFILES = {
    "arms": (1, 3, 2, (12294,)), "fury": (1, 4, 2, (23881,)),
    "shadowstep": (4, 12, 5, (36554,)), "mutilate": (4, 10, 5, (1329,)),
    "discipline": (5, 3, 5, (33206,)), "shadow": (5, 5, 5, (34914,)),
    "frost": (8, 9, 5, (31687,)), "pom_pyro": (8, 11, 5, (12043,)),
    "ua": (9, 4, 5, (30108,)), "sl_sl": (9, 13, 5, (18265, 19028)),
    "resto": (11, 7, 6, (18562,)), "restokin": (11, 10, 6, (24858,)),
}
SLOTS = {"head": {1}, "shoulder": {3}, "chest": {5,20}, "legs": {7},
         "hands": {10}, "medallion": {12}, "main_hand": {13,17,21}, "off_hand": {13,22,23}}
# S1 tier/weapon baseline, not complete BIS sets. Empty optional slots cannot be counted as final gear.
ITEMS = {
    1: (24545,24546,24544,24547,24549,30344,28298),
    4: (25830,25832,25831,25833,25834,28240,28312,28310),
    5: (31410,31412,31413,31411,31409,30346,32451,32452),
    8: (25855,25854,25856,25858,25857,28239,24557),
    9: (24553,24554,24552,24555,24556,30343,28297,28346),
    11: (31376,31378,31379,31377,31375,28241,32451,32452),
}
TEAMS = {
    "mage_disc": ("frost","discipline"), "arms_disc": ("arms","discipline"),
    "fury_disc": ("fury","discipline"), "pom_disc": ("pom_pyro","discipline"),
    "shadowstep_mage": ("shadowstep","frost"), "mutilate_mage": ("mutilate","frost"),
    "step_shadow": ("shadowstep","shadow"), "shadowstep_disc": ("shadowstep","discipline"),
    "ua_resto": ("ua","resto"), "sl_resto": ("sl_sl","resto"), "sl_restokin": ("sl_sl","restokin"),
}
PAIRINGS = (
    ("mage_disc","arms_disc"), ("arms_disc","fury_disc"), ("mage_disc","pom_disc"),
    ("shadowstep_mage","mutilate_mage"), ("shadowstep_mage","shadowstep_disc"),
    ("shadowstep_disc","step_shadow"), ("ua_resto","sl_resto"), ("sl_resto","sl_restokin"),
)
SEEDS = (101,211,307,401)


def talent_fixtures(data, conf, profiles=PROFILES, items=ITEMS, *, catalog=False):
    tabs = {}
    for raw in dbc_rows(data/"dbc/TalentTab.dbc"):
        values=struct.unpack_from("<22I",raw)
        tabs[values[0]]=(values[20],values[21])
    talents=[struct.unpack_from("<21I",raw) for raw in dbc_rows(data/"dbc/Talent.dbc")]
    text=conf.read_text(encoding="utf-8-sig")
    out={}
    for key,(cls,index,race,must) in profiles.items():
        # Some config files contain older duplicate entries. The first PvP class/index
        # must resolve to exactly one distinct legal level-70 candidate under TBC DBC.
        candidates=set(re.findall(rf"^AiPlayerbot\.PremadeSpecLink\.{cls}\.{index}\.70\s*=\s*([0-5-]+)",text,re.M))
        trees=[sorted((r for r in talents if r[1] in tabs and tabs[r[1]][0] & (1 << (cls-1))
                        and tabs[r[1]][1]==page),key=lambda r:(r[2],r[3])) for page in range(3)]
        legal=[]
        for link in sorted(candidates):
            rows=link.split("-")
            rows+=[""]*(3-len(rows))
            if len(rows)!=3:
                continue
            ranks=[list(map(int,s)) for s in rows]
            if sum(map(sum,ranks))!=61 or any(len(a)>len(b) for a,b in zip(ranks,trees)):
                continue
            alloc={}
            valid=True
            for page, (ranks_in_tree, entries) in enumerate(zip(ranks,trees)):
                pairs=list(zip(ranks_in_tree,entries))
                for rank,row in pairs:
                    if rank<=0: continue
                    if not row[3+rank] or sum(x for x,y in pairs if y[2]<row[2]) < row[2]*5:
                        valid=False
                    alloc[row[0]]=(rank,row[3+rank],row[13],row[16])
            if not valid or any(dep and (dep not in alloc or alloc[dep][0]<max(1,dep_rank))
                                for _,_,dep,dep_rank in alloc.values()):
                continue
            if not set(must).issubset({v[1] for v in alloc.values()}):
                continue
            legal.append(dict(class_id=cls, race_id=race, level=70,
                              premade=f"{cls}.{index}", points=list(map(sum,ranks)),
                              encoded=link, talent_ranks={i:v[0] for i,v in alloc.items()},
                              locked_slots=dict(zip(SLOTS,items.get(cls,())))))
        if catalog:
            out[key]=legal
            continue
        if len(legal)!=1:
            raise ValueError(f"Fixture {key} has {len(legal)} legal builds matching required TBC spells")
        out[key]=legal[0]
    return out


def verify_items(runtime):
    import pymysql
    text=(runtime/"mangosd.conf").read_text(encoding="utf-8")
    values=re.findall(r'^WorldDatabaseInfo\s*=\s*"([^"]+)"',text,re.M)
    host,port,user,password,db=values[0].split(";")[:5]
    if len(values)!=1 or host not in ("127.0.0.1","localhost") or db!=LAB_SCHEMA["World"]:
        raise ValueError("Refusing non-lab world database")
    keys=sorted({v for row in ITEMS.values() for v in row})
    with pymysql.connect(host=host,port=int(port),user=user,password=password,
                          database=db,connect_timeout=4) as conn:
        with conn.cursor() as c:
            c.execute("SELECT entry,InventoryType,AllowableClass,RequiredLevel,ItemLevel FROM item_template WHERE entry IN ("
                      + ",".join(["%s"]*len(keys)) + ")",keys)
            rows={i:(slot,mask,level,itemlevel) for i,slot,mask,level,itemlevel in c.fetchall()}
    for cls,ids in ITEMS.items():
        for slot,item in zip(SLOTS,ids):
            kind,mask,req,ilvl=rows.get(item,(-1,0,99,0))
            budget=115 if slot=="medallion" else 123
            if kind not in SLOTS[slot] or not (mask & (1<<(cls-1))) or req>70 or ilvl!=budget:
                raise ValueError(f"Invalid TBC PvP item {item} for class {cls}, slot {slot}")
    return len(keys)


def schedule(seeds=SEEDS):
    pairs=list(PAIRINGS)+[(t,t) for t in TEAMS]
    out=[]
    for (arena,mid,kind,_), (team_a,team_b), seed in itertools.product(MAPS,pairs,seeds):
        for swap in (False,True):
            key=f"{arena}/{team_a}/{team_b}/{seed}/{int(swap)}"
            out.append(dict(id=hashlib.sha256(key.encode()).hexdigest()[:16],map=arena,
                            map_id=mid, native_type=kind, seed=seed,
                            alliance_side=(team_b if swap else team_a),
                            horde_side=(team_a if swap else team_b),paired_side_swap=swap,
                            driver_ready=False, evaluation_pool="open_control" if kind is None else "native_2v2"))
    if len({r["id"] for r in out})!=len(out):
        raise ValueError("Duplicate fixture IDs")
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",type=Path,default=DEFAULT_DATA)
    p.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    runtime=check_runtime(a.runtime)
    c=REPO/"src/modules/PlayerBots/playerbot/aiplayerbot.conf.dist.in.tbc"
    profiles=talent_fixtures(a.data,c)
    items=verify_items(runtime)
    jobs=schedule()
    output=dict(stage="planned_only",fixture_gear="S1_core_slots_only",profiles=profiles,
                teams=TEAMS,jobs=jobs,
                blockers=["apply fixtures to dedicated lab characters",
                          "implement native start/reset/observation/winner bridge",
                          "verify open ring geofence and its two playable start anchors"])
    if a.out:
        dest=a.out.resolve()
        if dest.parent!=runtime:
            raise ValueError("Write fixture manifest only inside isolated lab runtime")
        with dest.open("x",encoding="utf-8") as stream:
            json.dump(output,stream,indent=2)
            stream.write("\n")
    print(f"Verified {len(profiles)} TBC talent presets, {items} item templates, {len(jobs)} scheduled fixtures (not played).")


if __name__=="__main__":
    try: main()
    except (OSError, ValueError, RuntimeError) as e: sys.exit(str(e))
    except Exception as e: sys.exit(f"{type(e).__name__}: code={e.args[0] if e.args and isinstance(e.args[0],int) else 'unknown'}")
