#!/usr/bin/env python3
"""Run the six-test workload against go-judge inside the comparison image.

The go-judge server is started by run_go_judge.sh. This script only talks to
its local HTTP API, so the workload and I/O file are the same files used by the
other sandboxes in sandbox-compare:local.
"""
import argparse, json, statistics, time, urllib.request
from pathlib import Path

URL = 'http://127.0.0.1:5050/run'
WORKLOAD = '/usr/local/bin/workload'
IO = '/usr/share/io.bin'


def api(args, cpu=5_000_000_000, clock=5_000_000_000, mem=512 * 1024 * 1024):
    payload = {"cmd": [{
        "args": args,
        "env": ["PATH=/usr/bin:/bin", "GOMAXPROCS=1"],
        "files": [{"content": ""}, {"name": "stdout", "max": 65536}, {"name": "stderr", "max": 65536}],
        "cpuLimit": cpu, "clockLimit": clock, "memoryLimit": mem, "procLimit": 64,
    }]}
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'}, method='POST')
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as r:
        out = json.loads(r.read().decode())[0]
    return (time.perf_counter() - t) * 1000, out


def rec(test, rep, wall, out):
    return {"test": test, "system": "go-judge", "rep": rep, "wall_ms": wall,
            "status": out.get("status"), "cpu_us": out.get("time", 0) / 1000.0,
            "rss_peak_kb": int(out.get("memory", 0)) // 1024,
            "run_time_us": out.get("runTime"), "exit_status": out.get("exitStatus"),
            "stderr_tail": out.get("files", {}).get("stderr", "")[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    outdir = Path(args.out); outdir.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        api([WORKLOAD, 'noop'])
    runs = []
    for i in range(1, 21):
        w, o = api([WORKLOAD, 'noop']); runs.append(rec('startup', i, w, o))
    for i in range(1, 11):
        w, o = api([WORKLOAD, '-ms', '100', 'sleep']); runs.append(rec('memory', i, w, o))
    for i in range(1, 11):
        w, o = api([WORKLOAD, '-ms', '200', 'busy']); runs.append(rec('cpu', i, w, o))
    for b in range(1, 7):
        t = time.perf_counter()
        for _ in range(20):
            w, o = api([WORKLOAD, 'noop'])
            if o.get('status') != 'Accepted':
                raise RuntimeError(o)
        wall = (time.perf_counter() - t) * 1000
        runs.append({"test": "throughput", "system": "go-judge", "rep": b,
                     "wall_ms": wall, "runs_per_sec": 20 * 1000 / wall})
    for i in range(1, 11):
        w, o = api([WORKLOAD, '-path', IO, 'read']); runs.append(rec('io', i, w, o))
    for i in range(1, 6):
        w, o = api([WORKLOAD, 'limit'], cpu=1_000_000_000, clock=1_000_000_000); runs.append(rec('limit', i, w, o))
    data = {"meta": {"system": "go-judge", "version": "v1.14.2", "mode": "fallback (clone3 probe disabled)",
                     "image": "sandbox-compare:go-judge", "workload": WORKLOAD, "io": IO,
                     "pre_fork": 1, "parallelism": 1,
                     "memory_note": "go-judge API-reported peak; not process-tree overhead"},
            "runs": runs}
    (outdir / 'go-judge-results.json').write_text(json.dumps(data, indent=2))
    print('wrote', len(runs), 'runs to', outdir / 'go-judge-results.json')


if __name__ == '__main__':
    main()
