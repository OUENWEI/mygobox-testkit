#!/usr/bin/env bash
set -euo pipefail
BENCH="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DOCKER_CONFIG="$BENCH/../../.dockerconfig"
mkdir -p "$DOCKER_CONFIG" "$BENCH/results"
docker build -q -t sandbox-compare:local "$BENCH"
rm -rf "$BENCH/results"/*
docker run --rm --privileged \
  -v "$BENCH/results:/out" \
  --entrypoint /bin/bash sandbox-compare:local \
  -c '/harness/setup_cgroup.sh && python3 /harness/run_bench.py --out /out'
python3 "$BENCH/plot_compare.py"
python3 "$BENCH/plot_purego.py"
python3 "$BENCH/summarize_compare.py"
