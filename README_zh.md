**[English](README.md) | [简体中文](README_zh.md)**

# mygobox-testkit

[`mygobox`](https://github.com/OUENWEI/mygobox) 的数据附录和可复现证据。

这**不是通用测试框架或托管服务**，而是一个独立版本化的数据/可复现仓库。它的存在，是让核心仓库能够公开数据来源——benchmark 结果、对比矩阵、原始 JSONL、图表、历史测试和报告——而不用把 Docker、Python、第三方二进制或大体积夹具塞进核心库。

原始 JSONL 是事实来源；汇总和图表都由它生成。

## 相关项目

- [`mygobox`](https://github.com/OUENWEI/mygobox) — 核心沙盒库。
- [`mygobox-runner`](https://github.com/OUENWEI/mygobox-runner) — 官方高层 Go API。

- 核心库：[mygobox](https://github.com/OUENWEI/mygobox)
- 使用说明：[USAGE_zh.md](https://github.com/OUENWEI/mygobox/blob/master/USAGE_zh.md)
- 依赖 `github.com/OUENWEI/mygobox v0.3.0`。

## 数据里有什么

| 数据集 | 范围 |
|---|---|
| 最新六项对比 | mygobox + go-sandbox + isolate + nsjail + bare baseline |
| 纯 Go 子集 | mygobox + go-sandbox + baseline |
| 历史 50 轮微基准 | 旧 mygobox 构建，约 145 ms 负载 |
| OJ 1 s 空转探针 | 旧 mygobox 构建，20 轮 |
| 安全探针矩阵 | default / seccomp-only / legacy，20 项检查 |
| 原始结果 | 每轮 JSON + JSONL、图表、汇总 |

最新六项测试包含：启动 20 次、内存/CPU/I/O 各 10 次、吞吐 6 批（每批 20 个 noop）、限制响应 5 次。

## 最新六项对比

环境：8 vCPU、Linux 7.0、cgroup v2、特权容器、静态 Go 负载。本表只包含 cold per-run/daemonless 数据；go-judge warm-service 参照见 `docs/GO_JUDGE_REPORT.md`。启动/内存/CPU 为额外开销，吞吐/I/O 为吞吐量，限制响应为墙钟。

| 测试 | mygobox | go-sandbox | isolate | nsjail | bare baseline |
|---|---:|---:|---:|---:|---:|
| 启动额外开销 (ms) | 4.2 | 7.0 | 2.1 | 4.5 | 0 |
| 内存额外开销 (MiB) | 4.1 | 8.8 | 2.9 | 8.3 | 0 |
| CPU 额外开销，200 ms busy (ms) | 4.9 | 7.5 | 2.4 | 4.8 | 0 |
| 吞吐量 (noop/s) | 130.7 | 60.1 | 217.7 | 102.7 | 694.5 |
| I/O 读，32 MiB (MB/s) | 3116.2 | 2449.1 | 3883.6 | 1906.3 | 5368.6 |
| 1 s 限制响应 (ms) | 1004.6 | 1004.9 | 1042.2* | 1009.2 | — |

\* isolate 本轮出现 3 次约 1102 ms 的离群值，中位数约 1003 ms；表中是均值。

## 纯 Go 子集

| 测试 | mygobox | go-sandbox | baseline |
|---|---:|---:|---:|
| 启动额外开销 (ms) | 4.2 | 7.0 | 0 |
| 内存额外开销 (MiB) | 4.1 | 8.8 | 0 |
| CPU 额外开销 (ms) | 4.9 | 7.5 | 0 |
| 吞吐量 (noop/s) | 130.7 | 60.1 | 694.5 |
| I/O 读 (MB/s) | 3116.2 | 2449.1 | 5368.6 |
| 1 s 限制响应 (ms) | 1004.6 | 1004.9 | — |

- 汇总：[`benchmark/compare/results/purego_summary.md`](benchmark/compare/results/purego_summary.md)
- 图表：[`purego_lines.png`](benchmark/compare/results/purego_lines.png)、[`purego_bars.png`](benchmark/compare/results/purego_bars.png)

## 历史 50 轮微基准

这是早期构建 + 不同负载（约 145 ms），只作为历史上下文，不能和六项表直接比较。

| 指标 | 结果 |
|---|---:|
| 墙钟额外开销均值 | +1.91 ms |
| 墙钟额外开销中位数 | +3.74 ms |
| 95% CI | [-2.44, 6.27] ms |
| 内存额外开销 | +3.43 MiB |
| CPU 额外开销 | +15.04 ms |
| 沙盒更慢的轮次 | 35 / 50（符号检验 p≈0.0066） |

- 汇总：[`benchmark/results/summary.md`](benchmark/results/summary.md)
- 原始：[`benchmark/results/results.jsonl`](benchmark/results/results.jsonl)
- 图：[`benchmark/results/benchmark.png`](benchmark/results/benchmark.png)

## 历史 OJ 1 s 探针

20 轮 1 s 空转/ sleep 负载，旧构建：

| 指标 | 结果 |
|---|---:|
| 墙钟额外开销 | +3.34 ms |
| 子进程 CPU（计给选手） | -0.08 ms |
| 监督进程 CPU | +98.58 ms / 1 s |
| 监督进程 RSS | +4.65 MiB |

- 汇总：[`benchmark/results/oj_probe/summary.md`](benchmark/results/oj_probe/summary.md)

## 安全探针数据

三种模式都记录。这张表是数据，不是安全认证。

| 检查 | default | seccomp-only | legacy |
|---|---|---|---|
| seccomp mode | 2 | 2 | 0 |
| 有效 capability | `0x0` | `0x0` | `0x0` |
| 沙盒 rootfs 写 | DENIED | ALLOWED | ALLOWED |
| mount / unshare / chroot | DENIED | DENIED | DENIED |
| 宿主 `/etc`、`/proc`、`/sys`、`/dev/mem` | 不可见 | 不可见 | 不可见 |
| 外网 TCP | 不可达 | 不可达 | 不可达 |
| loopback listen | 允许 | 允许 | 允许 |

- 矩阵：[`benchmark/security/results/security_matrix.md`](benchmark/security/results/security_matrix.md)
- 原始 JSON：[`benchmark/security/results/`](benchmark/security/results/)
- 完整报告：[`docs/SECURITY_REPORT.md`](docs/SECURITY_REPORT.md)

## 数据文件

| 路径 | 内容 |
|---|---|
| `benchmark/compare/results/results.json` | 最新六项原始数据 |
| `benchmark/compare/results/results.jsonl` | 每次测量的逐行结果 |
| `benchmark/compare/results/summary.md` | 全系统汇总 |
| `benchmark/compare/results/comparison_lines.png` | 逐轮折线图 |
| `benchmark/compare/results/comparison_bars.png` | 均值柱状图 |
| `benchmark/compare/results/purego_lines.png` | 纯 Go 折线图 |
| `benchmark/compare/results/purego_bars.png` | 纯 Go 柱状图 |
| `benchmark/results/` | 历史 50 轮 / OJ 探针 |
| `benchmark/security/results/` | 安全探针 JSON 和矩阵 |
| `docs/PERFORMANCE_REPORT.md` | 完整性能报告 |
| `docs/SECURITY_REPORT.md` | 完整安全报告 |
| `docs/GO_JUDGE_REPORT.md` | 修补后的 go-judge fallback 测试报告 |
| `benchmark/compare/ENVIRONMENT.md` | 一致的 benchmark 环境 |
| `benchmark/verify_results.py` | 仅依赖标准库的校验脚本 |

## 构建与运行

要求：Go 1.27.4、Docker、Python 3 + matplotlib；跨沙盒对比还需要预构建的 `isolate`/`nsjail`/`runprog` 二进制。外部源码 clone 不随仓库提供。

```bash
# 在 mygobox-testkit 仓库根目录
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/mygoboxrun ./benchmark/compare/cmd/mygoboxrun
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/workload ./benchmark/compare/cmd/workload
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/securityprobe ./benchmark/security/probe
GOTOOLCHAIN=local CGO_ENABLED=0 go build \
  -o benchmark/compare/bin/securityrun ./benchmark/security/runner

# seccomp-exec 属于核心模块。
# 在 mygobox 源码目录构建后复制到 benchmark/compare/bin/。

cd benchmark/compare
./run_compare.sh
python3 plot_purego.py
python3 summarize_compare.py

cd ../security
./run_security.sh
```

## 范围与注意事项

- 单请求、串行测量，共享 8 vCPU 宿主。
- 绝对数字会随宿主负载波动；内存/CPU 比墙钟更稳定。
- I/O 是 32 MiB 读取；mygobox 使用只读 bind mount。
- 本环境无法运行 stock go-judge；仓库包含明确标注的 fallback 数据和报告。
- 安全表是特定时间的探针矩阵，不是认证。
- 本仓库依赖已发布的核心模块，独立版本化。

## License

MIT，见 [LICENSE](LICENSE)。

## 致谢

本数据附录依赖：

- [Go](https://go.dev/) 及其标准库（BSD-3-Clause）。
- [elastic/go-seccomp-bpf](https://github.com/elastic/go-seccomp-bpf)（Apache-2.0）。
- [golang.org/x/sys](https://pkg.go.dev/golang.org/x/sys) 与 [golang.org/x/net](https://pkg.go.dev/golang.org/x/net)（BSD-3-Clause）。
- [Moby/Docker default seccomp profile](https://github.com/moby/profiles)（Apache-2.0）。
- [Docker](https://www.docker.com/)、[Python](https://www.python.org/) 与
  [matplotlib](https://matplotlib.org/)，用于 benchmark harness 和图表。

对比测试还依赖
[go-sandbox](https://github.com/criyle/go-sandbox)、
[go-judge](https://github.com/criyle/go-judge)、
[isolate](https://github.com/ioi/isolate) 和
[nsjail](https://github.com/google/nsjail) 的维护者与发布版本。它们是对比对象，
不是随包依赖；对比中的错误由本项目负责。

感谢所有为本项目提供依赖、工具和参考工作的维护者与贡献者。

