"""Python localhost adapter to the opt-in C++ arena fixture mailbox."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socketserver
import sys
import time
import uuid

from pvp_lab import DEFAULT_RUNTIME, LAB_SCHEMA, WORLD_PORT, check_runtime
from pvp_teacher import MAX_FRAME, PORT, job_identity

PAIR = ("arms_disc", "mage_disc")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def roster(runtime, *, duel=False):
    import pymysql
    text=(runtime/"mangosd.conf").read_text(encoding="utf-8")
    conns={}
    for label in ("Login","Character"):
        rows=re.findall(rf'^{label}DatabaseInfo\s*=\s*"([^"\n]+)"',text,re.M)
        require(len(rows)==1,"Malformed private lab connection config")
        h,p,u,pw,d=rows[0].split(";")[:5]
        require(h in ("127.0.0.1","localhost") and d==LAB_SCHEMA[label],"Refusing non-lab roster lookup")
        conns[label]=(h,int(p),u,pw,d)
    def query(label,sql,args=()):
        h,p,u,pw,d=conns[label]
        with pymysql.connect(host=h,port=p,user=u,password=pw,database=d,
                              connect_timeout=4,read_timeout=4) as conn:
            with conn.cursor() as cur:
                cur.execute(sql,args)
                return cur.fetchall()
    accounts=query("Login","SELECT id FROM account WHERE username=%s",("PVPLAB0",))
    require(len(accounts)==1,"Dedicated local fixture account missing")
    rows=query("Character","SELECT guid,race,class FROM characters WHERE account=%s ORDER BY guid",(accounts[0][0],))
    pin=runtime/"native_roster.json"
    if duel and len(rows)==2 and not pin.is_file():
        # The parity lab has no teammates. Reuse the class/race requirements
        # of the current native fixture, independent of character GUID order.
        pair={(c,r):g for g,r,c in rows}
        require(set(pair)=={(8,5),(1,2)}, "Unexpected isolated duel fixtures")
        return [pair[8,5],pair[1,2]]
    if pin.is_file():
        ids=json.loads(pin.read_text(encoding="utf-8"))["guids"]
        have={g:(c,r) for g,r,c in rows}
        require(isinstance(ids,list) and len(ids)==len(set(ids))==4 and
                [have.get(g) for g in ids]==[(8,5),(5,5),(1,2),(5,5)],
                "Pinned roster no longer matches dedicated-account fixtures")
        return [ids[0],ids[2]] if duel else ids
    require(len(rows)==4,"Expected exactly four dedicated local fixture characters")
    groups={(c,r):[g for g,rr,cc in rows if c==cc and r==rr] for c,r in ((8,5),(5,5),(1,2))}
    require(len(groups[8,5])==len(groups[1,2])==1 and len(groups[5,5])==2,"Unexpected local fixture classes")
    ids=[groups[8,5][0],groups[5,5][0],groups[1,2][0],groups[5,5][1]]
    return [ids[0],ids[2]] if duel else ids


class Mailbox:
    def __init__(self,runtime,guids):
        self.directory=runtime/"native_mailbox"
        self.guids=guids
        self.episode=None
        self.stopped=False
        self.jobs={j["id"]:j for j in json.loads((runtime/"fixtures.json").read_text())["jobs"]
                   if j["map"]=="nagrand" and tuple(sorted((j["alliance_side"],j["horde_side"])))==PAIR}

    def exchange(self,obj):
        require(not self.stopped,"Native mailbox stopped after a timed-out request")
        self.directory.mkdir(exist_ok=True)
        request,reply=[self.directory/f for f in ("request.json","reply.json")]
        require(not request.exists() and not reply.exists(),"Native mailbox contains an unclaimed operation")
        pending=self.directory/"request.tmp"
        with pending.open("x",encoding="utf-8") as f:
            json.dump(obj,f,separators=(",",":"),allow_nan=False)
        pending.replace(request)
        end=time.monotonic()+(118 if obj["op"]=="reset" else 5)
        while time.monotonic()<end:
            if reply.exists():
                answer=json.loads(reply.read_text(encoding="utf-8"))
                reply.unlink()
                return answer
            time.sleep(.05)
        self.stopped=True
        raise ValueError("Native arena operation timed out; restart isolated native lab before retrying")

    def route(self,msg):
        op=msg.get("op")
        if op=="hello":
            self.episode=None
            res=self.exchange({"op":"hello"})
            if res.get("ok") is True:
                res["supported_matchups"]=[list(PAIR)]
            return res
        if op=="reset":
            supplied=msg.get("job",{})
            job=self.jobs.get(supplied.get("id"))
            require(job and job_identity(supplied)==job_identity(job),"Unsupported pilot fixture")
            self.episode=uuid.uuid4().hex
            return self.exchange(dict(op="reset",roster=self.guids,identity=job_identity(job),
                                      swap=job["alliance_side"]=="arms_disc",episode=self.episode))
        if op=="step" and self.episode and msg.get("episode")==self.episode:
            return self.exchange(dict(op="step",episode=self.episode,tick=msg["tick"],actions=msg["actions"]))
        raise ValueError("Unexpected or stale operation")


def serve(runtime):
    runtime=check_runtime(runtime)
    state=json.loads((runtime/"lab.json").read_text())
    require(state["ports"]["world"]==WORLD_PORT,"Unexpected local lab world port")
    with (runtime/"mangosd.exe").open("rb") as f:
        require(state["build_sha256"]["mangosd.exe"]==hashlib.file_digest(f,"sha256").hexdigest(),
                "Lab executable differs from the manifest")
    mailbox=Mailbox(runtime,roster(runtime))
    h=mailbox.route({"op":"hello"})
    require(h.get("ok") is True and h.get("native") is True and h["build_sha256"]==state["build_sha256"]["mangosd.exe"],
            "World process did not acknowledge verified native feature flags")

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            for line in iter(lambda:self.rfile.readline(MAX_FRAME+1),b""):
                if len(line)>MAX_FRAME or not line.endswith(b"\n"):
                    return
                try:
                    value=mailbox.route(json.loads(line))
                except (ValueError,KeyError,TypeError):
                    value={"ok":False,"reason":"invalid_or_unavailable_native_operation"}
                self.wfile.write(json.dumps(value,separators=(",",":"),allow_nan=False).encode()+b"\n")
                self.wfile.flush()
                if mailbox.stopped:
                    return
    with socketserver.TCPServer(("127.0.0.1",PORT),Handler) as srv:
        print(f"Verified native 2v2 driver on 127.0.0.1:{PORT}",flush=True)
        srv.serve_forever()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command",choices=("roster","serve"))
    ap.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME)
    a=ap.parse_args()
    if a.command=="serve":
        serve(a.runtime)
    else:
        print(json.dumps(dict(verified_native_roster=roster(check_runtime(a.runtime)))))


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
