// Command mygoboxrun is the CLI adapter around engine.RunSandbox used by the
// cross-sandbox comparison harness.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"time"

	engine "github.com/OUENWEI/mygobox/sandbox"
	"github.com/OUENWEI/mygobox/sandbox/public"
)

func main() {
	bin := flag.String("bin", "/usr/local/bin/workload", "workload binary")
	code := flag.String("code", "", "optional read-only data/code file")
	timeMs := flag.Int64("time-ms", 5000, "time limit")
	memMB := flag.Int64("mem-mb", 256, "memory limit MiB")
	name := flag.String("name", "", "cgroup/workspace name")
	seccompEnabled := flag.Bool("seccomp", true, "enable seccomp-BPF allowlist")
	usernsEnabled := flag.Bool("userns", true, "enable user namespace + UID/GID mapping")
	seccompLauncher := flag.String("seccomp-launcher", "", "optional external pre-exec helper")
	flag.Parse()
	if *name == "" {
		*name = fmt.Sprintf("cmp_%d_%d", os.Getpid(), time.Now().UnixNano()%1_000_000)
	}

	cfg := public.SandboxConfig{
		Name:            *name,
		CodePath:        *code,
		TimeLimitMs:     *timeMs,
		MemoryLimitMB:   *memMB,
		CPUQuota:        100000,
		OutputLimitKB:   64,
		PidLimit:        32,
		EnableNetwork:   false,
		DisableSeccomp:  !*seccompEnabled,
		DisableUserNS:   !*usernsEnabled,
		SeccompLauncher: *seccompLauncher,
	}
	res := engine.RunSandbox(cfg, *bin)
	out := map[string]any{
		"verdict":    res.Verdict,
		"time_us":    res.TimeUsed.Microseconds(),
		"memory_kb":  res.MemoryUsed,
		"max_rss_kb": res.MaxRSSKB,
		"stdout_len": len(res.Stdout),
		"stderr_len": len(res.Stderr),
	}
	_ = json.NewEncoder(os.Stdout).Encode(out)
}
