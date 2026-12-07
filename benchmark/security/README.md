# Security probe

Black-box security checks for the sandbox. The probe runs as PID 1 inside a
real `RunSandbox` environment and reports what it can access or do.

## Run

```bash
./benchmark/security/run_security.sh
```

This builds the comparison image and runs three modes: secure defaults,
seccomp-only (user namespace off), and legacy (seccomp + user namespace off).
It writes:

- `results/security_default.json`
- `results/security_seccomp_only.json`
- `results/security_legacy.json`
- `results/security_matrix.md`

Latest narrative report: [`../../docs/SECURITY_REPORT.md`](../../docs/SECURITY_REPORT.md).

## Checks

- host filesystem: `/etc/passwd`, `/home`, `/root`, `/sys`, `/dev/mem`
- `/proc/self/status`
- external TCP connect / loopback listen
- rootfs write
- UID, PID, PPID, effective capabilities, seccomp mode
- `mount`, `unshare(CLONE_NEWNS)`, `unshare(CLONE_NEWUSER)`,
  `sethostname`, `chroot`, `setuid`

## Scope

These are safe, non-destructive probes. They do not attempt kernel exploits,
fd-based chroot escapes, SCM_RIGHTS, ptrace attacks, seccomp bypasses, or
multi-tenant races. A clean result is **not** a security certification.

The secure default is seccomp on + user namespace on + capability drop +
read-only rootfs. The other modes are compatibility opt-outs and are not
recommended for untrusted code.
