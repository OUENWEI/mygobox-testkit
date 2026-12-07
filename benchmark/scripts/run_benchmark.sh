#!/usr/bin/env bash
# Run the 50-round benchmark in a privileged, cgroup-v2 container and render
# the report + chart. Run as a normal user with access to the Docker daemon.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BENCH="$ROOT/benchmark"
ROUNDS="${1:-50}"
WARMUP="${2:-2}"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker not found. On a root Linux host you can instead run:" >&2
  echo "  sudo $BENCH/bin/stackbench --rounds $ROUNDS --warmup $WARMUP \\" >&2
  echo "    --workload $BENCH/bin/workload --code $BENCH/data/code_bundle.txt --out $BENCH/results" >&2
  exit 2
fi

# The harness home directory may be read-only (DSH sandbox). Keep Docker's
# client state inside the workspace.
export DOCKER_CONFIG="$BENCH/.dockerconfig"
mkdir -p "$DOCKER_CONFIG"

"$BENCH/scripts/build.sh"
docker build -q -t mygobox-bench:local "$BENCH"

mkdir -p "$BENCH/results"
rm -f "$BENCH/results/results.jsonl" \
      "$BENCH/results/metadata.json" \
      "$BENCH/results/summary.json" \
      "$BENCH/results/summary.md" \
      "$BENCH/results/results.csv" \
      "$BENCH/results/benchmark.svg" \
      "$BENCH/results/benchmark.png" \
      "$BENCH/results/run.log"

echo "running $ROUNDS rounds (warmup $WARMUP/mode) in privileged cgroup v2 container"
set +e
docker run --rm \
  --privileged \
  --cgroupns=host \
  --name "mygobox-bench-$$" \
  -v "$BENCH/results:/out" \
  mygobox-bench:local \
  --rounds "$ROUNDS" \
  --warmup "$WARMUP" \
  --workload /workload \
  --code /data/code_bundle.txt \
  --out /out 2>&1 | tee "$BENCH/results/run.log"
rc=${PIPESTATUS[0]}
set -e
if [[ $rc -ne 0 ]]; then
  echo "benchmark failed with exit code $rc" >&2
  exit "$rc"
fi

python3 "$BENCH/scripts/plot.py" --results-dir "$BENCH/results"
echo "report: $BENCH/results/summary.md"
echo "chart:  $BENCH/results/benchmark.png"
