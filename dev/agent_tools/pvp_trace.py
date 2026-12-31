"""Validate server-origin decision traces before policy distillation."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(rows):
    it=iter(rows)
    head=next(it,None)
    require(isinstance(head,dict) and head.get("kind")=="match" and head.get("version")==1,
            "Expected first match header v1")
    require(head.get("live") is True, "Only live backend episodes count as training data")
    require(re.fullmatch(r"[a-f0-9]{64}",str(head.get("world_binary_sha256",""))),
            "Missing world binary identity")
    roster=head.get("agents")
    require(isinstance(roster,dict) and len(roster)==4 and
            list(roster.values()).count("A")==list(roster.values()).count("B")==2,"Expected two agents per side")
    require(isinstance(head.get("map"),str) and bool(head.get("map")) and
            isinstance(head.get("fixture"),str) and bool(head.get("fixture")) and
            isinstance(head.get("policy_sha256"),dict) and set(head["policy_sha256"])==set(roster) and
            all(re.fullmatch(r"[a-f0-9]{64}",str(h)) for h in head["policy_sha256"].values()),
            "Missing map, fixture or policy fingerprint")
    ticks={a:-1 for a in roster}
    end=None
    n=0
    for row in it:
        require(end is None, "Records after terminal result")
        kind=row.get("kind")
        if kind=="result":
            end=row
            continue
        require(kind=="decision", "Unknown record type")
        agent=row.get("agent")
        tick=row.get("tick")
        require(agent in roster and type(tick) is int and tick>ticks[agent],"Agent/tick order invalid")
        ticks[agent]=tick
        obs=row.get("obs")
        require(isinstance(obs,dict) and isinstance(obs.get("self"),dict) and
                isinstance(obs.get("visible"),list) and isinstance(obs.get("geometry"),dict),
                "Incomplete observation")
        for visible in obs["visible"]:
            require(isinstance(visible,dict) and not ({"private_cooldowns","hidden_position","server_guid"} & set(visible)),
                    "Privileged opponent information in observation")
        actions=row.get("legal")
        require(isinstance(actions,list) and bool(actions) and
                all(isinstance(a,str) and a for a in actions) and len(set(actions))==len(actions),
                "Invalid legal action list")
        require(row.get("chosen") in actions,"Teacher chose an illegal action")
        require(row.get("execution") in {"applied","rejected_state_changed","not_executed"},
                "Execution outcome missing")
        logits=row.get("teacher_logits")
        if logits is not None:
            require(isinstance(logits,list) and len(logits)==len(actions) and
                    all(type(x) in (float,int) and math.isfinite(x) for x in logits),
                    "Teacher scores must match legal action order")
        n+=1
    require(end is not None and min(ticks.values())>=0, "Incomplete match or missing agent decisions")
    reason=end.get("reason")
    winner=end.get("winner")
    require((reason=="win" and winner in {"A","B"}) or
            (reason in {"draw","timeout","path_failure","backend_failure"} and winner is None),
            "Result outcome does not match the cause")
    return dict(decisions=n, reason=reason, winner=winner, counts_for_win_rate=reason in {"win","draw"})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace",type=argparse.FileType("r",encoding="utf-8"))
    args=parser.parse_args()
    print(json.dumps(validate(json.loads(line) for line in args.trace if line.strip())))


if __name__=="__main__":
    try: main()
    except ValueError as e: sys.exit(str(e))