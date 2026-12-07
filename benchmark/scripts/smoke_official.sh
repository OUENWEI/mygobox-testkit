#!/usr/bin/env bash
# One end-to-end call of the public RunSandbox API, with a 3 s watchdog.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BENCH="$ROOT/benchmark"
export DOCKER_CONFIG="$BENCH/.dockerconfig"
mkdir -p "$DOCKER_CONFIG" "$BENCH/diagnostics"

"$BENCH/scripts/build.sh"
docker build -q -t mygobox-bench:local "$BENCH"
set +e
docker run --rm --privileged --cgroupns=host \
  --entrypoint /officialsmoke \
  mygobox-bench:local /workload \
  2>&1 | tee "$BENCH/diagnostics/official_api_smoke.txt"
rc=${PIPESTATUS[0]}
set -e
exit "$rc"
