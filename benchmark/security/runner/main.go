// Command securityrun invokes engine.RunSandbox with the security probe and
// prints engine metadata plus the probe's stdout.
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
	bin := flag.String("bin", "/usr/local/bin/securityprobe", "probe binary")
	seccomp := flag.Bool("seccomp", true, "enable seccomp")
	userns := flag.Bool("userns", true, "enable user namespace + UID/GID mapping")
	launcher := flag.String("seccomp-launcher", "", "optional external pre-exec helper")
	name := flag.String("name", "", "sandbox name")
	flag.Parse()
	if *name == "" {
		*name = fmt.Sprintf("secprobe_%d_%d", os.Getpid(), time.Now().UnixNano()%1_000_000)
	}
	res := engine.RunSandbox(public.SandboxConfig{
		Name:            *name,
		TimeLimitMs:     5000,
		MemoryLimitMB:   256,
		CPUQuota:        100000,
		OutputLimitKB:   64,
		PidLimit:        32,
		EnableNetwork:   false,
		DisableSeccomp:  !*seccomp,
		DisableUserNS:   !*userns,
		SeccompLauncher: *launcher,
	}, *bin)
	_ = json.NewEncoder(os.Stdout).Encode(map[string]any{
		"verdict":    res.Verdict,
		"stdout":     string(res.Stdout),
		"stderr":     string(res.Stderr),
		"time_us":    res.TimeUsed.Microseconds(),
		"memory_kb":  res.MemoryUsed,
		"max_rss_kb": res.MaxRSSKB,
		"parent_uid": os.Getuid(),
		"parent_gid": os.Getgid(),
	})
}
