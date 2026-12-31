"""Masked PPO teacher for the isolated TBC PvP lab's native loopback driver.

No simulation fallback. Training fails closed before creating a checkpoint if no
verified live driver is connected. The driver, not the model, owns all game actions.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import random
import socket
import sys

from pvp_lab import DEFAULT_RUNTIME, MAPS, check_runtime
from pvp_trace import validate as validate_trace

PORT = 18087
VERSION = 1
AGENTS = ("A0", "A1", "B0", "B1")
# Changes require an explicit protocol version bump and a new checkpoint family.
MAX_FRAME = 1_048_576
MAX_EPISODE_DECISIONS = 6000
FAILURE_REASONS = {"path_failure", "backend_failure", "timeout"}
MAP_KEYS = {key for key, _, _, _ in MAPS}


class DriverError(RuntimeError):
    pass


def demand(value, message):
    if not value:
        raise DriverError(message)


def job_identity(job):
    return (job.get("id"), job.get("map"), job.get("map_id"), job.get("seed"),
            job.get("alliance_side"), job.get("horde_side"))


class Native:
    def __init__(self, build_hash, *, timeout=8):
        self.sock = None
        self.pipe = None
        try:
            self.sock = socket.create_connection(("127.0.0.1", PORT), timeout=timeout)
            self.pipe = self.sock.makefile("rwb")
            h = self.ask({"op": "hello", "protocol": VERSION})
            demand(h.get("protocol") == VERSION and h.get("native") is True and h.get("isolated") is True,
                   "Driver handshake is not an isolated live backend")
            demand(h.get("build_sha256") == build_hash, "Native driver build does not match the pinned lab")
            self.feature_ids = h.get("features")
            self.action_ids = h.get("actions")
            for arr in (self.feature_ids, self.action_ids):
                demand(isinstance(arr, list) and 2 <= len(arr) <= 512 and
                       all(isinstance(s, str) and 1 <= len(s) <= 72 for s in arr) and
                       len(arr) == len(set(arr)), "Invalid native feature or action schema")
            demand(isinstance(h.get("supported_maps"), list) and
                   set(h["supported_maps"]).issubset(MAP_KEYS) and bool(h["supported_maps"]),
                   "Driver did not declare native match maps")
            self.maps = set(h["supported_maps"])
            declared=h.get("supported_matchups")
            demand(isinstance(declared,list) and bool(declared) and
                   all(isinstance(p,list) and len(p)==2 and all(isinstance(k,str) for k in p) for p in declared),
                   "Native driver did not declare supported team pairings")
            self.matchups={tuple(sorted(p)) for p in declared}
        except OSError as exc:
            self.close()
            raise DriverError(f"No verified live arena driver on 127.0.0.1:{PORT}; not training") from exc
        except Exception:
            self.close()
            raise

    def ask(self, req):
        wire = json.dumps(req, separators=(",", ":"), allow_nan=False).encode("utf-8")
        demand(len(wire) < MAX_FRAME, "Native request too large")
        self.pipe.write(wire+b"\n")
        self.pipe.flush()
        self.sock.settimeout(125 if req.get("op")=="reset" else 8)
        buf = self.pipe.readline(MAX_FRAME+1)
        demand(bool(buf) and len(buf) <= MAX_FRAME and buf.endswith(b"\n"), "Native response missing or oversized")
        try:
            value = json.loads(buf)
        except (UnicodeDecodeError, ValueError) as exc:
            raise DriverError("Native response is not JSON") from exc
        demand(isinstance(value, dict), "Invalid native driver response")
        if value.get("ok") is not True:
            code = value.get("reason", "unknown")
            raise DriverError("Native driver refused: " + (code if isinstance(code,str) and code.replace("_","").isalnum() else "unknown"))
        return value

    def close(self):
        if self.pipe:
            self.pipe.close()
        if self.sock:
            self.sock.close()


def validate_turn(turn, nfeatures, nactions, previous_tick=-1):
    demand(turn.get("terminal") is False and type(turn.get("tick")) is int and
           turn["tick"] > previous_tick, "Expected a new decision tick")
    actors = turn.get("agents")
    demand(isinstance(actors, dict) and tuple(sorted(actors)) == AGENTS,
           "Expected observations from exactly four actors")
    for name in AGENTS:
        obs = actors[name]
        demand(isinstance(obs, dict), "Actor observation is missing")
        features, mask = obs.get("features"), obs.get("legal")
        demand(isinstance(features, list) and len(features) == nfeatures and
               all(type(v) in (float, int) and math.isfinite(v) and abs(v) <= 10 for v in features),
               "Observation vector must be finite and normalized")
        demand(isinstance(mask, list) and len(mask) == nactions and
               all(type(v) is bool for v in mask) and any(mask),
               "Actor has no valid action mask")
    return actors


def result(turn):
    demand(turn.get("terminal") is True and (turn.get("reason") in FAILURE_REASONS | {"win", "draw"}),
           "Invalid episode termination")
    reason, winner = turn["reason"], turn.get("winner")
    demand((reason == "win" and winner in ("A", "B")) or
           (reason != "win" and winner is None), "Invalid match outcome")
    return reason, winner


@dataclass
class Row:
    features: list
    mask: list
    act: int
    old_logp: float
    old_value: float
    target: float = 0.0


def create_model(torch, nin, nout, width=128):
    class Teacher(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.trunk = torch.nn.Sequential(torch.nn.Linear(nin,width),torch.nn.Tanh(),
                                             torch.nn.Linear(width,width),torch.nn.Tanh())
            self.actor = torch.nn.Linear(width,nout)
            self.value = torch.nn.Linear(width,1)

        def forward(self, state, mask):
            h = self.trunk(state)
            logits = self.actor(h).masked_fill(~mask, torch.finfo(h.dtype).min)
            return logits, self.value(h).squeeze(-1)
    return Teacher()


def rollout(driver, job, model, torch, build_hash, policy_hash, gamma=.997):
    replay={a:[] for a in AGENTS}
    state=driver.ask({"op":"reset","job":job})
    demand(state.get("fresh") is True and tuple(state.get("job_identity", ()))==job_identity(job),
           "Driver did not verify fresh reset or requested fixture")
    token=state.get("episode")
    demand(isinstance(token,str) and 1 <= len(token) <= 80, "Missing native episode token")
    trace=[dict(kind="match",version=1,live=True,map=job["map"],fixture=job["id"],
                world_binary_sha256=build_hash,agents={a:a[0] for a in AGENTS},
                policy_sha256={a:policy_hash for a in AGENTS})]
    tick=-1
    for _ in range(MAX_EPISODE_DECISIONS):
        demand(state.get("episode")==token, "Native driver changed episode token")
        if state.get("terminal") is True:
            reason,winner=result(state)
            if reason in FAILURE_REASONS:
                return [],reason,None
            rows=[]
            for agent,steps in replay.items():
                demand(bool(steps), "Match ended without decision samples")
                value=0.0 if winner is None else (1.0 if agent[0]==winner else -1.0)
                for s in reversed(steps):
                    s.target=value
                    value*=gamma
                rows.extend(steps)
            trace.append(dict(kind="result",reason=reason,winner=winner))
            if not any(r.get("kind")=="decision" and r.get("chosen")!="baseline" and r.get("execution")=="applied" for r in trace):
                return [],"no_executed_policy_action",None
            validate_trace(trace)
            return rows,reason,trace
        obs=validate_turn(state,len(driver.feature_ids),len(driver.action_ids),tick)
        tick=state["tick"]
        with torch.no_grad():
            fs=torch.tensor([obs[a]["features"] for a in AGENTS],dtype=torch.float32)
            ms=torch.tensor([obs[a]["legal"] for a in AGENTS],dtype=torch.bool)
            logits,vs=model(fs,ms)
            dist=torch.distributions.Categorical(logits=logits)
            indices=dist.sample()
            logps=dist.log_prob(indices)
        actions={}
        for i,agent in enumerate(AGENTS):
            idx=int(indices[i])
            replay[agent].append(Row(obs[agent]["features"],obs[agent]["legal"],idx,
                                     float(logps[i]),float(vs[i])))
            actions[agent]=driver.action_ids[idx]
        state=driver.ask({"op":"step","episode":token,"tick":tick,"actions":actions})
        applied=state.get("execution")
        demand(isinstance(applied,dict) and set(applied)==set(AGENTS),"Missing execution feedback")
        for i,agent in enumerate(AGENTS):
            legal=[k for k,allowed in enumerate(replay[agent][-1].mask) if allowed]
            observation=obs[agent].get("observation")
            # The trace validator checks this public snapshot independently of the numeric input.
            trace.append(dict(kind="decision",agent=agent,tick=tick,obs=observation,
                              features=replay[agent][-1].features,
                              legal=[driver.action_ids[k] for k in legal],chosen=actions[agent],
                              execution=applied[agent],teacher_logits=[float(logits[i,k]) for k in legal]))
    raise DriverError("Driver did not terminate within maximum decisions; no checkpoint")


def update(model,opt,rows,torch):
    obs=torch.tensor([r.features for r in rows],dtype=torch.float32)
    mask=torch.tensor([r.mask for r in rows],dtype=torch.bool)
    actions=torch.tensor([r.act for r in rows],dtype=torch.long)
    targets=torch.tensor([r.target for r in rows],dtype=torch.float32)
    old=torch.tensor([r.old_logp for r in rows],dtype=torch.float32)
    adv=targets-torch.tensor([r.old_value for r in rows],dtype=torch.float32)
    adv=(adv-adv.mean())/(adv.std(unbiased=False)+1e-6)
    total=0.0
    count=0
    for _ in range(4):
        for inds in torch.randperm(len(rows)).split(256):
            logits,value=model(obs[inds],mask[inds])
            policy=torch.distributions.Categorical(logits=logits)
            ratio=(policy.log_prob(actions[inds])-old[inds]).exp()
            a=adv[inds]
            obj=torch.minimum(ratio*a,ratio.clamp(.8,1.2)*a).mean()
            loss=-obj+.5*(targets[inds]-value).pow(2).mean()-.01*policy.entropy().mean()
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(),.5)
            opt.step()
            total+=float(loss.detach())
            count+=1
    return total/count


def open_manifest(runtime):
    base=check_runtime(runtime)
    lab=json.loads((base/"lab.json").read_text(encoding="utf-8"))
    fixtures=json.loads((base/"fixtures.json").read_text(encoding="utf-8"))
    sha=lab["build_sha256"]["mangosd.exe"]
    demand(len(sha)==64 and fixtures.get("stage")=="planned_only","Unrecognized lab or fixture manifest")
    with (base/"mangosd.exe").open("rb") as stream:
        demand(hashlib.file_digest(stream,"sha256").hexdigest()==sha,"Lab binary changed without a manifest refresh")
    return base,sha,fixtures


def train(runtime, iterations, nrollouts, seed, resume=False):
    base,sha,fixtures=open_manifest(runtime)
    driver=Native(sha)
    try:
        import torch
        random.seed(seed)
        torch.manual_seed(seed)
        torch.set_num_threads(2)
        randomizer=random.Random(seed)
        model=create_model(torch,len(driver.feature_ids),len(driver.action_ids))
        opt=torch.optim.Adam(model.parameters(),lr=3e-4)
        # Only approved match jobs on currently implemented native maps; hold out one
        # predefined scenario seed from training for evaluation EXTERNAL to this CLI.
        jobs=[j for j in fixtures["jobs"] if j["map"] in driver.maps and j["seed"]!=401
              and tuple(sorted((j["alliance_side"],j["horde_side"]))) in driver.matchups]
        demand(bool(jobs),"No eligible verified native fixtures")
        output=base/f"teacher-seed{seed}"
        first=0
        if resume:
            previous=output/"teacher.pt"
            demand(previous.is_file(),"No local verified checkpoint to resume")
            ck=torch.load(previous,map_location="cpu",weights_only=True)
            demand(ck["protocol"]==VERSION and ck["world_sha256"]==sha and ck["seed"]==seed
                   and ck["features"]==driver.feature_ids and ck["actions"]==driver.action_ids,
                   "Checkpoint is not compatible with the verified live backend")
            model.load_state_dict(ck["weights"])
            opt.load_state_dict(ck["optimizer"])
            first=ck["iteration"]
            randomizer.seed(seed+first)
            torch.manual_seed(seed+first)
        else:
            demand(not output.exists(),"Teacher run exists; use --resume explicitly")
        for i in range(first,first+iterations):
            batch=[]
            traces=[]
            digest=hashlib.sha256()
            for name,value in model.state_dict().items():
                digest.update(name.encode())
                digest.update(bytes(value.detach().cpu().contiguous().view(torch.uint8).flatten().tolist()))
            policy_hash=digest.hexdigest()
            counts={}
            for _ in range(nrollouts):
                rows,reason,trace=rollout(driver,randomizer.choice(jobs),model,torch,sha,policy_hash)
                if trace:
                    traces.append(trace)
                counts[reason]=counts.get(reason,0)+1
                batch.extend(rows)
            demand(bool(batch),"No valid real matches collected; refusing to write a checkpoint")
            loss=update(model,opt,batch,torch)
            if not output.exists():
                output.mkdir(exist_ok=False)
            for n,trace in enumerate(traces):
                with (output/f"episode-{i+1:06d}-{n:03d}.jsonl").open("x",encoding="utf-8") as fp:
                    for row in trace:
                        fp.write(json.dumps(row,allow_nan=False,separators=(",",":"))+"\n")
            summary={"iteration":i+1,"live_decisions":len(batch),"terminal_counts":counts,"mean_loss":loss}
            with (output/"training.jsonl").open("a",encoding="utf-8") as fp:
                fp.write(json.dumps(summary,allow_nan=False)+"\n")
            temp=output/"teacher.tmp"
            torch.save({"protocol":VERSION,"world_sha256":sha,"features":driver.feature_ids,
                        "actions":driver.action_ids,"weights":model.state_dict(),"optimizer":opt.state_dict(),
                        "iteration":i+1,"seed":seed},temp)
            temp.replace(output/"teacher.pt")
            print(json.dumps(summary),flush=True)
    finally:
        driver.close()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command",choices=("status","train"))
    ap.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME)
    ap.add_argument("--iterations",type=int,default=4)
    ap.add_argument("--rollouts",type=int,default=4)
    ap.add_argument("--seed",type=int,default=101)
    ap.add_argument("--resume",action="store_true")
    a=ap.parse_args()
    demand(1<=a.iterations<=10000 and 1<=a.rollouts<=64,"Invalid rollout or iteration count")
    if a.command=="status":
        _,sha,_=open_manifest(a.runtime)
        d=Native(sha)
        try: print(json.dumps({"native":True,"maps":sorted(d.maps),"features":len(d.feature_ids),"actions":len(d.action_ids)}))
        finally: d.close()
    else:
        train(a.runtime,a.iterations,a.rollouts,a.seed,a.resume)


if __name__=="__main__":
    try: main()
    except (DriverError,OSError,ValueError) as exc:
        sys.exit(str(exc))