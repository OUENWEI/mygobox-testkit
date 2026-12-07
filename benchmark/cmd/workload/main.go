// Command workload is the fixed, read-only benchmark payload.
//
// It reads its own executable image (the only file in the sandbox rootfs), hashes
// it deterministically and touches a fixed-size anonymous memory buffer. It
// never writes to the filesystem and never uses the network. The same binary
// is used for the baseline and for the sandboxed run, so the only difference
// between the two measurements is the execution path around it.
package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"runtime"
	"runtime/debug"
	"time"
)

const (
	// A ~46 KiB source bundle needs 4000 passes for ~184 MiB of hashing,
	// long enough that a few milliseconds of sandbox overhead is measurable.
	hashIterations  = 4000
	largeIterations = 40
	largeCodeBytes  = 1 << 20
	memoryMiB       = 16
)

type result struct {
	PID         int    `json:"pid"`
	ProcVisible bool   `json:"proc_visible"`
	CodePath    string `json:"code_path"`
	CodeBytes   int    `json:"code_bytes"`
	Checksum    string `json:"checksum"`
	MemoryMiB   int    `json:"memory_mib"`
	HashIters   int    `json:"hash_iters"`
	ElapsedUS   int64  `json:"elapsed_us"`
}

func main() {
	// One OS thread keeps the CPU work deterministic and makes the sandbox
	// CPU accounting easy to interpret.
	runtime.GOMAXPROCS(1)
	// The payload is short-lived; disabling the collector removes GC pauses
	// from the comparison without changing the peak memory footprint.
	debug.SetGCPercent(-1)

	started := time.Now()

	codePath := ""
	if len(os.Args) > 1 {
		codePath = os.Args[1]
	} else if _, err := os.Stat("/code.txt"); err == nil {
		codePath = "/code.txt"
	} else {
		codePath = os.Args[0]
	}
	if codePath == "" {
		codePath = "/app"
	}

	// Read-only: the sandbox rootfs contains the executable and code.txt.
	code, err := os.ReadFile(codePath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "read code: %v\n", err)
		os.Exit(2)
	}
	iters := hashIterations
	if len(code) > largeCodeBytes {
		iters = largeIterations
	}

	// Hash the code many times: a deterministic, read-only CPU workload.
	h := sha256.New()
	var codeDigest [sha256.Size]byte
	for i := 0; i < iters; i++ {
		h.Reset()
		_, _ = h.Write(code)
		h.Sum(codeDigest[:0])
	}

	// Touch a fixed amount of anonymous memory so peak RSS is meaningful.
	buf := make([]byte, memoryMiB<<20)
	for i := range buf {
		buf[i] = byte(i*31 + 17)
	}
	var memoryDigest [sha256.Size]byte
	h.Reset()
	_, _ = h.Write(buf)
	h.Sum(memoryDigest[:0])
	runtime.KeepAlive(buf)

	h.Reset()
	_, _ = h.Write(codeDigest[:])
	_, _ = h.Write(memoryDigest[:])
	var combined [sha256.Size]byte
	h.Sum(combined[:0])

	// In the sandbox /proc is not mounted in the chroot; in the baseline it is.
	_, procErr := os.Stat("/proc/self/status")

	res := result{
		PID:         os.Getpid(),
		ProcVisible: procErr == nil,
		CodePath:    codePath,
		CodeBytes:   len(code),
		Checksum:    hex.EncodeToString(combined[:16]),
		MemoryMiB:   memoryMiB,
		HashIters:   iters,
		ElapsedUS:   time.Since(started).Microseconds(),
	}
	_ = json.NewEncoder(os.Stdout).Encode(res)
}
