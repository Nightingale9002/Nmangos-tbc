#!/usr/bin/env python3
"""Exercise extracted Devastate and native aura stack methods with thin API stubs.

Run in WSL Ubuntu-20.04. CastSpell synchronously supplies a successful/failed
Sunder cast; AddThreat records raw script calls. This is not a server, DB threat,
armor, hit-roll, spell binding, or game encounter test.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def extract(source, signature, struct=False):
    begin = source.index(signature)
    brace = source.index("{", begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    if struct:
        assert source[end] == ";", "struct must end with a semicolon"
        end += 1
    return source[begin:end]


def read_core(path):
    # Read-only and tolerant of legacy source encoding. The extracted symbols
    # must themselves be ASCII, so generation never rewrites the source file.
    return path.read_bytes().decode("utf-8-sig", errors="surrogateescape")


def compile_and_run(source, output, name):
    cpp, binary = output / (name + ".cpp"), output / name
    cpp.write_text(source, encoding="utf-8")
    compile_result = subprocess.run(
        ["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
         "-fsanitize=address,undefined", "-fno-pie", "-no-pie",
         str(cpp), "-o", str(binary)],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    (output / (name + "_compile.log")).write_text(compile_result.stdout, encoding="utf-8")
    if compile_result.returncode:
        raise RuntimeError(name + " compilation failed:\n" + compile_result.stdout)
    result = subprocess.run([str(binary)], text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=30)
    (output / (name + "_results.txt")).write_text(result.stdout, encoding="utf-8")
    failed = re.findall(r"^FAIL ([a-z_]+):", result.stdout, re.M)
    return {"compile_exit": compile_result.returncode, "run_exit": result.returncode,
            "failed_cases": failed, "stdout": result.stdout}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    core = Path(__file__).resolve().parents[2]
    warrior = read_core(core / "src/game/Spells/Scripts/Scripting/ClassScripts/Warrior.cpp")
    auras = read_core(core / "src/game/Spells/SpellAuras.cpp")
    script = extract(warrior, "struct Devastate : public SpellScript", struct=True)
    native_stack = "\n\n".join([
        extract(auras, "bool SpellAuraHolder::ModStackAmount("),
        extract(auras, "void SpellAuraHolder::SetStackAmount("),
    ])
    script.encode("ascii")
    native_stack.encode("ascii")
    fixture = Path(__file__).with_suffix(".in.cpp").read_text(encoding="utf-8")
    actual = fixture.replace("// ACTUAL_STACK_METHODS", native_stack)
    actual = actual.replace("// ACTUAL_DEVASTATE", script)

    # Remove only the restored lookup, never replace the production body with
    # a separately maintained implementation. The same behavior suite must
    # reject this successfully compiled pre-fix variant.
    rescan = (r"(?m)^[ \t]*if\s*\(\s*!sunder\s*\)\s*\n"
              r"[ \t]*sunder\s*=\s*unitTarget->GetAura\([^;]+;[ \t]*\n?")
    old_script, removed = re.subn(rescan, "", script)
    if removed != 1:
        raise RuntimeError("expected exactly one restored conditional Sunder lookup; found " + str(removed))
    negative = fixture.replace("// ACTUAL_STACK_METHODS", native_stack)
    negative = negative.replace("// ACTUAL_DEVASTATE", old_script)

    with tempfile.TemporaryDirectory(prefix="devastate-threat-") as temporary:
        output = (args.output_dir or Path(temporary)).resolve()
        output.mkdir(parents=True, exist_ok=True)
        good = compile_and_run(actual, output, "actual")
        old = compile_and_run(negative, output, "old_without_rescan")
        required_failures = {"first_stack", "takeover_five", "alternating_ownership"}
        negative_ok = (old["run_exit"] == 1
                       and required_failures.issubset(set(old["failed_cases"]))
                       and "AddressSanitizer" not in old["stdout"]
                       and "runtime error:" not in old["stdout"])
        summary = {
            "extracted_devastate_sha256": hashlib.sha256(script.encode("ascii")).hexdigest(),
            "extracted_stack_methods_sha256": hashlib.sha256(native_stack.encode("ascii")).hexdigest(),
            "actual": {k: v for k, v in good.items() if k != "stdout"},
            "old_without_rescan": {k: v for k, v in old.items() if k != "stdout"},
            "negative_control_rejected_behaviorally": negative_ok,
            "limits": "Extracted Devastate + native stack/ownership methods; stub cast, aura lookup, modifier hooks, and raw threat sink; no DB/game validation.",
        }
        (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(good["stdout"], end="")
        print("Old source negative control: " + ("PASS (compiled, behavior failed)" if negative_ok else "FAIL"))
        print("Artifacts: " + str(output))
        if good["run_exit"] or not negative_ok:
            print(old["stdout"], end="")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
