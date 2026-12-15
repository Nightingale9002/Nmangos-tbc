#!/usr/bin/env python3
"""Append stack samples for BOT-AI-SLOW records to the daily performance log."""

import argparse
from collections import Counter
from datetime import datetime
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import tempfile
import time


SLOW = re.compile(
    r"\[BOT-AI-SLOW\] guid=(\d+) map=(\d+) inst=(\d+) update=(\d+) "
    r"steady_us=(\d+) total_us=(\d+) cpu_us=(\d+)(?: tid=(\d+))?\b"
)
SAMPLE = re.compile(
    r"^.*?\s+(\d+)\s+(\d+)\.(\d+):\s+(cpu-clock[^:]*|sched:sched_switch):"
)


def update_window(line):
    match = SLOW.search(line)
    if match:
        return tuple(int(value or 0) for value in match.groups())
    return None


def sample_stacks(output, updates):
    """Select real on-CPU and blocking stacks from the precise update windows."""
    samples = [Counter() for update in updates]
    sample = None
    frames = []

    def save():
        if sample is None or not frames:
            return
        thread, micros, event = sample
        for update, counts in zip(updates, samples):
            _, _, _, _, start, duration, _, tid = update
            if start <= micros <= start + duration and (not tid or tid == thread):
                counts[thread, event, tuple(frames)] += 1

    for line in output.splitlines():
        match = SAMPLE.match(line)
        if match:
            save()
            thread, seconds, fraction, event = match.groups()
            micros = int(seconds) * 1_000_000 + int(fraction[:6].ljust(6, "0"))
            sample = int(thread), micros, "blocked" if event.startswith("sched:") else "cpu"
            frames = []
        elif line[:1].isspace() and sample is not None and len(frames) < 14:
            frame = line.strip()
            if frame:
                frames.append(frame)
        elif not line:
            save()
            sample = None
    save()
    return samples


def current_world_pid(executable):
    pids = subprocess.run(
        ["pgrep", "-x", executable.name], universal_newlines=True, stdout=subprocess.PIPE, check=False
    ).stdout.split()
    matching = []
    for pid in pids:
        try:
            path = os.readlink(f"/proc/{pid}/exe")
        except FileNotFoundError:
            continue
        if path == str(executable):
            matching.append(int(pid))
    return matching[0] if len(matching) == 1 else None


def append(out, message):
    now = datetime.now()
    with (out / f"perf-{now:%Y%m%d}.log").open("a") as log:
        log.write(f"{now:%Y-%m-%d %H:%M:%S} [BOT-AI-SLOW-STACK] {message}\n")


class Recorder:
    def __init__(self, pid, work):
        self.pid = pid
        self.work = work
        self.build_id = self._build_id()
        self.started = time.monotonic()
        self.process = subprocess.Popen(
            [
                "perf", "record", "-q", "-N", "-k", "mono",
                "-e", "cpu-clock/freq=49/",
                "-e", "sched:sched_switch", "--filter", "prev_state != 0",
                "--call-graph", "dwarf,4096", "-m", "512", "--overwrite",
                "--switch-output=signal", "--switch-max-files=2",
                "-o", str(work / "perf.data"), "-p", str(pid),
            ],
            stdout=subprocess.DEVNULL,
        )

    def _build_id(self):
        notes = subprocess.run(
            ["readelf", "-n", f"/proc/{self.pid}/exe"], universal_newlines=True,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
        ).stdout
        match = re.search(r"Build ID:\s+(\w+)", notes)
        return match[1] if match else "unknown"

    def close(self):
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def snapshot(self, stop):
        previous = set(self.work.glob("perf.data.*"))
        self.process.send_signal(signal.SIGUSR2)
        wait_until = time.monotonic() + 3
        while not stop() and self.process.poll() is None and time.monotonic() < wait_until:
            # perf writes perf.data and publishes the timestamped file by rename.
            snapshots = set(self.work.glob("perf.data.*"))
            if snapshots - previous:
                return sorted(snapshots)
            time.sleep(0.04)
        return None


def write_samples(out, recorder, updates, snapshots):
    outputs = []
    status = "snapshot-timeout"
    lost_samples = False
    if snapshots:
        first = min(update[4] for update in updates)
        last = max(update[4] + update[5] for update in updates)
    for snapshot in snapshots or ():
        try:
            result = subprocess.run(
                ["perf", "script", "--ns", "-F", "comm,tid,time,event,ip,sym,dso",
                 "--time", f"{first // 1000000}.{first % 1000000:06d},{last // 1000000}.{last % 1000000:06d}",
                 "-i", str(snapshot)],
                encoding="utf-8", errors="replace", stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, check=False, timeout=5,
            )
            if result.returncode == 0:
                outputs.append(result.stdout)
                status = "no-matching-samples"
                lost_samples |= "lost " in result.stderr.lower()
            else:
                status = f"perf-script-exit-{result.returncode}"
                if result.stderr:
                    print(result.stderr.strip(), flush=True)
        except subprocess.TimeoutExpired:
            status = "perf-script-timeout"

    for update, stacks in zip(updates, sample_stacks("\n".join(outputs), updates)):
        guid, map_id, instance, sequence, start, duration, cpu, tid = update
        key = (f"guid={guid} map={map_id} inst={instance} update={sequence} "
               f"steady_us={start} total_us={duration} cpu_us={cpu} "
               f"tid={tid} pid={recorder.pid} build_id={recorder.build_id} "
               f"lost_samples={int(lost_samples)}")
        if not stacks:
            append(out, f"{key} status={status}")
            continue
        for event in ("blocked", "cpu"):
            ranked = [(stack, count) for stack, count in stacks.most_common() if stack[1] == event]
            for (thread, _, frames), count in ranked[:3]:
                stack = " | ".join(frame[:160] for frame in frames)
                correlation = "thread" if tid else "time-window"
                append(out, f"{key} sample_tid={thread} correlation={correlation} "
                       f"event={event} samples={count} stack={stack}")


def follow(log, out, executable):
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with tempfile.TemporaryDirectory(prefix=".spike-", dir=out) as work:
        work = Path(work)
        tail = subprocess.Popen(
            ["tail", "-n", "0", "-s", "0.1", "-F", "--", str(log)],
            stdout=subprocess.PIPE, bufsize=0,
        )
        recorder = None
        next_check = 0
        next_snapshot = 0
        fragment = b""
        pending = {}
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(tail.stdout, selectors.EVENT_READ)
                while not stopped:
                    now = time.monotonic()
                    if now >= next_check:
                        pid = current_world_pid(executable)
                        if recorder and (recorder.pid != pid or recorder.process.poll() is not None):
                            recorder.close()
                            recorder = None
                        if pid and recorder is None:
                            pending.clear()
                            for old_file in work.glob("perf.data.*"):
                                old_file.unlink()
                            recorder = Recorder(pid, work)
                        next_check = now + 2

                    for key, _ in selector.select(timeout=0.15):
                        data = os.read(key.fileobj.fileno(), 65536)
                        if not data:
                            if not stopped:
                                raise RuntimeError("performance log tail exited")
                            break
                        *lines, fragment = (fragment + data).split(b"\n")
                        for raw in lines:
                            update = update_window(raw.decode("utf-8", errors="replace"))
                            if recorder and update and update[4] >= int(recorder.started * 1_000_000):
                                pending[update] = None
                    if recorder and pending and now >= next_snapshot:
                        updates = list(pending)
                        pending.clear()
                        snapshot = recorder.snapshot(lambda: stopped)
                        write_samples(out, recorder, updates, snapshot)
                        next_snapshot = time.monotonic() + 1
        finally:
            if recorder:
                recorder.close()
            tail.terminate()
            tail.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, default=Path("/opt/mangos/logs/Server.log"))
    parser.add_argument("--out", type=Path, default=Path("/opt/mangos/logs/perf"))
    parser.add_argument("--exe", type=Path, default=Path("/opt/mangos/bin/mangosd"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    follow(args.log, args.out, args.exe.resolve())
