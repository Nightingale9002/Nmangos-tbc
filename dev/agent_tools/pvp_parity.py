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


def compare(out, remote):
    """Report differences without treating a coarse sample or an unmatched RNG as parity."""
    native = load(out/"native.json")
    receipt = load(remote)
    offline = receipt["replay"]
    expected = [out.parent/"pvp_duel.exe", out/"fixture.json", out/"script.json"]
    if receipt["inputs"] != [hashlib.sha256(p.read_bytes()).hexdigest() for p in expected]:
        raise ValueError("Unrelated replay inputs")
    for trace in [native, offline]:
        if [event["command"] for event in trace["casts"]] != native["script"]:
            raise ValueError("Different action inputs")
        stamps = [s["ms"] for s in trace["samples"]]
        if not stamps or stamps[0] != 0 or stamps != sorted(stamps):
            raise ValueError("Missing or unordered observations")

    # Preserve the server's actual return codes. The subset records named rejection
    # reasons and has no exact native error for every condition.
    decisions = []
    for left, right in zip(native["casts"], offline["casts"]):
        planned, actor, spell = left["command"]
        accepted = left.get("result") == 255 if spell else left["moved"]
        verdict = right["verdict"]
        decisions.append(dict(at=planned, actor=actor, spell=spell, delay_ms=left["ms"]-planned,
                              native=left.get("result", left.get("moved")), subset=verdict,
                              same_acceptance=accepted == (verdict in ("move", "ok"))))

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
    report = dict(verified=False, source=receipt["peer"], native_binary=native["binary"],
                  native_max_gap_ms=max(gaps), decisions=decisions, actors=actors,
                  reasons=["Native RNG stream not synchronized", "Native observations are not per-tick"])
    save(out/"comparison.json", report)
    print("Accepted/rejected matches", sum(row["same_acceptance"] for row in decisions), "/", len(decisions))
    for row in decisions:
        if not row["same_acceptance"]:
            print(row)
    for row in actors:
        print(row["guid"], "HP delta", row["hp_delta"], "XY error", round(row["xy_error"], 3))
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
