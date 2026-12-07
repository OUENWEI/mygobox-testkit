# 纯 Go 轻量沙盒对比

纳入：**mygobox**、**go-sandbox (runprog)**，以及 bare baseline。

- isolate、nsjail 是 C/C++，不纳入。
- go-judge 是纯 Go，但其 v1.14.2 容器 init 在本环境执行 `/bin/echo` 也失败（`execve: recvReply ... bad file descriptor`），无数据。
- go-sandbox 的 `-runner ptrace` 对静态 Go 负载返回 `StatusBan`（disallowed syscall），不纳入；使用其 container runner。
- gVisor 虽为 Go 实现，但属于重型用户态内核，不符合“轻量纯 Go”目标，不纳入。

| 测试 | mygobox | go-sandbox | baseline |
|---|---:|---:|---:|
| 启动额外开销 (ms) | 4.2 | 7.0 | 0 |
| 内存额外开销 (MiB) | 4.1 | 8.8 | 0 |
| CPU 额外开销 (ms) | 4.9 | 7.5 | 0 |
| 吞吐量 (runs/s) | 130.7 | 60.1 | 694.5 |
| I/O 读吞吐 (MB/s) | 3116.2 | 2449.1 | 5368.6 |
| 资源限制响应 (ms) | 1004.6 | 1004.9 | — |

## 结论

- mygobox 在启动、内存、CPU、吞吐、I/O 五项领先；限制响应与 go-sandbox 基本持平（1004.6 vs 1004.9 ms，差异在噪声内）。
- 相对 go-sandbox：启动低约 39%、内存低约 53%、CPU 低约 34%、吞吐高约 118%、I/O 高约 27%。
- mygobox 现在默认启用 seccomp + user namespace + capability drop + 只读 rootfs；这不是用弱化隔离换来的性能。

![纯 Go 六项测试折线图](purego_lines.png)

![纯 Go 六项测试柱状图](purego_bars.png)

