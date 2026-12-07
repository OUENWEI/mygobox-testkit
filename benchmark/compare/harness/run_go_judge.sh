#!/usr/bin/env bash
set -euo pipefail
/usr/local/bin/go-judge-patched -pre-fork 1 -parallelism 1 -http-addr :5050 >/tmp/go-judge.log 2>&1 &
PID=$!
trap 'kill "$PID" 2>/dev/null || true' EXIT
for _ in $(seq 1 100); do
  if curl -s -o /dev/null http://127.0.0.1:5050/; then break; fi
  sleep 0.1
done
python3 /harness/go_judge_env.py --out /out
