#!/usr/bin/env python3
"""Reject oversized tracked blobs and raw recording/data files."""
from __future__ import annotations
import os
import subprocess
import sys

MAX_BLOB_BYTES = 200 * 1024
FORBIDDEN_SUFFIXES = {".parquet", ".npz", ".npy", ".pcap"}

def main() -> int:
    result = subprocess.run(["git", "ls-files", "-z"], check=True, capture_output=True)
    paths = [p.decode("utf-8", errors="surrogateescape") for p in result.stdout.split(b"\0") if p]
    violations: list[str] = []
    for path in paths:
        if any(path.lower().endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
            violations.append(f"{path}: raw data/recording files are forbidden")
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size > MAX_BLOB_BYTES:
            violations.append(f"{path}: {size} bytes exceeds {MAX_BLOB_BYTES}")
    if violations:
        print("\n".join(violations), file=sys.stderr)
        return 1
    print(f"size-guard: {len(paths)} tracked paths checked")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
