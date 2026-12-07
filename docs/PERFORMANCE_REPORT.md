# mygobox 性能测试报告

> 测试日期：2026-12-06  
> 目标：轻量化纯 Go 沙盒  
> 代码版本：当前工作区（安全默认配置）  
> 详细原始数据：`../benchmark/compare/results/`

## 1. 执行摘要

在当前 8 vCPU、Linux 7.0、cgroup v2、无预热/无 pre-fork 池、默认启用 seccomp + user namespace + capability drop 的条件下，mygobox 的最终六项指标为：

| 指标 | 最终结果 |
|---|---:|
| 启动额外开销 | **4.2 ms** |
| 内存额外开销 | **4.1 MiB** |
| CPU 额外开销（200 ms busy） | **4.9 ms** |
| 吞吐量 | **130.7 noop/s** |
| I/O 读吞吐（32 MiB） | **3116 MB/s** |
| 1 s 资源限制响应 | **1004.6 ms** |

相对最初的版本（CPU +24.4 ms、I/O 662 MB/s、吞吐 74.5/s）：

- CPU 额外开销下降约 **80%**
- I/O 吞吐提升约 **4.7x**
- 吞吐提升约 **75%**
- 内存额外开销从 6.6 MiB 降到 **4.1 MiB**
- 启动额外开销从 4.9 ms 降到 **4.2 ms**
- 限制响应从 1012.3 ms 降到 **1004.6 ms**

## 2. 最终横向对比

### 2.1 纯 Go 轻量沙盒

可稳定完成六项测试的纯 Go 轻量实现：

- **mygobox**（安全默认配置）
- **go-sandbox**（`runprog` container runner）
- **bare baseline**：同一个静态 Go workload 直接执行

| 测试 | mygobox | go-sandbox | baseline |
|---|---:|---:|---:|
| 启动额外开销 (ms) | **4.2** | 7.0 | 0 |
| 内存额外开销 (MiB) | **4.1** | 8.8 | 0 |
| CPU 额外开销 (ms) | **4.9** | 7.5 | 0 |
| 吞吐量 (runs/s) | **130.7** | 60.1 | 694.5 |
| I/O 读吞吐 (MB/s) | **3116.2** | 2449.1 | 5368.6 |
| 资源限制响应 (ms) | **1004.6** | 1004.9 | — |

mygobox 在启动、内存、CPU、吞吐、I/O 五项领先；限制响应与 go-sandbox 基本持平。

![纯 Go 六项测试折线图](../benchmark/compare/results/purego_lines.png)

![纯 Go 六项测试柱状图](../benchmark/compare/results/purego_bars.png)

### 2.2 非纯 Go 参照

| 测试 | isolate (C) | nsjail (C++) |
|---|---:|---:|
| 启动额外开销 (ms) | 2.1 | 4.5 |
| 内存额外开销 (MiB) | 2.9 | 8.3 |
| CPU 额外开销 (ms) | 2.4 | 4.8 |
| 吞吐量 (runs/s) | 217.7 | 102.7 |
| I/O 读吞吐 (MB/s) | 3883.6 | 1906.3 |
| 资源限制响应 (ms) | 1042.2* | 1009.2 |

\* isolate 本轮限制响应出现 3 次约 1102 ms 的离群值，中位数约 1003 ms；表中为均值。

![全系统折线图](../benchmark/compare/results/comparison_lines.png)

![全系统柱状图](../benchmark/compare/results/comparison_bars.png)

## 3. 测试环境

| 项目 | 值 |
|---|---|
| CPU | 8 vCPU（共享宿主） |
| 内核 | Linux 7.0.0-44-generic |
| cgroup | v2，私有 cgroup namespace |
| 容器 | Docker，`--privileged` |
| Go | go1.27.4 |
| 测试负载 | 静态 Go 二进制 |
| 沙盒配置 | 256 MiB memory.max、1 CPU quota、5 s 限制、64 KB 输出、32 PID、关闭网络 |
| 默认安全 | seccomp on、user namespace on、cap drop、no_new_privs、只读 rootfs |

所有测量在同一个特权容器内完成；先把容器内进程移入 `/sys/fs/cgroup/init`，再在根 cgroup 启用 `cpu memory pids` 控制器。

## 4. 测试方法

### 4.1 六项横评

| 测试 | 负载/方法 | 重复次数 |
|---|---|---:|
| 启动额外开销 | noop，墙钟减去同轮 baseline | 20 |
| 内存额外开销 | 100 ms sleep，进程树峰值 RSS − baseline | 10 |
| CPU 额外开销 | 200 ms busy，容器根 cgroup CPU 时间 − baseline | 10 |
| 吞吐量 | 连续 20 个 noop 的往返速率 | 6 批 |
| I/O 读吞吐 | 读取 32 MiB 文件，换算 MB/s | 10 |
| 资源限制响应 | busy 死循环 + 1 s CPU/真实时间限制，测返回墙钟 | 5 |

每个系统先做一次预热（丢弃），随后进行正式测量。**每个正式样本都是新进程/新 cgroup，没有 pre-fork、没有常驻 worker、没有跨轮次复用。**

### 4.2 早期 50 轮微基准（历史）

第一轮针对 mygobox 的 50 轮测试使用 145 ms 左右代码负载：

| 指标 | 结果 |
|---|---:|
| 墙钟额外开销均值 | +1.91 ms |
| 墙钟额外开销中位数 | +3.74 ms |
| 95% CI | [-2.44, 6.27] ms |
| 内存额外开销 | +3.43 MiB |
| CPU 额外开销 | +15.04 ms |
| 50 轮中沙盒更慢 | 35/50（符号检验 p≈0.0066） |

这组数据是**安全加固前**的历史结果，和当前六项测试的负载/口径不同，不能与最终 4.2 ms / 4.1 MiB 直接相减。

### 4.3 OJ 1 s 空转探针（历史）

优化前另做过 20 轮 1 s sleep 探针：

| 指标 | 结果 |
|---|---:|
| 墙钟额外开销 | +3.34 ms |
| 子进程 CPU（计给选手） | -0.08 ms |
| 监督进程 CPU | +98.58 ms / 1 s |
| 监督进程 RSS | +4.65 MiB |

它暴露了 1 ms OOM 轮询的 CPU 成本，也是后续优化到 post-hoc OOM 的依据。该探针同样是历史数据。

## 5. 优化演进

| 阶段 | 启动 (ms) | 内存 (MiB) | CPU (ms) | 吞吐 (noop/s) | I/O (MB/s) | 限制响应 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| 初始四系统（seccomp 前） | 4.9 | 6.6 | 24.4 | 74.5 | 662 | 1012.3 |
| 第一次优化（10 ms OOM、CodePath bind、seccomp） | 6.8 | 6.4 | 9.5 | 86.4 | 2609 | 1015.5 |
| 性能最终版（app bind、post-hoc OOM、cgroupfd、预编译 filter） | 3.8 | 3.6 | 3.8 | 130.9 | 3130 | 1003.8 |
| **安全默认版（userns + cap drop + 只读 rootfs + 自启动 launcher）** | **4.2** | **4.1** | **4.9** | **130.7** | **3116** | **1004.6** |

说明：

- 第一次优化中 seccomp/launcher 增加了启动和限制响应；性能最终版把它压了回来；
- 安全默认版引入 user namespace、capability drop 和自启动 launcher，启动/内存/CPU 增加约 0.4–1.1 ms/MiB，吞吐基本不变；
- isolate 的限制响应在本轮有离群值，不能直接与 mygobox 的 1004.6 ms 做严格排序。

### 5.1 已完成的代码改动

1. **RunSandbox 启动顺序修复**
   - 先建管道再 `cmd.Start`，修复死锁；
   - 输出/内存限制单位修正；
   - cgroup 清理补 `rmdir`。

2. **CodePath / workload / launcher 全部 bind mount**
   - 不再复制进 rootfs；
   - 内存额外开销显著下降。

3. **OOM 检测**
   - 1 ms 轮询 → 10 ms ticker → 最终退出后读一次 `memory.events`；
   - OOM 仍返回 `memory oom killed`。

4. **seccomp-BPF**
   - 白名单来自 Moby/Docker 默认 seccomp profile（amd64 允许项）；
   - 额外硬拒绝 `ptrace`、`mount`、`unshare`、`setns`、`bpf`、`keyctl` 等；
   - 预编译为 313 条 BPF 指令；
   - 在 chroot 后、execve 前安装；
   - 设置 `no_new_privs` 和 `TSYNC`。

5. **clone3(CLONE_INTO_CGROUP)**
   - 子进程启动时直接进入目标 cgroup；
   - 去掉 post-start `AddPidToCgroup`。

6. **安全默认**
   - 默认启用 seccomp；
   - 默认启用 user namespace + UID/GID mapping（容器 0 → 宿主 100000）；
   - launcher 始终清空 capability；
   - workload 通过 pre-exec launcher 执行；
   - rootfs 对 workload 不可写。

## 6. 验证结果

| 验证项 | 结果 |
|---|---|
| 六项测试全部完成 | ✅ |
| 50 轮微基准全部 Success | ✅ |
| 50 对代码校验和一致 | ✅ |
| 沙盒内 PID = 1 | ✅ |
| 沙盒内 `/proc` 不可见 | ✅ |
| baseline `/proc` 可见 | ✅ |
| 默认 seccomp mode 2 | ✅ |
| 默认 capability 0 | ✅ |
| 默认 rootfs 不可写 | ✅ |
| 默认 `mount`/`unshare`/`chroot`/`sethostname` 拒绝 | ✅ |
| OOM 路径 | ✅ `memory oom killed` |
| `go test ./...` | ✅ |
| `go vet ./...` | ✅ |

> 安全测试的完整矩阵、残余风险和未覆盖范围见 [SECURITY_REPORT.md](SECURITY_REPORT.md)。

## 7. 分析

### 7.1 mygobox vs go-sandbox

mygobox 五项领先：

- 启动低约 39%
- 内存低约 53%
- CPU 低约 34%
- 吞吐高约 118%
- I/O 高约 27%
- 限制响应基本持平（1004.6 vs 1004.9 ms）

### 7.2 mygobox vs isolate

isolate 的优势来自 C 实现、单 CLI、更少的进程/运行时：

| 维度 | mygobox | isolate | 差距 |
|---|---:|---:|---:|
| 启动 | 4.2 ms | 2.1 ms | +2.1 ms |
| 内存 | 4.1 MiB | 2.9 MiB | +1.2 MiB |
| CPU | 4.9 ms | 2.4 ms | +2.5 ms |
| 吞吐 | 130.7/s | 217.7/s | 约 1.7x |
| I/O | 3116 MB/s | 3884 MB/s | 约 20% |
| 限制响应 | 1004.6 ms | 约 1003 ms（中位数） | 约 +2 ms |

结论：

- 计算/内存/限制响应仍接近 isolate；
- 启动和吞吐差距主要来自**每轮 engine 进程 + launcher + workload** 的进程模型；
- 安全默认版比性能最终版多约 0.4–1.1 ms，属于可接受的安全成本。

### 7.3 当前架构的极限

在“纯 Go + 不预热 + 不 pool”的约束下：

- **CPU / 内存 / 限制响应**：已接近实际上限，继续压榨空间约 5–10%；
- **启动 / I/O**：还有约 10–20%，主要依赖更小的 launcher 或减少进程；
- **吞吐**：仍未到纯 Go 上限，但剩余空间主要靠 C launcher、embedding 或 pre-fork/pool；继续改 Go 业务代码收益有限。

## 8. 限制与注意事项

- **没有并发测试**：当前是单请求串行；真实 OJ 的并发、CPU 配额、内存压力会改变结果。
- **CLI 适配器成本**：mygobox 通过 `mygoboxrun` CLI 每轮启动；真实 OJ 若嵌入常驻进程，启动/吞吐会更好，当前数字偏保守。
- **内存口径**：进程树峰值 RSS，包含 engine、launcher、workload；不是内核 namespace/cgroup 对象内存。
- **I/O 口径**：32 MiB 只读文件；mygobox 使用只读 bind mount。
- **isolate 限制响应离群值**：本轮 mean 1042.2 ms，中位数约 1003 ms；不应据此认为 isolate 变慢。
- **安全边界**：默认已加固，但仍不是敌对多租户边界；详见安全报告。
- **go-judge 无数据**：v1.14.2 容器 init 在本环境执行 `/bin/echo` 也失败；未伪造。
- **宿主噪声**：8 vCPU 共享宿主，绝对值会波动；内存和 CPU 更稳定。

## 9. 复现

```bash
cd benchmark/compare

# 已构建好镜像和 bin/ 时：
./run_compare.sh

# 纯 Go 子集图表
python3 plot_purego.py

# 安全测试
cd ../..
./benchmark/security/run_security.sh
```

## 10. 产物索引

- 最终纯 Go 报告：`../benchmark/compare/results/purego_summary.md`
- 最终纯 Go 图：`purego_lines.png` / `purego_bars.png`
- 全系统报告：`../benchmark/compare/results/summary.md`
- 全系统图：`comparison_lines.png` / `comparison_bars.png`
- 原始六项数据：`../benchmark/compare/results/results.json` / `results.jsonl`
- 安全报告：`SECURITY_REPORT.md`
- 安全矩阵：`../benchmark/security/results/security_matrix.md`
- 历史 50 轮：`../benchmark/results/summary.md`
- 历史 OJ 探针：`../benchmark/results/oj_probe/summary.md`
