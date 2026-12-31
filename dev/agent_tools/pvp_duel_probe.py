"""Run one baseline duel on the isolated Native PvP lab, without training."""
import argparse
import json
from pathlib import Path
import re
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", required=True, type=Path)
    parser.add_argument("--mailbox", type=Path, help="Override isolated duel mailbox")
    args = parser.parse_args()
    mailbox = args.mailbox or args.lab / "duel_mailbox"
    reply, request = mailbox / "reply.json", mailbox / "request.json"
    if not mailbox.is_dir() or reply.exists() or request.exists():
        parser.error("duel mailbox is missing or already in use")
    log = args.lab / "logs" / "mangosd.stdout"
    roster = json.loads((args.lab / "native_roster.json").read_text(encoding="utf-8-sig"))["guids"]
    mage, warrior = roster[0], roster[2]
    pattern = re.compile(r"type=(\d+) winner=(\d+) loser=(\d+)")
    ready_by = time.monotonic() + 75
    with log.open(encoding="utf-8", errors="replace") as stream:
        stream.seek(0, 2)
        while time.monotonic() < ready_by:
            with (mailbox / "request.tmp").open("x", encoding="utf-8") as out:
                json.dump({"op": "duel_start", "roster": [mage, warrior]}, out)
            (mailbox / "request.tmp").rename(request)
            until = min(ready_by, time.monotonic() + 25)
            while not reply.exists() and time.monotonic() < until:
                time.sleep(0.1)
            if not reply.exists():
                raise SystemExit("The isolated server did not acknowledge the duel.")
            response = json.loads(reply.read_text(encoding="utf-8"))
            reply.unlink()
            if response.get("ok"):
                print(json.dumps(response), flush=True)
                break
            if "duel_roster_not_ready" not in json.dumps(response):
                raise SystemExit(json.dumps(response))
            time.sleep(2)
        else:
            raise SystemExit("Dedicated duel roster did not come online.")
        deadline = time.monotonic() + 133
        started = False
        while time.monotonic() < deadline:
            line = stream.readline()
            if not line:
                time.sleep(0.15)
                continue
            if "[PVP-LAB-DUEL] " in line:
                print(line.rstrip(), flush=True)
                started |= " started " in line
                if " aborted " in line:
                    return 2
            elif "[PVP-LAB-DUEL-RESULT]" in line:
                row = pattern.search(line)
                if not row:
                    continue
                kind, winner, loser = map(int, row.groups())
                if loser not in (mage, warrior):
                    continue
                print(line.rstrip(), flush=True)
                if started and kind == 1 and {winner, loser} == {mage, warrior}:
                    print("Winner:", "Frost Mage" if winner == mage else "Arms Warrior", flush=True)
                    return 0
                return 2
    raise SystemExit("No authoritative duel result was recorded.")


if __name__ == "__main__":
    raise SystemExit(main())
