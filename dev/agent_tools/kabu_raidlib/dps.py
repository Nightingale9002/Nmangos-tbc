"""Offline checks for one pull. Never mix damage from packets with server totals."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median

from .state import Reader, State, entry


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def records(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def replay(path, start, end, actors, need_damage):
    state = State()
    failures = defaultdict(Counter)
    damage = []
    updates = {"SMSG_UPDATE_OBJECT", "SMSG_COMPRESSED_UPDATE_OBJECT"}
    hits = {"SMSG_SPELLNONMELEEDAMAGELOG", "SMSG_ATTACKERSTATEUPDATE", "SMSG_PERIODICAURALOG"}
    for packet in records(path):
        at, op = packet["time"], packet["opcode"]
        if at > end or packet["direction"] != "S2C":
            continue
        if at <= start and op in ("SMSG_LOGIN_VERIFY_WORLD", "SMSG_NEW_WORLD"):
            # Pet low GUIDs in the server log are map-local. Outdoor
            # summons can reuse all the same numbers in another order.
            # Keep every owner seen in the encounter world, even after death.
            state.objects.clear()
            state.feed(op, bytes.fromhex(packet["payload"]), at)
        elif op in updates:
            state.feed(op, bytes.fromhex(packet["payload"]), at)
        elif at >= start and op == "SMSG_SPELL_FAILURE":
            r = Reader(bytes.fromhex(packet["payload"]))
            caster, spell, reason = r.guid(), r.get("I"), r.get("B")
            if caster in actors:
                failures[caster][spell, reason] += 1
        elif need_damage and at >= start and op in hits:
            state.feed(op, bytes.fromhex(packet["payload"]), at)
            damage.extend(state.damage)
            state.damage.clear()
    owners = defaultdict(set)
    for guid, obj in state.objects.items():
        owner = state.row(guid)["owner"]
        if owner in actors:
            # Combat CSV identifies pets by creature template, not pet number.
            owners[guid & 0xffffff, obj["fields"].get(3)].add(owner)
    return state, owners, failures, damage


def server_events(path, pull, boss, start, end, actors, owners, deaths):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = [r for r in csv.reader(stream) if r and r[0].isdigit()
                and int(start) <= int(r[0]) <= int(end) and int(r[2]) == int(pull["instance"])]
    pair = (str(boss & 0xffffff), str(entry(boss)))
    maps = {r[1] for r in rows if pair in ((r[4], r[6]), (r[9], r[11]))}
    # An early encounter checkpoint may end before the boss has any
    # combat events. Match a participant's hit on a sampled assistant
    # from the same boss, instance and time window. Keep the original
    # boss GUID for classifying damage, and reject ambiguous maps.
    samples = path.parent / "fight_samples.jsonl"
    if not maps and samples.is_file():
        adds = {(str(a["guid"] & 0xffffff), str(a["entry"]))
                for frame in records(samples)
                if start <= frame["time"] <= end and (frame.get("boss") or {}).get("guid") == boss
                for a in frame.get("adds", ()) if a.get("guid") and entry(a["guid"]) == a.get("entry")}
        maps = {r[1] for r in rows if r[3] in ("SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "SWING_DAMAGE")
                and r[7:9] == ["P", "1"] and int(r[4]) in actors and r[12:14] == ["C", "0"]
                and (r[9], r[11]) in adds and int(r[15]) > 0}
    if len(maps) != 1:
        raise ValueError("Cannot establish unique boss map and instance")
    for r in rows:
        if r[1] not in maps:
            continue
        at = max(start, int(r[0]))
        if r[3] == "UNIT_DIED" and r[12] == "P" and int(r[9]) in actors:
            deaths[int(r[9])].append(at)
        if r[3] not in ("SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "SWING_DAMAGE"):
            continue
        if r[8] != "1" or r[12:14] != ["C", "0"] or not int(r[11]):
            continue
        source = int(r[4])
        if r[7] == "P":
            if source not in actors:
                continue
            owner = source
        elif r[7] == "C":
            choices = owners[source, int(r[6])]
            owner = next(iter(choices)) if len(choices) == 1 else None
        else:
            continue
        yield (at, owner, r[7] == "C", int(r[11]), (r[9], r[11]) == pair,
               int(r[14]), int(r[15]), r[5])


def packet_events(state, damage, actors, boss):
    for at, src, dst, spell, amount in damage:
        if dst >> 48 != 0xf130 or not entry(dst):
            continue
        owner = src if src in actors else state.row(src)["owner"]
        if owner in actors:
            yield at, owner, src != owner, entry(dst), dst == boss, spell, amount, str(src)


def windows(path, actors, deaths, start, end):
    """Only score gaps while alive. A resurrection opens a new interval."""
    spans = defaultdict(list)
    alive = dict.fromkeys(actors, start)
    if path.exists():
        for frame in records(path):
            at = frame["time"]
            if not start <= at <= end:
                continue
            for m in frame["members"]:
                g = m["guid"]
                if g not in actors or not m.get("visible", True):
                    continue
                if m["dead"] and g in alive:
                    spans[g].append((alive.pop(g), at))
                elif not m["dead"] and g not in alive:
                    alive[g] = at
    for g, begin in alive.items():
        spans[g].append((begin, end))
    for g in actors:
        for begin, stop in spans[g]:
            stop = min([stop] + [d for d in deaths[g] if begin <= d < stop])
            yield g, begin, stop


def report(base, pull=None, roster=None, add_entries=None):
    base = Path(base)
    if pull is None:
        pull = read(base / "result.json")
    start, duration = pull["engaged_at"], pull["combat_s"]
    boss = int(pull["boss_guid"])
    if duration <= 0 or not entry(boss):
        raise ValueError("Missing combat window or boss GUID")
    end = start + duration
    if roster is None:
        observer = base / "observer.json"
        gm = read(observer)["guid"] if observer.exists() else None
        roster = [a for a in read(base / "roster.json") if a["guid"] != gm]
    actors = {a["guid"]: a for a in roster}
    if not actors or len(actors) != len(roster):
        raise ValueError("Missing or duplicate participants")
    log = next((base / n for n in ("instance_only.csv", "boss_native.csv", "combat.csv")
                if (base / n).is_file()), None)
    state, owners, failures, damage = replay(base / "packets.jsonl", start, end, actors, not log)
    deaths = defaultdict(list)
    events = (server_events(log, pull, boss, start, end, actors, owners, deaths) if log
              else packet_events(state, damage, actors, boss))
    hits = defaultdict(list)
    direct, summons = defaultdict(list), defaultdict(list)
    skills, targets = defaultdict(Counter), defaultdict(Counter)
    unknown, other, total = Counter(), Counter(), Counter()
    for at, g, pet, npc, main, spell, amount, name in events:
        if amount <= 0:
            continue
        if not main and add_entries is not None and npc not in add_entries:
            other[npc] += amount
            continue
        total["boss" if main else "adds"] += amount
        if g is None:
            unknown[name] += amount
            continue
        hits[g].append(at)
        (summons if pet else direct)[g].append(at)
        skills[g][("pet/" if pet else "") + str(spell)] += amount
        targets[g]["boss" if main else str(npc)] += amount
    if not total:
        raise ValueError("No matching damage in combat window")
    gaps, player_gaps, pet_gaps = defaultdict(list), defaultdict(list), defaultdict(list)
    for g, begin, stop in windows(base / "fight_samples.jsonl", actors, deaths, start, end):
        for source, out in ((hits, gaps), (direct, player_gaps), (summons, pet_gaps)):
            if source is summons and not source[g]:
                continue
            times = [begin] + sorted(t for t in source[g] if begin <= t <= stop) + [stop]
            for a, b in zip(times, times[1:]):
                if b - a >= 8:
                    out[g].append([round(a - start, 1), round(b - start, 1)])
    players = []
    for g, actor in actors.items():
        amount = sum(targets[g].values())
        pet = sum(v for k, v in skills[g].items() if k.startswith("pet/"))
        players.append(dict(guid=g, name=actor["name"], spec=actor.get("spec"), role=actor.get("role"),
                            dps=round(amount / duration, 2), boss=targets[g]["boss"],
                            adds=amount - targets[g]["boss"], pet=pet, skills=skills[g], targets=targets[g],
                            gaps=gaps[g], player_gaps=player_gaps[g], pet_gaps=pet_gaps[g],
                            interrupts=sum(v for (_, r), v in failures[g].items() if r in (37, 38)),
                            failures=[dict(spell=s, reason=r, count=v) for (s, r), v in failures[g].most_common()]))
    for p in players:
        peers = [q["dps"] for q in players if p["spec"] and q["spec"] == p["spec"]
                 and q["guid"] != p["guid"]]
        if peers and median(peers):
            p["peer_pct"] = round(100 * p["dps"] / median(peers))
    data = dict(add_entries=add_entries, source=log.name if log else "packets.jsonl", seconds=duration, boss_guid=boss,
                team_dps=round(sum(total.values()) / duration, 2), damage=total, excluded=other,
                unattributed=unknown, packet_errors=sum(state.errors.values()),
                players=sorted(players, key=lambda p: -p["dps"]))
    (base / "dps.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 首领战输出核查", "",
             f"{data['source']} · {duration:.1f} 秒 · 团队 DPS {data['team_dps']:.1f}",
             f"首领 {total['boss']}，小怪 {total['adds']}，另计未纳入目标 {sum(other.values())}。",
             f"未归属召唤物伤害 {sum(unknown.values())}，观察包解析异常 {data['packet_errors']} 条。",
             "宠物已计入主人。对比值取其他同专精成员的 DPS 中位数。中断码 37、38 不区分来源。",
             "空档按存活时至少 8 秒无伤害统计，含控场、治疗及转阶段，需结合职责核查。"]
    if not log:
        lines.append("仅有观察者可见伤害，待实例战斗日志复核。")
    lines += ["", "|成员|专精|DPS|首领|小怪|其中宠物|中断|最长空档（秒）|同专精比|",
              "|---|---|---:|---:|---:|---:|---:|---|---:|"]
    for p in data["players"]:
        gap = max(p["gaps"], key=lambda v: v[1] - v[0], default=None)
        lines.append("|{name}|{spec}|{dps}|{boss}|{adds}|{pet}|{interrupts}|".format(**p)
                     + (f"{gap[0]}–{gap[1]}" if gap else "—") + "|"
                     + (str(p["peer_pct"]) + "%" if "peer_pct" in p else "—") + "|")
    (base / "DPS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--adds", type=int, nargs="*", help="Only count listed NPC entries alongside boss")
    args = parser.parse_args()
    print(report(args.directory, add_entries=args.adds)["team_dps"])
