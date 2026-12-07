#!/usr/bin/env bash
# Build the static benchmark binaries and the generated read-only code bundle.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BENCH="$ROOT/benchmark"
mkdir -p "$BENCH/bin" "$BENCH/data" "$BENCH/results" "$BENCH/diagnostics"

GO_BIN="${GO_BIN:-}"
if [[ -z "$GO_BIN" ]]; then
  for candidate in \
    "$(command -v go 2>/dev/null || true)" \
    "$HOME/sdk/go1.27.4/bin/go" \
    /usr/local/go/bin/go \
    /usr/lib/go-1.27/bin/go; do
    if [[ -n "$candidate" && -x "$candidate" ]] && "$candidate" version 2>/dev/null | grep -q 'go1\.27'; then
      GO_BIN="$candidate"
      break
    fi
  done
fi
if [[ -z "$GO_BIN" ]]; then
  echo "Go 1.27+ not found (go.mod requires go 1.27). Set GO_BIN=/path/to/go." >&2
  exit 2
fi

export GOTOOLCHAIN=local
export GOPROXY=off
export GOSUMDB=off
export CGO_ENABLED=0
export GOCACHE="$BENCH/.gocache"
mkdir -p "$GOCACHE"

python3 "$BENCH/scripts/gen_code_bundle.py" "$ROOT" "$BENCH/data/code_bundle.txt"

cd "$ROOT"
build() {
  local out="$1" pkg="$2"
  "$GO_BIN" build -trimpath -buildvcs=false -ldflags='-s -w' -o "$out" "$pkg"
  echo "built $out ($(stat -c%s "$out") bytes)"
}
build "$BENCH/bin/workload" ./benchmark/cmd/workload
build "$BENCH/bin/stackbench" ./benchmark/cmd/stackbench
build "$BENCH/bin/officialsmoke" ./benchmark/cmd/officialsmoke
# Supplementary OJ probe (not copied into the benchmark image; mount it when used).
build "$BENCH/bin/sleepwork" ./benchmark/cmd/sleepwork

file "$BENCH/bin/workload" "$BENCH/bin/stackbench" "$BENCH/bin/officialsmoke" | sed 's/^/  /'
