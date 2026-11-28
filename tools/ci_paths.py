#!/usr/bin/env python3
"""Classify changed paths for safe documentation-only CI admission."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import PurePosixPath


def is_documentation_only(paths: list[str]) -> bool:
    """Return true only for a non-empty change set limited to documentation paths."""
    if not paths:
        return False
    for raw_path in paths:
        path = PurePosixPath(raw_path)
        if raw_path.startswith(("firmware/", "hil/", "sim/", "contracts/", "proto/", "crates/", "tests/", "tools/", ".github/")):
            return False
        if raw_path.startswith("docs/"):
            continue
        if raw_path.startswith("evidence/protocols/"):
            continue
        if path.suffix.lower() == ".md":
            continue
        return False
    return True


def changed_paths(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "-z", f"{base}...{head}"],
        check=True,
        capture_output=True,
    )
    return [item.decode("utf-8", errors="surrogateescape") for item in result.stdout.split(b"\0") if item]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    paths = changed_paths(args.base, args.head)
    docs_only = is_documentation_only(paths)
    output = f"docs_only={'true' if docs_only else 'false'}\nchanged_count={len(paths)}\n"
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as stream:
            stream.write(output)
    else:
        sys.stdout.write(output)
    print(f"CI path classification: {len(paths)} changed paths; docs_only={str(docs_only).lower()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
