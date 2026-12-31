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


def run(args):
    import torch
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    lab = check_runtime(args.lab)
    manifest = json.loads((lab / "lab.json").read_text(encoding="utf-8-sig"))
    ids = roster(lab)
    pair = [ids[0], ids[2]]
    wire = Wire(args.mailbox.resolve())
    if wire.path.parent != lab.resolve() or not wire.path.name.startswith("duel_mailbox"):
        raise ValueError("refusing non-lab mailbox")
    run_root = lab / "duel_rl"
    run_root.mkdir(exist_ok=True)
    out = run_root / f"seed-{args.seed}-{time.time_ns()}"
    out.mkdir()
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
    p.add_argument("--mailbox", required=True, type=Path)
    p.add_argument("--episodes", type=int, default=1, choices=range(1,11))
    p.add_argument("--seed", type=int, default=42)
    raise SystemExit(run(p.parse_args()))
