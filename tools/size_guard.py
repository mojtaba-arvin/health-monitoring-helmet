#!/usr/bin/env python3
"""Reject oversized committed blobs and raw recording/data files."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BLOB_BYTES = 200 * 1024
FORBIDDEN_SUFFIXES = {
    ".parquet", ".csv", ".npz", ".npy", ".pcap", ".log",
    ".wav", ".flac", ".mp4", ".bin",
}


def check_repository(repo_root: Path) -> int:
    listing = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-s", "-z"],
        check=True,
        capture_output=True,
    ).stdout
    violations: list[str] = []
    entries = [entry for entry in listing.split(b"\0") if entry]
    for entry in entries:
        metadata, raw_path = entry.split(b"\t", maxsplit=1)
        mode, blob_sha, stage = metadata.split()
        path = raw_path.decode("utf-8", errors="surrogateescape")
        if stage != b"0":
            violations.append(f"{path}: unresolved index stage")
            continue
        if any(path.lower().endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
            violations.append(f"{path}: raw data/recording extension is forbidden")
            continue
        if mode == b"120000":
            continue
        size = int(
            subprocess.run(
                ["git", "-C", str(repo_root), "cat-file", "-s", blob_sha.decode()],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        if size > MAX_BLOB_BYTES:
            violations.append(
                f"{path}: committed blob is {size} bytes; limit is {MAX_BLOB_BYTES}"
            )
    if violations:
        print("\n".join(violations), file=sys.stderr)
        return 1
    print(f"size-guard: {len(entries)} index entries checked against committed blob sizes")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Git repository to inspect (defaults to this project's repository)",
    )
    args = parser.parse_args()
    return check_repository(args.root.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
