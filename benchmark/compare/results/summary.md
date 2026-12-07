# 沙盒横向对比：六项测试

环境：8 vCPU · Linux 7.0.0-44-generic · cgroup v2 · 私有 cgroup namespace。
系统：mygobox、go-sandbox、isolate、nsjail，外加直接执行 baseline。
**go-judge 未纳入**：其 v1.14.2 容器 init 在本嵌套特权容器中执行 `/bin/echo` 也失败（`execve: recvReply send msg ... bad file descriptor`），无法取得可比较数据。

| 测试 | mygobox | go-sandbox | isolate | nsjail | baseline |
|---|---:|---:|---:|---:|---:|
| ① 启动额外开销 (ms，越低越好) | 4.2 | 7.0 | 2.1 | 4.5 | 0 |
| ② 内存额外开销 (MiB，越低越好) | 4.1 | 8.8 | 2.9 | 8.3 | 0 |
| ③ CPU 额外开销 (ms，越低越好) | 4.9 | 7.5 | 2.4 | 4.8 | 0 |
| ④ 吞吐量 (runs/s，越高越好) | 130.7 | 60.1 | 217.7 | 102.7 | 694.5 |
| ⑤ I/O 读吞吐 (MB/s，越高越好) | 3116.2 | 2449.1 | 3883.6 | 1906.3 | 5368.6 |
| ⑥ 资源限制响应 (ms，越低越好) | 1004.6 | 1004.9 | 1042.2 | 1009.2 | — |

## 定义

- 启动：执行 noop 负载的墙钟时间减去同轮 baseline；20 次。
- 内存：执行 100 ms sleep 负载时，进程树（沙盒监督进程 + 负载）峰值 RSS 减去 baseline；10 次。
- CPU：执行 200 ms busy 负载时，容器根 cgroup 的 CPU 时间减去 baseline；10 次。
- 吞吐量：连续 20 个 noop 的往返速率，6 批。
- I/O：读取 32 MiB 文件的总墙钟换算为 MB/s；10 次。mygobox 通过只读 bind mount 暴露 CodePath，不再复制文件。
- 资源限制响应：busy 死循环，配置 1 s CPU/real 限制，测量从启动到返回的墙钟；5 次。

## 观察

- isolate 启动（+2.1 ms）、内存（+2.9 MiB）、CPU（+2.4 ms/200 ms）、吞吐（217.7/s）和 I/O（3884 MB/s）均领先；本轮 isolate 的限制响应有 3 次约 1102 ms 的离群值，中位数仍是 1003 ms。
- go-sandbox 的进程树内存最高（+8.8 MiB），启动（+7.0 ms）和吞吐（60.1/s）也最弱；CPU 额外开销 +7.5 ms。
- mygobox 在安全默认下：启动 +4.2 ms、内存 +4.1 MiB、CPU +4.9 ms、吞吐 130.7/s、I/O 3116 MB/s、限制响应 1004.6 ms；相对最初的 +24.4 ms CPU、662 MB/s I/O 已分别改善约 80% 和 4.7x。
- nsjail 处于中间：CPU +4.8 ms、吞吐 102.7/s、内存 +8.3 MiB、I/O 1906 MB/s。
- 限制响应：mygobox 1004.6 ms、go-sandbox 1004.9 ms，基本持平；isolate 本轮受离群值影响均值为 1042.2 ms，nsjail 为 1009.2 ms。
- mygobox 已默认启用 seccomp-BPF、user namespace、capability drop、no_new_privs 和只读 rootfs；所有 benchmark 负载通过。安全探针另见根目录 SECURITY_REPORT.md。
- 所有系统都启用各自默认的 namespace/cgroup/rlimit；隔离强度并非完全等价，比较的是“各自默认配置下的执行开销”。

## 文件

- `comparison_lines.png/svg`：六项测试逐轮折线图
- `comparison_bars.png/svg`：六项测试均值柱状图
- `results.json` / `results.jsonl`：原始测量

