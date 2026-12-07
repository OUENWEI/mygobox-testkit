#!/bin/bash
# Prepare a private cgroup namespace for the comparison arena.
set -euo pipefail

if [ ! -f /sys/fs/cgroup/cgroup.controllers ]; then
  echo "cgroup v2 is required" >&2
  exit 2
fi

# The container's cgroup is the root of this namespace. Move every process
# into /init so controllers can be enabled at the root, then let each sandbox
# create its own child cgroups below the root.
mkdir -p /sys/fs/cgroup/init
for p in /proc/[0-9]*; do
  pid="${p#/proc/}"
  echo "$pid" > /sys/fs/cgroup/init/cgroup.procs 2>/dev/null || true
done
echo "+cpu +memory +pids" > /sys/fs/cgroup/cgroup.subtree_control

mkdir -p /sys/fs/cgroup/isolate
echo "+cpu +memory +pids" > /sys/fs/cgroup/isolate/cgroup.subtree_control || true
mkdir -p /run/isolate/locks /var/local/lib/isolate

if command -v isolate >/dev/null 2>&1; then
  isolate --init --cg --box-id=0 >/dev/null
  box="/var/local/lib/isolate/0/box"
  if [ -d "$box" ]; then
    cp /usr/local/bin/workload "$box/workload"
    chmod 755 "$box/workload"
  fi
fi

# Make the result files writable by the host user when mounted out.
umask 0022
