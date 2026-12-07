**[English](README.md) | [简体中文](README_zh.md)**

# mygobox-testkit

Data appendix and reproducible evidence for [`mygobox`](https://github.com/OUENWEI/mygobox).

This is **not a general-purpose testing framework or hosted service**. It is an
independently versioned data/reproducibility repository. It exists so the core
repository can publish the data behind its claims — benchmark results, comparison matrices, raw JSONL, charts, historical
runs, and reports — without putting Docker, Python, third-party binaries, or
large fixtures into the core library.

The raw JSONL is the source of truth; the summaries and charts are derived from
it.

## Related projects

- [`mygobox`](https://github.com/OUENWEI/mygobox) — core sandbox library.
- [`mygobox-runner`](https://github.com/OUENWEI/mygobox-runner) — official high-level Go API.

- Core library: [mygobox](https://github.com/OUENWEI/mygobox)
- Usage guide: [USAGE.md](https://github.com/OUENWEI/mygobox/blob/master/USAGE.md)
- The module depends on `github.com/OUENWEI/mygobox v0.3.0`.

## What is in the data

| Dataset | Scope |
|---|---|
| Latest six-test comparison | mygobox + go-sandbox + isolate + nsjail + bare baseline |
| Pure-Go subset | mygobox + go-sandbox + baseline |
| Historical 50-round microbenchmark | old mygobox build, 145 ms workload |
| OJ 1 s idle probe | old mygobox build, 20 runs |
| Security probe matrix | default / seccomp-only / legacy, 20 checks |
| Raw results | JSON + JSONL per run, charts, summaries |

The latest six-test run uses 20 startup reps, 10 memory/CPU/I/O reps, 6
throughput batches of 20 noops, and 5 limit-response reps.

## Latest six-test comparison

Environment: 8 vCPU, Linux 7.0, cgroup v2, privileged container, static Go
workload. This table is cold per-run/daemonless only; the go-judge warm-service
reference is in `docs/GO_JUDGE_REPORT.md`. Lower is better for startup, memory,
CPU, and limit response; higher is better for throughput and I/O.

| Test | mygobox | go-sandbox | isolate | nsjail | bare baseline |
|---|---:|---:|---:|---:|---:|
| Startup overhead (ms) | 4.2 | 7.0 | 2.1 | 4.5 | 0 |
| Extra memory (MiB) | 4.1 | 8.8 | 2.9 | 8.3 | 0 |
| Extra CPU, 200 ms busy (ms) | 4.9 | 7.5 | 2.4 | 4.8 | 0 |
| Throughput (noop/s) | 130.7 | 60.1 | 217.7 | 102.7 | 694.5 |
| I/O read, 32 MiB (MB/s) | 3116.2 | 2449.1 | 3883.6 | 1906.3 | 5368.6 |
| 1 s limit response (ms) | 1004.6 | 1004.9 | 1042.2* | 1009.2 | — |

\* isolate had three ~1102 ms outliers in this run; its median was about
1003 ms. The table reports the mean.

## Pure-Go subset

| Test | mygobox | go-sandbox | baseline |
|---|---:|---:|---:|
| Startup overhead (ms) | 4.2 | 7.0 | 0 |
| Extra memory (MiB) | 4.1 | 8.8 | 0 |
| Extra CPU (ms) | 4.9 | 7.5 | 0 |
| Throughput (noop/s) | 130.7 | 60.1 | 694.5 |
| I/O read (MB/s) | 3116.2 | 2449.1 | 5368.6 |
| 1 s limit response (ms) | 1004.6 | 1004.9 | — |

- Raw summary: [`benchmark/compare/results/purego_summary.md`](benchmark/compare/results/purego_summary.md)
- Charts: [`purego_lines.png`](benchmark/compare/results/purego_lines.png), [`purego_bars.png`](benchmark/compare/results/purego_bars.png)

## Historical 50-round microbenchmark

This is an earlier build and a different workload (about 145 ms), so it is
historical context, not directly comparable with the six-test table.

| Metric | Result |
|---|---:|
| Wall-time overhead, mean | +1.91 ms |
| Wall-time overhead, median | +3.74 ms |
| 95% CI | [-2.44, 6.27] ms |
| Extra memory | +3.43 MiB |
| Extra CPU | +15.04 ms |
| Rounds where sandbox was slower | 35 / 50 (sign test p≈0.0066) |

- Summary: [`benchmark/results/summary.md`](benchmark/results/summary.md)
- Raw: [`benchmark/results/results.jsonl`](benchmark/results/results.jsonl)
- Chart: [`benchmark/results/benchmark.png`](benchmark/results/benchmark.png)

## Historical OJ 1 s probe

20 runs of a 1 s idle/sleep workload, old build:

| Metric | Result |
|---|---:|
| Wall-time overhead | +3.34 ms |
| Child CPU (charged to the workload) | -0.08 ms |
| Supervisor CPU | +98.58 ms / 1 s |
| Supervisor RSS | +4.65 MiB |

- Summary: [`benchmark/results/oj_probe/summary.md`](benchmark/results/oj_probe/summary.md)

## Security probe data

Three modes are recorded. This table is data, not a security certification.

| Check | default | seccomp-only | legacy |
|---|---|---|---|
| seccomp mode | 2 | 2 | 0 |
| effective capabilities | `0x0` | `0x0` | `0x0` |
| sandbox rootfs write | DENIED | ALLOWED | ALLOWED |
| mount / unshare / chroot | DENIED | DENIED | DENIED |
| host `/etc`, `/proc`, `/sys`, `/dev/mem` | not visible | not visible | not visible |
| external TCP | unreachable | unreachable | unreachable |
| loopback listen | allowed | allowed | allowed |

- Matrix: [`benchmark/security/results/security_matrix.md`](benchmark/security/results/security_matrix.md)
- Raw JSON: [`benchmark/security/results/`](benchmark/security/results/)
- Narrative: [`docs/SECURITY_REPORT.md`](docs/SECURITY_REPORT.md)

## Data files

| Path | Contents |
|---|---|
| `benchmark/compare/results/results.json` | latest six-test raw data |
| `benchmark/compare/results/results.jsonl` | one row per measured run |
| `benchmark/compare/results/summary.md` | all-system summary |
| `benchmark/compare/results/comparison_lines.png` | per-round line chart |
| `benchmark/compare/results/comparison_bars.png` | mean bar chart |
| `benchmark/compare/results/purego_lines.png` | pure-Go line chart |
| `benchmark/compare/results/purego_bars.png` | pure-Go bar chart |
| `benchmark/results/` | historical 50-round and OJ probe |
| `benchmark/security/results/` | security probe JSON and matrix |
| `docs/PERFORMANCE_REPORT.md` | full performance narrative |
| `docs/SECURITY_REPORT.md` | full security narrative |
| `docs/GO_JUDGE_REPORT.md` | patched go-judge fallback benchmark |
| `benchmark/compare/ENVIRONMENT.md` | consistent benchmark environment |
| `benchmark/verify_results.py` | standard-library verification script |

## Build and run

Requirements: Go 1.27.4, Docker, Python 3 + matplotlib, and prebuilt
`isolate`/`nsjail`/`runprog` binaries for the cross-sandbox comparison. The
external source clones are not vendored.

```bash
# from the mygobox-testkit repository root
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/mygoboxrun ./benchmark/compare/cmd/mygoboxrun
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/workload ./benchmark/compare/cmd/workload
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/securityprobe ./benchmark/security/probe
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/securityrun ./benchmark/security/runner

# seccomp-exec belongs to the core module.
# Build it from a mygobox checkout, then copy it into benchmark/compare/bin/.

cd benchmark/compare
./run_compare.sh
python3 plot_purego.py
python3 summarize_compare.py

cd ../security
./run_security.sh
```

## Scope and caveats

- Single-request, serial measurements on a shared 8 vCPU host.
- Absolute numbers vary with host load; memory/CPU are more stable than wall time.
- I/O is a 32 MiB read; mygobox uses a read-only bind mount.
- `go-judge` stock data is unavailable in this environment; the repository
  includes a clearly labeled fallback-mode dataset and report.
- The security table is a point-in-time probe matrix, not a certification.
- This repository depends on the released core module; it is independently versioned.

## License

MIT. See [LICENSE](LICENSE).

## Acknowledgements

This data appendix relies on:

- [Go](https://go.dev/) and its standard library (BSD-3-Clause).
- [elastic/go-seccomp-bpf](https://github.com/elastic/go-seccomp-bpf) (Apache-2.0).
- [golang.org/x/sys](https://pkg.go.dev/golang.org/x/sys) and [golang.org/x/net](https://pkg.go.dev/golang.org/x/net) (BSD-3-Clause).
- [Moby/Docker default seccomp profile](https://github.com/moby/profiles) (Apache-2.0).
- [Docker](https://www.docker.com/), [Python](https://www.python.org/), and
  [matplotlib](https://matplotlib.org/) for the benchmark harness and charts.

The comparison also depends on the maintainers and releases of
[go-sandbox](https://github.com/criyle/go-sandbox),
[go-judge](https://github.com/criyle/go-judge),
[isolate](https://github.com/ioi/isolate), and
[nsjail](https://github.com/google/nsjail). They are comparison targets, not
vendored dependencies. Any mistakes in the comparison are ours.

Thanks to all maintainers and contributors whose work this data builds on.

