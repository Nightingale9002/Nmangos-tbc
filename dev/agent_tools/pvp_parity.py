"""Capture one scripted local duel and compare it to an offline timeline.

Only capture imports the lab and export helpers. No outcome is copied into the fixture.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, data):
    with path.open("x", encoding="utf8") as out:
        json.dump(data, out, separators=(",", ":"), allow_nan=False)


def capture(lab, out, scenario, timeline):
    from pvp_lab import check_runtime
    from pvp_duel_train import Wire
    from pvp_native_driver import roster
    from pvp_snapshot import export

    lab = check_runtime(lab)
    box = lab / "duel_mailbox_parity"
    if box.resolve().parent != lab or not box.is_dir():
        raise ValueError("Missing lab parity mailbox")
    wire = Wire(box)
    identity = wire.call("hello")
    binary = hashlib.sha256((lab/"mangosd.parity.exe").read_bytes()).hexdigest()
    if not (identity.get("isolated") and identity.get("native") and identity.get("build_sha256") == binary):
        raise ValueError("Unexpected lab binary")
    ids = roster(lab)
    pair = [ids[0], ids[2]]
    snapshot = export(lab, load(scenario))
    if [a["guid"] for a in snapshot["actors"]] != pair:
        raise ValueError("Wrong actors")
    script = load(timeline)["timeline"]
    out.mkdir(exist_ok=False)
    save(out/"identity.json", {"binary": binary})
    save(out/"saved.json", snapshot)
    save(out/"script.json", {"timeline": script})
    response = wire.call("duel_parity_start", roster=pair, script=script)
    if not response.get("ok"):
        raise ValueError(response)
    deadline = time.monotonic() + 140
    while time.monotonic() < deadline:
        time.sleep(1)
        response = wire.call("duel_parity_observe")
        if not response.get("ok"):
            raise ValueError(response)
        if response.get("ready"):
            report = response["report"]
            report["binary"] = binary
            save(out/"native.json", report)
            print("native samples", len(report["samples"]), "actions", len(report["casts"]))
            return
    raise TimeoutError("No completed duel")


def recover(out, mailbox):
    # An asynchronous native error may precede the final observation. Never
    # start a second duel, delete a foreign reply or reconstruct combat data.
    packet = load(mailbox/"reply.json")
    if not packet.get("ok") or not packet.get("ready"):
        raise ValueError("No completed observation in mailbox")
    report = packet["report"]
    if not report["complete"] or report["script"] != load(out/"script.json")["timeline"]:
        raise ValueError("Different or unfinished duel")
    report["binary"] = load(out/"identity.json")["binary"]
    save(out/"native.json", report)


def join(out):
    snapshot = load(out/"saved.json")
    report = load(out/"native.json")
    if not report["complete"] or report["script"] != load(out/"script.json")["timeline"]:
        raise ValueError("Incomplete or different script")
    if len(report["actors"]) != 2:
        raise ValueError("Expected two actors")
    for actor, native in zip(snapshot["actors"], report["actors"]):
        gear = {str(r["slot"]): r["itemEntry"] for r in actor["gear"] if not r["bag"] and r["slot"] < 19}
        if gear != native["gear"] or any(native[k] != actor[k] for k in ("guid", "level", "class")):
            raise ValueError(("Saved and live loadout differ", actor["guid"], gear, native["gear"]))
        if set(map(int, native["abilities"])) != set(actor["actions"]):
            raise ValueError(("Different abilities", actor["guid"]))
        actor["native"] = native
    snapshot["native_binary"] = report["binary"]
    save(out/"fixture.json", snapshot)


def action_observations(trace):
    """Use the post-command observation on each side, not the nearest wall timestamp."""
    samples = trace["samples"]
    initial = trace.get("actors")
    by_ms = {s["ms"]: s["units"] for s in samples}
    if len(by_ms) != len(samples):
        raise ValueError("Ambiguous duplicate observation time")
    observations = []
    for event in trace["casts"]:
        ms = event["ms"]
        if ms not in by_ms:
            raise ValueError(f"No observation at action time {ms}")
        observations.append((ms, by_ms[ms]))
    if not observations or observations[0][0] != 0:
        raise ValueError("A time-zero observation is required")
    if initial and any(p["hp"] != u["hp"] for p, u in zip(initial, observations[0][1])):
        raise ValueError("First action changed health before the baseline observation")
    return observations + [(samples[-1]["ms"], samples[-1]["units"])]


def action_deltas(native, offline):
    """Net changes by sampling window. A window can include several hits or regeneration."""
    windows = [action_observations(trace) for trace in (native, offline)]
    result = []
    for i, command in enumerate(native["script"]):
        row = {"command": command, "actors": []}
        for name, timeline in zip(("native", "subset"), windows):
            row[name + "_window_ms"] = [timeline[i][0], timeline[i+1][0]]
        for actor, profile in enumerate(native["actors"]):
            left, right = [timeline[i][1][actor] for timeline in windows]
            changes = [[timeline[i+1][1][actor][key] - timeline[i][1][actor][key]
                        for key in ("hp", "power")] for timeline in windows]
            timers = {}
            for kind, labels in (("cd", ("spell_ms", "category_ms", "gcd_ms", "permanent")),
                                 ("aura", ("remaining_ms", "duration_ms"))):
                a, b = left.get(kind, {}), right.get(kind, {})
                for spell in sorted(a.keys() | b.keys()):
                    # Missing a timer is distinct from observing its expiration.
                    v, w = a.get(spell), b.get(spell)
                    if v == w:
                        continue
                    timers[kind + "/" + spell] = {
                        "native": dict(zip(labels, v)) if v is not None else None,
                        "subset": dict(zip(labels, w)) if w is not None else None,
                    }
            row["actors"].append(dict(
                guid=profile["guid"], xy_error=math.dist(left["xy"], right["xy"]),
                current_cast=[left["cast"], right["cast"]],
                net_hp=[changes[0][0], changes[1][0]],
                net_power=[changes[0][1], changes[1][1]], timer_differences=timers))
        result.append(row)
    return result


def unexpected_spell_timers(actors, trace):
    """Flag spell timers absent from the opening profile, keeping category and GCD separate.

    A later modifier or script can add a cooldown. Preserve the observation for diagnosis.
    """
    anomalies = {}
    for sample in trace["samples"]:
        for actor, unit in zip(actors, sample["units"]):
            for spell, (remaining, category, _, permanent) in unit.get("cd", {}).items():
                ability = actor["abilities"].get(spell)
                if not ability or ability["cooldown"] or permanent or not remaining:
                    continue
                row = anomalies.setdefault((actor["guid"], spell), dict(
                    guid=actor["guid"], spell=int(spell), first_ms=sample["ms"],
                    spell_ms=remaining, category_ms=category, samples=0))
                row["samples"] += 1
                row["last_ms"] = sample["ms"]
    return list(anomalies.values())


def decision_report(native, offline):
    """Keep acceptance, native unit selection and rejection evidence separate."""
    decisions = []
    actors = native["actors"]
    for left, right in zip(native["casts"], offline["casts"]):
        planned, actor, spell = left["command"]
        accepted = left["result"] == 255 if spell else left["moved"]
        verdict = right["verdict"]
        subset_accepted = verdict == ("ok" if spell else "move")
        row = dict(at=planned, actor=actor, spell=spell, delay_ms=left["ms"]-planned,
                   native=left["result"] if spell else left["moved"], subset=verdict,
                   same_acceptance=accepted == subset_accepted)
        if spell:
            area = actors[actor]["abilities"][str(spell)].get("caster_area")
            if area is not None:
                if type(area) is not bool or "target_guid" not in left:
                    raise ValueError("Incomplete native target observation")
                expected = actors[actor if area else 1-actor]["guid"]
                row.update(native_target_guid=left["target_guid"], caster_area=area,
                           native_target_matches_profile=left["target_guid"] == expected)
            if not accepted and not subset_accepted:
                # A native error may cover several distinct subset failures.
                row["rejection_reason_verified"] = False
        decisions.append(row)
    return decisions


def damage_report(native, offline):
    """Keep packet amounts separate from net HP. A missing stream is not a miss."""
    actors = {actor["guid"] for actor in native["actors"]}
    groups, coverage = {}, {}
    for name, trace in (("native", native), ("subset", offline)):
        if "spell_damage" not in trace and "damage_complete" not in trace:
            coverage[name] = "unobserved"
            continue
        if type(trace.get("damage_complete")) is not bool or not isinstance(trace.get("spell_damage"), list):
            raise ValueError("Malformed damage stream")
        coverage[name] = "recorded" if trace["damage_complete"] else "truncated"
        for hit in trace["spell_damage"]:
            if ({hit["source"], hit["target"]} != actors or not hit["spell"]
                    or type(hit["amount"]) is not int or hit["amount"] < 0
                    or type(hit["ms"]) is not int or hit["ms"] < 0):
                raise ValueError("Invalid duel damage event")
            key = hit["source"], hit["target"], hit["spell"]
            group = groups.setdefault(key, dict(source=key[0], target=key[1], spell=key[2]))
            event = dict(ms=hit["ms"], amount=hit["amount"])
            if name == "native":
                event.update({field: hit[field] for field in ("critical", "absorbed", "blocked", "resisted")})
            group.setdefault(name, []).append(event)
    # Pair by source, target and spell only. Different cast outcomes or flight times
    # can desynchronize hits even when both traces have the same number of actions.
    return dict(coverage=coverage, groups=list(groups.values()))


def compare(out, remote):
    """Report differences without treating a coarse sample or an unmatched RNG as parity."""
    native = load(out/"native.json")
    receipt = load(remote)
    offline = receipt["replay"]
    expected = [out.parent/"pvp_duel.exe", out/"fixture.json", out/"script.json"]
    if receipt["inputs"] != [hashlib.sha256(p.read_bytes()).hexdigest() for p in expected]:
        raise ValueError("Unrelated replay inputs")
    fixture = load(out/"fixture.json")
    if (fixture["native_binary"] != native["binary"] or not native["complete"]
            or [a["native"] for a in fixture["actors"]] != native["actors"]
            or load(out/"script.json")["timeline"] != native["script"]):
        raise ValueError("Native snapshot, binary or script mismatch")
    if [s["ms"] for s in offline["samples"]] != list(range(0, native["script"][-1][0] + 3501, 50)):
        raise ValueError("Offline coverage must include every 50 ms step through the final observation")
    if [r["ms"] for r in offline["casts"]] != [cmd[0] for cmd in native["script"]]:
        raise ValueError("Replay did not issue the actions on the requested ticks")
    for trace in [native, offline]:
        if [event["command"] for event in trace["casts"]] != native["script"]:
            raise ValueError("Different action inputs")
        stamps = [s["ms"] for s in trace["samples"]]
        if not stamps or stamps[0] != 0 or stamps != sorted(stamps):
            raise ValueError("Missing or unordered observations")

    decisions = decision_report(native, offline)

    def observations(trace, actor):
        previous = None
        hits, changes, first_cd = [], [], {}
        units = [(sample["ms"], sample["units"][actor]) for sample in trace["samples"]]
        for ms, unit in units:
            if previous:
                if unit["hp"] != previous["hp"]:
                    hits.append([ms, unit["hp"] - previous["hp"]])
                if unit["cast"] != previous["cast"]:
                    changes.append([ms, unit["cast"]])
            for spell, cd in unit.get("cd", {}).items():
                for i, kind in enumerate(("spell", "category", "gcd")):
                    if cd[i]:
                        first_cd.setdefault(spell + "/" + kind, [ms, cd[i]])
            previous = unit
        auras = {}
        for ms, unit in units:
            for spell, (remaining, maximum) in unit.get("aura", {}).items():
                auras.setdefault(spell, [ms, remaining, maximum])
        end = units[-1][1]
        return dict(health_changes=hits, cast_transitions=changes, first_cooldowns=first_cd,
                    first_auras=auras, final_hp=end["hp"], final_power=end["power"], xy=end["xy"])

    actors = []
    for i, actor in enumerate(native["actors"]):
        left, right = observations(native, i), observations(offline, i)
        actors.append(dict(guid=actor["guid"], native=left, subset=right,
                           hp_delta=right["final_hp"]-left["final_hp"],
                           xy_error=math.dist(left["xy"], right["xy"])))
    gaps = [b["ms"]-a["ms"] for a,b in zip(native["samples"], native["samples"][1:])]
    timers = {name: unexpected_spell_timers(native["actors"], trace)
              for name, trace in (("native", native), ("subset", offline))}
    report = dict(verified=False, source=receipt["peer"], native_binary=native["binary"],
                  transport=receipt.get("transport", "unknown"), unexpected_spell_timers=timers,
                  spell_damage=damage_report(native, offline),
                  native_max_gap_ms=max(gaps), decisions=decisions, actors=actors,
                  pair_order=["native", "subset"], windows=action_deltas(native, offline),
                  reasons=["Native RNG stream not synchronized", "Native observations are not per-tick"])
    save(out/"comparison.json", report)
    print("Accepted/rejected matches", sum(row["same_acceptance"] for row in decisions), "/", len(decisions))
    for row in decisions:
        if (not row["same_acceptance"] or row.get("native_target_matches_profile") is False
                or row.get("rejection_reason_verified") is False):
            print(row)
    for row in actors:
        print(row["guid"], "HP delta", row["hp_delta"], "XY error", round(row["xy_error"], 3))
    for name, anomalies in timers.items():
        for row in anomalies:
            print(name, "unexpected spell timer", row)
    print("Diagnostic only. Training remains disabled.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="op", required=True)
    for name in ("capture", "join", "recover", "compare"):
        cmd = commands.add_parser(name)
        cmd.add_argument("out", type=Path)
        if name == "capture":
            cmd.add_argument("lab", type=Path)
        if name == "recover":
            cmd.add_argument("mailbox", type=Path)
        if name == "compare":
            cmd.add_argument("remote", type=Path)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    if args.op == "capture":
        capture(args.lab, args.out, base/"gurubashi.json", base/"gurubashi_parity.json")
    if args.op == "recover":
        recover(args.out, args.mailbox)
    if args.op == "compare":
        compare(args.out, args.remote)
    else:
        join(args.out)
