# mygobox 沙盒性能基准（50 轮）

生成时间：2026-12-06T08:47:25+00:00  
环境：8 vCPU · Linux 7.0.0-44-generic · cgroup v2 · go1.27.4

## 结论

- **时间额外开销**：每轮平均 **+1.91 ms**（中位数 +3.74 ms，95% CI [-2.44, 6.27]），相对基线 145.17 ms 增加 **1.3%**。
- **内存额外开销**：每轮平均 **+3.43 MiB**（中位数 +3.40 MiB，95% CI [3.37, 3.49]），相对基线总峰值 22.86 MiB 增加 **15.0%**。
- **CPU 额外开销**：每轮平均 **+15.04 ms**（中位数 +15.80 ms），其中监督进程 CPU 增加 **+16.77 ms**。
- 时间开销受宿主机调度抖动影响：本轮最大偏差出现在第 21 轮、38 轮；均值对离群敏感，建议同时看中位数与 95% CI。
- 50 轮中 35 轮沙盒更慢、15 轮更快；双侧符号检验 p≈0.0066，墙钟增量方向仍显著。
- 注意：墙钟额外开销的 95% CI 跨 0，说明在共享 vCPU 主机上，数毫秒级的墙钟增量会被调度噪声部分淹没；内存和 CPU 的结果不受此影响。

![50 轮结果曲线](benchmark.png)

![墙钟延迟与监督进程 RSS](latency_rss.png)

## 主要结果

### 时间

| 指标 | 基线 | 沙盒 | 额外开销（均值 ± SD） |
|---|---:|---:|---:|
| 墙钟时间 | 145.17 ± 14.78 ms | 147.08 ± 13.91 ms | +1.91 ± 15.32 ms |
| 总 CPU 时间 | 145.55 ± 13.47 ms | 160.59 ± 15.14 ms | +15.04 ± 15.21 ms |
| 监督进程 CPU | 0.86 ± 0.16 ms | 17.64 ± 2.90 ms | +16.77 ± 2.87 ms |

> 墙钟时间包含工作负载本身（约 130–140 ms）、沙盒编排、cgroup/namespace/chroot 与清理。监督进程 CPU 与工作负载在不同核心上并行，因此墙钟增量（约 1.9 ms）远小于 CPU 增量（约 15.0 ms）。

### 内存

| 指标 | 基线 | 沙盒 | 额外开销（均值 ± SD） |
|---|---:|---:|---:|
| 监督进程峰值 RSS | 3.46 ± 0.06 MiB | 6.93 ± 0.12 MiB | +3.46 ± 0.14 MiB |
| 工作负载峰值 RSS | 19.40 ± 0.13 MiB | 19.37 ± 0.09 MiB | -0.03 ± 0.17 MiB |
| 总峰值内存（近似） | 22.86 ± 0.14 MiB | 26.30 ± 0.16 MiB | +3.43 ± 0.22 MiB |
| 沙盒 cgroup memory.peak | — | 16.80 ± 0.20 MiB | — |

> 总峰值内存按“监督进程 VmHWM + 子进程 ru_maxrss”计算，是同一轮两个进程峰值之和的近似值；沙盒多出的约 3.4 MiB 主要来自 `RunSandbox` 把 2.8 MiB 工作负载读入内存并写入 rootfs、以及 Go 运行时/IO/cgroup 监控对象。

### 额外开销的稳健统计

| 指标 | 均值 | 中位数 | SD | 95% CI | 5%–95% 分位 | 相对基线 |
|---|---:|---:|---:|---:|---:|---:|
| 墙钟时间 (ms) | +1.91 | +3.74 | 15.32 | [-2.44, 6.27] | [-24.03, 22.39] | 1.3% |
| 总 CPU (ms) | +15.04 | +15.80 | 15.21 | [10.72, 19.36] | [-8.66, 36.63] | 10.3% |
| 总峰值内存 (MiB) | +3.43 | +3.40 | 0.22 | [3.37, 3.49] | [3.11, 3.76] | 15.0% |

## 测量方法

- **负载**：同一个静态 Go 二进制读取只读代码包（约 41 KB，沙盒内为 `/code.txt`），执行 4000 轮 SHA-256，再分配并触碰 16 MiB 匿名内存；不写文件、不联网。
- **基线**：在同一个特权容器内直接 `exec` 该负载，记录墙钟、`getrusage` CPU 与 `ru_maxrss`。
- **沙盒**：调用修复后的 `engine.RunSandbox`，启用 PID/UTS/IPC/MNT/NET namespace、chroot、cgroup v2 CPU/内存/PID 限制、Rlimit，以及 1 ms OOM 监控；记录同样的指标。
- **轮次**：预热 2 轮/模式（丢弃），正式 50 轮；基线/沙盒顺序逐轮交替；每轮使用全新监督进程，因此 `VmHWM` 是本轮监督进程的独立峰值，而不是累计值。
- **内存口径**：监督进程峰值 = 驱动进程的 `/proc/self/status:VmHWM`；负载峰值 = 子进程 `ru_maxrss`；总峰值 = 两者之和（近似）。
- **额外开销**：逐轮配对做差后统计，避免把全局时间漂移混入。

## 校验

| 校验项 | 结果 |
|---|---|
| 100 次运行 verdict 均为 Success | ✅ |
| 50 对代码 SHA-256 校验和一致 | ✅ |
| 基线与沙盒读取的代码字节数一致 | ✅ |
| 沙盒内进程 PID 均为 1（PID namespace 生效） | ✅ |
| 沙盒内 /proc 不可见（chroot/mount namespace 生效） | ✅ |
| 基线 /proc 可见 | ✅ |
| 沙盒 cgroup memory.peak 可读 | ✅ |
| 监督进程 VmHWM 可读 | ✅ |

## 本次对主流程的修复

基准测试暴露并修复了以下会阻塞或影响结果的问题（原始 `sandbox/` 代码由另一个 AI 编写，经确认后允许修改）：

1. **启动顺序死锁**：`RunSandbox` 原先在 `cmd.Start()` 之后调用 `iocontrol.IORead`，而 `IORead` 内部调用 `cmd.StdoutPipe()`；Go 的 `os/exec` 在进程启动后拒绝该调用。错误被丢弃，`ioDoneChan` 永不关闭，超时分支永久阻塞。现在先建管道再启动进程，并增加有界 IO 等待。
2. **输出限制单位**：`OutputLimitKB` 直接作为字节数传给 `IORead`，64 KB 实际变成 64 B，负载 JSON 被截断并误报 Output Limit Exceeded。现在乘以 1024。
3. **内存限制单位**：`MemoryLimitMB` 直接传给按 KB 解释的 `ram.MemoryLimit`，实际限制缩小 1024 倍。现在在调用处换算为 KB。
4. **OOM 监控路径**：`ram.MemoryOOM` 把 cgroup 目录当作文件读取，监控立即退出；现在读取 `memory.events`（`cpu.MonitorCPUTime` 同样改为 `cpu.stat`）。监督进程 CPU 增量约 16 ms/轮，其中包含每 1 ms 轮询 cgroup 文件的 OOM 监控开销。
5. **cgroup 清理**：cgroupfs 不允许 unlink 虚拟文件，`os.RemoveAll` 可能留下目录；`CleanCgroup` 现在追加 `rmdir`。
6. **结果可观测性**：`public.Result` 增加 `MaxRSSKB`；`SandboxConfig` 增加可选 `CodePath`，把只读代码包复制进 rootfs，供沙盒内负载读取。

## 解释与限制

- 绝对数字依赖宿主机（8 vCPU 共享、容器内运行），不同机器/负载应重新测量，不宜直接横向比较。
- 墙钟增量小是因为监督进程的 CPU 工作与工作负载在 8 个核心上并行；CPU 增量更能反映单核/满载场景的代价。
- `VmHWM` 只统计用户态进程 RSS，不包含内核 namespace/cgroup 对象的内存；cgroup `memory.peak` 又因进程在启动后才加入 cgroup 而可能低于 `ru_maxrss`。
- 总峰值内存是两个进程峰值的和，不是严格同一时刻的 RSS；用于比较额外开销而不是精确绝对值。
- 沙盒配置：256 MiB `memory.max`、1.0 CPU quota、5 s 时间限制、64 KB 输出限制、32 PID 限制、关闭网络与 core dump。

## 复现

```bash
cd benchmark
./scripts/build.sh
./scripts/run_benchmark.sh 50 2
./scripts/plot.py
```

环境要求：Linux + cgroup v2 + root/特权容器（`--privileged --cgroupns=host`）；无 Docker 时可在 root shell 直接运行 `bin/stackbench`。

## 产物

- `results.jsonl`：100 条原始记录（每轮 baseline + sandbox）
- `summary.json` / `results.csv`：统计与逐轮数据
- `benchmark.svg` / `benchmark.png`：50 轮曲线
- `metadata.json`：环境与配置

