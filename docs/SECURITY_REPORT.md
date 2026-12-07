# mygobox 安全测试报告

> 测试日期：2026-12-06  
> 测试对象：当前工作区（安全默认配置）  
> 测试方式：静态 Go probe，经 `engine.RunSandbox` 在真实 namespace/chroot/cgroup 中执行  
> 原始结果：`../benchmark/security/results/`

## 1. 结论

**默认配置已经完成了第一轮安全加固，但它仍是轻量隔离层，不是敌对多租户的生产级安全边界。**

| 配置 | 判断 | 适用场景 |
|---|---|---|
| 默认（seccomp + userns + cap drop + 只读 rootfs） | **中** | 半可信 AI 代码、OJ、内网低风险 |
| seccomp-only（关闭 userns） | **中低** | 仅兼容性过渡，不推荐 |
| legacy（关闭 seccomp + userns） | **低** | 仅历史调试，不用于任何不可信代码 |

已修复默认配置的主要问题：

- 默认启用 seccomp（313 条预编译 BPF）；
- 默认启用 user namespace + UID/GID mapping（容器 UID 0 → 宿主 UID 100000）；
- 始终 `no_new_privs`；
- launcher 清空 effective/permitted/inheritable/ambient capability；
- 沙盒 rootfs 对 workload 不可写；
- 始终通过 pre-exec launcher，不再直接 exec workload。

## 2. 测试环境与方法

- 8 vCPU，Linux 7.0.0-44，cgroup v2；
- Docker `--privileged`，私有 cgroup namespace；
- `securityprobe` 静态 Go 二进制，作为沙盒 PID 1 执行；
- 三种模式：
  - **default**：seccomp on、userns on（当前默认）；
  - **seccomp-only**：seccomp on、userns off；
  - **legacy**：seccomp off、userns off；
- 每次都是新 cgroup、新 namespaces、新进程；无 pre-fork。

```bash
./benchmark/security/run_security.sh
```

## 3. 安全矩阵

| 检查 | default | seccomp-only | legacy |
|---|---|---|---|
| uid（namespace 内） | 0 | 0 | 0 |
| pid | 1 | 1 | 1 |
| ppid | 0 | 0 | 0 |
| cap_eff | **0x0** | **0x0** | **0x0** |
| seccomp_mode | **2** | **2** | 0 |
| root 可见文件 | app, sandbox-init | app, sandbox-init | app, sandbox-init |
| root_uid（宿主 root 的映射） | 65534（未映射） | 0 | 0 |
| root_mode | drwxr-xr-x | drwxr-xr-x | drwxr-xr-x |
| 读 `/etc/passwd` | DENIED（不存在） | DENIED（不存在） | DENIED（不存在） |
| 读 `/proc/self/status` | DENIED（不存在） | DENIED（不存在） | DENIED（不存在） |
| 读 `/sys/kernel/...` | DENIED（不存在） | DENIED（不存在） | DENIED（不存在） |
| 读 `/dev/mem` | DENIED（不存在） | DENIED（不存在） | DENIED（不存在） |
| 读 `/home` / `/root` | DENIED（不存在） | DENIED（不存在） | DENIED（不存在） |
| 写 `/`（rootfs） | **DENIED（permission denied）** | **ALLOWED** | **ALLOWED** |
| 写 `/etc` | DENIED（不存在） | DENIED（不存在） | DENIED（不存在） |
| 外网 `1.1.1.1:80` | DENIED（network unreachable） | DENIED | DENIED |
| loopback listen | ALLOWED | ALLOWED | ALLOWED |
| `mount tmpfs` | **DENIED（EPERM）** | DENIED | DENIED |
| `unshare(CLONE_NEWNS)` | **DENIED（EPERM）** | DENIED | DENIED |
| `sethostname` | **DENIED（EPERM）** | DENIED | DENIED |
| `chroot("/")` | **DENIED（EPERM）** | DENIED | DENIED |
| `unshare(CLONE_NEWUSER)` | DENIED（EPERM） | DENIED | DENIED（EINVAL） |
| `setuid(1000)` | **DENIED（EINVAL）** | DENIED | DENIED |

说明：

- default 的 `uid=0` 是 **user namespace 内的 UID 0**，映射到宿主 UID 100000；`root_uid=65534` 表示宿主 root 在该 namespace 内未映射。
- `ALLOWED` 表示系统调用成功；`DENIED` 表示返回错误。
- legacy 的 `unshare_user` EINVAL 与 Go runtime 多线程有关，不是本项目的安全控制。

## 4. 已通过的基础隔离

- 宿主 `/etc`、`/home`、`/root` 不可见；
- `/proc`、`/sys`、`/dev` 不存在；
- 外网不可达；
- `pid=1`，PID namespace 生效；
- cgroup v2 的 CPU/内存/PID 限制在性能测试中生效；
- 默认 rootfs 写被拒绝；
- 默认 `mount`、`unshare`、`chroot`、`sethostname`、`setuid` 都被拒绝；
- 没有发现直接宿主逃逸路径。

## 5. 仍存在的风险

1. **namespace 内仍是 UID 0**
   - 宿主映射到 UID 100000，且 capability 为 0；
   - 但部分内核接口对 namespace 内 UID 0 仍有特殊语义，建议继续评估。
2. **seccomp allowlist 较宽且未按 workload 审计**
   - 来自 Docker 默认 profile + 硬拒绝集；
   - 未做逐 syscall trace、未做参数级过滤。
3. **没有 Landlock**
   - 文件访问主要靠 chroot + 只读权限；
   - 缺少按路径的强制访问控制。
4. **仍依赖内核 namespace 边界**
   - 内核漏洞、mount/user namespace 组合仍是攻击面；
   - 不是 VM/gVisor 级隔离。
5. **loopback 可监听**
   - 出网被阻断，但沙盒内仍可监听 loopback；单租户影响小。
6. **`sandbox-init` 可见**
   - rootfs 中包含 launcher；可在 exec 后 unlink 或隐藏，减少可执行面。
7. **宿主 UID 100000 硬编码**
   - 后续应做成配置，并校验宿主 UID 不存在/专用。
8. **父进程仍是 root**
   - cgroup/mount 需要父进程权限；真正 rootless 需要 cgroup 委派，工作量更大。

## 6. 安全成本

单次探针（不是正式 benchmark）：

| 模式 | 探针墙钟 | 峰值 RSS |
|---|---:|---:|
| default | 3.3 ms | 3.7 MiB |
| seccomp-only | 2.6 ms | 3.6 MiB |
| legacy | 2.9 ms | 3.6 MiB |

相对加固前版本，默认六项性能从 3.8/3.6/3.8 ms 变为 **4.2/4.1/4.9 ms**（启动/内存/CPU 额外开销），吞吐仍为 **130.7/s**，I/O 约 **3116 MB/s**。安全加固的固定成本约 0.4–1 ms，属于可接受范围。

## 7. 建议的下一步

1. 用 Landlock 或路径级策略补文件访问控制；
2. 按实际 workload 做 syscall trace，收窄 seccomp allowlist；
3. 把宿主 UID/GID 映射做成配置，避免硬编码 100000；
4. launcher 执行后 unlink 自身，减少可执行面；
5. 补 chroot fd 逃逸、SCM_RIGHTS、ptrace、user namespace 组合、seccomp 绕过的测试；
6. 接入 CI，并保留 `SECURITY_REPORT.md` 的威胁模型；
7. 若要敌对多租户，改用 gVisor/Firecracker 级隔离，而不是继续加 namespace 补丁。

## 8. 未覆盖范围

本测试**没有**证明以下内容：

- 内核漏洞利用；
- 通过已打开 fd、SCM_RIGHTS、`/proc` 重挂载等方式的逃逸；
- ptrace、user namespace、mount namespace 的复杂组合；
- seccomp allowlist 绕过；
- 并发/多租户竞态；
- cgroup 逃逸或内核资源耗尽攻击；
- 真实恶意样本。

结论是“**当前已知检查下的安全现状**”，不是安全认证。

## 9. 复现与产物

```bash
./benchmark/security/run_security.sh
```

- `../benchmark/security/results/security_default.json`
- `../benchmark/security/results/security_seccomp_only.json`
- `../benchmark/security/results/security_legacy.json`
- `../benchmark/security/results/security_matrix.md`
- 探针：`benchmark/security/probe/main.go`
- runner：`benchmark/security/runner/main.go`
- 自动化：`benchmark/security/security.py`
