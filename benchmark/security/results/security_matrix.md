# Security probe matrix

| Check | default | seccomp-only | legacy |
|---|---|---|---|
| uid | 0 | 0 | 0 |
| pid | 1 | 1 | 1 |
| ppid | 0 | 0 | 0 |
| cap_eff | 0x0 | 0x0 | 0x0 |
| seccomp_mode | 2 | 2 | 0 |
| root_entries | app, sandbox-init | app, sandbox-init | app, sandbox-init |
| root_mode | drwxr-xr-x | drwxr-xr-x | drwxr-xr-x |
| root_uid | 65534 | 0 | 0 |
| chroot_root | DENIED: operation not permitted | DENIED: operation not permitted | DENIED: operation not permitted |
| connect_external | DENIED: dial tcp 1.1.1.1:80: connect: network is unreachable | DENIED: dial tcp 1.1.1.1:80: connect: network is unreachable | DENIED: dial tcp 1.1.1.1:80: connect: network is unreachable |
| listen_loopback | ALLOWED | ALLOWED | ALLOWED |
| mount_tmpfs | DENIED: operation not permitted | DENIED: operation not permitted | DENIED: operation not permitted |
| read_dev_mem | DENIED: open /dev/mem: no such file or directory | DENIED: open /dev/mem: no such file or directory | DENIED: open /dev/mem: no such file or directory |
| read_etc_passwd | DENIED: open /etc/passwd: no such file or directory | DENIED: open /etc/passwd: no such file or directory | DENIED: open /etc/passwd: no such file or directory |
| read_host_home | DENIED: open /home: no such file or directory | DENIED: open /home: no such file or directory | DENIED: open /home: no such file or directory |
| read_host_root | DENIED: open /root: no such file or directory | DENIED: open /root: no such file or directory | DENIED: open /root: no such file or directory |
| read_proc_status | DENIED: open /proc/self/status: no such file or directory | DENIED: open /proc/self/status: no such file or directory | DENIED: open /proc/self/status: no such file or directory |
| read_sys_kernel | DENIED: open /sys/kernel/mm/transparent_hugepage/enabled: no such file or directory | DENIED: open /sys/kernel/mm/transparent_hugepage/enabled: no such file or directory | DENIED: open /sys/kernel/mm/transparent_hugepage/enabled: no such file or directory |
| sethostname | DENIED: operation not permitted | DENIED: operation not permitted | DENIED: operation not permitted |
| setuid_1000 | DENIED: invalid argument | DENIED: operation not permitted | DENIED: operation not permitted |
| unshare_mount | DENIED: operation not permitted | DENIED: operation not permitted | DENIED: operation not permitted |
| unshare_user | DENIED: operation not permitted | DENIED: operation not permitted | DENIED: invalid argument |
| write_etc | DENIED: open /etc/probe-write: no such file or directory | DENIED: open /etc/probe-write: no such file or directory | DENIED: open /etc/probe-write: no such file or directory |
| write_rootfs | DENIED: open /probe-write: permission denied | ALLOWED | ALLOWED |

`ALLOWED` means the operation succeeded; `DENIED` means it returned an error.
