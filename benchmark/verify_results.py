#!/usr/bin/env python3
"""Independent arithmetic verification for the six-test results.

This script performs no benchmark. It checks the raw JSONL/JSON, recomputes the
summary values, and reports bootstrap confidence intervals. It is intentionally
written with the Python standard library only so a reviewer can run it without
installing a statistics stack.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "benchmark" / "compare" / "results"
RUNS = RESULTS / "results.json"
SUMMARY = RESULTS / "summary.json"
JSONL = RESULTS / "results.jsonl"
IO_MIB = 32.0
SEED = 20261206


def load():
    data = json.loads(RUNS.read_text())
    summary = json.loads(SUMMARY.read_text())
    return data, summary


def metric(test: str, row: dict) -> float | None:
    if test == "startup":
        return float(row["wall_ms"])
    if test == "memory":
        return float(row["rss_peak_kb"]) / 1024.0
    if test == "cpu":
        return float(row["cpu_us"]) / 1000.0
    if test == "io":
        wall = float(row["wall_ms"])
        return IO_MIB * 1000.0 / wall if wall > 0 else None
    if test == "throughput":
        return float(row["runs_per_sec"])
    if test == "limit":
        return float(row["wall_ms"])
    raise ValueError(test)


def bootstrap_ci(xs: list[float], reps: int = 10000) -> tuple[float, float]:
    rng = random.Random(SEED)
    n = len(xs)
    means = []
    for _ in range(reps):
        means.append(sum(xs[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    return means[int(0.025 * reps)], means[int(0.975 * reps) - 1]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    data, summary = load()
    runs = data["runs"]
    systems = list(summary["systems"]) + ["baseline"]
    tests = ["startup", "memory", "cpu", "throughput", "io", "limit"]
    problems = []

    # 1. Count checks.
    expected = {"startup": 20, "memory": 10, "cpu": 10, "throughput": 6, "io": 10, "limit": 5}
    grouped = defaultdict(list)
    for row in runs:
        grouped[(row["test"], row["system"])].append(row)
    for test in tests:
        for system in systems:
            if test == "limit" and system == "baseline":
                continue
            got = len(grouped[(test, system)])
            if got != expected[test]:
                problems.append(f"{test}/{system}: expected {expected[test]} rows, got {got}")

    # 2. Duplicate / finite checks.
    seen = set()
    for row in runs:
        key = (row["test"], row["system"], row["rep"])
        if key in seen:
            problems.append(f"duplicate row {key}")
        seen.add(key)
        for k in ("wall_ms", "cpu_us", "rss_peak_kb"):
            if k in row:
                try:
                    v = float(row[k])
                except (TypeError, ValueError):
                    problems.append(f"non-numeric {k} in {key}")
                    continue
                if not math.isfinite(v) or v < 0:
                    problems.append(f"invalid {k}={v} in {key}")

    # 2b. JSONL line count must match the JSON array.
    jsonl_rows = sum(1 for _ in JSONL.open())
    if jsonl_rows != len(runs):
        problems.append(f"JSONL rows {jsonl_rows} != JSON rows {len(runs)}")

    # 3. Recompute raw and paired values.
    computed = defaultdict(dict)
    paired_mygo = {}
    for test in tests:
        base = {r["rep"]: r for r in grouped[(test, "baseline")]} if test != "limit" else {}
        for system in systems:
            rows = grouped[(test, system)]
            if test == "limit" and system == "baseline":
                continue
            if test in ("startup", "memory", "cpu"):
                vals = []
                for r in rows:
                    b = base.get(r["rep"])
                    if b is None:
                        continue
                    vals.append(metric(test, r) - metric(test, b))
                if system == "mygobox":
                    paired_mygo[test] = vals
            else:
                vals = [metric(test, r) for r in rows]
            if not vals or any(v is None for v in vals):
                problems.append(f"{test}/{system}: missing metric")
                continue
            computed[test][system] = {
                "mean": sum(vals) / len(vals),
                "median": statistics.median(vals),
                "stdev": statistics.stdev(vals) if len(vals) > 1 else 0.0,
                "n": len(vals),
            }

    # 4. Compare recomputed means with summary.json.
    for test in tests:
        for system, st in computed[test].items():
            if system == "baseline":
                continue
            expected_mean = summary["means"][test].get(system)
            if expected_mean is None:
                problems.append(f"summary missing {test}/{system}")
                continue
            if abs(st["mean"] - expected_mean) > 1e-6:
                problems.append(f"{test}/{system}: recomputed {st['mean']:.12f}, summary {expected_mean:.12f}")

    # 5. Paired bootstrap CIs for mygobox vs go-sandbox overhead.
    pair_cis = {}
    for test in ("startup", "memory", "cpu", "io", "throughput"):
        base = {r["rep"]: r for r in grouped[(test, "baseline")]}
        a = {r["rep"]: r for r in grouped[(test, "mygobox")]} if test in ("startup", "memory", "cpu") else {}
        # For these three tests, CIs are over paired differences.
        if test in ("startup", "memory", "cpu"):
            vals = [metric(test, row) - metric(test, base[row["rep"]]) for row in a.values()]
        else:
            vals = [metric(test, r) for r in grouped[(test, "mygobox")]]
        pair_cis[test] = (sum(vals) / len(vals), *bootstrap_ci(vals), len(vals))

    print("DATA_VERIFICATION")
    print("raw_sha256", sha256(RUNS))
    print("summary_sha256", sha256(SUMMARY))
    print("jsonl_sha256", sha256(JSONL))
    print("rows", len(runs), "expected", sum(expected.values()) * len(systems) - expected["limit"])
    print("problems", len(problems))
    for p in problems:
        print("PROBLEM", p)
    print("TABLE test system mean median sd n")
    for test in tests:
        for system in systems:
            st = computed[test].get(system)
            if st:
                print(f"{test:10} {system:12} {st['mean']:.6f} {st['median']:.6f} {st['stdev']:.6f} {st['n']}")
    print("MYGO_95CI test mean lo hi n")
    for test, (mean, lo, hi, n) in pair_cis.items():
        print(f"{test:10} {mean:.6f} {lo:.6f} {hi:.6f} {n}")

    # 6. Paired mygobox - go-sandbox differences (same rep).
    print("MYGO_MINUS_GOSANDBOX test mean lo hi n")
    for test in ("startup", "memory", "cpu", "throughput", "io", "limit"):
        a = {r["rep"]: r for r in grouped[(test, "mygobox")]}
        b = {r["rep"]: r for r in grouped[(test, "go-sandbox")]}
        common = sorted(set(a) & set(b))
        if test in ("startup", "memory", "cpu"):
            vals = [metric(test, a[k]) - metric(test, b[k]) for k in common]
        else:
            vals = [metric(test, a[k]) - metric(test, b[k]) for k in common]
        mean = sum(vals) / len(vals)
        lo, hi = bootstrap_ci(vals)
        print(f"{test:10} {mean:.6f} {lo:.6f} {hi:.6f} {len(vals)}")

    print("STATUS", "PASS" if not problems else "FAIL")


if __name__ == "__main__":
    main()
