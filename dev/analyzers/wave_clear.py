"""Offline clear-window calibration. Run with Python 3.8+ and a C++17 compiler.

python3 dev/analyzers/wave_clear.py --train RUN1 --validate RUN2 --out report.json
Each RUN contains fight_samples.jsonl, optionally roster.json or tide_roster.json,
combat.csv / instance_only.csv and seed.log. Normal OT replays also require training packets.jsonl. Keep each file scoped to one fight.
No server login, database connection or automatic changes to policy.
"""
import argparse
import csv
import json
import math
import os
import random
import re
import statistics
import subprocess
import tempfile
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENTRIES = {"hyjal": {17895, 17897, 17898, 17899, 17905},
           "janalai": {23598}, "morogrim": {21920}}
TANKS = {"防骑", "熊德", "防战"}
MAGES = {"火法", "奥法", "冰法"}
LOCKS = {"毁灭术", "痛苦术", "恶魔术"}


def windows(header, requests):
    """Run the production constexpr policy, once per distinct roster and candidate."""
    requests = sorted(requests)
    payload = "".join(" ".join(map(str, row)) + "\n" for row in requests)
    code = r'''
    #include <cstdint>
    #include <iostream>
    using uint64 = std::uint64_t;
    #include "EncounterCombat.h"
    using namespace ai::encountercombat::waves;
    static_assert(ClearCapacity(5, 1) == 26200 && ClearCapacity(0, 0) == 0);
    static_assert(ClearThreshold(26200).base == 26200);
    static_assert(ClearThreshold(26200, 50).RequiredLead(13100) == 0);
    static_assert(ClearThreshold(26200, 50).RequiredLead(14078) == 978);
    static_assert(!ClearThreshold(26200, 50).Covers(26201));
    static_assert(ClearThreshold(26200, 101).base == 26200);
    int main() {
        unsigned w, m, wl, mage, percent;
        while (std::cin >> w >> m >> wl >> mage >> percent) {
            const auto window = ClearThreshold(ClearCapacity(w, m, wl, mage), percent);
            std::cout << window.base << ' ' << window.cap << '\n';
        }
    }
    '''
    with tempfile.TemporaryDirectory() as tmp:
        prefix = ["wsl", "-d", "Ubuntu-20.04", "--exec"] if os.name == "nt" else []
        inc = header.resolve().parent.as_posix()
        if not header.is_file():
            raise ValueError(str(header))
        if prefix:
            inc = subprocess.check_output(prefix + ["wslpath", "-a", inc], text=True).strip()
        subprocess.run(prefix + ["c++", "-std=c++17", "-I", inc, "-x", "c++", "-o", "probe", "-"],
                       cwd=tmp, text=True, input=code, check=True)
        rows = subprocess.check_output(prefix + ["./probe"], cwd=tmp, input=payload, text=True).splitlines()
    if len(rows) != len(requests):
        raise RuntimeError("incomplete threshold matrix")
    return {key: tuple(map(int, row.split())) for key, row in zip(requests, rows)}


# Damage effect IDs, not necessarily the spell IDs of the parent casts.
# Keep rank-one Blizzard and the seed DoT visible but out of the burst estimate.
LOCK_AREA = {27285}
MAGE_AREA = {27086, 10216, 27082, 42198}


def skill_profile(events, horizon, outcomes):
    """Describe packets separately from casts. Never turn pack damage into single-target damage."""
    starts, successes = Counter(), Counter()
    amounts, hosts, bursts = defaultdict(list), defaultdict(set), defaultdict(list)
    targets, covered = defaultdict(set), defaultdict(set)
    effects = defaultdict(lambda: defaultdict(list))
    for sec, caster, role, event, spell, target, damage, main in events:
        key = role, spell
        if event == "SPELL_CAST_START":
            starts[key] += 1
        elif event == "SPELL_CAST_SUCCESS":
            successes[key] += 1
            if target:
                hosts[key].add(target)
        elif main and damage > 0:
            amounts[key].append(damage)
            effects[key][event].append(damage)
            targets[key].add(target)
            for offset in range(1, horizon + 1):
                if (target, sec - offset) in outcomes:
                    covered[key].add((target, sec - offset))
            if role in LOCKS and spell in LOCK_AREA:
                bursts["warlock", caster, target].append((sec, damage))
            if role in MAGES and spell in MAGE_AREA:
                bursts["mage", caster, target].append((sec, damage))
    spells = []
    for key in sorted(starts.keys() | successes.keys() | amounts.keys()):
        packets = amounts[key]
        spells.append(dict(role=key[0], spell=key[1], starts=starts[key], successes=successes[key],
                           distinct_success_targets=len(hosts[key]), hits=len(packets),
                           distinct_hit_targets=len(targets[key]), damage=sum(packets),
                           effects={event: dict(hits=len(hits), median=statistics.median(hits))
                                    for event, hits in effects[key].items()},
                           covered_decisions=len(covered[key])))
    # Non-overlapping windows start on the first actual hit for each caster/victim.
    # These conditional estimates cannot measure the probability of landing a spell.
    windows_by_class = defaultdict(list)
    for (group, caster, target), packets in bursts.items():
        until = -math.inf
        for sec, damage in sorted(packets):
            if sec >= until:
                windows_by_class[group].append(0)
                until = sec + horizon
            windows_by_class[group][-1] += damage
    active = {k: dict(samples=len(v), median=statistics.median(v)) for k, v in windows_by_class.items()}
    return dict(spells=spells, active_damage=active), windows_by_class


def load_run(folder, encounter, horizon, slow, by_role=False):
    """Sample at most one decision per enemy per second. Despawn is not death."""
    entries = ENTRIES[encounter]
    map_id = {"hyjal": "534", "janalai": "568", "morogrim": "548"}[encounter]
    result = folder / "result.json"
    instance = json.loads(result.read_bytes()).get("instance") if result.exists() else None
    roles = {}
    if (folder / "roster.json").exists():
        roles.update({p["name"]: p.get("role") for p in json.loads((folder / "roster.json").read_bytes())})
    if (folder / "tide_roster.json").exists():
        roles.update(json.loads((folder / "tide_roster.json").read_bytes())["roles"])
    tracks, alive = defaultdict(dict), {}
    members, events = {}, []
    deaths, tank_ids = {}, set()
    last = {}
    start, finish = math.inf, -math.inf
    seen_tank = set()
    with (folder / "fight_samples.jsonl").open("rb") as stream:
        for line in stream:
            f = json.loads(line)
            ts = f["time"]
            if ts < finish:
                raise ValueError("fight samples not ordered by time")
            start, finish = min(start, ts), ts
            live, ids = Counter(), []
            for p in f.get("actors", f.get("members", [])):
                role = p.get("role") or roles.get(p["name"])
                if not role:
                    raise ValueError("missing role for " + p["name"])
                members[p["guid"]] = role
                if role in TANKS:
                    tank_ids.add(p["guid"])
                if p["hp"] and not p["dead"]:
                    live[role] += 1
                    if role in LOCKS or role in MAGES:
                        ids.append((p['guid'], role))
            alive[ts] = tuple(ids)
            roster = (sum(live[r] for r in LOCKS), max(0, sum(live[r] for r in MAGES) - slow))
            for add in f["adds"]:
                if add["entry"] not in entries or not add.get("visible", True):
                    continue
                key = (add["entry"], add["guid"] & 0xffffff)
                if add["dead"]:
                    deaths.setdefault(key, ts)
                    continue
                last[key] = ts
                if not add["combat"] or not add["hp"]:
                    continue
                if add["victim"] in tank_ids:
                    seen_tank.add(key)
                if key in seen_tank and add["hp"] < add["maxhp"]:
                    tracks[key].setdefault(int(ts), (ts, add["hp"], roster))
    if not tracks:
        raise ValueError("no tank-contact samples in " + str(folder))
    swings = defaultdict(list)
    combat = next((folder / n for n in ("combat.csv", "instance_only.csv") if (folder / n).exists()), None)
    if not combat and instance and (folder / "combatlog_instances.csv").exists():
        combat = folder / "combatlog_instances.csv"
    scoped = set()
    if combat:
        with combat.open(encoding="utf-8-sig") as data:
            for row in csv.reader(data):
                if len(row) != 18 or not row[0].isdigit():
                    continue
                if (row[1] != map_id or (instance and row[2] != str(instance))
                        or not int(start) <= int(row[0]) <= int(finish)):
                    continue
                scoped.add(row[2])
                if (row[7] == "P" and int(row[4]) in members and row[3] in
                        ("SPELL_CAST_START", "SPELL_CAST_SUCCESS", "SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE")):
                    caster = int(row[4])
                    target = (int(row[11]), int(row[9])) if row[12:14] == ["C", "0"] else None
                    events.append((int(row[0]), caster, members[caster], row[3], int(row[14]), target,
                                   int(row[15]), target is not None and target[0] in entries))
                if row[3] == "UNIT_DIED" and row[12] == "C" and row[13] == "0":
                    deaths[int(row[11]), int(row[9])] = int(row[0]) + .5
                if row[3] == "SWING_DAMAGE" and row[12] == "P" and int(row[9]) in members and int(row[9]) not in tank_ids:
                    swings[int(row[6]), int(row[4])].append(int(row[0]))
    if combat and len(scoped) != 1:
        raise ValueError("combat log does not identify one matching instance in " + str(folder))
    decisions, outcomes, times, unknown = [], {}, [], 0
    for key, samples in tracks.items():
        for sec, (ts, hp, roster) in samples.items():
            end = ts + horizon
            death = deaths.get(key)
            if death is None and last[key] < end:
                unknown += 1
                continue
            hit = any(sec < s <= min(end, death if death else end) for s in swings[key])
            safe = death is not None and death <= end and not hit
            decisions.append((key, hp, roster, safe, hit))
            outcomes[key, sec] = safe
            times.append(ts)
    # Binned seed holds include the caster's in-flight threat. Use only the same
    # victim, caster and second, and never infer missing threat from damage.
    holds, estimates = {}, {}
    seedlog = folder / "seed.log"
    if seedlog.exists():
        with seedlog.open(encoding="utf8") as data:
            for line in data:
                if "[SEED-HOLD]" not in line:
                    continue
                fields = dict(re.findall(r"(\w+)=(-?[\d.]+)", line))
                key = (int(fields["entry"]), int(fields["blocked"]))
                caster = int(fields["bot"])
                if caster not in members or key not in tracks:
                    continue
                sec = int(datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
                          .replace(tzinfo=timezone(timedelta(hours=8))).timestamp())
                sample = tracks[key].get(sec)
                if sample and (key, sec) in outcomes:
                    if fields.get("explosions") == "1":
                        estimates.setdefault((key, caster, sec), float(fields["extra"]))
                    holds.setdefault((key, caster, sec), (*sample[1:], float(fields["tank"]),
                                                         float(fields["own"]), outcomes[key, sec]))
    profile, damage = skill_profile(events, horizon, outcomes)
    role_samples = role_damage(events, tracks, finish) if by_role else None
    return dict(name=folder.name, encounter=encounter, start=start, finish=finish, instance=instance,
                rows=decisions, holds=list(holds.values()), unobserved=unknown,
                mobs=len(tracks), melee_log=bool(combat), skills=profile, damage=damage, estimates=list(estimates.values()),
                events=events, times=times, alive=alive, role_damage=role_samples, packets=folder / "packets.jsonl")


def relative_weights(run, reference):
    """Estimate caster strength from earlier seconds only. Wide packs get one vote per skill/second."""
    packets = defaultdict(list)
    for sec, caster, role, event, spell, _, damage, main in run["events"]:
        if (main and damage > 0 and event in ("SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE")
                and (role, spell, event) in reference):
            packets[sec, caster, role, spell, event].append(damage)
    by_second = defaultdict(list)
    for (sec, caster, role, spell, event), hits in packets.items():
        by_second[sec, caster].append(statistics.median(hits) / reference[role, spell, event])
    history = defaultdict(lambda: deque(maxlen=5))
    weights = {}
    future = sorted(by_second, reverse=True)
    for ts in sorted(set(run["times"])):
        while future and future[-1][0] < int(ts):
            index = future.pop()
            history[index[1]].append(statistics.median(by_second[index]))
        ratios = {True: [], False: []}
        for caster, role in run["alive"][ts]:
            ratios[role in LOCKS].append(statistics.median(history[caster] or [1]))
        weights[ts] = tuple(round(base * statistics.mean(ratios[k] or [1]))
                            for k, base in ((True, 5000), (False, 1200)))
    return [weights[ts] for ts in run["times"]]


def score_windows(run, bases, beta):
    tp = fp = fn = hit_count = 0
    for (_, hp, _, safe, hit), base in zip(run["rows"], bases):
        if hp <= base:
            tp += safe
            fp += not safe
            hit_count += hit
        else:
            fn += safe
    weight = beta * beta
    return dict(correct=tp, early=fp, missed=fn, windows_with_non_tank_swing=hit_count,
                precision=tp / max(1, tp + fp), recall=tp / max(1, tp + fn),
                score=(1 + weight) * tp / max(1, (1 + weight) * tp + fp + weight * fn))


def evaluate(run, candidate, table, lead, beta):
    bases = (table[(*row[2], *candidate)][0] for row in run["rows"])
    base_only = 0
    # Sensitivity only. The server currently uses a one-to-one credit.
    bonus = {str(f): dict(added=0, early=0) for f in (0.5, 1.0, 1.5)}
    for hp, roster, tank, own, safe in run["holds"]:
        base, cap = table[(*roster, *candidate)]
        if tank > 0 and tank >= lead and hp <= cap:
            base_only += hp <= base
            if hp > base:
                for factor, counts in bonus.items():
                    if (tank - own) * float(factor) > hp - base:
                        counts["added"] += 1
                        counts["early"] += not safe
    return dict(score_windows(run, bases, beta), held_base=base_only,
                held_extra=bonus["1.0"]["added"], credit_sensitivity=bonus)


def admit(hp, credit, cost, base, cap):
    return credit > cost or hp <= base or (hp <= cap and credit > hp - base)


def simulate(train, table, args):
    """Paired stress test, one grouped volley. All mobs are damaged, tanked and in range."""
    roster = Counter(row[2] for run in train for row in run["rows"]).most_common(1)[0][0]
    rooms = [tank - own for run in train for _, _, tank, own, _ in run["holds"] if tank >= args.lead]
    estimates = [v for run in train for v in run["estimates"]]
    seed_hits = [v for run in train for _, _, role, event, spell, _, v, main in run["events"]
                 if role in LOCKS and main and event == "SPELL_DAMAGE" and spell == 27285 and v > 0]
    mage_hits = [v for run in train for v in run["damage"]["mage"]]
    if (not roster[0] or not estimates or not seed_hits or (roster[1] and not mage_hits)
            or (args.room is None and not rooms)):
        raise ValueError("need training seed holds, active casters and their damage for simulation")
    room = statistics.median(rooms) if args.room is None else args.room
    costs = [statistics.median(estimates) * args.seed_scale] * roster[0]
    seed_hits = [round(v * args.seed_scale) for v in seed_hits]
    if roster[1]:
        costs.extend([statistics.median(mage_hits)] * roster[1])
    pools = [seed_hits] * roster[0] + [mage_hits] * roster[1]
    # Reset the RNG for each percentage. Even a held spell gets the same potential
    # hits, so changing a decision does not change any other caster's random draws.
    results = []
    for percent in sorted(set(args.percent)):
        rng = random.Random(args.seed)
        base, cap = table[(*roster, 5000, 1200, percent)]
        clear_times = []
        living = residual = admitted = risk = exposed = landed = 0
        for _ in range(args.trials):
            hp = list(args.simulate)
            volley = [[rng.choice(pool) for _ in hp] for pool in pools]
            order = list(range(len(pools)))
            rng.shuffle(order)
            due = {}
            crossed = still_exposed = False
            for t in range(args.horizon + 1):
                credit = room + t * args.tank_growth
                if t:
                    hp = [max(0, h - args.background) for h in hp]
                overruns = set()
                for i in order:
                    if due.get(i) == t:
                        landed += 1
                        for j, hit in enumerate(volley[i]):
                            hp[j] = max(0, hp[j] - hit)
                            if hp[j] and hit >= credit:
                                overruns.add(j)
                crossed |= bool(overruns)
                still_exposed |= any(hp[j] for j in overruns)
                if not any(hp):
                    clear_times.append(t)
                    break
                for i, cost in enumerate(costs):
                    if i in due:
                        continue
                    # Normal threat admission OR per-victim low-HP release.
                    if all(h == 0 or admit(h, credit, cost, base, cap)
                           for h in hp):
                        due[i] = t + args.delay
            risk += crossed
            exposed += still_exposed
            admitted += len(due)
            living += sum(h > 0 for h in hp)
            residual += sum(hp)
        n = args.trials
        results.append(dict(percent=percent, base=base, cap=cap, clear_rate=len(clear_times) / n,
                            median_clear_seconds=statistics.median(clear_times) if clear_times else None,
                            ceiling_crossed_while_alive=risk / n, exposed_after_tick=exposed / n,
                            mean_landed=landed / n, mean_remaining_mobs=living / n,
                            mean_remaining_hp=residual / n, mean_admissions=admitted / n))
    return dict(hp=args.simulate, roster=roster, room=room, costs=costs, background=args.background,
                seed_scale=args.seed_scale,
                tank_growth=args.tank_growth, delay=args.delay, trials=args.trials, seed=args.seed, results=results)



def chase_segments(args):
    """Elapsed seconds after OT. A new slow counts only from its effective tick."""
    if args.slow_left is not None:
        yield args.slow_left, args.speed
        if args.reslow_after is None:
            yield math.inf, args.free_speed
            return
        yield args.reslow_after - args.slow_left, args.free_speed
    yield math.inf, args.speed


def chase_time(args):
    distance = args.gap
    elapsed = 0
    for duration, speed in chase_segments(args):
        if speed > 0 and distance <= duration * speed:
            return elapsed + distance / speed
        if math.isinf(duration):
            return math.inf
        distance -= duration * speed
        elapsed += duration


def chase_step(args, start):
    """Integrate the same speed schedule over one half-second simulation tick."""
    step = elapsed = 0
    for duration, speed in chase_segments(args):
        end = elapsed + duration
        step += max(0, min(end, start + .5) - max(elapsed, start)) * speed
        if end >= start + .5:
            break
        elapsed = end
    return step


# Spell 27243, local TBC Spell.dbc effect 1 and projectile speed. The
# threshold model is a separate sensitivity test, never added to observed lag.
SEED_TRIGGER = 1044
SEED_SPEED = 28.0


def burst_seeds(plants, hp, threat, position, reserved, instant):
    """Resolve damage/death triggers to a fixed point, removing each aura before its hit."""
    count = 0
    while True:
        ready = next((key for key, (limit, _) in plants.items()
                      if instant or hp[key[1]] <= max(0, limit)), None)
        if ready is None:
            return count
        caster, target = ready
        _, hits = plants.pop(ready)
        reserved[caster] -= 1
        count += 1
        for j, hit in enumerate(hits):
            if hp[j] > 0 and abs(position[j] - position[target]) <= 8:
                hp[j] -= hit
                threat[j][caster + 1] += hit


def ot_trial(args, base, cap, initial, actors, rolls, follow, first_wave=None, fuses=None,
             snapshot=None, aura_credit=(0, 0), instant=False):
    """Half-second ticks, melee mobs on a line from tank to a stationary ranged group."""
    hp = list(args.simulate)
    count = len(hp)
    position = [0.0] * count
    victim = [0] * count
    threat = [[tank] + [own] * len(actors) + [0.0] * (1 + args.other_count)
              for tank, own in initial]
    ready = [i % math.ceil(actor[2]) if actor[0] == "seed" else 0 for i, actor in enumerate(actors)]
    pending = []
    reserved = [0] * len(actors)
    plants = {}
    if snapshot is not None:
        initial_hits, success, stats = snapshot
        for i, hits in enumerate(initial_hits):
            plants[i, 0] = hp[0] - SEED_TRIGGER + args.seed_progress, hits
            reserved[i] += 1
    credit = list(first_wave) if first_wave else []
    first = contact = None
    deadline = args.timeout * 2
    tick = 0
    while tick <= deadline:
        if tick:
            step = args.speed / 2
            if first is not None and getattr(args, 'slow_left', None) is not None:
                step = chase_step(args, (tick - first - 1) / 2)
            for j, h in enumerate(hp):
                if h <= 0:
                    continue
                toward = 1 if victim[j] else -1
                position[j] = max(0, min(args.gap, position[j] + toward * step))
                if position[j] >= args.gap and contact is None:
                    contact = tick
                # Ground threat stays at the gate. The slow mage maintains coverage.
                if position[j] <= 8:
                    threat[j][0] += args.tank_growth / 2
                    hp[j] -= args.tank_dps / 2
                hp[j] -= (args.background + args.slow_dps) / 2
                threat[j][len(actors) + 1] += args.slow_dps / 2
                for other in range(args.other_count):
                    threat[j][-1 - other] += args.background / (2 * args.other_count)

        # Casts already in flight land even when someone else pulls aggro.
        for item in pending[:]:
            i, due, centre, hits = item
            if tick < due:
                continue
            pending.remove(item)
            if snapshot is not None and actors[i][0] == "seed" and hits and hp[centre] > 0:
                plants[i, centre] = hp[centre] - SEED_TRIGGER, hits
                continue
            reserved[i] -= 1
            if credit:
                credit[i] = 0
            if hits is None:
                continue
            for j, hit in enumerate(hits):
                if hp[j] > 0 and abs(position[j] - position[centre]) <= 8:
                    hp[j] -= hit
                    threat[j][i + 1] += hit
        attached = [0] * count
        if snapshot is not None:
            if burst_seeds(plants, hp, threat, position, reserved, instant) and "first_burst" not in stats:
                stats["first_burst"] = tick / 2
                stats["tank_gain"] = threat[0][0] - initial[0][0]
            # Only confirmed auras on this mob, one per caster. The actual
            # trigger time and damage roll are hidden from the decision.
            for _, target in plants:
                attached[target] += 1
        live = [j for j, h in enumerate(hp) if h > 0]
        if not live:
            return first, tick, contact, 0

        # ThreatContainer::selectNextVictim, ordinary unsuppressed threat only.
        # Compare after all same-tick damage. A lethal volley cannot cause a new chase.
        for j in live:
            values = threat[j]
            current = victim[j]
            candidates = []
            for i, value in enumerate(values):
                melee = position[j] >= args.gap if i else position[j] <= 5
                if value > values[current] * (1.1 if melee else 1.3):
                    candidates.append(i)
            if candidates:
                victim[j] = max(candidates, key=values.__getitem__)
            if victim[j] and first is None:
                first = tick
                deadline = max(deadline, first + 2 * max(args.ot_window))

        # Shadow policy: credit at most one distinct volley before the first
        # switch. Never use future damage draws, and do not credit this volley
        # a second time as the pack loses HP. All contributors are ranged.
        bonus = sum(credit)
        safe = False
        if bonus:
            # Check each prospective caster against its own estimated cost.
            safe = all(threat[j][k + 1] + actors[k][1] <= threat[j][0] * 1.3
                       for k, value in enumerate(credit) if value for j in live)
        centre = None
        for i, (kind, cost, period) in enumerate(actors):
            if tick < ready[i]:
                continue
            # This is one closed cohort. No new mobs can inherit its release.
            if not (follow and first is not None):
                if not all(admit(hp[j], threat[j][0] - threat[j][i + 1] - reserved[i] * cost, cost,
                                 base + attached[j] * aura_credit[0], cap + attached[j] * aura_credit[1])
                           or (bonus and credit[i] and safe and hp[j] <= base + bonus) for j in live):
                    continue
            if snapshot is not None and kind == "seed":
                choices = [j for j in live if (i, j) not in plants and
                           not any(p[0] == i and p[2] == j for p in pending)]
                if not choices:
                    continue
                centre = max(choices, key=lambda k: sum(abs(position[k] - position[j]) <= 8 for j in live))
            elif centre is None or snapshot is not None:
                centre = max(live, key=lambda k: sum(abs(position[k] - position[j]) <= 8 for j in live))
            if snapshot is not None:
                stats.setdefault("start", tick)
            slot = int(tick // period)
            hits = rolls[i][slot]
            if kind == "seed":
                # Decisions are half-second snapshots. Carry any sub-tick cast
                # time across uninterrupted casts, even while a seed is planted.
                start = ready[i] if math.ceil(ready[i]) == tick else tick
                ready[i] = start + period
                if snapshot is not None:
                    # Projectile travels to the chosen target, independently of the next cast.
                    lag = (args.gap - position[centre]) * 1000 / SEED_SPEED if success[i][slot] else None
                else:
                    lag = fuses[i][slot] if fuses else 0
                due = ready[i] + (lag or 0) / 500
                if lag is None:
                    hits = None
            else:
                ready[i] = tick + max(period, 2 * args.delay)
                due = tick + 2 * args.delay
            pending.append((i, due, centre, hits))
            reserved[i] += 1
        tick += 1
    return first, None, contact, len(live)


def ot_summary(traces, windows):
    """Use only trials with a victim switch as the denominator of the OT objective."""
    ot = [t for t in traces if t[0] is not None]
    elapsed = sorted((end - first) / 2 for first, end, _, _ in ot if end is not None)
    clears = [end / 2 for _, end, _, _ in traces if end is not None]

    def quantile(p):
        index = math.ceil(len(ot) * p) - 1
        return elapsed[index] if 0 <= index < len(elapsed) else None

    counts = {n: sum(t <= n for t in elapsed) for n in windows}
    contact_times = [(t[2] - t[0]) / 2 for t in ot if t[2] is not None]
    return dict(trials=len(traces), no_ot=len(traces) - len(ot), ot=len(ot),
                cleared_without_ot=len(clears) - len(elapsed), timeout=len(traces) - len(clears),
                ot_timeout=len(ot) - len(elapsed), median_clear_seconds=statistics.median(clears) if clears else None,
                first_ot_seconds=statistics.median(t[0] / 2 for t in ot) if ot else None,
                reached_group=len(contact_times),
                ot_to_contact_p50=statistics.median(contact_times) if contact_times else None,
                cleared_before_contact=sum(t[2] is None and t[1] is not None for t in ot),
                ot_to_clear_p50=quantile(.5), ot_to_clear_p90=quantile(.9),
                cleared_in=counts, rates={n: v / len(ot) if ot else None for n, v in counts.items()},
                mean_remaining=sum(t[3] for t in traces) / len(traces))


# Cast-start anchors include failed starts. Instant effects and channels start
# on SPELL_CAST_SUCCESS. Only direct area effects and their own ticks count.
AREA_START = {27243, 27086, 10216, 27021, 25442}
AREA_INSTANT = {27085, 27022, 27082, 1680, 25231}
AREA_HITS = LOCK_AREA | MAGE_AREA | {42234, 27021, 25442, 1680, 44949, 25231}
LOG_SECONDS = (1, 2, 3, 4, 5)
PLAN_SECONDS = tuple(n / 2 for n in range(1, 11))


def role_damage(events, tracks, finish):
    """Per caster and per mob. Report opportunity cost separately from confirmed coverage."""
    cohort = defaultdict(set)
    # Use position samples before future survival or log-coverage filtering.
    for mob, samples in tracks.items():
        for sec in samples:
            cohort[sec].add(mob)
    damage = Counter()
    casts, hits = set(), set()
    for sec, caster, role, event, spell, target, value, main in events:
        if ((event == "SPELL_CAST_START" and spell in AREA_START)
                or (event == "SPELL_CAST_SUCCESS" and spell in AREA_INSTANT)):
            casts.add((sec, caster, role))
        if main and value > 0 and spell in AREA_HITS and event in ("SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE"):
            damage[sec, caster, target] += value
            hits.add((sec, caster, role, target))
    samples = defaultdict(lambda: defaultdict(list))
    for sec, caster, role in sorted(casts):
        mobs = cohort[sec]
        if len(mobs) < 2 or sec + LOG_SECONDS[-1] > finish:
            continue
        # Logs have whole seconds. Include the cast second for instant effects;
        # use [start, start+n) so adjacent windows never share a boundary hit.
        packets = [sum(damage.get((sec + n - 1, caster, mob), 0) for mob in mobs) / len(mobs)
                   for n in LOG_SECONDS]
        samples[role]["opening"].append([sum(packets[:n]) for n in LOG_SECONDS])
    for sec, caster, role, mob in sorted(hits):
        if sec + LOG_SECONDS[-1] > finish:
            continue
        packets = [damage.get((sec + n - 1, caster, mob), 0) for n in LOG_SECONDS]
        samples[role]["landing"].append([sum(packets[:n]) for n in LOG_SECONDS])
    return {role: {mode: dict(count=len(rows), values=half_steps([round(statistics.mean(col)) for col in zip(*rows)]))
                   for mode, rows in groups.items()} for role, groups in samples.items()}


def role_plan(train, args):
    """Derive parameters from training runs only, with equal weight per fight."""
    profiles = [run["role_damage"] for run in train]
    roles = Counter(args.role_roster)
    # The paired combat simulator has five warlocks, damage mages and other
    # damage dealers. Dedicated control and tank damage are modeled separately.
    if (sum(roles[k] for k in LOCKS) != 5 or sum(roles[k] for k in MAGES) != args.damage_mages
            or sum(roles.values()) != 5 + args.damage_mages + args.other_count):
        raise ValueError("role roster must match five warlocks, damage mages and other DPS, excluding the slow mage")
    travel = chase_time(args)
    budget = min(PLAN_SECONDS[-1], max(0, travel - args.margin))
    ticks = math.floor(2 * budget + 1e-9)
    plans = {}
    for mode in ("opening", "landing"):
        weights = {}
        for role in roles:
            values = [p[role][mode]["values"] for p in profiles if mode in p.get(role, {})]
            if values:
                weights[role] = [round(statistics.mean(col)) for col in zip(*values)]
        if not weights:
            raise ValueError("no matching role damage in training logs")
        plans[mode] = weights
    if args.role_values:
        custom = json.loads(args.role_values.read_bytes())
        if not isinstance(custom, dict) or not custom or set(custom) - roles.keys():
            raise ValueError("override keys must belong to the damage roster")
        for role, values in custom.items():
            if (not isinstance(values, list) or len(values) not in (5, 10)
                    or any(type(v) is not int or not 0 <= v <= 100000 for v in values)
                    or sorted(values) != values):
                raise ValueError("use 10 half-second or 5 whole-second cumulative nondecreasing integers per role")
            if len(values) == 5:
                custom[role] = half_steps(values)
        plans["custom"] = {**plans["opening"], **custom}
    result = {}
    for mode, weights in plans.items():
        curve = [sum(roles[role] * (round(v[i] * args.seed_scale) if role in LOCKS else v[i])
                     for role, v in weights.items()) for i in range(len(PLAN_SECONDS))]
        result[mode] = dict(weights=weights, unestimated=sorted(roles.keys() - weights.keys()), curve=curve,
                            base=curve[ticks - 1] if ticks else 0, cap=curve[-1] if ticks else 0)
    return dict(roster=roles, seconds=PLAN_SECONDS, travel=travel if math.isfinite(travel) else None,
                margin=args.margin, slow_left=args.slow_left, free_speed=args.free_speed, reslow_after=args.reslow_after,
                budget=budget, selected_ticks=ticks, selected_seconds=ticks / 2, plans=result)


def seed_timing(run):
    """Read per-caster cast timers and match Seed GO -> explosion GO on the same victim."""
    path = run["packets"]
    if not path.exists():
        raise ValueError("normal seed casts need packets.jsonl, or give --seed-interval for a fixed replay")

    def guid(data, pos):
        mask = data[pos]
        pos += 1
        value = 0
        for index in range(8):
            if mask & (1 << index):
                value |= data[pos] << (index * 8)
                pos += 1
        return value, pos

    def integer(data, pos):
        if pos + 4 > len(data):
            raise ValueError("truncated spell packet")
        return int.from_bytes(data[pos:pos + 4], "little")

    casters = {p for _, p, role, *_ in run["events"] if role in LOCKS}
    casts = defaultdict(list)
    starts, plants = {}, {}
    with path.open("rb") as stream:
        for line in stream:
            if b'SMSG_SPELL_START' not in line and b'SMSG_SPELL_GO' not in line:
                continue
            packet = json.loads(line)
            now, opcode = packet["time"], packet["opcode"]
            if not int(run["start"]) <= now < int(run["finish"]) + 1:
                continue
            data = bytes.fromhex(packet["payload"])
            _, pos = guid(data, 0)
            actor, pos = guid(data, pos)
            spell = integer(data, pos)
            if actor not in casters or spell not in (27243, 27285):
                continue
            if opcode == "SMSG_SPELL_START":
                if spell == 27243:
                    ms = integer(data, pos + 7)
                    if ms > 0:
                        casts[actor].append([ms, False, None])
                        starts[actor] = casts[actor][-1]
                continue
            # TBC spell GO has a hit list followed by GUID/reason misses.
            # Reflect misses have another byte, then SpellCastTargets begins.
            pos += 10
            pos += 1 + data[pos] * 8
            missed = data[pos]
            pos += 1
            for _ in range(missed):
                pos += 10 if data[pos + 8] == 11 else 9
            if not integer(data, pos) & 2:
                continue
            victim, _ = guid(data, pos + 4)
            if spell == 27243:
                row = starts.pop(actor, None)
                if row is not None:
                    row[1] = True
                    plants[actor, victim] = now, row
            elif (actor, victim) in plants:
                planted, row = plants.pop((actor, victim))
                row[2] = round((now - planted) * 1000)
    if not casts:
        raise ValueError("no roster seed cast timers in " + str(path))
    return casts


def half_steps(values):
    """Only combat.csv is whole-second. Midpoints are estimates, not observed hits."""
    return [v for a, b in zip([0] + values, values) for v in ((a + b) // 2, b)]


def seed_budget(plan, times, hit, interval):
    """Independent per-caster timers and empirical cumulative fuse probabilities."""
    roles = plan["roster"]
    weights = dict(plan["plans"]["opening"]["weights"])
    per_caster = []
    if interval is None:
        for ms in times["cast_ms"]:
            curve = []
            for end in range(500, 5001, 500):
                damage = 0
                for start in range(ms, end, ms):
                    i, part = divmod(end - start, 500)
                    a, b = times["detonated"][i:i + 2]
                    damage += hit * (a * (500 - part) + b * part) // (500 * times["starts"])
                curve.append(damage)
            per_caster.append(curve)
    else:
        # Explicit historical comparison: an immediate impact at the switch.
        per_caster = [[hit * math.ceil(n / interval) for n in PLAN_SECONDS]] * 5
    for role in roles.keys() & LOCKS:
        weights[role] = [round(statistics.mean(col)) for col in zip(*per_caster)]
    curve = [sum(roles[k] * values[i] for k, values in weights.items() if k not in LOCKS)
             + sum(row[i] for row in per_caster) for i in range(len(PLAN_SECONDS))]
    n = plan["selected_ticks"]
    return dict(weights=weights, unestimated=sorted(roles.keys() - weights.keys()), curve=curve,
                base=curve[n - 1] if n else 0, cap=curve[-1] if n else 0, per_caster=per_caster)


def simulate_ot(train, table, args):
    """Sample observed tank/caster pairs together. Keep draws fixed across admission rules."""
    roster = (5, args.damage_mages)
    cap = table[(*roster, 5000, 1200, args.percent[0])][1]
    pairs = [(tank, own) for run in train for hp, _, tank, own, _ in run["holds"]
             if hp <= cap and tank >= args.lead and 0 <= own <= tank and tank > 0]
    costs = [v for run in train for v in run["estimates"]]
    seeds = [round(v * args.seed_scale) for run in train for _, _, role, event, spell, _, v, main in run["events"]
             if role in LOCKS and main and event == "SPELL_DAMAGE" and spell == 27285 and v > 0]
    mages = [v for run in train for v in run["damage"]["mage"]]
    if not pairs or not costs or not seeds or (args.damage_mages and not mages):
        raise ValueError("need training low-health threat pairs, seed costs and damage logs")
    timing = None
    delays = []
    if args.seed_interval is None:
        samples = defaultdict(list)
        for run in train:
            for actor, events in seed_timing(run).items():
                samples[actor].extend(events)
        attempts = [event for events in samples.values() for event in events]
        # A timer per modeled actor, sorted by GUID for repeatable comparisons.
        timers = [int(statistics.median(c[0] for c in rows))
                  for _, rows in sorted(samples.items(), key=lambda pair: (-len(pair[1]), pair[0]))][:roster[0]]
        if len(timers) < roster[0]:
            raise ValueError("need five observed seed casters for the five-warlock replay")
        delays = [row[2] for row in attempts]
        timing = dict(cast_ms=timers, starts=len(delays), success=sum(row[1] for row in attempts),
                      matched=sum(d is not None for d in delays),
                      detonated=[sum(d is not None and 0 <= d < n for d in delays) for n in range(0, 5001, 500)])
    else:
        timers = [int(args.seed_interval * 1000)] * roster[0]
    actors = [("seed", statistics.median(costs) * args.seed_scale, ms / 500) for ms in timers]
    if roster[1]:
        actors.extend([("mage", statistics.median(mages), args.horizon * 2)] * roster[1])
    rng = random.Random(args.seed)
    extra_rng = random.Random(f"seed-extra-{args.seed}")
    trigger_rng = random.Random(f"seed-fuse-{args.seed}")
    cases = [(pct, follow) for pct in sorted(set(args.percent)) for follow in (False, True)]
    traces = {key: [] for key in cases}
    plan = role_plan(train, args) if args.role_roster else None
    variants = plan["plans"] if plan else {}
    if plan:
        # One prospective cast per lock and one grouped mage packet. The
        # first-wave credit is separate from, never added to, the tank lead.
        plan["volley"] = [round(statistics.median(seeds))] * roster[0]
        if roster[1]:
            plan["volley"].extend([round(statistics.median(mages))] * roster[1])
        variants["cadence"] = seed_budget(plan, timing, plan["volley"][0], args.seed_interval)
        if not timing:
            variants["cadence_two_phase"] = dict(variants["cadence"])
            variants["two_phase"] = dict(variants["landing"])
            if "custom" in variants:
                variants["custom_two_phase"] = dict(variants["custom"])
    shadows = {key: [] for key in variants}
    paired = {}
    if args.planted_seeds is not None:
        # Same damage, cast successes and initial threat for all four tests.
        pair_rng = random.Random(f"seed-application-{args.seed}")
        initial_rng = random.Random(f"seed-existing-{args.seed}")
        outcomes = [row[1] for row in attempts]
        cadence = variants["cadence"]
        stress = max(args.percent)
        stress_base = table[(*roster, 5000, 1200, stress)][0]
        values = [plan["volley"][0] * n // timing["success"] for n in timing["detonated"]]
        attached_credit = (values[plan["selected_ticks"]], values[-1]) if plan["selected_ticks"] else (0, 0)
        paired = {name: [] for name in ("tracked", "untracked", "stress", "stress_instant")}
        metrics = {name: [] for name in paired}
    for _ in range(args.trials):
        initial = [rng.choice(pairs) for _ in args.simulate]
        rolls, fuses = [], []
        for kind, _, period in actors:
            pool = seeds if kind == "seed" else mages
            # Preserve the original 2 s draws and starting threat pairs. Faster
            # casts use a separate stream only for slots past that same prefix.
            ticks = 2 * (args.timeout + max(args.ot_window))
            slots = 1 + math.ceil(ticks / period)
            prefix = 1 + math.ceil(ticks / 4) if kind == "seed" else slots
            hits = [rng.choices(pool, k=len(initial)) for _ in range(prefix)]
            hits.extend(extra_rng.choices(pool, k=len(initial)) for _ in range(slots - prefix))
            rolls.append(hits)
            if kind == "seed" and timing:
                fuses.append(trigger_rng.choices(delays, k=slots))
        if paired:
            initial_hits = [initial_rng.choices(seeds, k=len(initial)) for _ in range(args.planted_seeds)]
            success = [pair_rng.choices(outcomes, k=len(items)) for items in fuses]
            for name in paired:
                controlled = name.startswith("stress")
                stats = {}
                trace = ot_trial(args, stress_base if controlled else cadence["base"],
                                 cap if controlled else cadence["cap"], initial, actors, rolls, True,
                                 snapshot=(initial_hits, success, stats),
                                 aura_credit=attached_credit if name == "tracked" else (0, 0),
                                 instant=name == "stress_instant")
                paired[name].append(trace)
                metrics[name].append(stats)
        for pct, follow in cases:
            base = table[(*roster, 5000, 1200, pct)][0]
            trace = ot_trial(args, base, cap, initial, actors, rolls, follow, fuses=fuses)
            traces[pct, follow].append(trace)
        # Do not change physical damage between policies. Only change the
        # admission threshold. The other DPS already contribute via background.
        for key, variant in variants.items():
            pre = None
            if key.endswith("two_phase") and plan["selected_seconds"]:
                pre = plan["volley"]
            trace = ot_trial(args, variant["base"], variant["cap"], initial, actors, rolls, True, pre, fuses)
            shadows[key].append(trace)

    def outcome(runs):
        summary = ot_summary(runs, args.ot_window)
        if plan:
            good = sum(first is not None and end is not None and contact is None
                       and (end - first) / 2 <= plan["budget"] + 1e-9
                       for first, end, contact, _ in runs)
            summary["within_budget"] = good
            summary["missed_budget"] = summary["ot"] - good
        return summary

    for key, runs in shadows.items():
        variants[key]["result"] = outcome(runs)
    if paired:
        results = {name: outcome(traces_) for name, traces_ in paired.items()}
        shifts = [(a[0] - b[0]) / 2 for a, b in zip(paired["stress"], paired["stress_instant"])
                  if a[0] is not None and b[0] is not None]
        gain = [a["tank_gain"] - b["tank_gain"]
                for a, b in zip(metrics["stress"], metrics["stress_instant"])
                if "tank_gain" in a and "tank_gain" in b]
        # Pair by trial, including cases where the kill made another cast unnecessary.
        advances = [b.get("start", math.inf) > a["start"]
                    for a, b in zip(metrics["tracked"], metrics["untracked"]) if "start" in a]
        earlier = later = 0
        for a, b in zip(paired["tracked"], paired["untracked"]):
            end_a = a[1] if a[1] is not None else math.inf
            end_b = b[1] if b[1] is not None else math.inf
            earlier += end_a < end_b
            later += end_a > end_b
        timing["trigger_test"] = dict(earlier_start=sum(advances), faster_clear=earlier, slower_clear=later,
                                      planted=args.planted_seeds, progress=args.seed_progress,
                                      damage_trigger=SEED_TRIGGER, projectile_speed=SEED_SPEED,
                                      aura_credit=attached_credit, stress_percent=stress, results=results,
                                      both_ot=len(shifts), first_ot_shift_p50=statistics.median(shifts) if shifts else None,
                                      both_burst=len(gain), tank_gain_p50=statistics.median(gain) if gain else None)
    return dict(hp=args.simulate, warlocks=roster[0], damage_mages=roster[1], slow_mages=1,
                tank_growth=args.tank_growth, tank_dps=args.tank_dps, slow_dps=args.slow_dps,
                other_count=args.other_count, background=args.background, gap=args.gap, speed=args.speed,
                timeout=args.timeout, delay=args.delay, seed_interval=args.seed_interval, seed=args.seed,
                seed_scale=args.seed_scale,
                initial_pairs=len(pairs), **({"timing": timing} if timing else {}),
                **({"role_plan": plan} if plan else {}), results=[
                    dict(percent=p, after_ot="continue" if f else "gated",
                         **outcome(traces[p, f])) for p, f in cases])



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True, nargs="+")
    parser.add_argument("--validate", type=Path, required=True, nargs="+")
    parser.add_argument("--encounter", choices=ENTRIES, default="hyjal")
    parser.add_argument("--header", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--simulate", type=int, nargs="+", metavar="HP", help="one picked-up pack, remaining HP per mob")
    parser.add_argument("--room", type=float, help="starting threat headroom per caster and mob")
    parser.add_argument("--tank-growth", type=float, help="additional threat per mob per second")
    parser.add_argument("--background", type=int, help="other damage per mob per second")
    parser.add_argument("--delay", type=int, default=2, help="single-volley delay or damage mage delay in OT mode")
    parser.add_argument("--seed-interval", type=float, help="legacy immediate-impact replay, overrides measured cast and trigger times")
    parser.add_argument("--trials", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=79)
    parser.add_argument("--seed-scale", type=float, default=1.0, help="scale seed damage and projected threat together")
    parser.add_argument("--horizon", type=int, default=3, help="whole seconds, 1 to 60")
    parser.add_argument("--beta", type=float, default=.5)
    parser.add_argument("--slow", type=int, default=1)
    parser.add_argument("--lead", type=int, default=500)
    parser.add_argument("--percent", type=int, nargs="+", default=list(range(10, 101, 5)))
    parser.add_argument("--warlock", type=int, nargs="+", default=[5000])
    parser.add_argument("--mage", type=int, nargs="+", default=[1200])
    parser.add_argument("--ot-window", type=float, nargs="+", help="seconds after first threat switch")
    parser.add_argument("--timeout", type=int, default=30, help="seconds allowed for the starting pack")
    parser.add_argument("--tank-dps", type=float, default=87, help="paladin damage per mob per second")
    parser.add_argument("--slow-dps", type=float, default=25, help="slow mage damage per mob per second")
    parser.add_argument("--damage-mages", type=int, default=1, help="additional damage mages")
    parser.add_argument("--other-count", type=int, default=8, help="DPS sharing background damage")
    parser.add_argument("--gap", type=float, default=15, help="yards to reach the group's melee range")
    parser.add_argument("--speed", type=float, default=2.1, help="yards per second under sustained slow")
    parser.add_argument("--planted-seeds", type=int, choices=range(6),
                        help="additional paired trigger test with 0..5 different warlocks on the first mob")
    parser.add_argument("--seed-progress", type=int, default=0,
                        help="damage already taken towards triggering each starting aura")
    parser.add_argument("--role-roster", nargs="+", help="DPS specializations, one per actor, omit tank and slow mage")
    parser.add_argument("--role-values", type=Path, help="JSON per-role cumulative damage at 10 half-seconds or 5 whole seconds")
    parser.add_argument("--margin", type=float, default=1, help="reserve in seconds before melee contact")
    parser.add_argument("--slow-left", type=float, help="seconds of slow remaining at first aggro switch")
    parser.add_argument("--reslow-after", type=float, help="seconds after OT when a replacement slow takes effect")
    parser.add_argument("--free-speed", type=float, default=7, help="yards per second after chill expires")
    a = parser.parse_args()
    if a.seed_interval is not None and (not a.ot_window or not 0.5 <= a.seed_interval <= 300 or not (2 * a.seed_interval).is_integer()):
        parser.error("--seed-interval requires OT mode and a multiple of 0.5 seconds from 0.5 to 300")
    if ((a.planted_seeds is not None and (not a.role_roster or a.seed_interval is not None))
            or (a.seed_progress and not a.planted_seeds) or not 0 <= a.seed_progress < SEED_TRIGGER):
        parser.error("trigger test needs normal OT role replay and progress below the trigger on existing seeds")
    if a.reslow_after is not None and (not math.isfinite(a.reslow_after) or a.slow_left is None
                                       or a.reslow_after < a.slow_left):
        parser.error("--reslow-after requires --slow-left and cannot precede its expiry")
    if a.role_values and a.role_values.resolve() == a.out.resolve():
        parser.error("use separate role input and report files")
    if ((a.role_roster and not a.ot_window) or ((a.role_values or a.slow_left is not None) and not a.role_roster)
            or not math.isfinite(a.margin) or a.margin < 0
            or not math.isfinite(a.free_speed) or a.free_speed <= 0
            or (a.slow_left is not None and (not math.isfinite(a.slow_left) or a.slow_left < 0))):
        parser.error("role calibration needs --ot-window and --role-roster, nonnegative times and positive free speed")
    if a.tank_growth is None:
        a.tank_growth = 250 if a.ot_window else 0
    if a.background is None:
        a.background = 500 if a.ot_window else 0
    if a.ot_window and (not a.simulate or a.room is not None or a.slow != 1 or a.other_count < 1
                        or a.damage_mages < 0 or not 1 <= a.timeout <= 300
                        or any(not math.isfinite(n) or not 0 < n <= 300 for n in a.ot_window)
                        or any(not math.isfinite(v) or v < 0 for v in (a.tank_dps, a.slow_dps, a.speed, a.gap))
                        or a.gap <= 0):
        parser.error("OT mode needs --simulate, one slow mage, observed threat, positive deadlines and gap")
    if (not 1 <= a.horizon <= 60 or not math.isfinite(a.beta) or a.beta <= 0
            or min(a.lead, a.slow) < 0 or not all(0 < p <= 100 for p in a.percent)
            or not all(0 <= x <= 100000 for x in a.warlock + a.mage)):
        parser.error("invalid horizon, beta, lead, slow count, percent or damage weight")
    if a.simulate and (a.encounter != "hyjal" or min(a.simulate) <= 0 or a.delay < 1
                       or not math.isfinite(a.seed_scale) or a.seed_scale <= 0
                       or a.trials < 1 or not math.isfinite(a.tank_growth) or a.tank_growth < 0
                       or a.background < 0 or (a.room is not None and not math.isfinite(a.room))):
        parser.error("simulation requires Hyjal, positive HP, trials and delay, and valid rates")
    paths = a.train + a.validate
    if len(set(p.resolve() for p in paths)) != len(paths):
        parser.error("train and validation fights must be distinct")
    header = a.header or Path(__file__).resolve().parents[2] / "src/modules/PlayerBots/playerbot/EncounterCombat.h"
    runs = [load_run(d, a.encounter, a.horizon, a.slow, bool(a.role_roster)) for d in paths]
    identities = {(r["start"], r["finish"], r["instance"]) for r in runs}
    if len(identities) != len(runs):
        parser.error("repeated fight in calibration and validation")
    if any(a.out.resolve().parent == d.resolve() and a.out.resolve().name.lower() in
           ("fight_samples.jsonl", "roster.json", "tide_roster.json", "result.json", "packets.jsonl", "combat.csv",
            "combatlog_instances.csv", "instance_only.csv", "seed.log") for d in paths):
        parser.error("use a separate report filename")
    if any(not any(row[3] for row in r["rows"]) for r in runs):
        parser.error("no positive outcome in one or more fights")
    grid = [(w, m, pct) for w in a.warlock for m in a.mage for pct in a.percent]
    rosters = {row[2] for run in runs for row in run["rows"]}
    # Per-fight medians give equal weight to each training fight. Never fit on validation.
    profiles = [r["skills"]["active_damage"] for r in runs[:len(a.train)]]
    observed = []
    if all("warlock" in p and "mage" in p for p in profiles):
        weights = [round(statistics.median(p[k]["median"] for p in profiles)) for k in ("warlock", "mage")]
        observed = [(*weights, pct) for pct in a.percent]
    requests = {(*r, *p) for r in rosters for p in grid + observed}
    # Compare the current base with a damage-scaled variant, holding roster and percent fixed.
    anchors = defaultdict(list)
    for run in runs[:len(a.train)]:
        for spell in run["skills"]["spells"]:
            role, effect = spell["role"], spell["spell"]
            if spell["hits"] and ((role in LOCKS and effect in LOCK_AREA)
                                  or (role in MAGES and effect in MAGE_AREA)):
                for event, distribution in spell["effects"].items():
                    anchors[role, effect, event].append(distribution["median"])
    anchors = {key: statistics.median(values) for key, values in anchors.items()}
    pct = 40 if a.encounter == "hyjal" else 100
    requests.update((*r, 5000, 1200, pct) for r in rosters)
    for run in runs:
        weights = relative_weights(run, anchors)
        run["keys"] = [(*r[2], *w, pct) for r, w in zip(run["rows"], weights)]
        requests.update(run["keys"])
    if a.simulate:
        requests.update((*r, 5000, 1200, p) for r in rosters for p in a.percent)
    if a.ot_window:
        requests.update((5, a.damage_mages, 5000, 1200, p) for p in a.percent)
    table = windows(header, requests)
    for run in runs:
        fixed = [table[(*k[:2], 5000, 1200, pct)][0] for k in run["keys"]]
        scaled = [table[k][0] for k in run["keys"]]
        run["relative"] = dict(percent=pct, changed=sum(x != y for x, y in zip(fixed, scaled)),
                               fixed=score_windows(run, fixed, a.beta), scaled=score_windows(run, scaled, a.beta))
    rows = []
    for param in grid + observed:
        results = [evaluate(run, param, table, a.lead, a.beta) for run in runs]
        score = statistics.mean(r["score"] for r in results[:len(a.train)])
        rows.append(dict(params=param, train_score=score, results=results))
    measured = rows[len(grid):]
    rows = rows[:len(grid)]
    best = max(rows, key=lambda r: (r["train_score"], -r["params"][2]))
    meta = [dict(name=r["name"], decisions=len(r["rows"]), seed_holds=len(r["holds"]),
                 unobserved=r["unobserved"], mobs=r["mobs"], melee_log=r["melee_log"],
                 skills=r["skills"], relative=r["relative"]) for r in runs]
    if a.role_roster:
        for run, summary in zip(runs, meta):
            summary["role_damage"] = run["role_damage"]
    # A small data set can favour very different thresholds in different pulls.
    # Keep per-fight scores and identify candidates that improve on the reference
    # everywhere. These are exploratory comparisons, not an out-of-sample result.
    reference = next((r for r in rows if r["params"] == (5000, 1200, 50)), None)
    stable = [r["params"] for r in rows if reference and
              all(x["score"] > y["score"] and x["early"] <= y["early"]
                  for x, y in zip(r["results"], reference["results"]))]
    report = dict(encounter=a.encounter, horizon=a.horizon, beta=a.beta, slow=a.slow, lead=a.lead,
                  train_count=len(a.train), runs=meta, train_winner=best, active_damage_grid=measured,
                  exploratory_improvements_over_50=stable, grid=rows)
    if a.ot_window:
        report["ot_simulation"] = simulate_ot(runs[:len(a.train)], table, a)
    elif a.simulate:
        report["simulation"] = simulate(runs[:len(a.train)], table, a)
    a.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    if a.ot_window:
        if a.role_roster:
            for name, variant in report["ot_simulation"]["role_plan"]["plans"].items():
                print(name, "base/cap", variant["base"], variant["cap"], "OT", variant["result"]["ot"],
                      "missed", variant["result"]["missed_budget"], "median clear", variant["result"]["median_clear_seconds"], "missing", variant["unestimated"])
        for result in report["ot_simulation"]["results"]:
            print(result["percent"], result["after_ot"], "OT", result["ot"],
                  "cleared by deadline", result["cleared_in"], "contact", result["reached_group"])
        return
    print("Train winner", best["params"], [(round(r["precision"], 3), round(r["recall"], 3),
                            round(r["score"], 3)) for r in best["results"]])
    print("Exploratory improvements over 50%:", stable[:10], "total", len(stable))


if __name__ == "__main__":
    main()
