// Command sleepwork is a supplementary OJ probe: it sleeps for one second and
// performs no CPU or memory work. Comparing it with the direct baseline isolates
// the part of the sandbox overhead that scales with the time a test case lives
// (notably the 1 ms OOM polling loop) from the fixed setup/teardown cost.
package main

import (
	"encoding/json"
	"os"
	"time"
)

const sleepFor = time.Second

func main() {
	started := time.Now()
	time.Sleep(sleepFor)
	_, procErr := os.Stat("/proc/self/status")
	_ = json.NewEncoder(os.Stdout).Encode(map[string]any{
		"pid":          os.Getpid(),
		"proc_visible": procErr == nil,
		"code_path":    "sleep",
		"code_bytes":   0,
		"checksum":     "sleep-1s",
		"memory_mib":   0,
		"hash_iters":   0,
		"elapsed_us":   time.Since(started).Microseconds(),
	})
}
