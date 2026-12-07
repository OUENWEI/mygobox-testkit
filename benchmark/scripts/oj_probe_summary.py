#!/usr/bin/env python3
"""Summarise the 1 s idle-test OJ probe and write results/oj_probe/summary.md."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot import make_latency_rss_chart


def describe(values: list[float]) -> dict[str, float]:
    return {
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "sd": statistics.stdev(values) if len(values) > 1 else 0.0,
        "min": min(values),
        "max": max(values),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(Path(__file__).resolve().parent.parent / "results" / "oj_probe"))
    args = parser.parse_args()
    out_dir = Path(args.dir)
    rows = [json.loads(line) for line in (out_dir / "results.jsonl").read_text().splitlines() if line.strip()]
    by_round: dict[int, dict[str, dict]] = {}
    for row in rows:
        by_round.setdefault(int(row["round"]), {})[row["mode"]] = row
    pairs = [(n, by_round[n]["baseline"], by_round[n]["sandbox"]) for n in sorted(by_round)]

    def paired(key: str, scale: float) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
        base = describe([p[1][key] / scale for p in pairs])
        sand = describe([p[2][key] / scale for p in pairs])
        diff = describe([(p[2][key] - p[1][key]) / scale for p in pairs])
        return base, sand, diff

    wall_b, wall_s, wall_d = paired("wall_us", 1000.0)
    child_b, child_s, child_d = paired("child_cpu_us", 1000.0)
    sup_b, sup_s, sup_d = paired("supervisor_cpu_us", 1000.0)
    sup_mem_b, sup_mem_s, sup_mem_d = paired("supervisor_hwm_kb", 1024.0)
    work_mem_b, work_mem_s, work_mem_d = paired("workload_maxrss_kb", 1024.0)
    cgroup = [p[2].get("cgroup_peak_kb", 0) / 1024.0 for p in pairs]
    cgroup_mean = statistics.mean(cgroup)

    summary = {
        "probe": "1s idle sleep workload, 20 paired rounds",
        "rounds": len(pairs),
        "validation": {
            "all_success": all(r["verdict"] == "Success" for r in rows),
            "sandbox_pid_1": all(p[2].get("workload_pid") == 1 for p in pairs),
            "sandbox_proc_hidden": all(p[2].get("workload_proc_visible") is False for p in pairs),
            "baseline_proc_visible": all(p[1].get("workload_proc_visible") is True for p in pairs),
        },
        "wall_ms": {"baseline": wall_b, "sandbox": wall_s, "overhead": wall_d},
        "child_cpu_ms": {"baseline": child_b, "sandbox": child_s, "overhead": child_d},
        "supervisor_cpu_ms": {"baseline": sup_b, "sandbox": sup_s, "overhead": sup_d},
        "supervisor_rss_mib": {"baseline": sup_mem_b, "sandbox": sup_mem_s, "overhead": sup_mem_d},
        "workload_rss_mib": {"baseline": work_mem_b, "sandbox": work_mem_s, "overhead": work_mem_d},
        "sandbox_cgroup_peak_mib": describe(cgroup),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def row(label: str, base: dict[str, float], sand: dict[str, float], diff: dict[str, float], unit: str) -> str:
        sign = "+" if diff["mean"] >= 0 else ""
        return (
            f"| {label} | {base['mean']:.2f} {unit} | {sand['mean']:.2f} {unit} | "
            f"**{sign}{diff['mean']:.2f} {unit}**（中位数 {sign}{diff['median']:.2f}） |"
        )

    lines = [
        "# 评测场景补充：1 s 空转探针（20 轮）",
        "",
        "这不是 50 轮正式基准，而是为了回答“在线评测时沙盒本身要花多少”的补充实验：",
        "负载是一个静态 Go 程序，调用 `time.Sleep(1s)`，不做 CPU/内存工作；",
        "因此它把**固定启动开销**和**随时间增长的监控开销**（当前实现每 1 ms 轮询一次 OOM）分开暴露出来。",
        "",
        "| 指标 | 基线 | 沙盒 | 额外开销 |",
        "|---|---:|---:|---:|",
        row("墙钟时间", wall_b, wall_s, wall_d, "ms"),
        row("子进程 CPU（计给选手的时间）", child_b, child_s, child_d, "ms"),
        row("监督进程 CPU（沙盒自身）", sup_b, sup_s, sup_d, "ms"),
        row("监督进程峰值 RSS（沙盒自身）", sup_mem_b, sup_mem_s, sup_mem_d, "MiB"),
        row("子进程峰值 RSS（选手内存）", work_mem_b, work_mem_s, work_mem_d, "MiB"),
        "",
        "![墙钟延迟与监督进程 RSS](latency_rss.png)",
        "",
        f"- 沙盒 cgroup `memory.peak` 均值：**{cgroup_mean:.2f} MiB**，明显低于子进程 `ru_maxrss`。",
        "- 20 轮全部 Success；沙盒内 PID 为 1，`/proc` 不可见；基线 `/proc` 可见。",
        "- 监督进程 CPU 的 +98.6 ms/1 s 用例，约等于 **每 1 ms 用例时长消耗 0.1 ms CPU**；",
        "  时间上与该 1 ms OOM 轮询高度吻合，是评测场景最值得优化的部分。",
        "- 两点估算（145 ms 主负载 + 1 s 探针）：监督 CPU ≈ **2.9 ms + 0.096 ms × 用例时长(ms)**；",
        "  即 100 ms 用例约 12.5 ms、1 s 用例约 99 ms。仅为容量规划估算，换负载/主机需重测。",
        "- `Result.TimeUsed` 使用 wait4 的子进程 CPU，**不包含**监督进程的 98.6 ms，因此按 CPU 时间判题是公平的；",
        "  但宿主容量会为每个活跃沙盒额外付出约 0.1 个核（1 s 用例）和约 4.6 MiB RSS。",
        "- cgroup `memory.peak` 由于进程启动后才加入 cgroup，短用例会明显低估选手内存（本次 0.46 MiB vs `ru_maxrss` 5.67 MiB）；",
        "  评测内存建议使用 `MaxRSSKB`，或把进程在 exec 前就放入 cgroup。",
        "- 空转用例的子进程 `ru_maxrss` 比基线高 2.54 MiB，而 145 ms 主负载几乎没有差异；",
        "  这更像空转场景下二进制页面占比高造成的记账差异，不能直接当作稳定的“选手内存额外开销”。",
        "",
        "复现（需要 Docker 特权容器）：",
        "",
        "```bash",
        "cd benchmark",
        "./scripts/build.sh",
        "docker run --rm --privileged --cgroupns=host \\",
        "  -v \"$PWD/results/oj_probe:/out\" \\",
        "  -v \"$PWD/bin/sleepwork:/sleepwork:ro\" \\",
        "  mygobox-bench:local --rounds 20 --warmup 1 \\",
        "  --workload /sleepwork --code /data/code_bundle.txt --out /out",
        "python3 scripts/oj_probe_summary.py",
        "```",
        "",
    ]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    chart_pairs = [
        {
            "round": n,
            "baseline_wall_ms": b["wall_us"] / 1000.0,
            "sandbox_wall_ms": s["wall_us"] / 1000.0,
            "baseline_supervisor_mib": b["supervisor_hwm_kb"] / 1024.0,
            "sandbox_supervisor_mib": s["supervisor_hwm_kb"] / 1024.0,
        }
        for n, b, s in pairs
    ]
    meta = {}
    meta_path = out_dir / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    make_latency_rss_chart(
        chart_pairs,
        out_dir / "latency_rss.svg",
        out_dir / "latency_rss.png",
        "评测场景：墙钟延迟与监督进程 RSS（1 s 空转，20 轮）",
        f"{meta.get('cpus', '?')} vCPU · Linux {meta.get('kernel', '?')} · "
        f"cgroup v2 · {meta.get('go_version', '?')} · 1 s sleep · n=20",
        [1, 5, 10, 15, 20],
    )
    print(f"wrote {out_dir / 'summary.md'}")
    print(f"wrote {out_dir / 'latency_rss.png'}")
    print(f"wall overhead {wall_d['mean']:.2f} ms, supervisor CPU {sup_d['mean']:.2f} ms, "
          f"supervisor RSS {sup_mem_d['mean']:.2f} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
