#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../compare"
export DOCKER_CONFIG="$PWD/../../.dockerconfig"
mkdir -p "$DOCKER_CONFIG"
docker build -q -t sandbox-compare:local . >/dev/null
OUT="$PWD/../security/results"
mkdir -p "$OUT"
rm -rf "$OUT"/*
docker run --rm --privileged \
  -v "$OUT:/out" \
  --entrypoint /bin/bash \
  sandbox-compare:local \
  -c '/harness/setup_cgroup.sh && python3 /harness/security.py --out /out'
