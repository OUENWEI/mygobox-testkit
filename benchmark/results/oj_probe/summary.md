# 评测场景补充：1 s 空转探针（20 轮）

这不是 50 轮正式基准，而是为了回答“在线评测时沙盒本身要花多少”的补充实验：
负载是一个静态 Go 程序，调用 `time.Sleep(1s)`，不做 CPU/内存工作；
因此它把**固定启动开销**和**随时间增长的监控开销**（当前实现每 1 ms 轮询一次 OOM）分开暴露出来。

| 指标 | 基线 | 沙盒 | 额外开销 |
|---|---:|---:|---:|
| 墙钟时间 | 1002.44 ms | 1005.78 ms | **+3.34 ms**（中位数 +3.52） |
| 子进程 CPU（计给选手的时间） | 1.84 ms | 1.76 ms | **-0.08 ms**（中位数 0.01） |
| 监督进程 CPU（沙盒自身） | 0.87 ms | 99.45 ms | **+98.58 ms**（中位数 +98.31） |
| 监督进程峰值 RSS（沙盒自身） | 3.48 MiB | 8.13 MiB | **+4.65 MiB**（中位数 +4.63） |
| 子进程峰值 RSS（选手内存） | 3.13 MiB | 5.67 MiB | **+2.54 MiB**（中位数 +2.56） |

![墙钟延迟与监督进程 RSS](latency_rss.png)

- 沙盒 cgroup `memory.peak` 均值：**0.46 MiB**，明显低于子进程 `ru_maxrss`。
- 20 轮全部 Success；沙盒内 PID 为 1，`/proc` 不可见；基线 `/proc` 可见。
- 监督进程 CPU 的 +98.6 ms/1 s 用例，约等于 **每 1 ms 用例时长消耗 0.1 ms CPU**；
  时间上与该 1 ms OOM 轮询高度吻合，是评测场景最值得优化的部分。
- 两点估算（145 ms 主负载 + 1 s 探针）：监督 CPU ≈ **2.9 ms + 0.096 ms × 用例时长(ms)**；
  即 100 ms 用例约 12.5 ms、1 s 用例约 99 ms。仅为容量规划估算，换负载/主机需重测。
- `Result.TimeUsed` 使用 wait4 的子进程 CPU，**不包含**监督进程的 98.6 ms，因此按 CPU 时间判题是公平的；
  但宿主容量会为每个活跃沙盒额外付出约 0.1 个核（1 s 用例）和约 4.6 MiB RSS。
- cgroup `memory.peak` 由于进程启动后才加入 cgroup，短用例会明显低估选手内存（本次 0.46 MiB vs `ru_maxrss` 5.67 MiB）；
  评测内存建议使用 `MaxRSSKB`，或把进程在 exec 前就放入 cgroup。
- 空转用例的子进程 `ru_maxrss` 比基线高 2.54 MiB，而 145 ms 主负载几乎没有差异；
  这更像空转场景下二进制页面占比高造成的记账差异，不能直接当作稳定的“选手内存额外开销”。

复现（需要 Docker 特权容器）：

```bash
cd benchmark
./scripts/build.sh
docker run --rm --privileged --cgroupns=host \
  -v "$PWD/results/oj_probe:/out" \
  -v "$PWD/bin/sleepwork:/sleepwork:ro" \
  mygobox-bench:local --rounds 20 --warmup 1 \
  --workload /sleepwork --code /data/code_bundle.txt --out /out
python3 scripts/oj_probe_summary.py
```

