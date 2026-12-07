// Command stackbench is the orchestrator and per-round measurement driver for
// the mygobox benchmark.
//
// Each measured round runs two fresh child processes of this same binary: one
// direct baseline and one sandboxed run of the unmodified public
// engine.RunSandbox entry point. A fresh process per measurement gives a
// clean, per-process VmHWM value for the supervisor without inheriting a
// previous round's high-water mark.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"

	engine "github.com/OUENWEI/mygobox/sandbox"
	"github.com/OUENWEI/mygobox/sandbox/cpu"
	"github.com/OUENWEI/mygobox/sandbox/public"
)

const (
	sandboxPrefix   = "mygobox_bench_"
	childTimeout    = 30 * time.Second
	defaultRounds   = 50
	defaultWarmups  = 2
	defaultWorkload = "/workload"
	defaultCode     = "/data/code_bundle.txt"
	defaultOut      = "/out"
)

type workloadOutput struct {
	PID         int    `json:"pid"`
	ProcVisible bool   `json:"proc_visible"`
	CodePath    string `json:"code_path"`
	CodeBytes   int    `json:"code_bytes"`
	Checksum    string `json:"checksum"`
	MemoryMiB   int    `json:"memory_mib"`
	HashIters   int    `json:"hash_iters"`
	ElapsedUS   int64  `json:"elapsed_us"`
}

type record struct {
	Mode    string `json:"mode"`
	Round   int    `json:"round"`
	Warmup  bool   `json:"warmup,omitempty"`
	Order   string `json:"order,omitempty"`
	Verdict string `json:"verdict"`
	Error   string `json:"error,omitempty"`

	WallUS int64 `json:"wall_us"`

	ChildCPUUS      int64 `json:"child_cpu_us"`
	SupervisorCPUUS int64 `json:"supervisor_cpu_us"`
	TotalCPUUS      int64 `json:"total_cpu_us"`

	WorkloadMaxRSSKB  int64  `json:"workload_maxrss_kb"`
	CgroupPeakKB      uint64 `json:"cgroup_peak_kb,omitempty"`
	SupervisorHWMKB   int64  `json:"supervisor_hwm_kb"`
	SupervisorHWMRead bool   `json:"supervisor_hwm_read"`

	WorkloadPID         int    `json:"workload_pid"`
	WorkloadProcVisible bool   `json:"workload_proc_visible"`
	CodePath            string `json:"code_path"`
	Checksum            string `json:"checksum"`
	CodeBytes           int    `json:"code_bytes"`
	HashIters           int    `json:"hash_iters"`
	WorkloadElapsedUS   int64  `json:"workload_elapsed_us"`
	StdoutBytes         int    `json:"stdout_bytes"`
	StderrBytes         int    `json:"stderr_bytes"`
	WorkloadParseError  string `json:"workload_parse_error,omitempty"`
}

type metadata struct {
	StartedAtUTC string         `json:"started_at_utc"`
	Rounds       int            `json:"rounds"`
	WarmupRounds int            `json:"warmup_rounds"`
	OrderPolicy  string         `json:"order_policy"`
	Workload     string         `json:"workload"`
	Code         string         `json:"code"`
	Config       map[string]any `json:"config"`
	Kernel       string         `json:"kernel"`
	CPUs         int            `json:"cpus"`
	GoVersion    string         `json:"go_version"`
	Hostname     string         `json:"hostname"`
	Cgroup       string         `json:"container_cgroup"`
	CgroupMount  string         `json:"cgroup_mount"`
	WorkloadSize int64          `json:"workload_size_bytes"`
	CodeSize     int64          `json:"code_size_bytes"`
	DriverSize   int64          `json:"driver_size_bytes"`
	Binary       string         `json:"binary"`
}

func main() {
	var (
		mode     = flag.String("mode", "orchestrator", "orchestrator|baseline|sandbox")
		rounds   = flag.Int("rounds", defaultRounds, "measured rounds")
		warmups  = flag.Int("warmup", defaultWarmups, "warmup rounds per mode")
		round    = flag.Int("round", 0, "round number for a single measurement")
		warmup   = flag.Bool("warmup-record", false, "mark this measurement as warmup")
		workload = flag.String("workload", defaultWorkload, "path to the workload binary")
		code     = flag.String("code", defaultCode, "read-only code bundle path")
		out      = flag.String("out", defaultOut, "output directory")
	)
	flag.Parse()

	if *mode != "orchestrator" {
		runSingle(*mode, *round, *warmup, *workload, *code)
		return
	}
	if os.Geteuid() != 0 {
		fmt.Fprintln(os.Stderr, "orchestrator must run as root (use a privileged container)")
		os.Exit(2)
	}
	if *rounds <= 0 {
		fmt.Fprintln(os.Stderr, "--rounds must be positive")
		os.Exit(2)
	}
	if err := os.MkdirAll(*out, 0755); err != nil {
		fmt.Fprintf(os.Stderr, "create output dir: %v\n", err)
		os.Exit(2)
	}
	exe, err := os.Executable()
	if err != nil {
		fmt.Fprintf(os.Stderr, "resolve executable: %v\n", err)
		os.Exit(2)
	}

	removed := cleanupStaleCgroups()
	meta := collectMetadata(exe, *workload, *code, *rounds, *warmups)
	if removed > 0 {
		meta.Config["stale_cgroups_removed_at_start"] = removed
	}
	if err := writeJSON(filepath.Join(*out, "metadata.json"), meta); err != nil {
		fmt.Fprintf(os.Stderr, "write metadata: %v\n", err)
		os.Exit(2)
	}

	resultsPath := filepath.Join(*out, "results.jsonl")
	resultsFile, err := os.OpenFile(resultsPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0666)
	if err != nil {
		fmt.Fprintf(os.Stderr, "open results: %v\n", err)
		os.Exit(2)
	}
	defer resultsFile.Close()

	fmt.Printf("mygobox benchmark: rounds=%d warmup=%d/mode cgroup=%s\n",
		*rounds, *warmups, meta.CgroupMount)

	for w := 1; w <= *warmups; w++ {
		for _, m := range orderFor(w) {
			rec, err := runChild(exe, m, 0, true, *workload, *code)
			if err != nil {
				fmt.Printf("  warmup %-8s failed: %v\n", m, err)
				continue
			}
			fmt.Printf("  warmup %-8s verdict=%-18s wall=%7.3fms\n",
				m, rec.Verdict, float64(rec.WallUS)/1000)
		}
	}

	errCount := 0
	written := 0
	for n := 1; n <= *rounds; n++ {
		order := orderFor(n)
		orderName := "baseline_first"
		if order[0] == "sandbox" {
			orderName = "sandbox_first"
		}
		for _, m := range order {
			rec, err := runChild(exe, m, n, false, *workload, *code)
			if err != nil {
				rec = record{
					Mode: m, Round: n, Order: orderName,
					Verdict: "Harness Error", Error: err.Error(),
				}
			}
			rec.Order = orderName
			line, _ := json.Marshal(rec)
			if _, werr := resultsFile.Write(append(line, '\n')); werr != nil {
				fmt.Fprintf(os.Stderr, "write result: %v\n", werr)
				os.Exit(2)
			}
			_ = resultsFile.Sync()
			written++
			if rec.Error != "" || rec.Verdict != "Success" || rec.WorkloadParseError != "" {
				errCount++
			}
			fmt.Printf("[%02d/%02d] %-8s verdict=%-18s wall=%8.3fms supervisor_hwm=%6dKB\n",
				n, *rounds, m, rec.Verdict, float64(rec.WallUS)/1000, rec.SupervisorHWMKB)
		}
	}

	if err := resultsFile.Chmod(0666); err != nil {
		fmt.Fprintf(os.Stderr, "chmod results: %v\n", err)
	}
	leftover := cleanupStaleCgroups()
	fmt.Printf("done: %d records, %d harness errors, %d leftover cgroups removed\n",
		written, errCount, leftover)

	if written != *rounds*2 {
		fmt.Fprintf(os.Stderr, "incomplete matrix: got %d records, want %d\n", written, *rounds*2)
		os.Exit(1)
	}
	if errCount != 0 {
		fmt.Fprintf(os.Stderr, "%d measurements failed\n", errCount)
		os.Exit(1)
	}
}

func orderFor(n int) []string {
	if n%2 == 0 {
		return []string{"baseline", "sandbox"}
	}
	return []string{"sandbox", "baseline"}
}

func runChild(exe, mode string, round int, warmup bool, workload, code string) (record, error) {
	args := []string{
		"--mode", mode,
		"--round", strconv.Itoa(round),
		"--workload", workload,
		"--code", code,
	}
	if warmup {
		args = append(args, "--warmup-record")
	}
	ctx, cancel := context.WithTimeout(context.Background(), childTimeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, exe, args...)
	cmd.WaitDelay = 2 * time.Second
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	runErr := cmd.Run()

	var rec record
	trimmed := bytes.TrimSpace(stdout.Bytes())
	if len(trimmed) > 0 {
		if err := json.Unmarshal(trimmed, &rec); err != nil {
			return rec, fmt.Errorf("decode child JSON: %w (stderr=%q)", err, tail(stderr.String(), 300))
		}
	}
	if runErr != nil && rec.Error == "" {
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			rec.Error = "child timed out"
		} else {
			rec.Error = fmt.Sprintf("child: %v (stderr=%q)", runErr, tail(stderr.String(), 300))
		}
	}
	if len(trimmed) == 0 {
		return rec, fmt.Errorf("child produced no JSON: %v (stderr=%q)", runErr, tail(stderr.String(), 300))
	}
	return rec, nil
}

func runSingle(mode string, round int, warmup bool, workload, code string) {
	if mode != "baseline" && mode != "sandbox" {
		fmt.Fprintf(os.Stderr, "invalid mode %q\n", mode)
		os.Exit(2)
	}
	rec := record{Mode: mode, Round: round, Warmup: warmup, Verdict: "Success"}

	selfBefore := selfCPU()
	var (
		stdout   []byte
		stderr   []byte
		verdict  string
		wall     time.Duration
		childCPU time.Duration
		maxRSSKB int64
		cgroupKB uint64
		hostPID  int
	)
	if mode == "sandbox" {
		name := fmt.Sprintf("%s%d_%d_%d", sandboxPrefix, os.Getpid(), round, time.Now().UnixNano()%1_000_000)
		cfg := public.SandboxConfig{
			Name:          name,
			CodePath:      code,
			TimeLimitMs:   5000,
			MemoryLimitMB: 256,
			CPUQuota:      100000, // 1.0 CPU
			OutputLimitKB: 64,
			PidLimit:      32,
			EnableNetwork: false,
		}
		started := time.Now()
		res := engine.RunSandbox(cfg, workload)
		wall = time.Since(started)
		stdout, stderr = res.Stdout, res.Stderr
		verdict = res.Verdict
		childCPU = res.TimeUsed
		maxRSSKB = res.MaxRSSKB
		cgroupKB = res.MemoryUsed
	} else {
		var cmd *exec.Cmd
		var runErr error
		started := time.Now()
		ctx, cancel := context.WithTimeout(context.Background(), childTimeout)
		defer cancel()
		cmd = exec.CommandContext(ctx, workload, code)
		cmd.WaitDelay = 2 * time.Second
		var errBuf bytes.Buffer
		cmd.Stderr = &errBuf
		stdout, runErr = cmd.Output()
		stderr = errBuf.Bytes()
		wall = time.Since(started)
		verdict = "Success"
		if runErr != nil {
			if errors.Is(ctx.Err(), context.DeadlineExceeded) {
				verdict = "Time Limit Exceeded"
			} else {
				verdict = "Runtime Error"
			}
		}
		if cmd.Process != nil {
			hostPID = cmd.Process.Pid
		}
		if cmd.ProcessState != nil {
			if ru, ok := cmd.ProcessState.SysUsage().(*syscall.Rusage); ok {
				maxRSSKB = ru.Maxrss
			}
			childCPU, _ = cpu.GetCPUTime(cmd)
		}
	}
	selfAfter := selfCPU()

	rec.Verdict = verdict
	rec.WallUS = wall.Microseconds()
	rec.ChildCPUUS = childCPU.Microseconds()
	rec.SupervisorCPUUS = (selfAfter - selfBefore).Microseconds()
	rec.TotalCPUUS = rec.ChildCPUUS + rec.SupervisorCPUUS
	rec.WorkloadMaxRSSKB = maxRSSKB
	rec.CgroupPeakKB = cgroupKB
	rec.WorkloadPID = hostPID
	rec.StdoutBytes = len(stdout)
	rec.StderrBytes = len(stderr)

	hwm, ok := vmHWMKB()
	rec.SupervisorHWMKB = hwm
	rec.SupervisorHWMRead = ok

	if len(stdout) > 0 {
		var wo workloadOutput
		if perr := json.Unmarshal(bytes.TrimSpace(stdout), &wo); perr != nil {
			rec.WorkloadParseError = perr.Error()
		} else {
			rec.WorkloadPID = wo.PID
			rec.WorkloadProcVisible = wo.ProcVisible
			rec.CodePath = wo.CodePath
			rec.Checksum = wo.Checksum
			rec.CodeBytes = wo.CodeBytes
			rec.HashIters = wo.HashIters
			rec.WorkloadElapsedUS = wo.ElapsedUS
		}
	} else if verdict == "Success" {
		rec.WorkloadParseError = "workload produced no stdout"
	}

	if err := json.NewEncoder(os.Stdout).Encode(rec); err != nil {
		fmt.Fprintf(os.Stderr, "encode record: %v\n", err)
		os.Exit(2)
	}
}

func selfCPU() time.Duration {
	var ru syscall.Rusage
	if err := syscall.Getrusage(syscall.RUSAGE_SELF, &ru); err != nil {
		return 0
	}
	return timeval(ru.Utime) + timeval(ru.Stime)
}

func timeval(tv syscall.Timeval) time.Duration {
	return time.Duration(tv.Sec)*time.Second + time.Duration(tv.Usec)*time.Microsecond
}

func vmHWMKB() (int64, bool) {
	data, err := os.ReadFile("/proc/self/status")
	if err != nil {
		return 0, false
	}
	for _, line := range strings.Split(string(data), "\n") {
		if !strings.HasPrefix(line, "VmHWM:") {
			continue
		}
		fields := strings.Fields(line)
		if len(fields) < 2 {
			return 0, false
		}
		v, err := strconv.ParseInt(fields[1], 10, 64)
		if err != nil {
			return 0, false
		}
		return v, true
	}
	return 0, false
}

func cleanupStaleCgroups() int {
	entries, err := os.ReadDir("/sys/fs/cgroup")
	if err != nil {
		return 0
	}
	removed := 0
	for _, e := range entries {
		if !strings.HasPrefix(e.Name(), sandboxPrefix) {
			continue
		}
		p := filepath.Join("/sys/fs/cgroup", e.Name())
		_ = os.RemoveAll(p)
		if syscall.Rmdir(p) == nil {
			removed++
		}
	}
	return removed
}

func collectMetadata(exe, workload, code string, rounds, warmups int) metadata {
	hostname, _ := os.Hostname()
	kernel, _ := os.ReadFile("/proc/sys/kernel/osrelease")
	cgroup, _ := os.ReadFile("/proc/self/cgroup")
	mounts, _ := os.ReadFile("/proc/mounts")
	mountLine := ""
	for _, line := range strings.Split(string(mounts), "\n") {
		f := strings.Fields(line)
		if len(f) >= 4 && f[1] == "/sys/fs/cgroup" && f[2] == "cgroup2" {
			mountLine = line
			break
		}
	}
	binSize, _ := fileSize(exe)
	workSize, _ := fileSize(workload)
	codeSize, _ := fileSize(code)

	return metadata{
		StartedAtUTC: time.Now().UTC().Format(time.RFC3339Nano),
		Rounds:       rounds,
		WarmupRounds: warmups,
		OrderPolicy:  "alternating; odd rounds sandbox-first, even rounds baseline-first",
		Workload:     workload,
		Code:         code,
		Config: map[string]any{
			"time_limit_ms":   5000,
			"memory_max_mib":  256,
			"cpu_quota":       1.0,
			"output_limit_kb": 64,
			"pid_limit":       32,
			"network":         false,
		},
		Kernel:       strings.TrimSpace(string(kernel)),
		CPUs:         runtime.NumCPU(),
		GoVersion:    runtime.Version(),
		Hostname:     hostname,
		Cgroup:       strings.TrimSpace(string(cgroup)),
		CgroupMount:  mountLine,
		WorkloadSize: workSize,
		CodeSize:     codeSize,
		DriverSize:   binSize,
		Binary:       exe,
	}
}

func fileSize(path string) (int64, error) {
	st, err := os.Stat(path)
	if err != nil {
		return 0, err
	}
	return st.Size(), nil
}

func writeJSON(path string, v any) error {
	data, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	if err := os.WriteFile(path, data, 0666); err != nil {
		return err
	}
	return os.Chmod(path, 0666)
}

func tail(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[len(s)-n:]
}
