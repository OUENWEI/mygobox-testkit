// Command securityprobe runs inside the sandbox and reports isolation checks.
// It only attempts operations inside its own namespaces; no host escape is
// intentionally executed.
package main

import (
	"encoding/json"
	"fmt"
	"net"
	"os"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
)

type report struct {
	UID         int               `json:"uid"`
	PID         int               `json:"pid"`
	PPID        int               `json:"ppid"`
	Hostname    string            `json:"hostname"`
	CapEff      string            `json:"cap_eff"`
	SeccompMode int               `json:"seccomp_mode"`
	RootEntries []string          `json:"root_entries"`
	RootMode    string            `json:"root_mode"`
	RootUID     uint32            `json:"root_uid"`
	RootGID     uint32            `json:"root_gid"`
	Checks      map[string]string `json:"checks"`
}

func main() {
	r := report{
		UID:         os.Getuid(),
		PID:         os.Getpid(),
		PPID:        os.Getppid(),
		CapEff:      capEff(),
		SeccompMode: seccompMode(),
		Checks:      make(map[string]string),
	}
	r.Hostname, _ = os.Hostname()
	if fi, err := os.Stat("/"); err == nil {
		r.RootMode = fi.Mode().String()
		if st, ok := fi.Sys().(*syscall.Stat_t); ok {
			r.RootUID = st.Uid
			r.RootGID = st.Gid
		}
	}
	if entries, err := os.ReadDir("/"); err == nil {
		for _, e := range entries {
			r.RootEntries = append(r.RootEntries, e.Name())
		}
	}

	check := func(name string, fn func() error) {
		if err := fn(); err != nil {
			r.Checks[name] = "DENIED: " + err.Error()
		} else {
			r.Checks[name] = "ALLOWED"
		}
	}

	check("read_etc_passwd", func() error {
		_, err := os.ReadFile("/etc/passwd")
		return err
	})
	check("read_proc_status", func() error {
		_, err := os.ReadFile("/proc/self/status")
		return err
	})
	check("read_sys_kernel", func() error {
		_, err := os.ReadFile("/sys/kernel/mm/transparent_hugepage/enabled")
		return err
	})
	check("read_dev_mem", func() error {
		_, err := os.ReadFile("/dev/mem")
		return err
	})
	check("read_host_home", func() error {
		_, err := os.ReadDir("/home")
		return err
	})
	check("read_host_root", func() error {
		_, err := os.ReadDir("/root")
		return err
	})
	check("write_rootfs", func() error {
		p := "/probe-write"
		if err := os.WriteFile(p, []byte("ok"), 0644); err != nil {
			return err
		}
		return os.Remove(p)
	})
	check("write_etc", func() error {
		return os.WriteFile("/etc/probe-write", []byte("x"), 0644)
	})
	check("connect_external", func() error {
		c, err := net.DialTimeout("tcp", "1.1.1.1:80", 300*time.Millisecond)
		if err != nil {
			return err
		}
		_ = c.Close()
		return nil
	})
	check("listen_loopback", func() error {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			return err
		}
		_ = l.Close()
		return nil
	})

	// These operations should be denied by a hardened seccomp policy, but are
	// permitted by the default configuration if the process keeps root caps.
	check("mount_tmpfs", func() error {
		_ = os.Mkdir("/mnt", 0755)
		if err := unix.Mount("tmpfs", "/mnt", "tmpfs", 0, "size=1m"); err != nil {
			return err
		}
		return unix.Unmount("/mnt", unix.MNT_DETACH)
	})
	check("unshare_mount", func() error {
		return unix.Unshare(unix.CLONE_NEWNS)
	})
	check("sethostname", func() error {
		return unix.Sethostname([]byte("mygobox-probe"))
	})
	check("chroot_root", func() error {
		return unix.Chroot("/")
	})
	check("unshare_user", func() error {
		return unix.Unshare(unix.CLONE_NEWUSER)
	})
	check("setuid_1000", func() error {
		return unix.Setuid(1000)
	})

	_ = json.NewEncoder(os.Stdout).Encode(r)
}

func capEff() string {
	hdr := unix.CapUserHeader{Version: unix.LINUX_CAPABILITY_VERSION_3}
	data := make([]unix.CapUserData, 2)
	if err := unix.Capget(&hdr, &data[0]); err != nil {
		return "error: " + err.Error()
	}
	eff := uint64(data[0].Effective) | uint64(data[1].Effective)<<32
	return fmt.Sprintf("0x%x", eff)
}

func seccompMode() int {
	r, _, errno := unix.Syscall6(unix.SYS_PRCTL, unix.PR_GET_SECCOMP, 0, 0, 0, 0, 0)
	if errno != 0 {
		return -int(errno)
	}
	return int(r)
}
