"""First real 1v1 policy-gradient baseline, on the isolated Gurubashi realm only."""
import argparse
import json
import math
from pathlib import Path
import re
import time

from pvp_lab import check_runtime
from pvp_native_driver import roster

RESULT = re.compile(r"\[PVP-LAB-DUEL-RESULT\] type=(\d+) winner=(\d+) loser=(\d+)")
# Priors only seed exploration; every legal spell/rank retains nonzero probability.
PRIOR = {30455: 2.4, 27072: 2.7, 27071: 2.0, 122: 0.4, 27088: 0.7, 1953: 0.5}


class Wire:
    def __init__(self, path):
        self.path = path
        if not self.path.is_dir():
            raise ValueError("dedicated duel mailbox does not exist")

    def call(self, op, **data):
        request, reply, temporary = [self.path / f for f in ("request.json", "reply.json", "request.tmp")]
        if any(q.exists() for q in (request, reply, temporary)):
            raise ValueError("duel mailbox is already in use")
        with temporary.open("x", encoding="utf-8") as out:
            json.dump({"op": op, **data}, out, allow_nan=False)
        temporary.rename(request)
        deadline = time.monotonic() + 12
        while not reply.exists() and time.monotonic() < deadline:
            time.sleep(.035)
        if not reply.exists():
            raise ValueError("isolated world did not reply")
        answer = json.loads(reply.read_text(encoding="utf-8"))
        reply.unlink()
        return answer


def choose(torch, logits, legal):
    valid = torch.zeros_like(logits, dtype=torch.bool)
    valid[legal] = True
    dist = torch.distributions.Categorical(logits=logits.masked_fill(~valid, -1e9))
    action = dist.sample()
    return int(action.item()), dist.log_prob(action), dist.entropy()


def find_result(log, pair):
    for line in log:
        m = RESULT.search(line)
        if m:
            kind, winner, loser = map(int, m.groups())
            if loser in pair and winner in (0, *pair):
                return kind, winner
    return None


def start(wire, pair):
    for _ in range(18):
        a = wire.call("duel_rl_start", roster=pair)
        if a.get("ok"):
            break
        if a.get("reason") not in {"duel_roster_not_ready", "duel_actor_busy"}:
            raise ValueError(a)
        time.sleep(1.0)
    else:
        raise ValueError("dedicated actors not ready")
    for _ in range(32):
        sample = wire.call("duel_rl_observe", catalog=True)
        if sample.get("ready"):
            return sample
        if sample.get("terminal"):
            raise ValueError("Duel ended before the first policy observation")
        time.sleep(.25)
    raise ValueError("No decision-ready duel")


def train_auxiliary(args, torch, lab, manifest):
    """Replay one first-policy trajectory; no terminal bonus is imputed."""
    source = args.aux_from.resolve()
    if not source.is_relative_to((lab / "duel_rl").resolve()):
        raise ValueError("Auxiliary input must be an isolated native lab trajectory")
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    header, result = rows[0], rows[-1]
    if (header.get("type") != "match" or header.get("mode") != "1v1"
        or header.get("map") != "gurubashi" or header.get("action_mode") != "native"
        or header.get("binary") != manifest["build_sha256"]["mangosd.exe"]
        or header.get("episode") != 0 or result.get("type") != "result"
        or result.get("native") != [0, 0] or result.get("trained")):
        raise ValueError("Expected an untrained first-policy native interrupted trajectory")
    steps = rows[1:-1]
    if (len(steps) != result["decisions"] or len(steps) < 60 or result["casts"] < 3
        or result["movements"] < 1 or result["observed_damage"] < 1):
        raise ValueError("Not enough validated native transitions")
    catalog = header["catalog"]
    dim = len(steps[0]["state"]["state"])
    weights = torch.nn.ModuleDict({
        "skills": torch.nn.Linear(dim, len(catalog)), "move": torch.nn.Linear(dim, 7)
    })
    for head in weights.values():
        torch.nn.init.zeros_(head.weight)
        torch.nn.init.zeros_(head.bias)
    with torch.no_grad():
        weights["skills"].bias[:] = torch.tensor(
            [0.0 if n == 0 else (-2.0 if n == 1 else PRIOR.get(spell, -1.25))
             for n, (spell, _) in enumerate(catalog)]
        )
        weights["move"].bias[:] = torch.tensor([1.2, .4, -.9, -.5, -.5, -.5, -1.0])
    log_probs, entropies, rewards = [], [], []
    # The sparse win/loss return is intentionally absent. An 8-step
    # auxiliary horizon also avoids propagating the interrupted end as a loss.
    for row in steps:
        if row.get("type") != "step" or not row["exec"].get("ok"):
            raise ValueError("Invalid native step")
        state = row["state"]
        v = torch.tensor(state["state"], dtype=torch.float32)
        lp, en = [], []
        for head, mask, action in (
                ("skills", state["skill_mask"], row["skill"]),
                ("move", state["move_mask"], row["move"])):
            if action not in mask:
                raise ValueError("Action was not in the recorded server mask")
            logits = weights[head](v)
            valid = torch.zeros_like(logits, dtype=torch.bool)
            valid[mask] = True
            d = torch.distributions.Categorical(logits=logits.masked_fill(~valid, -1e9))
            lp.append(d.log_prob(torch.tensor(action)))
            en.append(d.entropy())
        log_probs.append(sum(lp))
        entropies.append(sum(en))
        rewards.append(row["reward"])
    short = []
    for i in range(len(rewards)-7):
        short.append(sum((.97**j)*rewards[i+j] for j in range(8)))
    target = torch.tensor(short)
    target = (target-target.mean()) / target.std(unbiased=False).clamp_min(.01)
    loss = -(torch.stack(log_probs[:len(short)])*target).mean() - .015*torch.stack(entropies).mean()
    if not bool(torch.isfinite(loss)):
        raise ValueError("Non-finite auxiliary loss")
    opt = torch.optim.Adam(weights.parameters(), lr=.01)
    loss.backward()
    grad = torch.nn.utils.clip_grad_norm_(weights.parameters(), 1.0)
    if not bool(torch.isfinite(grad)) or float(grad)<=0:
        raise ValueError("No finite auxiliary gradient")
    opt.step()
    out = source.parent / "policy-auxiliary.pt"
    summary = source.parent / "auxiliary-update.json"
    if out.exists() or summary.exists():
        raise ValueError("Auxiliary output already exists")
    metrics = {"trained":True,"win_loss_trained":False,"training":"auxiliary_short_horizon",
               "decisions":len(steps),"usable_horizons":len(short),"loss":float(loss.detach()),
               "grad_norm":float(grad),"native_result":result["native"]}
    torch.save({"state_dict":weights.state_dict(),"catalog":catalog,"seed":header["seed"],
                "schema":"gurubashi-1v1-v1","metrics":metrics}, out)
    summary.write_text(json.dumps(metrics,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(metrics),flush=True)
    print(f"Saved: {out}",flush=True)
    return 0



def load_checkpoint(torch, path, run_root):
    """Load only a local, tensor-only checkpoint with the known action schema."""
    source = path.resolve()
    if not source.is_relative_to(run_root.resolve()) or not source.is_file():
        raise ValueError("Resume checkpoint must be an existing local duel_rl artifact")
    data = torch.load(source, map_location="cpu", weights_only=True)
    if data.get("schema") != "gurubashi-1v1-v1" or not isinstance(data.get("catalog"), list):
        raise ValueError("Incompatible duel checkpoint")
    return data


def save_checkpoint(torch, path, weights, optimizer, catalog, episode, updates):
    tmp = path.with_suffix(".tmp")
    torch.save({"schema":"gurubashi-1v1-v1","state_dict":weights.state_dict(),
                "optimizer":optimizer.state_dict(),"catalog":catalog,"episodes":episode,
                "updates":updates,"rng_state":torch.random.get_rng_state()}, tmp)
    tmp.replace(path)


def terminal_details(log, pair):
    current = None
    timeout = False
    for line in log:
        m = RESULT.search(line)
        if m:
            kind, winner, loser = map(int, m.groups())
            if loser in pair and winner in (0, *pair):
                current = (kind, winner)
        if "[PVP-LAB-DUEL] aborted reason=timeout" in line:
            timeout = True
    return current, timeout


def match_outcome(result, timeout, pair):
    if result and result[0] == 1:
        return "mage_win" if result[1] == pair[0] else "warrior_win"
    return "timeout" if timeout else "invalid"


def start_match(wire, pair, distance, scripted=False):
    for _ in range(22):
        a = wire.call("duel_start" if scripted else "duel_rl_start",
                      roster=pair, half_distance=distance/2)
        if a.get("ok"):
            return
        if a.get("reason") not in {"duel_roster_not_ready", "duel_actor_busy", "duel_already_running"}:
            raise ValueError(a)
        time.sleep(.8)
    raise ValueError("dedicated actors not ready")


def run_rules(wire, pair, distance, log):
    start_match(wire, pair, distance, scripted=True)
    deadline = time.monotonic()+138
    result, timeout = None, False
    samples = 0
    old = None
    hp_loss = 0
    started = False
    while time.monotonic() < deadline:
        line = log.readline()
        if not line:
            if result and result[0]==1 or timeout:
                break
            time.sleep(.2)
            continue
        if "[PVP-LAB-DUEL] started" in line:
            started = True
        m = re.search(r"\[PVP-LAB-DUEL\] sample ms=(\d+) mage_hp=(\d+) warrior_hp=(\d+)", line)
        if m:
            samples += 1
            now = int(m[3])
            if old is not None:
                hp_loss += max(0, old-now)
            old = now
        m = RESULT.search(line)
        if m:
            kind, winner, loser = map(int,m.groups())
            if loser in pair and winner in (0,*pair):
                result=(kind,winner)
        if "[PVP-LAB-DUEL] aborted reason=" in line:
            timeout = "reason=timeout" in line
            break
    return {"mode":"rules","distance":distance,"outcome":match_outcome(result,timeout,pair),
            "native":result,"samples":samples,"observed_damage":hp_loss,"started":started}


def run_policy(wire, pair, distance, trace, torch, weights, training, initial=None):
    if initial is None:
        start_match(wire,pair,distance)
        state=observe_first(wire)
    else:
        state=initial
    decisions=[]
    landed=0
    cast_count=0
    moved_count=0
    deadline=time.monotonic()+148
    while time.monotonic()<deadline and not state.get("terminal"):
        if not state.get("ready"):
            raise ValueError("unexpected non-ready training duel")
        v=torch.tensor(state["state"],dtype=torch.float32)
        skill,ls,es=choose(torch,weights["skills"](v),state["skill_mask"])
        move,lm,em=choose(torch,weights["move"](v),state["move_mask"])
        step=wire.call("duel_rl_step", decision=state["decision"],skill=skill,move=move,
                       wait_for_observation=state.get("step_observation",False))
        if step.get("terminal"):
            break
        if not step.get("ok"):
            if step.get("reason") in ("duel_rl_actors_invalid","duel_rl_step_too_early_or_stale"):
                time.sleep(.35)
                state=wire.call("duel_rl_observe")
                continue
            raise ValueError(step)
        after=step.pop("observation",None)
        if after is None:
            time.sleep(.29)
            after=wire.call("duel_rl_observe")
        reward=0.0
        moved=False
        if after.get("ready"):
            if state["state"][5] and after["state"][5]:
                reward+=2*(state["state"][1]-after["state"][1])
                landed+=max(0,state["enemy_hp"]-after["enemy_hp"])
            reward-=state["state"][0]-after["state"][0]
            moved=bool(step.get("move_issued") and move in (2,3,4,5) and math.dist(state["xy"],after["xy"])>.1)
            moved_count+=int(moved)
        if skill>1 and not step.get("skill_issued"):
            reward-=.015
        cast_count+=int(skill>1 and step.get("skill_issued",False))
        decisions.append((ls+lm,es+em,reward))
        trace.write(json.dumps({"type":"step","state":state,"skill":skill,"move":move,
                                "exec":step,"moved":moved,"reward":reward})+"\n")
        state=after
        if len(decisions)%60==0:
            trace.flush()
            print(f"  {len(decisions)} decisions; casts={cast_count}, moved={moved_count}, damage={landed}",flush=True)
    return decisions,{"decisions":len(decisions),"casts":cast_count,"movements":moved_count,
                      "observed_damage":landed}


def observe_first(wire):
    for _ in range(32):
        state=wire.call("duel_rl_observe",catalog=True)
        if state.get("ready"):
            return state
        if state.get("terminal"):
            raise ValueError("Duel ended before first policy observation")
        time.sleep(.25)
    raise ValueError("No decision-ready duel")


def build_policy(torch, state):
    catalog=state["catalog"]
    dim=len(state["state"])
    weights=torch.nn.ModuleDict({
        "skills":torch.nn.Linear(dim,len(catalog)), "move":torch.nn.Linear(dim,7)
    })
    for head in weights.values():
        torch.nn.init.zeros_(head.weight)
        torch.nn.init.zeros_(head.bias)
    with torch.no_grad():
        weights["skills"].bias[:]=torch.tensor(
            [0.0 if n==0 else (-2.0 if n==1 else PRIOR.get(spell,-1.25))
             for n,(spell,_) in enumerate(catalog)]
        )
        weights["move"].bias[:]=torch.tensor([1.2,.4,-.9,-.5,-.5,-.5,-1.0])
    return weights


def update_policy(torch, weights, optimizer, decisions, outcome, metrics):
    if (len(decisions)<12 or metrics["casts"]<2 or metrics["observed_damage"]<1
        or outcome not in ("mage_win","warrior_win","timeout")):
        return None
    rewards=[x[2] for x in decisions]
    if outcome=="timeout":
        # A truncated sample supplies only short-horizon auxiliary returns.
        rs=[sum(.97**j*rewards[i+j] for j in range(8)) for i in range(len(rewards)-7)]
    else:
        value=5.0 if outcome=="mage_win" else -5.0
        rs=[]
        for r in reversed(rewards):
            value=r+.99*value
            rs.append(value)
        rs.reverse()
    target=torch.tensor(rs)
    target=(target-target.mean())/target.std(unbiased=False).clamp_min(.01)
    loss=-(torch.stack([x[0] for x in decisions[:len(rs)]])*target).mean()-.015*torch.stack([x[1] for x in decisions]).mean()
    if not bool(torch.isfinite(loss)):
        raise ValueError("Non-finite update")
    optimizer.zero_grad()
    loss.backward()
    grad=torch.nn.utils.clip_grad_norm_(weights.parameters(),1.0)
    if not bool(torch.isfinite(grad)):
        raise ValueError("Non-finite gradient")
    optimizer.step()
    return "auxiliary" if outcome=="timeout" else "win_loss"


def latest_checkpoint(root):
    candidates = list(root.glob("*/policy-latest.pt"))
    if not candidates:
        candidates = list(root.glob("*/policy-auxiliary.pt"))
    return max(candidates,key=lambda x:x.stat().st_mtime_ns) if candidates else None


def native_samples(path, offset):
    health=[]
    start_hp=None
    with path.open(encoding="utf-8",errors="replace") as source:
        source.seek(offset)
        for line in source:
            match=re.search(r"\[PVP-LAB-DUEL\] started mage_hp=\d+ warrior_hp=(\d+)",line)
            if match:
                start_hp=int(match[1])
            match=re.search(r"\[PVP-LAB-DUEL\] sample ms=(\d+) mage_hp=\d+ warrior_hp=(\d+)",line)
            if match:
                health.append(int(match[2]))
    return {"shared_samples":len(health),"enemy_min_hp_pct":
            round(100*min(health)/start_hp,1) if health and start_hp else None}


def save_report(out, summary):
    path=out/"report.json"
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)


def run_unattended(args,torch,lab,manifest,wire,pair,out):
    source=args.resume or (None if args.fresh else latest_checkpoint(lab/"duel_rl"))
    resumed=load_checkpoint(torch,source,lab/"duel_rl") if source else None
    weights,optimizer,vocabulary=None,None,None
    updates = dict(resumed.get("updates",{})) if resumed else {}
    episodes = int(resumed.get("episodes",0)) if resumed else 0
    consecutive_bad=0
    summary={"resumed":bool(resumed),"results":[],"comparisons":[],"stop":None,"status":"running"}
    logpath=lab/"logs"/"mangosd.stdout"
    for local_ep in range(args.episodes):
        completed=episodes+local_ep+1
        distance=(12.0,16.0,22.0)[(completed-1)%3]
        with logpath.open(encoding="utf-8",errors="replace") as log, \
                (out/f"episode-{completed:04}.jsonl").open("x",encoding="utf-8") as trace:
            log.seek(0,2)
            start_match(wire,pair,distance)
            state=observe_first(wire)
            if weights is None:
                vocabulary=state["catalog"]
                weights=build_policy(torch,state)
                optimizer=torch.optim.Adam(weights.parameters(),lr=.01)
                if resumed:
                    if vocabulary!=resumed["catalog"]:
                        raise ValueError("Checkpoint spell IDs/ranks differ from the live catalog")
                    weights.load_state_dict(resumed["state_dict"],strict=True)
                    if "optimizer" in resumed:
                        optimizer.load_state_dict(resumed["optimizer"])
                    if "rng_state" in resumed:
                        torch.random.set_rng_state(resumed["rng_state"])
                    print("Loaded local checkpoint; training from saved weights.",flush=True)
            if vocabulary!=state["catalog"]:
                raise ValueError("Live spell catalog changed")
            print(f"Training round {completed}, start {distance:.0f} yd",flush=True)
            trace.write(json.dumps({"type":"match","mode":"1v1","map":"gurubashi","distance":distance,
                                    "roster":pair,"catalog":vocabulary,"binary":manifest["build_sha256"]["mangosd.exe"]})+"\n")
            decisions,metrics=run_policy(wire,pair,distance,trace,torch,weights,True,state)
            result,timeout=terminal_details(log,pair)
            outcome=match_outcome(result,timeout,pair)
            updated=update_policy(torch,weights,optimizer,decisions,outcome,metrics)
            if updated:
                updates[updated]=updates.get(updated,0)+1
                consecutive_bad=0
            else:
                consecutive_bad+=1
            data={"type":"result","mode":"train","episode":completed,"distance":distance,
                  "outcome":outcome,"native":result,"update":updated,**metrics}
            trace.write(json.dumps(data)+"\n")
            print(json.dumps(data),flush=True)
            summary["results"].append(data)
        save_checkpoint(torch,out/"policy-latest.pt",weights,optimizer,vocabulary,completed,updates)
        summary["updates"]=updates
        save_report(out,summary)
        if consecutive_bad>=args.stop_after:
            summary["stop"]="consecutive_no_valid_damage_or_result"
            break
        if args.check_every and (local_ep+1)%args.check_every==0:
            state_save=torch.random.get_rng_state()
            holdout=(14.0,20.0,24.0)[len(summary["comparisons"])%3]
            variants=("model","rules") if len(summary["comparisons"])%2==0 else ("rules","model")
            comparison={"episode":completed,"holdout_distance":holdout,"pair":[]}
            for variant in variants:
                with logpath.open(encoding="utf-8",errors="replace") as log, \
                     (out/f"eval-{completed:04}-{variant}.jsonl").open("x",encoding="utf-8") as trace:
                    log.seek(0,2)
                    offset=log.tell()
                    if variant=="rules":
                        row=run_rules(wire,pair,holdout,log)
                    else:
                        eval_seed=9000+completed
                        torch.manual_seed(eval_seed)
                        with torch.no_grad():
                            _,metrics=run_policy(wire,pair,holdout,trace,torch,weights,False)
                        result,timeout=terminal_details(log,pair)
                        row={"mode":"model","distance":holdout,"outcome":match_outcome(result,timeout,pair),
                             "native":result,"seed":eval_seed,**metrics}
                    row.update(native_samples(logpath,offset))
                    trace.write(json.dumps({"type":"result",**row})+"\n")
                    comparison["pair"].append(row)
                    print(f"Holdout {variant}: {json.dumps(row)}",flush=True)
            torch.random.set_rng_state(state_save)
            summary["comparisons"].append(comparison)
            save_report(out,summary)
    summary["updates"]=updates
    summary["status"]="finished"
    summary["stop"]=summary["stop"] or "episode_limit"
    save_report(out,summary)
    print(f"Stop: {summary['stop']}; output: {out}",flush=True)
    return 0


def run(args):
    import torch
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    lab = check_runtime(args.lab)
    manifest = json.loads((lab / "lab.json").read_text(encoding="utf-8-sig"))
    if args.aux_from is not None:
        return train_auxiliary(args, torch, lab, manifest)
    ids = roster(lab)
    pair = [ids[0], ids[2]]
    if args.mailbox is None:
        raise ValueError("--mailbox is required for live training")
    wire = Wire(args.mailbox.resolve())
    if wire.path.parent != lab.resolve() or not wire.path.name.startswith("duel_mailbox"):
        raise ValueError("refusing non-lab mailbox")
    run_root = lab / "duel_rl"
    run_root.mkdir(exist_ok=True)
    out = run_root / f"seed-{args.seed}-{time.time_ns()}"
    out.mkdir()
    if args.unattended:
        # One session owns the mailbox for the whole round/benchmark sequence.
        lock = wire.path / "unattended.lock"
        with lock.open("x", encoding="utf-8") as marker:
            marker.write(out.name + "\n")
        try:
            return run_unattended(args,torch,lab,manifest,wire,pair,out)
        finally:
            lock.unlink(missing_ok=True)
    if args.resume:
        raise ValueError("--resume requires --unattended")
    weights, optimizer, vocabulary = None, None, None
    for episode in range(args.episodes):
        with (lab / "logs" / "mangosd.stdout").open(encoding="utf-8", errors="replace") as log, \
                (out / f"episode-{episode:03}.jsonl").open("x", encoding="utf-8") as trace:
            log.seek(0, 2)
            state = start(wire, pair)
            catalog = state["catalog"]
            if weights is None:
                vocabulary = catalog
                dim = len(state["state"])
                weights = torch.nn.ModuleDict({
                    "skills": torch.nn.Linear(dim, len(catalog)), "move": torch.nn.Linear(dim, 7)
                })
                for head in weights.values():
                    torch.nn.init.zeros_(head.weight)
                    torch.nn.init.zeros_(head.bias)
                with torch.no_grad():
                    weights["skills"].bias[:] = torch.tensor(
                        [0.0 if n == 0 else (-2.0 if n == 1 else PRIOR.get(spell, -1.25))
                         for n, (spell, _) in enumerate(catalog)]
                    )
                    weights["move"].bias[:] = torch.tensor([1.2, .4, -.9, -.5, -.5, -.5, -1.0])
                optimizer = torch.optim.Adam(weights.parameters(), lr=.01)
            if vocabulary != catalog:
                raise ValueError("Spell catalog changed in the middle of a training run")
            trace.write(json.dumps({"type":"match","mode":"1v1","map":"gurubashi",
                                    "roster":pair,"catalog":catalog,"binary":manifest["build_sha256"]["mangosd.exe"],
                                    "seed":args.seed,"action_mode":"native","episode":episode})+"\n")
            print(f"Episode {episode+1} started; {len(catalog)-2} spell/target choices and 7 movement choices",flush=True)
            step_limit = time.monotonic()+148
            decisions = []
            cast_count = 0
            native_movement = 0
            damage = 0
            old_state = state
            while time.monotonic() < step_limit:
                if state.get("terminal"):
                    break
                v = torch.tensor(state["state"], dtype=torch.float32)
                skill, ls, es = choose(torch, weights["skills"](v), state["skill_mask"])
                move, lm, em = choose(torch, weights["move"](v), state["move_mask"])
                step = wire.call("duel_rl_step", decision=state["decision"], skill=skill, move=move)
                if step.get("terminal"):
                    break
                if not step.get("ok"):
                    if step.get("reason") == "duel_rl_actors_invalid":
                        time.sleep(.35)
                        state = wire.call("duel_rl_observe")
                        continue
                    raise ValueError(step)
                time.sleep(.29)
                after = wire.call("duel_rl_observe")
                reward = 0.0
                moved = False
                if after.get("ready"):
                    if state["state"][5] and after["state"][5]:
                        reward += 2 * (state["state"][1] - after["state"][1])
                        damage += max(0, state["enemy_hp"] - after["enemy_hp"])
                    reward -= state["state"][0] - after["state"][0]
                    moved = step.get("move_issued") and move in (2,3,4,5) and math.dist(state["xy"], after["xy"]) > .1
                    native_movement += int(moved)
                    old_state = after
                if skill>1 and not step.get("skill_issued"):
                    reward -= .015
                cast_count += int(skill>1 and step.get("skill_issued",False))
                decisions.append((ls+lm, es+em, reward))
                trace.write(json.dumps({"type":"step","state":state,"skill":skill,"move":move,
                                        "exec":step,"moved":moved,"reward":reward})+"\n")
                state = after
                if len(decisions)%60==0:
                    trace.flush()
                    print(f"  {len(decisions)} decisions; casts={cast_count}, moved={native_movement}, enemy_hp={old_state['enemy_hp']}",flush=True)
            result = find_result(log, pair)
            settled = result is not None and result[0]==1 and result[1] in pair
            accepted = settled and cast_count>0 and native_movement>0 and damage>0 and len(decisions)>5
            # An interruption is never converted into a win or a loss. Record it,
            # but don't update weights from an unvalidated rollout in this first run.
            if accepted:
                total = 5.0 if result[1] == pair[0] else -5.0
                returns = []
                for _, _, r in reversed(decisions):
                    total = r + .99*total
                    returns.append(total)
                target = torch.tensor(list(reversed(returns)))
                target = (target - target.mean()) / target.std(unbiased=False).clamp_min(.01)
                log_probs = torch.stack([x[0] for x in decisions])
                entropy = torch.stack([x[1] for x in decisions]).mean()
                loss = -(log_probs*target).mean() - .015*entropy
                if not bool(torch.isfinite(loss)):
                    raise ValueError("Non-finite policy update")
                optimizer.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(weights.parameters(), 1.0)
                optimizer.step()
                torch.save({"state_dict":weights.state_dict(),"catalog":catalog,"seed":args.seed,
                            "decisions":len(decisions),"schema":"gurubashi-1v1-v1"},out/"policy.pt")
            else:
                loss = None
            summary = {"type":"result","native":result,"decisions":len(decisions), "casts":cast_count,
                       "movements":native_movement,"observed_damage":damage,"trained":accepted,
                       "loss":None if loss is None else float(loss.detach())}
            trace.write(json.dumps(summary)+"\n")
            print(json.dumps(summary),flush=True)
    print(f"Output: {out}",flush=True)
    return 0 if (out / "policy.pt").exists() else 2


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lab", required=True, type=Path)
    p.add_argument("--mailbox", type=Path)
    p.add_argument("--aux-from", type=Path)
    p.add_argument("--episodes", type=int, default=1, choices=range(1,101))
    p.add_argument("--unattended", action="store_true")
    resume=p.add_mutually_exclusive_group()
    resume.add_argument("--resume", type=Path)
    resume.add_argument("--fresh", action="store_true")
    p.add_argument("--check-every", type=int, default=10, choices=range(0,101))
    p.add_argument("--stop-after", type=int, default=3, choices=range(1,11))
    p.add_argument("--seed", type=int, default=42)
    raise SystemExit(run(p.parse_args()))
