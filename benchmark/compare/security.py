#!/usr/bin/env python3
"""Run the sandbox security probe in default and seccomp-hardened modes."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

PROBE = "/usr/local/bin/securityprobe"
RUNNER = "/usr/local/bin/securityrun"


def run(mode: str, seccomp: bool, userns: bool) -> dict:
    cmd = [
        RUNNER,
        "--bin", PROBE,
        "--seccomp=" + ("true" if seccomp else "false"),
        "--userns=" + ("true" if userns else "false"),
        "--name", "sec_" + mode.replace("-", "_"),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise SystemExit(f"{mode}: runner rc={p.returncode} stderr={p.stderr}")
    outer = json.loads(p.stdout)
    inner = json.loads(outer["stdout"])
    return {"mode": mode, "outer": outer, "probe": inner}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/out")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    modes = [
        ("default", True, True),
        ("seccomp-only", True, False),
        ("legacy", False, False),
    ]
    results = [run(name, seccomp, userns) for name, seccomp, userns in modes]
    for item in results:
        (out / f"security_{item['mode'].replace('-', '_')}.json").write_text(
            json.dumps(item, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def col(item, key):
        return item["probe"].get(key, "")

    header = "| Check | " + " | ".join(item["mode"] for item in results) + " |"
    sep = "|---|" + "|".join("---" for _ in results) + "|"
    rows = [
        ("uid", "uid"), ("pid", "pid"), ("ppid", "ppid"),
        ("cap_eff", "cap_eff"), ("seccomp_mode", "seccomp_mode"),
        ("root_entries", "root_entries"), ("root_mode", "root_mode"),
        ("root_uid", "root_uid"),
    ]
    lines = ["# Security probe matrix", "", header, sep]
    for label, key in rows:
        vals = []
        for item in results:
            v = col(item, key)
            if isinstance(v, list):
                v = ", ".join(v)
            vals.append(str(v))
        lines.append(f"| {label} | " + " | ".join(vals) + " |")
    checks = sorted(set().union(*(item["probe"]["checks"] for item in results)))
    for c in checks:
        lines.append(f"| {c} | " + " | ".join(
            item["probe"]["checks"].get(c, "") for item in results
        ) + " |")
    lines += ["", "`ALLOWED` means the operation succeeded; `DENIED` means it returned an error."]
    (out / "security_matrix.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
