#!/usr/bin/env python3
"""Build the read-only source bundle used by the sandbox workload.

The sandboxed process only ever reads this file. Keeping it a generated copy of
the real sandbox sources means the benchmark workload is reading the code that
is under test, without giving the sandbox access to the repository.
"""
from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: gen_code_bundle.py <repo-root> <output>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]).resolve()

    files: list[Path] = []
    for name in ("README.md", "README_zh.md", "go.mod"):
        p = root / name
        if p.is_file():
            files.append(p)
    files.extend(sorted((root / "sandbox").rglob("*.go")))
    files.extend(sorted((root / "benchmark").rglob("*.go")))

    parts: list[str] = []
    for p in files:
        rel = p.relative_to(root).as_posix()
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        parts.append(f"// ===== {rel} =====\n{text}\n")
    bundle = "".join(parts)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(bundle, encoding="utf-8")
    print(f"code bundle: {out} ({len(bundle)} bytes, {len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
