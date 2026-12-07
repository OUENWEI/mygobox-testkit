> 说明：本目录的 50 轮数据是早期负载/旧实现的历史结果。最新六项横评、纯 Go 对比和最终性能见仓库根目录的 [PERFORMANCE_REPORT.md](../docs/PERFORMANCE_REPORT.md)。

# mygobox Benchmark：50 轮沙盒额外开销

本目录是 `mygobox` 的端到端性能基准。目标是在**不改动工作负载行为**的前提下，比较：

- **基线（baseline）**：在容器内直接 `exec` 负载；
- **沙盒（sandbox）**：通过 `engine.RunSandbox` 执行同一个负载，启用 namespace、chroot、cgroup v2、Rlimit 和 OOM 监控。

负载只读取一份只读代码包，然后做固定量的 SHA-256 计算和 16 MiB 匿名内存访问；它不写文件、不联网。沙盒 rootfs 中只有可执行文件和只读的 `code.txt`。

## 结果速览（最终 50 轮）

| 指标 | 基线 | 沙盒 | 额外开销（均值） |
|---|---:|---:|---:|
| 墙钟时间 | 145.17 ms | 147.08 ms | **+1.91 ms（+1.3%）**，中位数 +3.74 ms |
| 总 CPU 时间 | 145.55 ms | 160.59 ms | **+15.04 ms（+10.3%）** |
| 总峰值内存 | 22.86 MiB | 26.30 MiB | **+3.43 MiB（+15.0%）** |
| 监督进程峰值 RSS | 3.46 MiB | 6.93 MiB | +3.46 MiB |
| 工作负载峰值 RSS | 19.40 MiB | 19.37 MiB | -0.03 MiB |

- **时间额外开销均值：+1.91 ms/轮**（中位数 +3.74 ms，95% CI [-2.44, 6.27]）。
- **内存额外开销均值：+3.43 MiB/轮**（中位数 +3.40 MiB，95% CI [3.37, 3.49]）。
- CPU 增量为 +15.04 ms，其中监督进程自身约 +16.77 ms；墙钟增量较小，是因为监督进程与负载在 8 vCPU 上并行。
- 墙钟均值的 95% CI 跨 0：共享宿主机的调度噪声（第 21 轮 +53 ms、第 38 轮 -38 ms）足以淹没几毫秒的延迟差；中位数 +3.74 ms 更稳健。50 轮中 35 轮沙盒更慢、15 轮更快，双侧符号检验 p≈0.0066，方向性仍显著。内存和 CPU 结果不受此影响。
- 所有 100 次运行均为 `Success`，50 对代码校验和一致，沙盒内 PID 均为 1 且 `/proc` 不可见。

![50 轮结果曲线](results/benchmark.png)

完整报告见 [results/summary.md](results/summary.md)，机器可读统计见 `results/summary.json`。

## 评测（OJ）场景补充

主基准的 145 ms 负载会把“固定启动”和“运行期监控”混在一起。为了回答“评测一个测试点，沙盒本身要花多少”，另跑了 **20 轮 1 s 空转探针**（`time.Sleep(1s)`，不做 CPU/内存工作）：

| 指标 | 基线 | 沙盒 | 额外开销 |
|---|---:|---:|---:|
| 墙钟时间 | 1002.44 ms | 1005.78 ms | **+3.34 ms** |
| 子进程 CPU（计给选手的时间） | 1.84 ms | 1.76 ms | **-0.08 ms** |
| 监督进程 CPU（沙盒自身） | 0.87 ms | 99.45 ms | **+98.58 ms** |
| 监督进程峰值 RSS（沙盒自身） | 3.48 MiB | 8.13 MiB | **+4.65 MiB** |
| 子进程峰值 RSS | 3.13 MiB | 5.67 MiB | +2.54 MiB |

- **判题时间公平**：`Result.TimeUsed` 是子进程 `wait4` CPU，不包含监督进程的 98.6 ms；按 CPU 时间判题不会被沙盒自身开销污染。
- **沙盒自身 CPU**：1 s 用例约 **+99 ms**，约等于每 1 ms 用例时长消耗 0.1 ms CPU；当前 1 ms OOM 轮询是主要来源。两点估算约为 **2.9 ms 固定 + 0.096 ms/ms 用例时长**（100 ms 用例约 12.5 ms，1 s 约 99 ms）。评测容量要按这个算，不能只看 145 ms 主负载的 +15 ms。
- **沙盒自身内存**：1 s 用例约 **+4.65 MiB RSS/并发沙盒**；145 ms 主负载约 +3.46 MiB。
- **延迟**：固定墙钟增量约 **+3.3 ms**（1 s 用例的 0.33%）。
- **内存计量注意**：短用例的 cgroup `memory.peak` 会明显低于 `ru_maxrss`（本次 0.46 MiB vs 5.67 MiB），因为进程在启动后才加入 cgroup；评测内存建议用 `MaxRSSKB`，或改为 exec 前入 cgroup。

详细报告见 [results/oj_probe/summary.md](results/oj_probe/summary.md)。

## 快速开始

```bash
cd benchmark

# 1) 构建静态二进制、生成只读代码包
./scripts/build.sh

# 2) 50 轮正式测量（2 轮预热/模式），并自动生成报告和曲线
./scripts/run_benchmark.sh 50 2

# 3) 只重新绘图/统计（不重新运行）
python3 scripts/plot.py --results-dir results

# 可选：单次公开 API 冒烟（3 秒看门狗）
./scripts/smoke_official.sh
```

环境要求：

- Linux + cgroup v2 + root 权限；
- 推荐 Docker：脚本用 `--privileged --cgroupns=host` 启动一个 scratch 容器。cgroup namespace 使用 host，才能在容器内创建带 CPU/内存控制器的子 cgroup；
- 构建需要 Go 1.27+（脚本会自动尝试 `$HOME/sdk/go1.27.4/bin/go`）；
- 绘图需要 Python 3；SVG 由纯 Python 生成，PNG 用本机 Chrome/Chromium 截图；没有 Chrome 时仍会输出 SVG；
- 没有 Docker、但当前 shell 是 root 且 `/sys/fs/cgroup` 可写时，可用 `sudo ./scripts/run_local.sh 50 2`。

## 方法

- **配对测量**：50 轮，每轮先/后各跑一次基线和沙盒，顺序逐轮交替，避免单调漂移。
- **独立监督进程**：每次测量都启动新的 `stackbench` 子进程；用 `/proc/self/status:VmHWM` 取监督进程峰值 RSS，避免高水位跨轮累积。
- **同一负载**：基线和沙盒使用同一个静态 workload 二进制、同一份 41 KB 代码包、同样的 4000 次 SHA-256 和 16 MiB 内存。
- **沙盒配置**：256 MiB `memory.max`、1.0 CPU quota、5 s 时间限制、64 KB 输出限制、32 PID 限制、关闭网络和 core dump。
- **内存口径**：
  - 监督进程峰值 = driver 的 `VmHWM`（只统计用户态 RSS）；
  - 工作负载峰值 = 子进程 `ru_maxrss`；
  - 总峰值 = 两者之和，是近似值；
  - 沙盒另有 cgroup `memory.peak`，因为进程启动后才加入 cgroup，通常低于 `ru_maxrss`（本轮 16.86 MiB）。
- **额外开销**：逐轮做差 `sandbox - baseline` 后再统计，均值、中位数、SD、95% CI、5%–95% 分位都写入报告。

## 校验

- 100 条记录全部 `verdict=Success`；
- 50 对代码 SHA-256 完全一致，代码字节数一致；
- 沙盒内 `os.Getpid() == 1`，`/proc/self/status` 不存在；
- 基线内 `/proc` 可见；
- 沙盒 cgroup `memory.peak` 可读；
- 每轮清理后无残留 `mygobox_bench_*` cgroup。

## 对主流程的修复

原始 `sandbox/` 代码存在阻塞性问题，经确认可以修改后，本次基准修复了：

1. **`RunSandbox` 死锁**：原来在 `cmd.Start()` 之后调用 `IORead`，而 `IORead` 内部调用 `cmd.StdoutPipe()`；Go 在进程启动后拒绝该调用，错误被丢弃，`ioDoneChan` 永不关闭。现在先建管道再启动，并对超时路径的 IO 等待加上 3 s 上限。
2. **输出限制单位**：`OutputLimitKB` 被当作字节传给 `IORead`，64 KB 实际变成 64 B，导致负载 JSON 被截断并误报 Output Limit Exceeded；现在乘 1024。
3. **内存限制单位**：`MemoryLimitMB` 被直接传给按 KB 解释的 `ram.MemoryLimit`，实际限制缩小 1024 倍；现在在调用处换算为 KB。
4. **OOM 监控路径**：`ram.MemoryOOM` 把 cgroup 目录当文件读，监控立即退出；现在读 `memory.events`，`cpu.MonitorCPUTime` 读 `cpu.stat`。这激活了 1 ms 轮询，也是监督进程 CPU 增量的重要来源。
5. **cgroup 清理**：`cg.CleanCgroup` 在 `os.RemoveAll` 后追加 `rmdir`，避免 cgroupfs 虚拟文件导致目录残留。
6. **可观测性与输入**：`public.Result` 增加 `MaxRSSKB`；`SandboxConfig` 增加可选 `CodePath`，把只读代码包复制到 rootfs 的 `/code.txt`，满足“沙盒内只读代码”的要求。

## 解释与限制

- **墙钟 vs CPU**：沙盒的监督工作（复制 2.8 MiB 二进制、cgroup/namespace 配置、1 ms OOM 轮询、清理）主要在另一个核心上与负载并行，所以墙钟平均只增加约 2 ms（中位数约 3.7 ms），但 CPU 消耗增加约 15 ms。在单核或高负载场景，延迟增量会更接近 CPU 增量。
- **时间均值的抖动**：宿主机是共享的 8 vCPU 容器，个别轮次出现 +53/-38 ms 的停顿；建议同时看均值、中位数和 95% CI。重复跑多次 50 轮时墙钟均值在约 1.9–5.7 ms 之间波动，中位数约 3.3–3.8 ms；内存均值稳定在约 3.4 MiB。
- **内存口径**：`VmHWM` 不含内核 namespace/cgroup 对象；总峰值是两个进程峰值的和，不是严格同一时刻的 RSS。要比较沙盒机制本身的开销，看“监督进程峰值 RSS”的 +3.46 MiB 更直接。
- **环境相关**：绝对数字依赖内核、容器运行时、CPU 频率和负载；换机器应重新跑，不宜直接横向比较。
- **OOM 监控开销**：当前实现每 1 ms 读一次 `memory.events`。如果追求更低 CPU 开销，可以改大轮询间隔，或改用 `cgroup.events`/内核通知；本次没有为此优化，因为基准要反映当前实现。

## 文件

```text
benchmark/
├── cmd/workload/        # 只读代码 + 固定 CPU/内存负载
├── cmd/stackbench/      # 50 轮编排、基线/沙盒测量、JSONL 输出
├── cmd/officialsmoke/   # 公开 API 单次冒烟
├── cmd/sleepwork/       # 1 s 空转 OJ 探针
├── scripts/build.sh     # Go 构建 + 生成代码包
├── scripts/run_benchmark.sh
├── scripts/run_local.sh
├── scripts/plot.py      # 统计、summary.md、SVG/PNG 曲线
├── scripts/oj_probe_summary.py
├── Dockerfile           # scratch + 静态二进制
├── data/code_bundle.txt # 生成的只读代码包
└── results/             # results.jsonl / summary.* / benchmark.* / latency_rss.* / three_results.* / oj_probe/
```

原始记录：`results/results.jsonl`（100 条）；宽表：`results/results.csv`；环境：`results/metadata.json`。
