// Command officialsmoke exercises the public RunSandbox entry point once with
// an external watchdog. It is a small end-to-end sanity check, not part of the
// 50-round measurements.
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"syscall"
	"time"

	engine "github.com/OUENWEI/mygobox/sandbox"
	"github.com/OUENWEI/mygobox/sandbox/public"
)

func main() {
	name := fmt.Sprintf("mygobox_official_%d", os.Getpid())
	cfg := public.SandboxConfig{
		Name:          name,
		TimeLimitMs:   500,
		MemoryLimitMB: 256,
		CPUQuota:      100000,
		OutputLimitKB: 64,
		PidLimit:      32,
	}
	bin := "/workload"
	if len(os.Args) > 1 {
		bin = os.Args[1]
	}

	done := make(chan public.Result, 1)
	started := time.Now()
	go func() {
		done <- engine.RunSandbox(cfg, bin)
	}()

	select {
	case res := <-done:
		out := map[string]any{
			"result":     "returned",
			"verdict":    res.Verdict,
			"elapsed_ms": time.Since(started).Milliseconds(),
			"stdout_len": len(res.Stdout),
			"stderr_len": len(res.Stderr),
			"memory_kb":  res.MemoryUsed,
		}
		_ = json.NewEncoder(os.Stdout).Encode(out)
	case <-time.After(3 * time.Second):
		cleanup(name)
		out := map[string]any{
			"result":     "hang",
			"timeout_ms": 3000,
			"detail":     "RunSandbox did not return within 3s",
		}
		_ = json.NewEncoder(os.Stdout).Encode(out)
		os.Exit(3)
	}
	cleanup(name)
}

func cleanup(name string) {
	_ = os.RemoveAll(filepath.Join("/tmp", "mygobox_"+name))
	path := filepath.Join("/sys/fs/cgroup", name)
	_ = os.RemoveAll(path)
	_ = syscall.Rmdir(path)
}
