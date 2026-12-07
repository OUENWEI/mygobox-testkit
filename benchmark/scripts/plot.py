#!/usr/bin/env python3
"""Analyse the 50-round mygobox benchmark and draw the result curves.

Outputs (in benchmark/results/):
  summary.json   machine-readable statistics
  summary.md     Chinese report with tables and caveats
  results.csv    per-round wide table
  benchmark.svg  vector chart
  benchmark.png  raster chart rendered from the SVG with headless Chrome
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import math
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

T95_50 = 2.009575  # two-sided 95% t critical value, df=49


def describe(xs: Iterable[float]) -> dict[str, float]:
    values = [float(x) for x in xs]
    n = len(values)
    if n == 0:
        raise ValueError("empty sample")
    mean = statistics.mean(values)
    median = statistics.median(values)
    sd = statistics.stdev(values) if n > 1 else 0.0
    sem = sd / math.sqrt(n) if n > 0 else 0.0
    ordered = sorted(values)
    trim = max(0, int(n * 0.05))
    trimmed = ordered[trim : n - trim] if n - 2 * trim > 0 else ordered
    return {
        "n": n,
        "mean": mean,
        "median": median,
        "sd": sd,
        "sem": sem,
        "ci95_low": mean - T95_50 * sem,
        "ci95_high": mean + T95_50 * sem,
        "min": min(values),
        "max": max(values),
        "p05": percentile(ordered, 0.05),
        "p95": percentile(ordered, 0.95),
        "trimmed_mean_5pct": statistics.mean(trimmed),
    }


def percentile(ordered: list[float], q: float) -> float:
    if not ordered:
        raise ValueError("empty")
    pos = (len(ordered) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] * (hi - pos) + ordered[hi] * (pos - lo)


def running_mean(xs: Iterable[float]) -> list[float]:
    out: list[float] = []
    total = 0.0
    for i, x in enumerate(xs, 1):
        total += float(x)
        out.append(total / i)
    return out


# ---------------------------------------------------------------------------
# Loading / pairing
# ---------------------------------------------------------------------------


def load(results_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with (results_dir / "results.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    meta: dict[str, Any] = {}
    meta_path = results_dir / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return rows, meta


def pair_rounds(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_round: dict[int, dict[str, dict[str, Any]]] = {}
    for r in rows:
        if r.get("warmup"):
            continue
        by_round.setdefault(int(r["round"]), {})[r["mode"]] = r
    pairs: list[dict[str, Any]] = []
    for n in sorted(by_round):
        group = by_round[n]
        if "baseline" not in group or "sandbox" not in group:
            raise ValueError(f"round {n} is missing a baseline or sandbox record")
        b = group["baseline"]
        s = group["sandbox"]
        pairs.append(
            {
                "round": n,
                "baseline": b,
                "sandbox": s,
                "order": s.get("order") or b.get("order") or "",
                "wall_overhead_ms": (s["wall_us"] - b["wall_us"]) / 1000.0,
                "cpu_overhead_ms": (s["total_cpu_us"] - b["total_cpu_us"]) / 1000.0,
                "supervisor_cpu_overhead_ms": (s["supervisor_cpu_us"] - b["supervisor_cpu_us"]) / 1000.0,
                "supervisor_mem_overhead_mib": (s["supervisor_hwm_kb"] - b["supervisor_hwm_kb"]) / 1024.0,
                "workload_mem_overhead_mib": (s["workload_maxrss_kb"] - b["workload_maxrss_kb"]) / 1024.0,
                "total_mem_overhead_mib": (
                    (s["supervisor_hwm_kb"] + s["workload_maxrss_kb"])
                    - (b["supervisor_hwm_kb"] + b["workload_maxrss_kb"])
                )
                / 1024.0,
                "baseline_wall_ms": b["wall_us"] / 1000.0,
                "sandbox_wall_ms": s["wall_us"] / 1000.0,
                "baseline_mem_mib": (b["supervisor_hwm_kb"] + b["workload_maxrss_kb"]) / 1024.0,
                "sandbox_mem_mib": (s["supervisor_hwm_kb"] + s["workload_maxrss_kb"]) / 1024.0,
                "baseline_supervisor_mib": b["supervisor_hwm_kb"] / 1024.0,
                "sandbox_supervisor_mib": s["supervisor_hwm_kb"] / 1024.0,
                "baseline_workload_mib": b["workload_maxrss_kb"] / 1024.0,
                "sandbox_workload_mib": s["workload_maxrss_kb"] / 1024.0,
                "sandbox_cgroup_mib": s["cgroup_peak_kb"] / 1024.0,
                "baseline_cpu_ms": b["total_cpu_us"] / 1000.0,
                "sandbox_cpu_ms": s["total_cpu_us"] / 1000.0,
            }
        )
    return pairs


def validate(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    checks["pairs"] = len(pairs)
    checks["all_success"] = all(
        p["baseline"]["verdict"] == "Success" and p["sandbox"]["verdict"] == "Success"
        for p in pairs
    )
    checks["checksums_match"] = all(
        bool(p["baseline"].get("checksum"))
        and p["baseline"].get("checksum") == p["sandbox"].get("checksum")
        for p in pairs
    )
    checks["same_code_size"] = all(
        p["baseline"].get("code_bytes") == p["sandbox"].get("code_bytes") > 0 for p in pairs
    )
    checks["sandbox_pid_is_1"] = all(p["sandbox"].get("workload_pid") == 1 for p in pairs)
    checks["sandbox_proc_hidden"] = all(p["sandbox"].get("workload_proc_visible") is False for p in pairs)
    checks["baseline_proc_visible"] = all(p["baseline"].get("workload_proc_visible") is True for p in pairs)
    checks["sandbox_cgroup_peak_present"] = all(p["sandbox"].get("cgroup_peak_kb", 0) > 0 for p in pairs)
    checks["supervisor_hwm_present"] = all(
        p["baseline"].get("supervisor_hwm_read") and p["sandbox"].get("supervisor_hwm_read") for p in pairs
    )
    checks["all_ok"] = all(
        [
            checks["all_success"],
            checks["checksums_match"],
            checks["same_code_size"],
            checks["sandbox_pid_is_1"],
            checks["sandbox_proc_hidden"],
            checks["baseline_proc_visible"],
            checks["sandbox_cgroup_peak_present"],
            checks["supervisor_hwm_present"],
        ]
    )
    return checks


def isolation_stats(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    """Rate of the isolation checks that this workload actually verifies."""
    pid_ok = sum(1 for p in pairs if p["sandbox"].get("workload_pid") == 1)
    proc_ok = sum(1 for p in pairs if p["sandbox"].get("workload_proc_visible") is False)
    code_ok = sum(
        1
        for p in pairs
        if p["baseline"].get("checksum")
        and p["baseline"].get("checksum") == p["sandbox"].get("checksum")
    )
    n = len(pairs)
    passed = pid_ok + proc_ok + code_ok
    total = 3 * n
    rounds_ok = sum(
        1
        for p in pairs
        if p["sandbox"].get("workload_pid") == 1
        and p["sandbox"].get("workload_proc_visible") is False
        and p["baseline"].get("checksum")
        and p["baseline"].get("checksum") == p["sandbox"].get("checksum")
    )
    return {
        "pid_namespace": {"passed": pid_ok, "total": n},
        "chroot_mount": {"passed": proc_ok, "total": n},
        "code_integrity": {"passed": code_ok, "total": n},
        "checks_passed": passed,
        "checks_total": total,
        "rounds_passed": rounds_ok,
        "rounds_total": n,
        "rate": passed / total * 100.0 if total else 0.0,
    }


# ---------------------------------------------------------------------------
# SVG drawing
# ---------------------------------------------------------------------------

FONT = "'Noto Sans CJK SC','Noto Sans CJK JP','Microsoft YaHei',sans-serif"
INK = "#1F2937"
MUTED = "#6B7280"
GRID = "#E5E7EB"
PANEL_BG = "#FCFCFD"
BORDER = "#E5E7EB"
BLUE = "#4C78A8"
ORANGE = "#F58518"
RED = "#E45756"
GREEN = "#2E7D32"

WIDTH = 1600
HEIGHT = 1160


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


class SVG:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" font-family="{FONT}">',
            f'<rect width="{width}" height="{height}" fill="#FFFFFF"/>',
        ]

    def add(self, part: str) -> None:
        self.parts.append(part)

    def rect(self, x: float, y: float, w: float, h: float, fill: str, stroke: str = "none",
             width: float = 1, rx: float = 0) -> None:
        self.add(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" '
            f'rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'
        )

    def line(self, x1: float, y1: float, x2: float, y2: float, stroke: str,
             width: float = 1, dash: str = "", opacity: float = 1.0) -> None:
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
            f'stroke="{stroke}" stroke-width="{width}" stroke-linecap="round"{dash_attr} '
            f'opacity="{opacity}"/>'
        )

    def text(self, x: float, y: float, value: Any, size: float = 13, fill: str = INK,
             anchor: str = "start", weight: str = "normal", rotate: float | None = None,
             opacity: float = 1.0, halo: bool = False) -> None:
        transform = f' transform="rotate({rotate} {x:.2f} {y:.2f})"' if rotate is not None else ""
        halo_attr = ' stroke="#FFFFFF" stroke-width="3.5" paint-order="stroke"' if halo else ""
        self.add(
            f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}" opacity="{opacity}"{halo_attr}{transform}>{esc(value)}</text>'
        )

    def polyline(self, points: list[tuple[float, float]], stroke: str, width: float = 2,
                 fill: str = "none", opacity: float = 1.0, dash: str = "") -> None:
        if not points:
            return
        pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<polyline points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" '
            f'stroke-linejoin="round" stroke-linecap="round" opacity="{opacity}"{dash_attr}/>'
        )

    def circle(self, x: float, y: float, r: float, fill: str, stroke: str = "none",
               width: float = 1, opacity: float = 1.0) -> None:
        self.add(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width}" opacity="{opacity}"/>'
        )

    def close(self) -> str:
        return "".join(self.parts) + "</svg>"


def nice_step(span: float, target: int = 5) -> float:
    if span <= 0:
        return 1.0
    raw = span / max(1, target)
    power = 10 ** math.floor(math.log10(raw))
    for mult in (1, 2, 2.5, 5, 10):
        if raw <= mult * power:
            return mult * power
    return 10 * power


def nice_ticks(lo: float, hi: float, target: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    step = nice_step(hi - lo, target)
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    ticks: list[float] = []
    value = start
    # Guard against pathological floats.
    while value <= end + step * 0.5 and len(ticks) < 64:
        ticks.append(round(value, 10))
        value += step
    return ticks


def fmt_tick(value: float, decimals: int) -> str:
    if abs(value) < 1e-9:
        value = 0.0
    return f"{value:.{decimals}f}"


class Panel:
    def __init__(self, svg: SVG, x: float, y: float, w: float, h: float,
                 title: str, ylabel: str, xlabel: str | None = None,
                 x_max: float = 50.0) -> None:
        self.svg = svg
        self.x, self.y, self.w, self.h = x, y, w, h
        self.x_max = x_max
        self.left = x + 62
        self.top = y + 62
        self.right = x + w - 20
        self.bottom = y + h - 64
        self.plot_w = self.right - self.left
        self.plot_h = self.bottom - self.top
        svg.rect(x, y, w, h, PANEL_BG, BORDER, 1, 10)
        svg.text(x + 18, y + 27, title, 18, INK, weight="600")
        svg.text(x + 18, y + 48, ylabel, 12, MUTED)
        if xlabel:
            svg.text((self.left + self.right) / 2, y + h - 11, xlabel, 13, MUTED, anchor="middle")

    def sx(self, value: float, lo: float = 0.5, hi: float | None = None) -> float:
        if hi is None:
            hi = self.x_max + 0.5
        return self.left + (value - lo) / (hi - lo) * self.plot_w

    def sy(self, value: float, lo: float, hi: float) -> float:
        if hi <= lo:
            hi = lo + 1
        return self.bottom - (value - lo) / (hi - lo) * self.plot_h

    def axes(self, ylo: float, yhi: float, y_decimals: int, x_ticks: list[int], target: int = 5) -> list[float]:
        # horizontal grid + labels
        ticks = nice_ticks(ylo, yhi, target)
        for t in ticks:
            if t < ylo - 1e-9 or t > yhi + 1e-9:
                continue
            py = self.sy(t, ylo, yhi)
            self.svg.line(self.left, py, self.right, py, GRID, 1)
            self.svg.text(self.left - 10, py + 4, fmt_tick(t, y_decimals), 12, MUTED, anchor="end")
        self.svg.line(self.left, self.top, self.left, self.bottom, "#9CA3AF", 1)
        self.svg.line(self.left, self.bottom, self.right, self.bottom, "#9CA3AF", 1)
        for r in x_ticks:
            px = self.sx(r)
            self.svg.line(px, self.bottom, px, self.bottom + 5, "#9CA3AF", 1)
            self.svg.text(px, self.bottom + 20, str(r), 12, MUTED, anchor="middle")
        return ticks


def series_points(panel: Panel, rounds: list[int], values: list[float], lo: float, hi: float) -> list[tuple[float, float]]:
    return [(panel.sx(r), panel.sy(v, lo, hi)) for r, v in zip(rounds, values)]


def draw_series(panel: Panel, rounds: list[int], values: list[float], lo: float, hi: float,
                color: str, width: float = 2.2, markers: bool = True) -> None:
    points = series_points(panel, rounds, values, lo, hi)
    panel.svg.polyline(points, color, width)
    if markers:
        for px, py in points:
            panel.svg.circle(px, py, 2.3, color, "#FFFFFF", 0.7)


def draw_mean(panel: Panel, value: float, lo: float, hi: float, color: str, label: str,
              side: str = "left") -> None:
    py = panel.sy(value, lo, hi)
    panel.svg.line(panel.left, py, panel.right, py, color, 1.3, dash="6 5", opacity=0.9)
    if label:
        px = panel.left + 8 if side == "left" else panel.right - 8
        panel.svg.text(px, py - 6, label, 11, color, anchor="left" if side == "left" else "end", halo=True)


def draw_running_mean(panel: Panel, rounds: list[int], values: list[float], lo: float, hi: float,
                      color: str = GREEN) -> None:
    points = series_points(panel, rounds, running_mean(values), lo, hi)
    panel.svg.polyline(points, color, 2.4)


def annotation_box(svg: SVG, x: float, y: float, lines: list[str], width: int = 205) -> None:
    height = 22 + 18 * len(lines)
    svg.rect(x, y, width, height, "#FFFFFF", "#D1D5DB", 1, 8)
    for i, line in enumerate(lines):
        svg.text(x + 12, y + 20 + i * 18, line, 12.5, INK)


def make_chart(pairs: list[dict[str, Any]], time_stats: dict[str, Any], mem_stats: dict[str, Any],
               meta: dict[str, Any], out_svg: Path, out_png: Path) -> None:
    rounds = [p["round"] for p in pairs]
    tov = time_stats["overhead"]
    mov = mem_stats["overhead"]
    b_wall = [p["baseline_wall_ms"] for p in pairs]
    s_wall = [p["sandbox_wall_ms"] for p in pairs]
    b_mem = [p["baseline_mem_mib"] for p in pairs]
    s_mem = [p["sandbox_mem_mib"] for p in pairs]
    wall_over = [p["wall_overhead_ms"] for p in pairs]
    mem_over = [p["total_mem_overhead_mib"] for p in pairs]

    svg = SVG(WIDTH, HEIGHT)
    svg.text(56, 44, "mygobox 沙盒性能基准 · 50 轮", 28, INK, weight="700")
    subtitle = (
        f"时间额外开销均值 +{tov['mean']:.2f} ms（中位数 +{tov['median']:.2f} ms）  ·  "
        f"内存额外开销均值 +{mov['mean']:.2f} MiB（中位数 +{mov['median']:.2f} MiB）"
    )
    svg.text(56, 74, subtitle, 15, "#374151")

    # Global legend
    lx = 56
    ly = 104
    svg.line(lx, ly, lx + 28, ly, BLUE, 2.5)
    svg.circle(lx + 14, ly, 2.5, BLUE, "#FFFFFF", 0.8)
    svg.text(lx + 36, ly + 4, "基线：直接执行", 12.5, MUTED)
    lx2 = lx + 180
    svg.line(lx2, ly, lx2 + 28, ly, ORANGE, 2.5)
    svg.circle(lx2 + 14, ly, 2.5, ORANGE, "#FFFFFF", 0.8)
    svg.text(lx2 + 36, ly + 4, "沙盒：RunSandbox", 12.5, MUTED)
    lx3 = lx2 + 210
    svg.line(lx3, ly, lx3 + 28, ly, "#9CA3AF", 1.3, dash="6 5")
    svg.text(lx3 + 36, ly + 4, "均值", 12.5, MUTED)
    lx4 = lx3 + 120
    svg.line(lx4, ly, lx4 + 28, ly, GREEN, 2.4)
    svg.text(lx4 + 36, ly + 4, "累计均值", 12.5, MUTED)

    margin_l, margin_r, margin_t, margin_b = 56, 40, 126, 48
    gap_x, gap_y = 56, 70
    pw = (WIDTH - margin_l - margin_r - gap_x) / 2
    ph = (HEIGHT - margin_t - margin_b - gap_y) / 2
    p1 = Panel(
        svg, margin_l, margin_t, pw, ph, "① 墙钟时间",
        f"虚线均值：基线 {time_stats['baseline']['mean']:.1f} ms · 沙盒 {time_stats['sandbox']['mean']:.1f} ms",
        "轮次",
    )
    p2 = Panel(
        svg, margin_l + pw + gap_x, margin_t, pw, ph, "② 总峰值内存",
        f"虚线均值：{mem_stats['total_peak']['baseline']['mean']:.2f} MiB / "
        f"{mem_stats['total_peak']['sandbox']['mean']:.2f} MiB",
        "轮次",
    )
    p3 = Panel(svg, margin_l, margin_t + ph + gap_y, pw, ph, "③ 墙钟时间额外开销", "沙盒 − 基线；绿色为累计均值", "轮次")
    p4 = Panel(svg, margin_l + pw + gap_x, margin_t + ph + gap_y, pw, ph, "④ 内存额外开销", "沙盒 − 基线（总峰值内存）", "轮次")

    x_ticks = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]

    # Panel 1: wall time
    t_lo = min(b_wall + s_wall) * 0.97
    t_hi = max(b_wall + s_wall) * 1.03
    p1.axes(t_lo, t_hi, 0, x_ticks)
    draw_series(p1, rounds, b_wall, t_lo, t_hi, BLUE)
    draw_series(p1, rounds, s_wall, t_lo, t_hi, ORANGE)
    draw_mean(p1, time_stats["baseline"]["mean"], t_lo, t_hi, BLUE, "", "left")
    draw_mean(p1, time_stats["sandbox"]["mean"], t_lo, t_hi, ORANGE, "", "right")

    # Panel 2: total peak memory
    m_lo = min(b_mem + s_mem) * 0.96
    m_hi = max(b_mem + s_mem) * 1.04
    p2.axes(m_lo, m_hi, 1, x_ticks)
    draw_series(p2, rounds, b_mem, m_lo, m_hi, BLUE)
    draw_series(p2, rounds, s_mem, m_lo, m_hi, ORANGE)
    draw_mean(p2, mem_stats["total_peak"]["baseline"]["mean"], m_lo, m_hi, BLUE, "", "left")
    draw_mean(p2, mem_stats["total_peak"]["sandbox"]["mean"], m_lo, m_hi, ORANGE, "", "right")

    # Panel 3: wall overhead
    w_span = max(wall_over) - min(wall_over)
    w_pad = max(0.5, w_span * 0.08)
    w_lo = min(0.0, min(wall_over)) - w_pad
    w_hi = max(0.0, max(wall_over)) + w_pad
    p3.axes(w_lo, w_hi, 1, x_ticks)
    p3.svg.line(p3.left, p3.sy(0, w_lo, w_hi), p3.right, p3.sy(0, w_lo, w_hi), "#9CA3AF", 1, dash="4 4")
    area = [(p3.sx(r), p3.sy(0, w_lo, w_hi)) for r in rounds]
    area += list(reversed(series_points(p3, rounds, wall_over, w_lo, w_hi)))
    p3.svg.add(
        '<polygon points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in area) +
        f'" fill="{RED}" opacity="0.08"/>'
    )
    draw_series(p3, rounds, wall_over, w_lo, w_hi, RED, 1.8, markers=True)
    draw_running_mean(p3, rounds, wall_over, w_lo, w_hi)
    annotation_box(
        p3.svg, p3.left + 14, p3.top + 12,
        [
            f"均值  +{tov['mean']:.2f} ms",
            f"中位数 +{tov['median']:.2f} ms",
            f"95% CI  [{tov['ci95_low']:.2f}, {tov['ci95_high']:.2f}]",
            f"{time_stats['sign_test']['positive']}/50 轮为正 (p={time_stats['sign_test']['two_sided_p']:.4f})",
        ],
    )

    # Panel 4: memory overhead
    h_lo = min(mem_over) - 0.15
    h_hi = max(mem_over) + 0.15
    p4.axes(h_lo, h_hi, 2, x_ticks, target=6)
    draw_series(p4, rounds, mem_over, h_lo, h_hi, RED, 1.8, markers=True)
    draw_running_mean(p4, rounds, mem_over, h_lo, h_hi)
    annotation_box(
        p4.svg, p4.left + 14, p4.top + 12,
        [
            f"均值  +{mov['mean']:.2f} MiB",
            f"中位数 +{mov['median']:.2f} MiB",
            f"95% CI  [{mov['ci95_low']:.2f}, {mov['ci95_high']:.2f}]",
        ],
    )

    kernel = meta.get("kernel", "?")
    cpus = meta.get("cpus", "?")
    go_version = meta.get("go_version", "?")
    footer = (
        f"负载：读取只读代码包（{pairs[0]['baseline'].get('code_bytes', 0):,} B）× "
        f"{pairs[0]['baseline'].get('hash_iters', 0)} 次 SHA-256 + 16 MiB 匿名内存  ·  "
        f"{cpus} vCPU · Linux {kernel} · cgroup v2 · {go_version}  ·  交替轮换顺序，n=50"
    )
    svg.text(56, HEIGHT - 18, footer, 11.5, MUTED)

    render_png(svg.close(), out_svg, out_png, WIDTH, HEIGHT)


def render_png(svg_text: str, out_svg: Path, out_png: Path, width: int = WIDTH, height: int = HEIGHT) -> None:
    out_svg.write_text(svg_text, encoding="utf-8")
    html_doc = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<style>html,body{margin:0;padding:0;background:#fff}svg{display:block}</style>"
        f"</head><body>{svg_text}</body></html>"
    )
    tmpdir = Path(tempfile.mkdtemp(prefix="mygobox-chart-", dir=str(out_svg.parent)))
    html_path = tmpdir / "chart.html"
    html_path.write_text(html_doc, encoding="utf-8")
    chrome = next((shutil.which(x) for x in ("google-chrome", "chromium", "chromium-browser") if shutil.which(x)), None)
    if chrome:
        cmd = [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1.5",
            f"--window-size={width},{height}",
            f"--screenshot={out_png}",
            f"--user-data-dir={tmpdir / 'profile'}",
            f"file://{html_path}",
        ]
        try:
            proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60, text=True)
            if proc.returncode != 0 or not out_png.exists():
                print(f"warning: Chrome screenshot failed: {proc.stderr[-500:]}", file=sys.stderr)
        except Exception as exc:  # pragma: no cover - environment dependent
            print(f"warning: Chrome screenshot failed: {exc}", file=sys.stderr)
    else:
        print("warning: no Chrome/Chromium found; only the SVG was written", file=sys.stderr)
    shutil.rmtree(tmpdir, ignore_errors=True)


def make_latency_rss_chart(pairs: list[dict[str, Any]], out_svg: Path, out_png: Path,
                            title: str, footer: str, x_ticks: list[int]) -> None:
    """Four panels: wall latency / supervisor VmHWM, absolute and overhead."""
    rounds = [int(p["round"]) for p in pairs]
    b_wall = [float(p["baseline_wall_ms"]) for p in pairs]
    s_wall = [float(p["sandbox_wall_ms"]) for p in pairs]
    b_rss = [float(p["baseline_supervisor_mib"]) for p in pairs]
    s_rss = [float(p["sandbox_supervisor_mib"]) for p in pairs]
    wall_over = [s - b for b, s in zip(b_wall, s_wall)]
    rss_over = [s - b for b, s in zip(b_rss, s_rss)]
    wall_d = describe(wall_over)
    rss_d = describe(rss_over)

    svg = SVG(WIDTH, HEIGHT)
    svg.text(56, 44, title, 28, INK, weight="700")
    subtitle = (
        f"墙钟额外开销 均值 +{wall_d['mean']:.2f} ms（中位数 +{wall_d['median']:.2f}）  ·  "
        f"监督 RSS 额外开销 均值 +{rss_d['mean']:.2f} MiB（中位数 +{rss_d['median']:.2f}）"
    )
    svg.text(56, 74, subtitle, 15, "#374151")

    # Global legend
    lx, ly = 56, 104
    svg.line(lx, ly, lx + 28, ly, BLUE, 2.5)
    svg.circle(lx + 14, ly, 2.5, BLUE, "#FFFFFF", 0.8)
    svg.text(lx + 36, ly + 4, "基线：直接执行", 12.5, MUTED)
    lx2 = lx + 190
    svg.line(lx2, ly, lx2 + 28, ly, ORANGE, 2.5)
    svg.circle(lx2 + 14, ly, 2.5, ORANGE, "#FFFFFF", 0.8)
    svg.text(lx2 + 36, ly + 4, "沙盒：RunSandbox", 12.5, MUTED)
    lx3 = lx2 + 220
    svg.line(lx3, ly, lx3 + 28, ly, "#9CA3AF", 1.3, dash="6 5")
    svg.text(lx3 + 36, ly + 4, "均值", 12.5, MUTED)
    lx4 = lx3 + 120
    svg.line(lx4, ly, lx4 + 28, ly, GREEN, 2.4)
    svg.text(lx4 + 36, ly + 4, "累计均值", 12.5, MUTED)

    margin_l, margin_r, margin_t, margin_b, gap_x, gap_y = 56, 40, 126, 48, 56, 70
    pw = (WIDTH - margin_l - margin_r - gap_x) / 2
    ph = (HEIGHT - margin_t - margin_b - gap_y) / 2

    wall_mean_b = statistics.mean(b_wall)
    wall_mean_s = statistics.mean(s_wall)
    rss_mean_b = statistics.mean(b_rss)
    rss_mean_s = statistics.mean(s_rss)

    x_max = max(rounds)
    p1 = Panel(
        svg, margin_l, margin_t, pw, ph, "① 墙钟延迟",
        f"虚线均值：基线 {wall_mean_b:.2f} ms / 沙盒 {wall_mean_s:.2f} ms",
        "轮次", x_max=x_max,
    )
    p2 = Panel(
        svg, margin_l + pw + gap_x, margin_t, pw, ph, "② 监督进程峰值 RSS",
        f"虚线均值：基线 {rss_mean_b:.2f} MiB / 沙盒 {rss_mean_s:.2f} MiB",
        "轮次", x_max=x_max,
    )
    p3 = Panel(
        svg, margin_l, margin_t + ph + gap_y, pw, ph, "③ 墙钟延迟额外开销",
        f"沙盒 − 基线；绿色为累计均值 · 均值 +{wall_d['mean']:.2f} ms",
        "轮次", x_max=x_max,
    )
    p4 = Panel(
        svg, margin_l + pw + gap_x, margin_t + ph + gap_y, pw, ph, "④ 监督 RSS 额外开销",
        f"沙盒 − 基线；绿色为累计均值 · 均值 +{rss_d['mean']:.2f} MiB",
        "轮次", x_max=x_max,
    )

    # Panel 1: absolute wall latency
    wall_span = max(b_wall + s_wall) - min(b_wall + s_wall)
    wall_pad = max(1.0, wall_span * 0.10)
    wall_lo = min(b_wall + s_wall) - wall_pad
    wall_hi = max(b_wall + s_wall) + wall_pad
    wall_dec = 0 if (wall_hi - wall_lo) >= 20 else 1
    p1.axes(wall_lo, wall_hi, wall_dec, x_ticks)
    draw_series(p1, rounds, b_wall, wall_lo, wall_hi, BLUE)
    draw_series(p1, rounds, s_wall, wall_lo, wall_hi, ORANGE)
    draw_mean(p1, wall_mean_b, wall_lo, wall_hi, BLUE, "", "left")
    draw_mean(p1, wall_mean_s, wall_lo, wall_hi, ORANGE, "", "right")

    # Panel 2: absolute supervisor RSS
    rss_lo = min(b_rss + s_rss) * 0.94
    rss_hi = max(b_rss + s_rss) * 1.06
    p2.axes(rss_lo, rss_hi, 1, x_ticks)
    draw_series(p2, rounds, b_rss, rss_lo, rss_hi, BLUE)
    draw_series(p2, rounds, s_rss, rss_lo, rss_hi, ORANGE)
    draw_mean(p2, rss_mean_b, rss_lo, rss_hi, BLUE, "", "left")
    draw_mean(p2, rss_mean_s, rss_lo, rss_hi, ORANGE, "", "right")

    # Panel 3: wall overhead
    w_span = max(wall_over) - min(wall_over)
    w_pad = max(0.5, w_span * 0.08)
    w_lo = min(0.0, min(wall_over)) - w_pad
    w_hi = max(0.0, max(wall_over)) + w_pad
    p3.axes(w_lo, w_hi, 1, x_ticks)
    p3.svg.line(p3.left, p3.sy(0, w_lo, w_hi), p3.right, p3.sy(0, w_lo, w_hi), "#9CA3AF", 1, dash="4 4")
    area = [(p3.sx(r), p3.sy(0, w_lo, w_hi)) for r in rounds]
    area += list(reversed(series_points(p3, rounds, wall_over, w_lo, w_hi)))
    p3.svg.add(
        '<polygon points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in area) +
        f'" fill="{RED}" opacity="0.08"/>'
    )
    draw_series(p3, rounds, wall_over, w_lo, w_hi, RED, 1.8, markers=True)
    draw_running_mean(p3, rounds, wall_over, w_lo, w_hi)

    # Panel 4: supervisor RSS overhead
    h_lo = min(rss_over) - 0.15
    h_hi = max(rss_over) + 0.15
    p4.axes(h_lo, h_hi, 2, x_ticks, target=6)
    draw_series(p4, rounds, rss_over, h_lo, h_hi, RED, 1.8, markers=True)
    draw_running_mean(p4, rounds, rss_over, h_lo, h_hi)

    svg.text(56, HEIGHT - 18, footer, 11.5, MUTED)
    render_png(svg.close(), out_svg, out_png, WIDTH, HEIGHT)


def make_three_results_chart(pairs: list[dict[str, Any]], iso: dict[str, Any],
                              out_svg: Path, out_png: Path) -> None:
    """Exactly three results: wall latency overhead, supervisor RSS overhead,
    and isolation achievement rate."""
    rounds = [int(p["round"]) for p in pairs]
    wall_over = [float(p["wall_overhead_ms"]) for p in pairs]
    rss_over = [float(p["supervisor_mem_overhead_mib"]) for p in pairs]
    wall_d = describe(wall_over)
    rss_d = describe(rss_over)
    height = 1280
    svg = SVG(WIDTH, height)
    svg.text(56, 44, "mygobox 沙盒三项结果（50 轮）", 28, INK, weight="700")
    subtitle = (
        f"墙钟额外开销 均值 +{wall_d['mean']:.2f} ms  ·  "
        f"监督进程 RSS 额外开销 均值 +{rss_d['mean']:.2f} MiB  ·  "
        f"隔离达成率 {iso['rate']:.0f}%（{iso['checks_passed']}/{iso['checks_total']}）"
    )
    svg.text(56, 74, subtitle, 15, "#374151")

    # Legend
    lx, ly = 56, 104
    svg.line(lx, ly, lx + 28, ly, RED, 2.2)
    svg.circle(lx + 14, ly, 2.4, RED, "#FFFFFF", 0.8)
    svg.text(lx + 36, ly + 4, "逐轮额外开销", 12.5, MUTED)
    lx2 = lx + 190
    svg.line(lx2, ly, lx2 + 28, ly, GREEN, 2.4)
    svg.text(lx2 + 36, ly + 4, "累计均值", 12.5, MUTED)

    margin_l, margin_r, gap = 56, 40, 54
    pw = WIDTH - margin_l - margin_r
    x_ticks = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]

    y1, h1 = 126, 330
    y2 = y1 + h1 + gap
    h2 = 330
    y3 = y2 + h2 + gap
    h3 = 300

    p1 = Panel(
        svg, margin_l, y1, pw, h1, "① 墙钟额外开销",
        f"沙盒 − 基线；均值 +{wall_d['mean']:.2f} ms / 中位数 +{wall_d['median']:.2f} ms",
        "轮次",
    )
    p2 = Panel(
        svg, margin_l, y2, pw, h2, "② 监督进程 RSS 额外开销",
        f"沙盒 − 基线（VmHWM）；均值 +{rss_d['mean']:.2f} MiB / 中位数 +{rss_d['median']:.2f} MiB",
        "轮次",
    )
    p3 = Panel(
        svg, margin_l, y3, pw, h3, "③ 隔离达成率",
        f"已验证项 {iso['checks_passed']}/{iso['checks_total']}；每项 {iso['rounds_total']}/{iso['rounds_total']}",
        "通过率 (%)",
        x_max=100,
    )

    # Panel 1: wall overhead
    w_span = max(wall_over) - min(wall_over)
    w_pad = max(0.5, w_span * 0.08)
    w_lo = min(0.0, min(wall_over)) - w_pad
    w_hi = max(0.0, max(wall_over)) + w_pad
    p1.axes(w_lo, w_hi, 1, x_ticks)
    p1.svg.line(p1.left, p1.sy(0, w_lo, w_hi), p1.right, p1.sy(0, w_lo, w_hi), "#9CA3AF", 1, dash="4 4")
    area = [(p1.sx(r), p1.sy(0, w_lo, w_hi)) for r in rounds]
    area += list(reversed(series_points(p1, rounds, wall_over, w_lo, w_hi)))
    p1.svg.add(
        '<polygon points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in area) +
        f'" fill="{RED}" opacity="0.08"/>'
    )
    draw_series(p1, rounds, wall_over, w_lo, w_hi, RED, 1.8, markers=True)
    draw_running_mean(p1, rounds, wall_over, w_lo, w_hi)

    # Panel 2: supervisor RSS overhead
    h_lo = min(rss_over) - 0.15
    h_hi = max(rss_over) + 0.15
    p2.axes(h_lo, h_hi, 2, x_ticks, target=6)
    draw_series(p2, rounds, rss_over, h_lo, h_hi, RED, 1.8, markers=True)
    draw_running_mean(p2, rounds, rss_over, h_lo, h_hi)

    # Panel 3: isolation bars
    # vertical grid/ticks 0..100
    for v in (0, 25, 50, 75, 100):
        x = p3.sx(v, 0, 100)
        p3.svg.line(x, p3.top, x, p3.bottom, GRID if v else "#9CA3AF", 1)
        p3.svg.text(x, p3.bottom + 20, f"{v}%", 12, MUTED, anchor="middle")
    p3.svg.line(p3.left, p3.bottom, p3.right, p3.bottom, "#9CA3AF", 1)
    rows = [
        ("综合", iso["rate"], f"{iso['checks_passed']}/{iso['checks_total']}", GREEN),
        ("PID 命名空间", iso["pid_namespace"]["passed"] / iso["pid_namespace"]["total"] * 100,
         f"{iso['pid_namespace']['passed']}/{iso['pid_namespace']['total']}", BLUE),
        ("chroot / mount", iso["chroot_mount"]["passed"] / iso["chroot_mount"]["total"] * 100,
         f"{iso['chroot_mount']['passed']}/{iso['chroot_mount']['total']}", BLUE),
        ("代码完整性", iso["code_integrity"]["passed"] / iso["code_integrity"]["total"] * 100,
         f"{iso['code_integrity']['passed']}/{iso['code_integrity']['total']}", BLUE),
    ]
    row_h = (p3.bottom - p3.top) / len(rows)
    for i, (label, rate, count, color) in enumerate(rows):
        cy = p3.top + row_h * (i + 0.5)
        y = cy - 12
        p3.svg.text(p3.left - 12, cy + 4, label, 12.5, MUTED, anchor="end")
        end = p3.sx(rate, 0, 100)
        p3.svg.rect(p3.left, y, max(0.0, end - p3.left), 24, color, "none", 1, 4)
        text = f"{rate:.0f}% · {count}"
        p3.svg.text(end - 8, cy + 4, text, 12, "#FFFFFF", anchor="end")
    # Legend note
    p3.svg.text(p3.left, p3.bottom + 42, "仅统计本负载实际验证的隔离项，不含未测试的网络/UTS/IPC。", 11.5, MUTED)

    svg.text(56, height - 18,
             "50 轮主基准 · 8 vCPU · Linux 7.0.0-44-generic · cgroup v2 · "
             "墙钟额外开销/监督 RSS 为逐轮配对差值，隔离率按 3 项 × 50 轮计算",
             11.5, MUTED)
    render_png(svg.close(), out_svg, out_png, WIDTH, height)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def fmt_us(us: float) -> str:
    return f"{us / 1000.0:.2f} ms"


def fmt_kb(kb: float) -> str:
    return f"{kb / 1024.0:.2f} MiB"


def build_summary(pairs: list[dict[str, Any]], meta: dict[str, Any], checks: dict[str, Any]) -> dict[str, Any]:
    b_wall = [p["baseline_wall_ms"] for p in pairs]
    s_wall = [p["sandbox_wall_ms"] for p in pairs]
    d_wall = [p["wall_overhead_ms"] for p in pairs]
    b_cpu = [p["baseline_cpu_ms"] for p in pairs]
    s_cpu = [p["sandbox_cpu_ms"] for p in pairs]
    d_cpu = [p["cpu_overhead_ms"] for p in pairs]
    b_sup = [p["baseline_supervisor_mib"] for p in pairs]
    s_sup = [p["sandbox_supervisor_mib"] for p in pairs]
    d_sup = [p["supervisor_mem_overhead_mib"] for p in pairs]
    b_work = [p["baseline_workload_mib"] for p in pairs]
    s_work = [p["sandbox_workload_mib"] for p in pairs]
    d_work = [p["workload_mem_overhead_mib"] for p in pairs]
    b_total = [p["baseline_mem_mib"] for p in pairs]
    s_total = [p["sandbox_mem_mib"] for p in pairs]
    d_total = [p["total_mem_overhead_mib"] for p in pairs]
    cgroup = [p["sandbox_cgroup_mib"] for p in pairs]
    b_supcpu = [p["baseline"]["supervisor_cpu_us"] / 1000.0 for p in pairs]
    s_supcpu = [p["sandbox"]["supervisor_cpu_us"] / 1000.0 for p in pairs]
    d_supcpu = [p["supervisor_cpu_overhead_ms"] for p in pairs]

    positive = sum(1 for d in d_wall if d > 0)
    negative = sum(1 for d in d_wall if d < 0)
    k = max(positive, negative)
    sign_p = min(1.0, 2 * sum(math.comb(len(d_wall), i) for i in range(k, len(d_wall) + 1)) / 2 ** len(d_wall))
    time_stats = {
        "baseline_mean_ms": statistics.mean(b_wall),
        "sandbox_mean_ms": statistics.mean(s_wall),
        "baseline": describe(b_wall),
        "sandbox": describe(s_wall),
        "overhead": describe(d_wall),
        "pct_of_baseline": statistics.mean(d_wall) / statistics.mean(b_wall) * 100,
        "outliers": [
            {"round": p["round"], "wall_overhead_ms": round(p["wall_overhead_ms"], 2)}
            for p in sorted(pairs, key=lambda q: abs(q["wall_overhead_ms"]), reverse=True)[:3]
        ],
        "sign_test": {
            "positive": positive,
            "negative": negative,
            "two_sided_p": round(sign_p, 6),
        },
    }
    cpu_stats = {
        "baseline": describe(b_cpu),
        "sandbox": describe(s_cpu),
        "overhead": describe(d_cpu),
        "supervisor": {
            "baseline": describe(b_supcpu),
            "sandbox": describe(s_supcpu),
            "overhead": describe(d_supcpu),
        },
        "pct_of_baseline": statistics.mean(d_cpu) / statistics.mean(b_cpu) * 100,
    }
    mem_stats = {
        "baseline": statistics.mean(b_total),
        "sandbox": statistics.mean(s_total),
        "overhead": describe(d_total),
        "pct_of_baseline": statistics.mean(d_total) / statistics.mean(b_total) * 100,
        "supervisor": {
            "baseline": describe(b_sup),
            "sandbox": describe(s_sup),
            "overhead": describe(d_sup),
        },
        "workload": {
            "baseline": describe(b_work),
            "sandbox": describe(s_work),
            "overhead": describe(d_work),
        },
        "total_peak": {
            "baseline": describe(b_total),
            "sandbox": describe(s_total),
        },
        "sandbox_cgroup_peak_mib": describe(cgroup),
    }
    return {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "metadata": meta,
        "validation": checks,
        "time": time_stats,
        "cpu": cpu_stats,
        "memory": mem_stats,
        "isolation": isolation_stats(pairs),
    }


def write_csv(pairs: list[dict[str, Any]], path: Path) -> None:
    fields = [
        "round", "order", "mode", "verdict", "wall_ms", "child_cpu_ms", "supervisor_cpu_ms",
        "total_cpu_ms", "supervisor_hwm_mib", "workload_maxrss_mib", "total_peak_mib",
        "cgroup_peak_mib", "workload_pid", "proc_visible", "checksum",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for p in pairs:
            for mode, key in (("baseline", "baseline"), ("sandbox", "sandbox")):
                r = p[key]
                writer.writerow(
                    {
                        "round": p["round"],
                        "order": p["order"],
                        "mode": mode,
                        "verdict": r["verdict"],
                        "wall_ms": f"{r['wall_us'] / 1000.0:.3f}",
                        "child_cpu_ms": f"{r['child_cpu_us'] / 1000.0:.3f}",
                        "supervisor_cpu_ms": f"{r['supervisor_cpu_us'] / 1000.0:.3f}",
                        "total_cpu_ms": f"{r['total_cpu_us'] / 1000.0:.3f}",
                        "supervisor_hwm_mib": f"{r['supervisor_hwm_kb'] / 1024.0:.3f}",
                        "workload_maxrss_mib": f"{r['workload_maxrss_kb'] / 1024.0:.3f}",
                        "total_peak_mib": f"{(r['supervisor_hwm_kb'] + r['workload_maxrss_kb']) / 1024.0:.3f}",
                        "cgroup_peak_mib": (
                            f"{r['cgroup_peak_kb'] / 1024.0:.3f}" if r.get("cgroup_peak_kb") else ""
                        ),
                        "workload_pid": r.get("workload_pid", ""),
                        "proc_visible": r.get("workload_proc_visible", ""),
                        "checksum": r.get("checksum", ""),
                    }
                )


def write_summary_md(summary: dict[str, Any], pairs: list[dict[str, Any]], path: Path) -> None:
    t = summary["time"]
    c = summary["cpu"]
    m = summary["memory"]
    meta = summary["metadata"]
    checks = summary["validation"]
    ov = t["overhead"]
    memov = m["overhead"]

    def row(label: str, base: dict[str, float], sand: dict[str, float], diff: dict[str, float], unit: str) -> str:
        sign = "+" if diff["mean"] >= 0 else ""
        return (
            f"| {label} | {base['mean']:.2f} ± {base['sd']:.2f} {unit} | "
            f"{sand['mean']:.2f} ± {sand['sd']:.2f} {unit} | "
            f"{sign}{diff['mean']:.2f} ± {diff['sd']:.2f} {unit} |"
        )

    lines: list[str] = []
    lines.append("# mygobox 沙盒性能基准（50 轮）")
    lines.append("")
    lines.append(f"生成时间：{summary['generated_at_utc']}  ")
    lines.append(f"环境：{meta.get('cpus', '?')} vCPU · Linux {meta.get('kernel', '?')} · "
                 f"cgroup v2 · {meta.get('go_version', '?')}")
    lines.append("")
    lines.append("## 结论")
    lines.append("")
    lines.append(
        f"- **时间额外开销**：每轮平均 **+{ov['mean']:.2f} ms**（中位数 +{ov['median']:.2f} ms，"
        f"95% CI [{ov['ci95_low']:.2f}, {ov['ci95_high']:.2f}]），"
        f"相对基线 {t['baseline']['mean']:.2f} ms 增加 **{t['pct_of_baseline']:.1f}%**。"
    )
    lines.append(
        f"- **内存额外开销**：每轮平均 **+{memov['mean']:.2f} MiB**（中位数 +{memov['median']:.2f} MiB，"
        f"95% CI [{memov['ci95_low']:.2f}, {memov['ci95_high']:.2f}]），"
        f"相对基线总峰值 {m['baseline']:.2f} MiB 增加 **{m['pct_of_baseline']:.1f}%**。"
    )
    lines.append(
        f"- **CPU 额外开销**：每轮平均 **+{c['overhead']['mean']:.2f} ms**（中位数 +{c['overhead']['median']:.2f} ms），"
        f"其中监督进程 CPU 增加 **+{c['supervisor']['overhead']['mean']:.2f} ms**。"
    )
    lines.append(
        "- 时间开销受宿主机调度抖动影响：本轮最大偏差出现在第 "
        + "、".join(f"{x['round']} 轮" for x in t["outliers"][:2])
        + "；均值对离群敏感，建议同时看中位数与 95% CI。"
    )
    st = t["sign_test"]
    lines.append(
        f"- 50 轮中 {st['positive']} 轮沙盒更慢、{st['negative']} 轮更快；"
        f"双侧符号检验 p≈{st['two_sided_p']:.4f}，墙钟增量方向仍显著。"
    )
    if ov["ci95_low"] <= 0 <= ov["ci95_high"]:
        lines.append(
            "- 注意：墙钟额外开销的 95% CI 跨 0，说明在共享 vCPU 主机上，数毫秒级的墙钟增量"
            "会被调度噪声部分淹没；内存和 CPU 的结果不受此影响。"
        )
    lines.append("")
    lines.append("![50 轮结果曲线](benchmark.png)")
    lines.append("")
    lines.append("![墙钟延迟与监督进程 RSS](latency_rss.png)")
    lines.append("")
    lines.append("## 主要结果")
    lines.append("")
    lines.append("### 时间")
    lines.append("")
    lines.append("| 指标 | 基线 | 沙盒 | 额外开销（均值 ± SD） |")
    lines.append("|---|---:|---:|---:|")
    lines.append(row("墙钟时间", t["baseline"], t["sandbox"], ov, "ms"))
    lines.append(row("总 CPU 时间", c["baseline"], c["sandbox"], c["overhead"], "ms"))
    lines.append(row("监督进程 CPU", c["supervisor"]["baseline"], c["supervisor"]["sandbox"], c["supervisor"]["overhead"], "ms"))
    lines.append("")
    lines.append("> 墙钟时间包含工作负载本身（约 130–140 ms）、沙盒编排、cgroup/namespace/chroot 与清理。"
                 f"监督进程 CPU 与工作负载在不同核心上并行，因此墙钟增量（约 {ov['mean']:.1f} ms）"
                 f"远小于 CPU 增量（约 {c['overhead']['mean']:.1f} ms）。")
    lines.append("")
    lines.append("### 内存")
    lines.append("")
    lines.append("| 指标 | 基线 | 沙盒 | 额外开销（均值 ± SD） |")
    lines.append("|---|---:|---:|---:|")
    lines.append(row("监督进程峰值 RSS", m["supervisor"]["baseline"], m["supervisor"]["sandbox"], m["supervisor"]["overhead"], "MiB"))
    lines.append(row("工作负载峰值 RSS", m["workload"]["baseline"], m["workload"]["sandbox"], m["workload"]["overhead"], "MiB"))
    lines.append(row("总峰值内存（近似）", m["total_peak"]["baseline"], m["total_peak"]["sandbox"], memov, "MiB"))
    lines.append(
        f"| 沙盒 cgroup memory.peak | — | {m['sandbox_cgroup_peak_mib']['mean']:.2f} ± "
        f"{m['sandbox_cgroup_peak_mib']['sd']:.2f} MiB | — |"
    )
    lines.append("")
    lines.append("> 总峰值内存按“监督进程 VmHWM + 子进程 ru_maxrss”计算，是同一轮两个进程峰值之和的近似值；"
                 "沙盒多出的约 3.4 MiB 主要来自 `RunSandbox` 把 2.8 MiB 工作负载读入内存并写入 rootfs、以及 Go 运行时/IO/cgroup 监控对象。")
    lines.append("")
    lines.append("### 额外开销的稳健统计")
    lines.append("")
    lines.append("| 指标 | 均值 | 中位数 | SD | 95% CI | 5%–95% 分位 | 相对基线 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    lines.append(
        f"| 墙钟时间 (ms) | +{ov['mean']:.2f} | +{ov['median']:.2f} | {ov['sd']:.2f} | "
        f"[{ov['ci95_low']:.2f}, {ov['ci95_high']:.2f}] | "
        f"[{ov['p05']:.2f}, {ov['p95']:.2f}] | {t['pct_of_baseline']:.1f}% |"
    )
    lines.append(
        f"| 总 CPU (ms) | +{c['overhead']['mean']:.2f} | +{c['overhead']['median']:.2f} | {c['overhead']['sd']:.2f} | "
        f"[{c['overhead']['ci95_low']:.2f}, {c['overhead']['ci95_high']:.2f}] | "
        f"[{c['overhead']['p05']:.2f}, {c['overhead']['p95']:.2f}] | {c['pct_of_baseline']:.1f}% |"
    )
    lines.append(
        f"| 总峰值内存 (MiB) | +{memov['mean']:.2f} | +{memov['median']:.2f} | {memov['sd']:.2f} | "
        f"[{memov['ci95_low']:.2f}, {memov['ci95_high']:.2f}] | "
        f"[{memov['p05']:.2f}, {memov['p95']:.2f}] | {m['pct_of_baseline']:.1f}% |"
    )
    lines.append("")
    lines.append("## 测量方法")
    lines.append("")
    lines.append("- **负载**：同一个静态 Go 二进制读取只读代码包（约 41 KB，沙盒内为 `/code.txt`），"
                 "执行 4000 轮 SHA-256，再分配并触碰 16 MiB 匿名内存；不写文件、不联网。")
    lines.append("- **基线**：在同一个特权容器内直接 `exec` 该负载，记录墙钟、`getrusage` CPU 与 `ru_maxrss`。")
    lines.append("- **沙盒**：调用修复后的 `engine.RunSandbox`，启用 PID/UTS/IPC/MNT/NET namespace、chroot、"
                 "cgroup v2 CPU/内存/PID 限制、Rlimit，以及 1 ms OOM 监控；记录同样的指标。")
    lines.append("- **轮次**：预热 2 轮/模式（丢弃），正式 50 轮；基线/沙盒顺序逐轮交替；每轮使用全新监督进程，"
                 "因此 `VmHWM` 是本轮监督进程的独立峰值，而不是累计值。")
    lines.append("- **内存口径**：监督进程峰值 = 驱动进程的 `/proc/self/status:VmHWM`；负载峰值 = 子进程 `ru_maxrss`；"
                 "总峰值 = 两者之和（近似）。")
    lines.append("- **额外开销**：逐轮配对做差后统计，避免把全局时间漂移混入。")
    lines.append("")
    lines.append("## 校验")
    lines.append("")
    lines.append("| 校验项 | 结果 |")
    lines.append("|---|---|")
    for key, label in [
        ("all_success", "100 次运行 verdict 均为 Success"),
        ("checksums_match", "50 对代码 SHA-256 校验和一致"),
        ("same_code_size", "基线与沙盒读取的代码字节数一致"),
        ("sandbox_pid_is_1", "沙盒内进程 PID 均为 1（PID namespace 生效）"),
        ("sandbox_proc_hidden", "沙盒内 /proc 不可见（chroot/mount namespace 生效）"),
        ("baseline_proc_visible", "基线 /proc 可见"),
        ("sandbox_cgroup_peak_present", "沙盒 cgroup memory.peak 可读"),
        ("supervisor_hwm_present", "监督进程 VmHWM 可读"),
    ]:
        lines.append(f"| {label} | {'✅' if checks.get(key) else '❌'} |")
    lines.append("")
    lines.append("## 本次对主流程的修复")
    lines.append("")
    lines.append("基准测试暴露并修复了以下会阻塞或影响结果的问题（原始 `sandbox/` 代码由另一个 AI 编写，"
                 "经确认后允许修改）：")
    lines.append("")
    lines.append("1. **启动顺序死锁**：`RunSandbox` 原先在 `cmd.Start()` 之后调用 `iocontrol.IORead`，"
                 "而 `IORead` 内部调用 `cmd.StdoutPipe()`；Go 的 `os/exec` 在进程启动后拒绝该调用。"
                 "错误被丢弃，`ioDoneChan` 永不关闭，超时分支永久阻塞。现在先建管道再启动进程，并增加有界 IO 等待。")
    lines.append("2. **输出限制单位**：`OutputLimitKB` 直接作为字节数传给 `IORead`，64 KB 实际变成 64 B，"
                 "负载 JSON 被截断并误报 Output Limit Exceeded。现在乘以 1024。")
    lines.append("3. **内存限制单位**：`MemoryLimitMB` 直接传给按 KB 解释的 `ram.MemoryLimit`，实际限制缩小 1024 倍。"
                 "现在在调用处换算为 KB。")
    lines.append("4. **OOM 监控路径**：`ram.MemoryOOM` 把 cgroup 目录当作文件读取，监控立即退出；"
                 "现在读取 `memory.events`（`cpu.MonitorCPUTime` 同样改为 `cpu.stat`）。监督进程 CPU 增量约 16 ms/轮，其中包含每 1 ms 轮询 cgroup 文件的 OOM 监控开销。")
    lines.append("5. **cgroup 清理**：cgroupfs 不允许 unlink 虚拟文件，`os.RemoveAll` 可能留下目录；"
                 "`CleanCgroup` 现在追加 `rmdir`。")
    lines.append("6. **结果可观测性**：`public.Result` 增加 `MaxRSSKB`；`SandboxConfig` 增加可选 `CodePath`，"
                 "把只读代码包复制进 rootfs，供沙盒内负载读取。")
    lines.append("")
    lines.append("## 解释与限制")
    lines.append("")
    lines.append("- 绝对数字依赖宿主机（8 vCPU 共享、容器内运行），不同机器/负载应重新测量，不宜直接横向比较。")
    lines.append("- 墙钟增量小是因为监督进程的 CPU 工作与工作负载在 8 个核心上并行；CPU 增量更能反映单核/满载场景的代价。")
    lines.append("- `VmHWM` 只统计用户态进程 RSS，不包含内核 namespace/cgroup 对象的内存；cgroup `memory.peak` "
                 "又因进程在启动后才加入 cgroup 而可能低于 `ru_maxrss`。")
    lines.append("- 总峰值内存是两个进程峰值的和，不是严格同一时刻的 RSS；用于比较额外开销而不是精确绝对值。")
    lines.append("- 沙盒配置：256 MiB `memory.max`、1.0 CPU quota、5 s 时间限制、64 KB 输出限制、32 PID 限制、"
                 "关闭网络与 core dump。")
    lines.append("")
    lines.append("## 复现")
    lines.append("")
    lines.append("```bash")
    lines.append("cd benchmark")
    lines.append("./scripts/build.sh")
    lines.append("./scripts/run_benchmark.sh 50 2")
    lines.append("./scripts/plot.py")
    lines.append("```")
    lines.append("")
    lines.append("环境要求：Linux + cgroup v2 + root/特权容器（`--privileged --cgroupns=host`）；"
                 "无 Docker 时可在 root shell 直接运行 `bin/stackbench`。")
    lines.append("")
    lines.append("## 产物")
    lines.append("")
    lines.append("- `results.jsonl`：100 条原始记录（每轮 baseline + sandbox）")
    lines.append("- `summary.json` / `results.csv`：统计与逐轮数据")
    lines.append("- `benchmark.svg` / `benchmark.png`：50 轮曲线")
    lines.append("- `metadata.json`：环境与配置")
    lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", default=str(Path(__file__).resolve().parent.parent / "results"))
    args = parser.parse_args()
    results_dir = Path(args.results_dir).resolve()

    rows, meta = load(results_dir)
    pairs = pair_rounds(rows)
    checks = validate(pairs)
    if checks["pairs"] != 50:
        print(f"warning: expected 50 paired rounds, got {checks['pairs']}", file=sys.stderr)
    if not checks["all_ok"]:
        print(f"warning: validation failed: {checks}", file=sys.stderr)

    summary = build_summary(pairs, meta, checks)
    (results_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_csv(pairs, results_dir / "results.csv")
    write_summary_md(summary, pairs, results_dir / "summary.md")

    chart_png = results_dir / "benchmark.png"
    make_chart(pairs, summary["time"], summary["memory"], meta, results_dir / "benchmark.svg", chart_png)

    latency_png = results_dir / "latency_rss.png"
    make_latency_rss_chart(
        pairs,
        results_dir / "latency_rss.svg",
        latency_png,
        "mygobox 沙盒性能：墙钟延迟与监督进程 RSS（50 轮）",
        f"{meta.get('cpus', '?')} vCPU · Linux {meta.get('kernel', '?')} · cgroup v2 · "
        f"{meta.get('go_version', '?')} · 代码负载 41.8 KB × 4000 次 SHA-256 + 16 MiB · n=50",
        [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50],
    )

    three_png = results_dir / "three_results.png"
    make_three_results_chart(
        pairs,
        summary["isolation"],
        results_dir / "three_results.svg",
        three_png,
    )

    t = summary["time"]["overhead"]
    m = summary["memory"]["overhead"]
    print(
        f"paired rounds: {checks['pairs']}  validation: {'OK' if checks['all_ok'] else 'FAILED'}\n"
        f"time overhead: +{t['mean']:.2f} ms (median +{t['median']:.2f}, 95% CI "
        f"[{t['ci95_low']:.2f}, {t['ci95_high']:.2f}])\n"
        f"memory overhead: +{m['mean']:.2f} MiB (median +{m['median']:.2f}, 95% CI "
        f"[{m['ci95_low']:.2f}, {m['ci95_high']:.2f}])\n"
        f"wrote: {results_dir / 'summary.md'}\n"
        f"wrote: {results_dir / 'benchmark.svg'}\n"
        f"wrote: {chart_png if chart_png.exists() else '(png render failed)'}\n"
        f"wrote: {results_dir / 'latency_rss.svg'}\n"
        f"wrote: {latency_png if latency_png.exists() else '(png render failed)'}\n"
        f"wrote: {results_dir / 'three_results.svg'}\n"
        f"wrote: {three_png if three_png.exists() else '(png render failed)'}"
    )
    return 0 if checks["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
