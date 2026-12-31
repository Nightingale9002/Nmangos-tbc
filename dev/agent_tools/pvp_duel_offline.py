"""Offline Gurubashi frost mage vs arms prototype. Never a native result."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import random
import re
import time

DT = .25
TICKS = 500
RADIUS = 25.
# Approximate mechanics for policy screening, not the server spell table.
ACTIONS = ("wait", "frostbolt", "ice_lance", "nova", "blink", "barrier", "ice_block")
MOVES = ("hold", "toward", "back", "left", "right")
PARAMS = ("kite_distance", "nova_distance", "blink_distance", "bolt_distance",
          "barrier_hp", "block_hp", "lance_finish_hp", "strafe")
BASELINE = (17., 6., 4., 14., .8, .19, .12, 0.)
BOUNDS = ((9., 24.), (2., 8.), (2., 8.), (5., 25.),
          (.25, 1.), (.05, .45), (.03, .45), (-1., 1.))
SCHEMA = "gurubashi-frost-arms-offline-v1"


@dataclass(frozen=True)
class Fixture:
    mage_hp: int
    warrior_hp: int
    provenance: str

    @classmethod
    def from_trace(cls, path):
        raw = path.read_bytes()
        lines = raw.splitlines()
        head, first = map(json.loads, lines[:2])
        if (head.get("type"), head.get("mode"), head.get("map"), head.get("roster"),
                first.get("type")) != (
                "match", "1v1", "gurubashi", [3, 1], "step"):
            raise ValueError("Requires a native Gurubashi frost mage/arms warrior lab trace")
        mode = head.get("action_mode")
        # Unattended native traces predate an explicit action_mode field.
        if (mode not in ("native", None)
                or (mode is None and not re.fullmatch("[0-9a-f]{64}", head.get("binary", "")))):
            raise ValueError("Unsupported training trace format")
        state = first["state"]
        if state["state"][:2] != [1., 1.]:
            raise ValueError("Fixture must start with both players at full health")
        hp = state["hp"], state["enemy_hp"]
        if not all(type(x) is int and 0 < x < 100000 for x in hp):
            raise ValueError("Invalid fixture health")
        return cls(*hp, hashlib.sha256(raw).hexdigest())


def inside(x, y):
    d = math.hypot(x, y)
    k = min(1., RADIUS / max(d, .001))
    return x*k, y*k


def direction(start, end):
    dx, dy = end[0]-start[0], end[1]-start[1]
    d = math.hypot(dx, dy)
    return (dx/d, dy/d) if d else (1., 0.)


class Arena:
    """One in-memory encounter; every step advances exactly DT simulated seconds."""
    def __init__(self, fixture, seed, items=True):
        r = self.rng = random.Random(seed)
        self.f = fixture
        half = r.choice((6., 8., 11.))
        self.m, self.w = (-half, 0.), (half, 0.)
        self.mhp, self.whp, self.mana = float(fixture.mage_hp), float(fixture.warrior_hp), 7500.
        self.tick, self.shield = 0, 0.
        self.gcd = self.root = self.slow = self.hamstring = self.block = self.lock = 0
        self.nova = self.blink = self.barrier = self.ice_block = 0
        self.cast = self.swing = self.charge = self.pummel = self.potion = 0
        self.mpot = self.wrage = 0
        self.w_speed = r.uniform(6.6, 7.15)
        self.w_damage = r.uniform(430, 590)
        self.w_resist = r.uniform(.83, 1.)
        self.kick = r.choice((True, False))
        self.items = items
        self.counts = Counter()

    @property
    def distance(self):
        return math.dist(self.m, self.w)

    def legal(self, d):
        if self.block or self.cast or self.gcd:
            return ("wait",)
        out = ["wait"]
        for name, valid in (
            ("frostbolt", d <= 33 and self.mana >= 330 and not self.lock),
            ("ice_lance", d <= 30 and self.mana >= 150 and not self.lock),
            ("nova", d <= 8 and not self.nova and self.mana >= 180 and not self.lock),
            ("blink", not self.blink and self.mana >= 360),
            ("barrier", not self.barrier and self.mana >= 380 and not self.lock),
            ("ice_block", not self.ice_block and not self.lock),
        ):
            if valid:
                out.append(name)
        return tuple(out)

    def policy(self, p):
        kite, nova, blink, bolt, barrier, block, finish, strafe = p
        d = self.distance
        legal = self.legal(d)
        hp = self.mhp / self.f.mage_hp
        for spell, want in (
            ("ice_block", hp < block and d < 6),
            ("barrier", hp < barrier),
            ("nova", d <= nova and not self.root),
            ("blink", d <= blink and not self.root),
            ("ice_lance", bool(self.root) or self.whp / self.f.warrior_hp < finish),
            ("frostbolt", d >= bolt),
            ("ice_lance", d > 23),
        ):
            if want and spell in legal:
                return spell, "hold" if spell == "frostbolt" else "back"
        vx, vy = direction(self.w, self.m)
        near_edge = math.hypot(self.m[0]+vx*3, self.m[1]+vy*3) > RADIUS-1
        move = ("left" if strafe >= 0 else "right") if near_edge and d < kite+1 else (
            "toward" if d > 28 else "back" if d < kite else
            ("left" if strafe > 0 else "right") if abs(strafe) > .5 and d < 22 else "hold")
        return "wait", "hold" if self.cast else move

    def step(self, action, move):
        if self.mhp <= 0 or self.whp <= 0 or self.tick >= TICKS:
            raise ValueError("Episode already ended")
        d = self.distance
        if action not in self.legal(d) or move not in MOVES:
            raise ValueError("Action outside offline mask")
        self.tick += 1
        if action != "wait":
            self.counts[action] += 1
            self.gcd = 6
        if action == "frostbolt":
            self.cast, self.mana = 10, self.mana - 330
        elif action == "ice_lance":
            self.mana -= 150
            self.whp -= (800 if self.root else 265) * self.w_resist * self.rng.uniform(.9, 1.1)
        elif action == "nova":
            self.mana -= 180
            self.nova, self.root = 100, 24
            self.whp -= 100
        elif action == "blink":
            self.mana -= 360
            self.blink, self.hamstring = 60, 0
            x, y = direction(self.w, self.m)
            for a, b in ((x,y), (-y,x), (y,-x)):
                dst = inside(self.m[0]+20*a, self.m[1]+20*b)
                if math.dist(dst, self.m) > 8:
                    self.m = dst
                    break
        elif action == "barrier":
            self.mana -= 380
            self.barrier, self.shield = 120, 1050.
        elif action == "ice_block":
            self.ice_block, self.block, self.hamstring = 1200, 16, 0

        if move != "hold" and self.cast:
            self.cast = 0
            self.counts["movement_cancel"] += 1
        if move != "hold" and not self.block:
            x, y = direction(self.w, self.m)
            a, b = {"back": (x,y), "toward": (-x,-y), "left": (-y,x), "right": (y,-x)}[move]
            speed = 7*DT*(.55 if self.hamstring else 1.)
            self.m = inside(self.m[0]+a*speed, self.m[1]+b*speed)

        if self.whp > 0 and not self.root and not self.block:
            d = self.distance
            x, y = direction(self.w, self.m)
            speed = min(max(0, d-2.5), self.w_speed*DT*(.5 if self.slow else 1.))
            if 8 <= d <= 25 and not self.charge:
                speed, self.charge = d-3., 100
                self.counts["charge"] += 1
            self.w = inside(self.w[0]+speed*x, self.w[1]+speed*y)
        if self.whp > 0 and self.distance <= 5 and not self.block:
            if self.cast and self.kick and not self.pummel:
                self.cast, self.pummel, self.lock = 0, 40, 16
                self.counts["interrupted"] += 1
            if not self.swing:
                self.swing, self.hamstring = 12, 28
                damage = self.w_damage * self.rng.uniform(.8, 1.25) * (1.5 if self.wrage else 1.)
                absorb = min(damage, self.shield)
                self.shield -= absorb
                self.mhp -= damage-absorb
                self.wrage = 8 if not self.wrage and self.rng.random()<.3 else self.wrage
        if self.cast == 1 and self.mhp > 0:
            if self.distance <= 33:
                self.whp -= 920 * self.w_resist * self.rng.uniform(.85, 1.15)
                self.slow = 32
                self.counts["bolt_hit"] += 1
        if self.items:
            # Unlimited inventory, not unlimited use speed. Heal only living actors.
            if 0 < self.whp < self.f.warrior_hp*.42 and not self.potion:
                self.whp = min(self.f.warrior_hp, self.whp+1500)
                self.potion = 480
                self.counts["warrior_item"] += 1
            if self.mhp > 0 and self.mana < 1250 and not self.mpot:
                self.mana = min(7500, self.mana+1800)
                self.mpot = 480
                self.counts["mage_item"] += 1
        self.mana = min(7500, self.mana+4.)
        for name in ("gcd","root","slow","hamstring","block","lock","nova","blink","barrier",
                     "ice_block","cast","swing","charge","pummel","potion","mpot","wrage"):
            n = getattr(self, name)
            if n:
                setattr(self, name, n-1)

    def result(self):
        if self.whp <= 0:
            score, label = 2., "mage_win"
        elif self.mhp <= 0:
            score, label = -2., "warrior_win"
        elif self.tick != TICKS:
            raise ValueError("Episode in progress")
        else:
            score, label = 0., "timeout"
        score += .65*(max(0, self.mhp)/self.f.mage_hp - max(0, self.whp)/self.f.warrior_hp)
        return label, score, self.tick, self.counts


def roll(args):
    fixture, p, seeds, items = args
    rows = []
    for seed in seeds:
        env = Arena(fixture, seed, items)
        while env.tick < TICKS and min(env.mhp, env.whp) > 0:
            env.step(*env.policy(p))
        rows.append(env.result())
    return rows


def stats(rows):
    c, actions = Counter(row[0] for row in rows), Counter()
    for row in rows:
        actions.update(row[3])
    return {"episodes": len(rows), "outcomes": dict(c),
            "score": sum(row[1] for row in rows)/len(rows),
            "sim_seconds": sum(row[2] for row in rows)*DT,
            "actions": dict(actions)}


def train(f, seed, workers, generations, population, games, items, executor=None):
    rng = random.Random(seed)
    # The same randomized arena conditions go to each candidate in a generation.
    # Holdout is fixed and disjoint; it is never used for optimizer selection.
    heldout = tuple(rng.sample(range(1_000_000, 2_000_000), 48))
    compare = executor.map if executor else map
    center, selected = BASELINE, BASELINE
    scale = [(hi-lo)*.22 for lo, hi in BOUNDS]
    results = []
    for _ in range(generations):
        seeds = tuple(rng.sample(range(1_000_000), games))
        candidates = [selected, BASELINE]+[
            tuple(max(lo, min(hi, rng.gauss(m, s))) for m, s, (lo,hi) in zip(center,scale,BOUNDS))
            for _ in range(population-2)]
        records = [stats(x) for x in compare(roll, ((f,p,seeds,items) for p in candidates))]
        order = sorted(range(population), key=lambda i: records[i]["score"], reverse=True)
        selected = candidates[order[0]]
        elite = [candidates[i] for i in order[:max(2,population//4)]]
        center = tuple(sum(col)/len(elite) for col in zip(*elite))
        scale = [s*.82 for s in scale]
        results.append({"best":records[order[0]]["score"], "baseline":records[1]["score"],
                        "sim_seconds":sum(row["sim_seconds"] for row in records)})
    a,b = compare(roll, ((f,p,heldout,items) for p in (BASELINE,selected)))
    return {"backend": SCHEMA, "native": False, "items": items, "seed": seed,
            "workers":workers,"fixture_sha256":f.provenance,
            "initial_health":{"mage":f.mage_hp,"warrior":f.warrior_hp},
            "train_episodes":generations*population*games, "generations":results,
            "holdout":{"baseline":stats(a), "selected":stats(b)},
            "offline_only_parameters":dict(zip(PARAMS,selected))}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--trace", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--seed", type=int, default=45)
    ap.add_argument("--workers", type=int, choices=range(1,9), default=2)
    ap.add_argument("--generations", type=int, default=6)
    ap.add_argument("--population", type=int, default=10)
    ap.add_argument("--games", type=int, default=8)
    ap.add_argument("--no-items", action="store_true")
    a = ap.parse_args()
    if not (1 <= a.generations <= 100 and 4 <= a.population <= 64 and 1 <= a.games <= 128):
        ap.error("Invalid rollout budget")
    if a.output.exists():
        ap.error("Output already exists")
    f = Fixture.from_trace(a.trace)
    start = time.perf_counter()
    kwargs = (f,a.seed,a.workers,a.generations,a.population,a.games,not a.no_items)
    if a.workers == 1:
        doc = train(*kwargs)
    else:
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            doc = train(*kwargs, executor=pool)
    doc["wall_seconds"] = round(time.perf_counter()-start, 3)
    doc["train_episodes_per_second"] = round(doc["train_episodes"]/max(.001,doc["wall_seconds"]),2)
    with a.output.open("x", encoding="utf-8") as out:
        json.dump(doc,out,indent=2)
        out.write("\n")
    print(json.dumps({k:doc[k] for k in ("backend","native","workers","train_episodes",
                                         "wall_seconds","train_episodes_per_second","holdout")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
