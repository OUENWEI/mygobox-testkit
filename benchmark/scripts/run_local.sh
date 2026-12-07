#!/usr/bin/env bash
# Run the benchmark directly as root on Linux with cgroup v2 mounted rw.
# Use this when Docker is unavailable; a privileged container is the safer
# option because the sandbox creates host cgroups and namespaces.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BENCH="$ROOT/benchmark"
ROUNDS="${1:-50}"
WARMUP="${2:-2}"

if [[ $EUID -ne 0 ]]; then
  echo "must run as root: sudo $0 ${ROUNDS} ${WARMUP}" >&2
  exit 2
fi
if [[ ! -w /sys/fs/cgroup ]]; then
  echo "/sys/fs/cgroup is not writable; cgroup v2 with delegation is required" >&2
  exit 2
fi

"$BENCH/scripts/build.sh"
mkdir -p "$BENCH/results"
"$BENCH/bin/stackbench" \
  --rounds "$ROUNDS" \
  --warmup "$WARMUP" \
  --workload "$BENCH/bin/workload" \
  --code "$BENCH/data/code_bundle.txt" \
  --out "$BENCH/results"
python3 "$BENCH/scripts/plot.py" --results-dir "$BENCH/results"
