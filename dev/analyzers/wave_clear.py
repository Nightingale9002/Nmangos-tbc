"""Offline clear-window calibration. Run with Python 3.8+ and a C++17 compiler.

python3 dev/analyzers/wave_clear.py --train RUN1 --validate RUN2 --out report.json
Each RUN contains fight_samples.jsonl, optionally roster.json or tide_roster.json,
combat.csv / instance_only.csv and seed.log. Keep each file scoped to one fight.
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


def load_run(folder, encounter, horizon, slow):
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
    return dict(name=folder.name, encounter=encounter, start=start, finish=finish, instance=instance,
                rows=decisions, holds=list(holds.values()), unobserved=unknown,
                mobs=len(tracks), melee_log=bool(combat), skills=profile, damage=damage, estimates=list(estimates.values()),
                events=events, times=times, alive=alive)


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
                    if all(h == 0 or credit > cost or h <= base or (h <= cap and credit > h - base)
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



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True, nargs="+")
    parser.add_argument("--validate", type=Path, required=True, nargs="+")
    parser.add_argument("--encounter", choices=ENTRIES, default="hyjal")
    parser.add_argument("--header", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--simulate", type=int, nargs="+", metavar="HP", help="one picked-up pack, remaining HP per mob")
    parser.add_argument("--room", type=float, help="starting threat headroom per caster and mob")
    parser.add_argument("--tank-growth", type=float, default=0, help="additional threat per mob per second")
    parser.add_argument("--background", type=int, default=0, help="other damage per mob per second")
    parser.add_argument("--delay", type=int, default=2, help="seconds from approval to modeled volley")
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
    a = parser.parse_args()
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
    runs = [load_run(d, a.encounter, a.horizon, a.slow) for d in paths]
    identities = {(r["start"], r["finish"], r["instance"]) for r in runs}
    if len(identities) != len(runs):
        parser.error("repeated fight in calibration and validation")
    if any(a.out.resolve().parent == d.resolve() and a.out.resolve().name.lower() in
           ("fight_samples.jsonl", "roster.json", "tide_roster.json", "result.json", "combat.csv",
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
    if a.simulate:
        report["simulation"] = simulate(runs[:len(a.train)], table, a)
    a.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print("Train winner", best["params"], [(round(r["precision"], 3), round(r["recall"], 3),
                            round(r["score"], 3)) for r in best["results"]])
    print("Exploratory improvements over 50%:", stable[:10], "total", len(stable))


if __name__ == "__main__":
    main()
