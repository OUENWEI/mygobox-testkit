#!/usr/bin/env python3
"""Draw the six line charts and six grouped bar charts for the sandbox comparison."""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
from plot import Panel, SVG, draw_series, nice_ticks, render_png  # noqa: E402

OUT = HERE / "results"
COLORS = {
    "mygobox": "#F58518",
    "go-sandbox": "#4C78A8",
    "isolate": "#2E7D32",
    "nsjail": "#7B61FF",
    "baseline": "#9CA3AF",
    "go-judge": "#E45756",
}
SYSTEMS = ["mygobox", "go-sandbox", "isolate", "nsjail"]
BASELINE = "baseline"
TITLES = {
    "startup": ("① 启动额外开销", "毫秒", "ms"),
    "memory": ("② 内存额外开销", "MiB", "MiB"),
    "cpu": ("③ CPU 额外开销", "毫秒", "ms"),
    "throughput": ("④ 吞吐量", "次/秒", "runs/s"),
    "io": ("⑤ I/O 读吞吐", "MB/s", "MB/s"),
    "limit": ("⑥ 资源限制响应时间", "毫秒", "ms"),
}
ORDER = ["startup", "memory", "cpu", "throughput", "io", "limit"]


def load() -> dict:
    return json.loads((OUT / "results.json").read_text())


def runs_of(data: dict, test: str, system: str) -> list[dict]:
    return sorted([r for r in data["runs"] if r["test"] == test and r["system"] == system],
                  key=lambda r: r["rep"])


def metric(test: str, r: dict, base: dict | None) -> float:
    if test == "startup":
        return r["wall_ms"] - base["wall_ms"]
    if test == "memory":
        return r["rss_peak_kb"] / 1024.0 - base["rss_peak_kb"] / 1024.0
    if test == "cpu":
        return r["cpu_us"] / 1000.0 - base["cpu_us"] / 1000.0
    if test == "throughput":
        return r["runs_per_sec"]
    if test == "io":
        return 32.0 * 1000.0 / r["wall_ms"] if r["wall_ms"] > 0 else 0.0
    if test == "limit":
        return r["wall_ms"]
    raise ValueError(test)


def baseline_means(data: dict) -> dict[str, float]:
    out = {}
    for test in ("startup", "memory", "cpu", "throughput", "io"):
        rs = runs_of(data, test, BASELINE)
        if not rs:
            continue
        key = {"startup": "wall_ms", "memory": "rss_peak_kb", "cpu": "cpu_us",
               "throughput": "runs_per_sec", "io": "wall_ms"}[test]
        out[test] = statistics.mean(r[key] for r in rs)
    return out


def series_for(data: dict, test: str) -> tuple[list[int], dict[str, list[float]], list[int]]:
    bm = baseline_means(data)
    series: dict[str, list[float]] = {}
    n = 0
    for system in SYSTEMS:
        rs = runs_of(data, test, system)
        if not rs:
            continue
        n = max(n, len(rs))
        values = []
        for i, r in enumerate(rs):
            if test in ("startup", "memory", "cpu"):
                br = runs_of(data, test, BASELINE)
                base = br[i]
                values.append(metric(test, r, base))
            else:
                values.append(metric(test, r, None))
        series[system] = values
    if test in ("throughput", "io"):
        rs = runs_of(data, test, BASELINE)
        if rs:
            n = max(n, len(rs))
            series[BASELINE] = [metric(test, r, None) for r in rs]
    return list(range(1, n + 1)), series, []


def bars_for(data: dict, test: str) -> tuple[list[str], list[float]]:
    systems = list(SYSTEMS)
    if test in ("throughput", "io"):
        systems.append(BASELINE)
    values = []
    for system in systems:
        _, series, _ = series_for(data, test)
        vals = series.get(system, [])
        values.append(statistics.mean(vals) if vals else 0.0)
    return systems, values


def x_ticks_for(n: int) -> list[int]:
    if n <= 6:
        return list(range(1, n + 1))
    if n <= 10:
        return [1, 5, 10]
    return [1, 5, 10, 15, 20]


def draw_line_panel(svg: SVG, test: str, x: float, y: float, w: float, h: float,
                    rounds: list[int], series: dict[str, list[float]], x_max: int) -> None:
    title, ylabel, unit = TITLES[test]
    subtitle = {
        "startup": "沙盒 − 基线；越低越好",
        "memory": "进程树峰值 RSS（含监督进程）− 基线；越低越好",
        "cpu": "cgroup CPU 增量 − 基线；越低越好",
        "throughput": "每秒完成的 noop 次数；越高越好",
        "io": "读取 32 MiB 的吞吐量；越高越好",
        "limit": "1 s CPU/real 限制下的返回时间；越低越好",
    }[test] + f" · {unit}"
    p = Panel(svg, x, y, w, h, title, subtitle, "轮次" if test != "throughput" else "批次", x_max=x_max)
    all_values = [v for vals in series.values() for v in vals]
    if test in ("startup", "memory", "cpu"):
        all_values += [0.0]
    lo = min(all_values)
    hi = max(all_values)
    span = max(hi - lo, 1e-6)
    pad = max(0.05 * span, 0.5 if unit in ("ms", "MiB") else 0.5)
    lo -= pad
    hi += pad
    ydec = 0 if span >= 20 else (1 if span >= 2 else 2)
    p.axes(lo, hi, ydec, x_ticks_for(x_max), target=5)
    if test in ("startup", "memory", "cpu"):
        svg.line(p.left, p.sy(0, lo, hi), p.right, p.sy(0, lo, hi), "#9CA3AF", 1, dash="4 4")
    for order, system in enumerate(SYSTEMS + [BASELINE]):
        vals = series.get(system)
        if not vals:
            continue
        color = COLORS[system]
        width = 1.6 if system == BASELINE else 2.2
        draw_series(p, rounds, vals, lo, hi, color, width, markers=False)


def draw_bar_panel(svg: SVG, test: str, x: float, y: float, w: float, h: float,
                   systems: list[str], values: list[float]) -> None:
    title, ylabel, unit = TITLES[test]
    subtitle = ("均值；越高越好" if test in ("throughput", "io") else "均值；越低越好") + f" · {unit}"
    p = Panel(svg, x, y, w, h, title, subtitle, None, x_max=len(systems))
    hi = max(values + [0.1])
    ticks = nice_ticks(0, hi * 1.18, 5)
    hi = max(ticks)
    for t in ticks:
        py = p.sy(t, 0, hi)
        p.svg.line(p.left, py, p.right, py, "#E5E7EB", 1)
        p.svg.text(p.left - 10, py + 4, f"{t:.0f}", 11, "#6B7280", anchor="end")
    p.svg.line(p.left, p.top, p.left, p.bottom, "#9CA3AF", 1)
    p.svg.line(p.left, p.bottom, p.right, p.bottom, "#9CA3AF", 1)
    n = len(systems)
    slot = p.plot_w / n
    bw = slot * 0.58
    for i, (system, value) in enumerate(zip(systems, values)):
        cx = p.left + slot * (i + 0.5)
        bar = p.sy(value, 0, hi)
        color = COLORS.get(system, "#888")
        p.svg.rect(cx - bw / 2, bar, bw, p.bottom - bar, color, "none", 1, 3)
        p.svg.text(cx, bar - 6, f"{value:.1f}", 10.5, "#374151", anchor="middle")
        label = "baseline" if system == BASELINE else system
        p.svg.text(cx, p.bottom + 20, label, 10.5, "#6B7280", anchor="middle", rotate=-20)


def draw_lines(data: dict, out_svg: Path, out_png: Path) -> None:
    width, height = 1800, 1250
    svg = SVG(width, height)
    if len(SYSTEMS) == 2:
        title = "纯 Go 轻量沙盒对比：六项测试的逐轮结果"
        sub = "mygobox / go-sandbox / bare baseline；isolate、nsjail 非纯 Go，不纳入"
    else:
        title = "沙盒横向对比：六项测试的逐轮结果"
        sub = "mygobox / go-sandbox / isolate / nsjail；go-judge 初始化失败，未纳入"
    svg.text(52, 42, title, 27, "#1F2937", weight="700")
    svg.text(52, 70, sub, 13, "#4B5563")
    lx, ly = 52, 100
    for system in SYSTEMS + [BASELINE]:
        svg.line(lx, ly, lx + 24, ly, COLORS[system], 2.5)
        svg.text(lx + 32, ly + 4, system, 11.5, "#6B7280")
        lx += 145
    margin_l, margin_r, top, bottom, gap_x, gap_y = 52, 38, 132, 56, 40, 52
    pw = (width - margin_l - margin_r - gap_x * 2) / 3
    ph = (height - top - bottom - gap_y) / 2
    for idx, test in enumerate(ORDER):
        r, c = divmod(idx, 3)
        rounds, series, _ = series_for(data, test)
        x = margin_l + c * (pw + gap_x)
        y = top + r * (ph + gap_y)
        draw_line_panel(svg, test, x, y, pw, ph, rounds, series, len(rounds))
    footer = ("2 个纯 Go 系统 + bare baseline · " if len(SYSTEMS) == 2 else "4 系统 + bare baseline · ")
    footer += ("8 vCPU · cgroup v2 · 启动 20 次、内存/CPU/I/O 各 10 次、吞吐 6×20、限制 5 次 · "
               "I/O 为读取 32 MiB")
    if len(SYSTEMS) == 2:
        footer += " · go-judge 容器 init 不可用，未纳入"
    else:
        footer += " · go-judge 无数据"
    svg.text(52, height - 18, footer, 10.5, "#6B7280")
    render_png(svg.close(), out_svg, out_png, width, height)


def draw_bars(data: dict, out_svg: Path, out_png: Path) -> None:
    width, height = 1800, 1100
    svg = SVG(width, height)
    if len(SYSTEMS) == 2:
        title = "纯 Go 轻量沙盒对比：六项测试均值"
        sub = "启动/内存/CPU 为相对 bare baseline 的额外开销；吞吐/I/O 越高越好；限制响应越低越好"
    else:
        title = "沙盒横向对比：六项测试均值"
        sub = "启动/内存/CPU 为相对 bare baseline 的额外开销；吞吐/I/O 越高越好；限制响应越低越好"
    svg.text(52, 42, title, 27, "#1F2937", weight="700")
    svg.text(52, 70, sub, 13, "#4B5563")
    lx, ly = 52, 100
    for system in SYSTEMS + [BASELINE]:
        svg.rect(lx, ly - 8, 20, 14, COLORS[system], "none", 1, 3)
        svg.text(lx + 28, ly + 4, system, 11.5, "#6B7280")
        lx += 145
    margin_l, margin_r, top, bottom, gap_x, gap_y = 52, 38, 132, 56, 40, 52
    pw = (width - margin_l - margin_r - gap_x * 2) / 3
    ph = (height - top - bottom - gap_y) / 2
    for idx, test in enumerate(ORDER):
        r, c = divmod(idx, 3)
        systems, values = bars_for(data, test)
        x = margin_l + c * (pw + gap_x)
        y = top + r * (ph + gap_y)
        draw_bar_panel(svg, test, x, y, pw, ph, systems, values)
    if len(SYSTEMS) == 2:
        foot = ("均值 · 2 个纯 Go 系统 + bare baseline · "
                "I/O 为读取 32 MiB（mygobox 为只读 bind mount） · go-judge 容器 init 不可用")
    else:
        foot = ("均值 · 4 系统 + bare baseline · go-judge 因容器 init socket 失败无数据 · "
                "I/O 为读取 32 MiB（mygobox 为只读 bind mount）")
    svg.text(52, height - 18, foot, 10.5, "#6B7280")
    render_png(svg.close(), out_svg, out_png, width, height)


def main() -> int:
    data = load()
    draw_lines(data, OUT / "comparison_lines.svg", OUT / "comparison_lines.png")
    draw_bars(data, OUT / "comparison_bars.svg", OUT / "comparison_bars.png")
    print("wrote", OUT / "comparison_lines.png")
    print("wrote", OUT / "comparison_bars.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
