#!/usr/bin/env python3
"""Cross-sandbox comparison harness.

Runs one of four sandbox systems (or a bare baseline) inside a private cgroup
namespace and records, per repetition:
  * wall time
  * cgroup CPU usage delta (usec)
  * process-tree peak RSS (KiB)
  * exit/status and a short error tail

The six tests are:
  startup, memory, cpu, throughput, io, resource-limit response.

The measurements are intentionally end-to-end and use the same payload,
working directory and cgroup accounting for every system. See README.md for the
caveats.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

WORKLOAD = "/usr/local/bin/workload"
MYGOBOX = "/usr/local/bin/mygoboxrun"
RUNPROG = "/usr/local/bin/runprog"
ISOLATE = "/usr/local/bin/isolate"
NSJAIL = "/usr/local/bin/nsjail"
IOSIZE_MB = 32
IOFILE = "/usr/share/io.bin"

TESTS = ("startup", "memory", "cpu", "throughput", "io", "limit")
SYSTEMS = ("mygobox", "go-sandbox", "isolate", "nsjail")
REPS = {
    "startup": 20,
    "memory": 10,
    "cpu": 10,
    "throughput": 6,
    "io": 10,
    "limit": 5,
}
BATCH = 20


def read_cpu_us() -> int:
    data = Path("/sys/fs/cgroup/cpu.stat").read_text()
    for line in data.splitlines():
        if line.startswith("usage_usec "):
            return int(line.split()[1])
    raise RuntimeError("usage_usec not found")


def read_rss_kb(pid: int) -> int:
    try:
        data = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return 0
    for line in data.splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return 0


def tree_rss_kb(root_pid: int) -> int:
    """Sum VmRSS over a process and all of its current descendants."""
    ppid: dict[int, int] = {}
    rss: dict[int, int] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            data = (entry / "status").read_text()
        except OSError:
            continue
        p = 0
        r = 0
        for line in data.splitlines():
            if line.startswith("PPid:"):
                p = int(line.split()[1])
            elif line.startswith("VmRSS:"):
                r = int(line.split()[1])
        ppid[pid] = p
        rss[pid] = r
    children: dict[int, list[int]] = {}
    for pid, p in ppid.items():
        children.setdefault(p, []).append(pid)
    total = 0
    stack = [root_pid]
    seen = set()
    while stack:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        total += rss.get(pid, 0)
        stack.extend(children.get(pid, ()))
    return total


def run_measured(cmd: list[str], env: dict | None = None, timeout: float = 15.0,
                sample_mem: bool = False) -> dict:
    cpu0 = read_cpu_us()
    started = time.perf_counter()
    timed_out = False
    stdout = b""
    stderr = b""
    rc: int | None = None
    peak = [0]
    stop = threading.Event()
    sampler = None
    proc: subprocess.Popen | None = None
    try:
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if sample_mem:
            def sample() -> None:
                while not stop.is_set() and proc.poll() is None:
                    peak[0] = max(peak[0], tree_rss_kb(proc.pid))
                    time.sleep(0.001)

            sampler = threading.Thread(target=sample, daemon=True)
            sampler.start()
        stdout, stderr = proc.communicate(timeout=timeout)
        rc = proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        if proc is not None:
            proc.kill()
            stdout, stderr = proc.communicate()
        stdout = stdout or (exc.stdout or b"")
        stderr = stderr or (exc.stderr or b"")
    finally:
        stop.set()
        if sampler is not None:
            sampler.join(timeout=1.0)
    wall_ms = (time.perf_counter() - started) * 1000.0
    cpu_us = read_cpu_us() - cpu0
    return {
        "wall_ms": wall_ms,
        "cpu_us": cpu_us,
        "rss_peak_kb": peak[0],
        "rc": rc,
        "timed_out": timed_out,
        "stdout_tail": stdout[-300:].decode("utf-8", "replace"),
        "stderr_tail": stderr[-300:].decode("utf-8", "replace"),
    }


def workload_args(test: str) -> list[str]:
    if test == "startup" or test == "throughput":
        return ["--mode", "noop"]
    if test == "memory":
        return ["--mode", "sleep", "--ms", "100"]
    if test == "cpu":
        return ["--mode", "busy", "--ms", "200"]
    if test == "io":
        return ["--mode", "read", "--path", IOFILE, "--size-mb", str(IOSIZE_MB)]
    if test == "limit":
        return ["--mode", "limit"]
    raise ValueError(test)


def env_for(test: str) -> dict:
    env = os.environ.copy()
    if test == "startup" or test == "throughput":
        env.update(WL_MODE="noop")
    elif test == "memory":
        env.update(WL_MODE="sleep", WL_MS="100")
    elif test == "cpu":
        env.update(WL_MODE="busy", WL_MS="200")
    elif test == "io":
        env.update(WL_MODE="read", WL_PATH="/code.txt", WL_SIZE_MB=str(IOSIZE_MB))
    elif test == "limit":
        env.update(WL_MODE="limit")
    return env


def command(system: str, test: str, rep: int) -> tuple[list[str], dict | None]:
    name = f"cmp_{system}_{test}_{rep}_{os.getpid()}"
    limit_ms = 1000 if test == "limit" else 5000
    time_sec = 1 if test == "limit" else 5
    args = workload_args(test)

    if system == "baseline":
        return [WORKLOAD] + args, None

    if system == "mygobox":
        cmd = [MYGOBOX, "--bin", WORKLOAD, "--time-ms", str(limit_ms),
               "--mem-mb", "256", "--name", name,
               "--seccomp"]
        if test == "io":
            cmd += ["--code", IOFILE]
        return cmd, env_for(test)

    if system == "go-sandbox":
        tl = "1" if test == "limit" else "5"
        return [
            RUNPROG, "-runner", "container", "-cgroup", "-cgroupfd",
            "-ml", "256", "-tl", tl, "-rtl", tl, "-ol", "64",
            "--", WORKLOAD, *args,
        ], None

    if system == "isolate":
        cmd = [
            ISOLATE, "--box-id=0", "--run", "--cg", "--cg-mem=262144",
            f"--time={time_sec}", "--processes=64", "--",
            "/box/workload", *args,
        ]
        return cmd, None

    if system == "nsjail":
        cmd = [
            NSJAIL, "-Mo", "--chroot", "/", "--user", "0", "--group", "0",
            "--time_limit", "5", "--detect_cgroupv2",
            "--cgroup_mem_max", "268435456", "--quiet",
        ]
        if test == "limit":
            cmd += ["--rlimit_cpu", "1"]
        cmd += ["--", WORKLOAD, *args]
        return cmd, None

    raise ValueError(system)


def throughput(system: str, batch: int, reps: int) -> list[dict]:
    rows = []
    for rep in range(reps):
        cmd, env = command(system, "startup", 1000 + rep)
        started = time.perf_counter()
        failures = 0
        for _ in range(batch):
            proc = subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=15)
            if proc.returncode != 0:
                failures += 1
        wall = time.perf_counter() - started
        rows.append({
            "test": "throughput",
            "system": system,
            "rep": rep,
            "batch": batch,
            "failures": failures,
            "wall_ms": wall * 1000.0,
            "runs_per_sec": batch / wall if wall > 0 else 0.0,
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/out")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--systems", default=",".join(SYSTEMS))
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    reps = {k: (1 if args.quick else v) for k, v in REPS.items()}
    if args.quick:
        reps["throughput"] = 1

    # sanity: cgroup setup done
    if not Path("/sys/fs/cgroup/cgroup.controllers").exists():
        print("cgroup v2 not available", file=sys.stderr)
        return 2

    results = {
        "meta": {
            "kernel": os.uname().release,
            "hostname": os.uname().nodename,
            "cpus": os.cpu_count(),
            "systems": systems,
            "reps": reps,
            "io_size_mb": IOSIZE_MB,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "runs": [],
    }
    output = out_dir / "results.jsonl"
    output.write_text("")

    def emit(row: dict) -> None:
        results["runs"].append(row)
        with output.open("a") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    for test in TESTS:
        all_systems = systems + (["baseline"] if test != "limit" else [])
        for system in all_systems:
            # warm-up (discard)
            try:
                cmd, env = command(system, test, 0)
                run_measured(cmd, env=env, timeout=15, sample_mem=(test == "memory"))
            except Exception as exc:
                print(f"warmup {test}/{system}: {exc}", file=sys.stderr)

            if test == "throughput":
                rows = throughput(system, BATCH, reps["throughput"])
                for row in rows:
                    emit(row)
                    print(f"{test:10s} {system:12s} rep={row['rep']:02d} "
                          f"{row['runs_per_sec']:8.2f} runs/s")
                continue

            for rep in range(reps[test]):
                cmd, env = command(system, test, rep + 1)
                try:
                    m = run_measured(cmd, env=env, timeout=15, sample_mem=(test == "memory"))
                except Exception as exc:
                    m = {"wall_ms": 0, "cpu_us": 0, "rss_peak_kb": 0, "rc": None,
                         "timed_out": False, "stdout_tail": "", "stderr_tail": str(exc)}
                row = {"test": test, "system": system, "rep": rep + 1, **m}
                emit(row)
                print(f"{test:10s} {system:12s} rep={rep+1:02d} "
                      f"wall={m['wall_ms']:8.2f}ms cpu={m['cpu_us']/1000:7.2f}ms "
                      f"rss_peak={m['rss_peak_kb']/1024:7.2f}MiB rc={m['rc']}")

    (out_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {out_dir / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
