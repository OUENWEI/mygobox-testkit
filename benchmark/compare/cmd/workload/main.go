// Command workload is the common benchmark payload used by all sandboxes.
//
// It supports a small set of modes so the same static binary can measure
// startup, CPU, memory, file I/O and time-limit response. When no arguments are
// supplied it reads WL_MODE/WL_MS/WL_MB/WL_PATH/WL_SIZE_MB from the
// environment (mygobox cannot pass argv to the sandboxed binary).
package main

import (
	"crypto/sha256"
	"flag"
	"fmt"
	"io"
	"os"
	"runtime"
	"strconv"
	"time"
)

func main() {
	mode := flag.String("mode", env("WL_MODE", "noop"), "noop|sleep|busy|mem|read|limit|memhog")
	ms := flag.Int("ms", envInt("WL_MS", 100), "duration / hold time in ms")
	mb := flag.Int("mb", envInt("WL_MB", 64), "memory in MiB")
	path := flag.String("path", env("WL_PATH", "/usr/share/io.bin"), "file path for read mode")
	sizeMB := flag.Int("size-mb", envInt("WL_SIZE_MB", 32), "read size in MiB")
	flag.Parse()
	if flag.NArg() > 0 {
		// The sandbox adapters pass arguments; the environment is a fallback.
		switch flag.Arg(0) {
		case "noop", "sleep", "busy", "mem", "read", "limit", "memhog":
			*mode = flag.Arg(0)
		}
	}

	switch *mode {
	case "noop":
		return
	case "sleep":
		time.Sleep(time.Duration(*ms) * time.Millisecond)
	case "busy", "limit":
		deadline := time.Now().Add(time.Duration(*ms) * time.Millisecond)
		if *mode == "limit" {
			deadline = time.Now().Add(24 * time.Hour)
		}
		h := sha256.New()
		buf := make([]byte, 4096)
		for {
			h.Reset()
			_, _ = h.Write(buf)
			var sum [sha256.Size]byte
			h.Sum(sum[:0])
			runtime.KeepAlive(sum)
			if *mode == "busy" && time.Now().After(deadline) {
				break
			}
		}
	case "mem", "memhog":
		n := *mb << 20
		if *mode == "memhog" {
			n = 1024 << 20
		}
		buf := make([]byte, n)
		for i := 0; i < len(buf); i += 4096 {
			buf[i] = byte(i)
		}
		runtime.KeepAlive(buf)
		time.Sleep(time.Duration(*ms) * time.Millisecond)
	case "read":
		f, err := os.Open(*path)
		if err != nil {
			fmt.Fprintf(os.Stderr, "open %s: %v\n", *path, err)
			os.Exit(2)
		}
		defer f.Close()
		remain := int64(*sizeMB) << 20
		buf := make([]byte, 1<<20)
		var sum byte
		for remain > 0 {
			n, err := f.Read(buf)
			if n > 0 {
				for i := 0; i < n; i += 4096 {
					sum += buf[i]
				}
				remain -= int64(n)
			}
			if err != nil {
				if err == io.EOF {
					break
				}
				fmt.Fprintf(os.Stderr, "read %s: %v\n", *path, err)
				os.Exit(2)
			}
		}
		runtime.KeepAlive(sum)
	default:
		fmt.Fprintf(os.Stderr, "unknown mode %q\n", *mode)
		os.Exit(2)
	}
}

func env(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func envInt(key string, def int) int {
	if v := os.Getenv(key); v != "" {
		if n, err := strconv.Atoi(v); err == nil {
			return n
		}
	}
	return def
}
