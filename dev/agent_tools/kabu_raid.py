"""Agent CLI for one local25 raid attempt. No WoW UI/addon required."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys

from kabu_raidlib.runtime import GateError, begin_logs, finish_logs, load_config, preflight, require
from kabu_raidlib.runner import Attempt, write_json
from kabu_raidlib.group_cleanup import prepare_bot_groups
from kabu_raidlib.recovery import recover_cleanup

ROOT=Path(__file__).resolve().parents[2]
WORKSPACE=ROOT.parent


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("preflight","run","cleanup"):
        s=sub.add_parser(name)
        s.add_argument("--config",required=True,type=Path,help="Local JSON config, kept under _agent_tmp")
        s.add_argument("--expected-md5",help="Expected current running executable MD5")
    run=sub.choices["run"]
    run.add_argument("--turn-id",required=True,help="Actual chat/turn identity; preparation failures may resume after cleanup")
    run.add_argument("--mode",choices=("fill25","full25"),default="full25")
    run.add_argument("--pull",action="store_true",help="After all gates send exactly one pull; default prepare only")
    run.add_argument("--gm-clear-prerequisite",action="store_true",help="Allow native GM Maulgar prerequisite kills; not a Maulgar strategy test")
    run.add_argument("--output",type=Path,help="Fresh output directory under workspace _agent_tmp")
    sub.choices["cleanup"].add_argument("directory",type=Path,help="Existing attempt directory; no recruit or pull")
    report=sub.add_parser("report")
    report.add_argument("directory",type=Path)
    return p


def reserve(turn_id, output=None):
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,100}",turn_id) is not None,"Invalid turn identity")
    temp=(WORKSPACE/"_agent_tmp").resolve()
    directory=(output or temp/("kabu_raid_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f"))).resolve()
    require(directory.is_relative_to(temp) and directory!=temp,"Output must be a fresh child of workspace _agent_tmp")
    guards=temp/"kabu_raid_attempt_guards"
    guards.mkdir(parents=True,exist_ok=True)
    guard_path=guards/(turn_id+".json")
    payload=dict(turn_id=turn_id,output=str(directory))
    try:
        with guard_path.open("x",encoding="utf-8") as guard:
            json.dump(payload,guard)
    except FileExistsError:
        lock=guard_path.with_suffix(".resume.lock")
        try:
            handle=lock.open("x",encoding="utf-8")
        except FileExistsError:
            raise GateError("This turn already reserved a preparation resume")
        try:
            with handle:
                prior=json.loads(guard_path.read_text(encoding="utf-8"))
                previous=Path(prior["output"]).resolve()
                require(previous.is_relative_to(temp) and previous!=temp,"Invalid previous attempt path")
                result_path=previous/"result.json"
                require(result_path.is_file(),"This turn already reserved a running attempt")
                result=json.loads(result_path.read_text(encoding="utf-8"))
                require(result.get("result") in {"PREPARATION_FAILED","PREPARED_FULL25","PREPARED_FILL25"}
                        and not result.get("pull_issued") and not result.get("combat_observed")
                        and not (previous/"pull_once.json").exists(),
                        "This turn already reserved a pull or observed combat; inspect its data")
                require(not result.get("cleanup_pending"),"Finish owned cleanup before resuming preparation")
                if (previous/"observer.json").exists():
                    receipt=previous/"cleanup_receipt.json"
                    require(receipt.is_file(),"Missing owned cleanup receipt")
                    rows=json.loads(receipt.read_text(encoding="utf-8"))
                    require(rows and not any(r["online"] or r.get("groupId") for r in rows),
                            "Owned actors remain online or grouped")
                require(not directory.exists(),"Preparation resume needs a fresh evidence directory")
                payload["preparation_history"]=[*prior.get("preparation_history",[]),str(previous)]
                guard_path.write_text(json.dumps(payload),encoding="utf-8")
        finally:
            lock.unlink()
    directory.mkdir(parents=True,exist_ok=False)
    write_json(directory/"attempt.json",dict(turn_id=turn_id,one_combat_test=True,
               preparation_history=payload.get("preparation_history",[])))
    return directory


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        require(__debug__,"Run without Python -O; protocol assertions must remain enabled")
        if args.command=="report":
            print((args.directory/"REPORT.md").read_text(encoding="utf-8"))
            return 0
        cfg=load_config(args.config)
        if args.command=="cleanup":
            directory=args.directory.resolve()
            temp=(WORKSPACE/"_agent_tmp").resolve()
            require(directory.is_relative_to(temp) and directory!=temp,"Cleanup requires a recorded attempt under _agent_tmp")
            result=recover_cleanup(cfg,preflight(cfg,args.expected_md5),directory)
            print(json.dumps(result,ensure_ascii=True),flush=True)
            return 0
        if args.command=="preflight":
            runtime=preflight(cfg,args.expected_md5)
            print(json.dumps({k:v for k,v in runtime.items() if k!="accounts"},ensure_ascii=True))
            print(json.dumps(dict(public_accounts=len(runtime["accounts"]),read_only=True)))
            return 0
        require(not (args.mode=="fill25" and args.pull),"fill25 prepares24bot+human; full25 required for25bot combat")
        directory=reserve(args.turn_id,args.output)
        print(json.dumps(dict(output=str(directory),turn_id=args.turn_id)),flush=True)
        phase="preflight"
        try:
            runtime=preflight(cfg,args.expected_md5)
            phase="group_cleanup"
            runtime=prepare_bot_groups(cfg,runtime,directory,lambda message:print(message,flush=True))
        except (Exception, KeyboardInterrupt) as error:
            result=dict(result="PREPARATION_FAILED",phase=phase,pull_issued=False,
                        combat_observed=False,error=type(error).__name__+": "+str(error))
            write_json(directory/"result.json",result)
            (directory/"REPORT.md").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
            raise
        cursor=begin_logs(runtime,directory)
        try:
            attempt=Attempt(cfg,runtime,directory,args.mode,args.gm_clear_prerequisite)
            result=attempt.execute(prepare_only=not args.pull)
        finally:
            finish_logs(cursor,directory)
        return 0 if result["result"] in {"PREPARED_FILL25","PREPARED_FULL25","KILL"} else 2
    except (Exception, KeyboardInterrupt) as error:
        print(json.dumps(dict(error=type(error).__name__+": "+str(error)),ensure_ascii=True),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
