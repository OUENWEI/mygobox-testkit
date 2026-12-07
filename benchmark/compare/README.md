# 沙盒横向 Benchmark：mygobox / go-sandbox / isolate / nsjail

在同一台 8 vCPU、Linux 7.0.0、cgroup v2 的特权容器中，用同一个静态 workload 对四套沙盒执行六项测试：

1. 沙盒启动额外开销
2. 内存额外开销
3. CPU 额外开销
4. 吞吐量
5. I/O 读吞吐
6. 资源限制响应时间

> **go-judge 数据来自一致的 fallback 环境**：`criyle/go-judge:v1.14.2`（以及从同版本源码构建的 server + init）在本环境的容器 init 阶段失败，执行 `/bin/echo` 也返回
> `execve: start: /bin/echo: clone: resource temporarily unavailable`。
> 一致环境中的本地 fallback 数据见 [GO_JUDGE_REPORT.md](../docs/GO_JUDGE_REPORT.md)。

![六项测试折线图](results/comparison_lines.png)

![六项测试均值柱状图](results/comparison_bars.png)

## 结果

| 测试 | mygobox | go-sandbox | isolate | nsjail | bare baseline |
|---|---:|---:|---:|---:|---:|
| 启动额外开销 (ms) | 4.2 | 7.0 | 2.1 | 4.5 | 0 |
| 内存额外开销 (MiB) | 4.1 | 8.8 | 2.9 | 8.3 | 0 |
| CPU 额外开销 (ms) | 4.9 | 7.5 | 2.4 | 4.8 | 0 |
| 吞吐量 (runs/s) | 130.7 | 60.1 | 217.7 | 102.7 | 694.5 |
| I/O 读吞吐 (MB/s) | 3116.2 | 2449.1 | 3883.6 | 1906.3 | 5368.6 |
| 资源限制响应 (ms) | 1004.6 | 1004.9 | 1042.2* | 1009.2 | — |

\* isolate 本轮有 3 次约 1102 ms 离群值，中位数约 1003 ms。

- **启动/内存/CPU** 是相对同轮 bare baseline 的额外开销；内存/CPU 各自做 10 次，启动 20 次。
- **吞吐量**：连续 20 个 noop 往返，6 批；数值是 batch 的平均。
- **I/O**：读取 32 MiB 文件；mygobox 通过 `SandboxConfig.CodePath` 的只读 bind mount 暴露文件，不再复制。
- **限制响应**：busy 死循环，配置 1 s CPU/真实时间限制；数值是返回墙钟（含启动）。
- 折线图展示逐轮值，柱状图展示均值；完整定义见 `results/summary.md`。

## 数据说明

- 表中是均值；启动/内存/CPU 相对同轮 bare baseline，吞吐/I/O 为原始吞吐，限制响应为墙钟。
- 每个系统使用自身默认配置和进程模型，数值只描述本环境下的执行开销。
- isolate/nsjail 是 C/C++ CLI；mygobox/go-sandbox 是 Go 实现；go-judge 是 warm service。
- 不同类别不合并为 cold-start 排名；详见环境说明与原始数据。

## mygobox 本轮修改

| 项目 | 优化前 | 优化后 |
|---|---:|---:|
| workload 二进制 | 读入后复制到 rootfs | **只读 bind mount** |
| CodePath | 整文件复制进 rootfs | **只读 bind mount** |
| OOM 检测 | 1 ms 轮询 | **退出后读一次 memory.events** |
| 进程入 cgroup | start 后 AddPid | **clone3 CLONE_INTO_CGROUP** |
| seccomp | 默认关闭 | **默认开启，313 条预编译 BPF** |
| 权限 | UID 0 + 全 capability | **user namespace + cap drop** |
| 默认 rootfs | 可写 | **只读** |
| CPU 额外开销 (200 ms busy) | +24.4 ms | +4.9 ms |
| I/O 读吞吐 | 662 MB/s | 3116 MB/s |
| 吞吐量 | 74.5/s | 130.7/s |
| 内存额外开销 | 6.6 MiB | 4.1 MiB |
| 启动额外开销 | +4.9 ms | +4.2 ms |
| 限制响应 | 1012.3 ms | 1004.6 ms |

Seccomp-BPF 使用 Moby/Docker 默认 profile（amd64 允许项）+ 少量高危 syscall 硬拒绝，由 `sandbox/seccomp` 实现；默认 re-exec 自身作为 pre-exec launcher，`cmd/seccomp-exec` 仍可作为外部 helper。默认还启用 user namespace、capability drop、`no_new_privs` 和只读 rootfs。安全测试与残余风险见根目录 `SECURITY_REPORT.md`。

## 纯 Go 轻量子集

目标如果是“轻量化纯 Go 沙盒”，应排除 isolate/nsjail（C/C++）。在可稳定运行的纯 Go 实现里：

- **mygobox**：Go 实现，seccomp 白名单；
- **go-sandbox**：Go 实现，`runprog` container runner；
- **go-judge**：纯 Go；stock 服务端在本环境不可用，fallback 一致环境数据见下方；
- gVisor 虽为 Go 实现，但不是轻量级，不纳入。

| 测试 | mygobox（daemonless） | go-sandbox（daemonless） | go-judge fallback（warm） | baseline |
|---|---:|---:|---:|---:|
| 启动额外开销 (ms) | 4.2 | 7.0 | 1.5 | 0 |
| 内存额外开销 (MiB) | 4.1 | 8.8 | 1.2* | 0 |
| CPU 额外开销 (ms) | 4.9 | 7.5 | -0.3* | 0 |
| 吞吐量 (runs/s) | 130.7 | 60.1 | 338.6 | 694.5 |
| I/O 读吞吐 (MB/s) | 3116.2 | 2449.1 | 2925.3† | 5368.6 |
| 资源限制响应 (ms) | 1004.6 | 1004.9 | 1010.5 | — |

\* go-judge 的 memory/CPU 计量口径与 mygobox 不同，不直接排名。
† go-judge 第二次 I/O 为 4059.5 MB/s，和 mygobox 有重叠。

go-judge 是 warm service（启动时 prefork 容器），mygobox/go-sandbox 是 daemonless、每轮新进程。两类分别列在表中，不合并成 cold-start 排名；CPU 与内存的计量口径也不同。

详见 [GO_JUDGE_REPORT.md](../../docs/GO_JUDGE_REPORT.md) 和 [ENVIRONMENT.md](ENVIRONMENT.md)。

![纯 Go 六项测试折线图](results/purego_lines.png)

![纯 Go 六项测试柱状图](results/purego_bars.png)

详见 [purego_summary.md](results/purego_summary.md)。

## 环境与版本

| 组件 | 版本/commit |
|---|---|
| mygobox | 当前工作区（含本仓库修复） |
| go-sandbox | `69b1a35`，`cmd/runprog -runner container` |
| isolate | 2.7，`ab9bd12` |
| nsjail | `5074e64`，cgroup v2 `--detect_cgroupv2` |
| go-judge | fallback warm-service 数据见上 |
| 内核 | 7.0.0-44-generic |
| CPU | 8 vCPU（共享宿主） |

测量都在同一个 `--privileged` 容器、**私有 cgroup namespace** 内完成：先把容器内所有进程移到 `/sys/fs/cgroup/init`，再在根上启用 `cpu memory pids` 控制器，使各沙盒创建的 cgroup 全部位于容器根之下。CPU 用根 `cpu.stat` 的 `usage_usec` 差值，内存用完整进程树的峰值 RSS（1 ms 采样），墙钟用 `perf_counter`。

## 复现

二进制和镜像已在本目录构建：

```bash
cd benchmark/compare

# 重新构建比较镜像（需要 bin/ 中的工具；构建方法见下）
docker build -t sandbox-compare:local .

# 运行完整测试并生成图表/摘要
./run_compare.sh
```

`run_compare.sh` 会执行 `/harness/setup_cgroup.sh`、运行六项测试，并调用 `plot_compare.py`、`summarize_compare.py`。

构建工具：

```bash
# mygobox adapter + seccomp launcher + common workload（在工作区根目录）
GOTOOLCHAIN=local CGO_ENABLED=0 \
  /path/to/go1.27.4/bin/go build -o benchmark/compare/bin/mygoboxrun ./benchmark/compare/cmd/mygoboxrun
GOTOOLCHAIN=local CGO_ENABLED=0 \
  /path/to/go1.27.4/bin/go build -o benchmark/compare/bin/seccomp-exec ./cmd/seccomp-exec
GOTOOLCHAIN=local CGO_ENABLED=0 \
  /path/to/go1.27.4/bin/go build -o benchmark/compare/bin/workload ./benchmark/compare/cmd/workload
GOTOOLCHAIN=local CGO_ENABLED=0 \
  /path/to/go1.27.4/bin/go build -o benchmark/compare/bin/securityprobe ./benchmark/security/probe
GOTOOLCHAIN=local CGO_ENABLED=0 \
  /path/to/go1.27.4/bin/go build -o benchmark/compare/bin/securityrun ./benchmark/security/runner

# go-sandbox
cd benchmark/compare/src/go-sandbox
GOTOOLCHAIN=local CGO_ENABLED=0 go build -o ../../bin/runprog ./cmd/runprog

# isolate / nsjail：用 Docker builder 安装 build-essential、libcap-dev、libseccomp-dev、
# libprotobuf-dev、protobuf-compiler、libnl-route-3-dev、bison、flex 后分别 make。
```

## 安全测试

安全探针不在六项性能测试里，单独运行：

```bash
./benchmark/security/run_security.sh
```

它会分别以默认配置和 seccomp-hardened 运行探针，输出到
`benchmark/security/results/`。当前结论见根目录
[SECURITY_REPORT.md](../../docs/SECURITY_REPORT.md)。

## 限制

- 8 vCPU 共享宿主；启动/吞吐的绝对值有波动，图表逐轮值可看分布。
- 进程树峰值 RSS 包含 CLI/监督进程与负载，是“系统总内存”，不是内核 namespace/cgroup 对象内存。
- 各系统默认的 namespace、seccomp、cgroup 配置不同；“隔离强度”不是本基准的结论。
- go-judge 的 HTTP server 未取得可比较数据；不应把它与其他系统的缺失数据当作性能优势。
