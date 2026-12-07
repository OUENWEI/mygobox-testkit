# Consistent benchmark environment

The comparison image is the environment boundary. Every system in this
directory sees the same workload and the same 32 MiB I/O file:

```text
/usr/local/bin/workload
/usr/share/io.bin
```

The base image is `sandbox-compare:local`; the go-judge extension is
`sandbox-compare:go-judge`.

## What is held constant

- Debian trixie-slim base image;
- Linux kernel and cgroup v2 namespace;
- `--privileged` container;
- `/harness/setup_cgroup.sh` moves all processes into `/sys/fs/cgroup/init`
  and enables `cpu memory pids` on the root;
- the same static Go workload binary and the same 32 MiB file;
- `GOMAXPROCS=1`, `procLimit=64` for go-judge;
- serial requests, no concurrency;
- 20 startup, 10 memory/CPU/I/O, 6 throughput batches, 5 limit runs.

## What is not identical

The systems have different process models and isolation defaults:

| System | Runtime model |
|---|---|
| mygobox | Go library + pre-exec launcher |
| go-sandbox | `runprog` container runner |
| isolate | C CLI |
| nsjail | C++ CLI |
| go-judge | HTTP service + prefork containers |

The benchmark measures **execution overhead under each default configuration**,
not equal isolation strength.

## go-judge exception

Stock `criyle/go-judge:v1.14.2` cannot start containers on this host:

```text
execve: start: /bin/echo: clone: resource temporarily unavailable
```

The image uses a local build with the clone3 probe disabled, so go-judge uses
its fallback path. The server runs with `-pre-fork 1 -parallelism 1` inside the
same container and uses the base image's `/usr/local/bin/workload` and
`/usr/share/io.bin`.

This is **go-judge v1.14.2 fallback mode**, not the stock image binary.

## Build and run

```bash
cd benchmark/compare

# Build the patched server first (see GO_JUDGE_REPORT.md).
# Put it at bin/go-judge-patched, then:
docker build -f Dockerfile.go-judge -t sandbox-compare:go-judge .

mkdir -p /tmp/gj-out
docker run --rm --privileged \
  -v /tmp/gj-out:/out \
  --entrypoint /bin/bash sandbox-compare:go-judge \
  -c '/harness/setup_cgroup.sh && /harness/run_go_judge.sh'
```

Output:

```text
/tmp/gj-out/go-judge-results.json
```

A second run was also recorded as `go-judge-results-run2.json` to show run-to-run
variation.

## Why this matters

The first go-judge attempts ran the server outside this prepared cgroup setup
and with a custom mount. In the consistent image, prefork containers are
effective: startup drops from ~19 ms (API wall) to ~2.8 ms and throughput rises
from ~57/s to ~339/s. That changes the Go-native ranking, so the environment is
part of the result, not an implementation detail.
