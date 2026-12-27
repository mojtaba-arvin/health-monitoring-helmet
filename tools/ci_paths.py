#!/usr/bin/env python3
"""Classify changed paths into conservative, complete T1 validation suites."""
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
        if raw_path.startswith("docs/plan/tasks/") or raw_path == "profiles/catalog.yaml":
            return False
        if raw_path.startswith(("firmware/", "hil/", "sim/", "contracts/", "proto/", "crates/", "tests/", "tools/", "profiles/", ".github/")):
            return False
        if raw_path.startswith(("docs/", "evidence/protocols/")) or path.suffix.lower() == ".md":
            continue
        return False
    return True


def has_documentation_changes(paths: list[str]) -> bool:
    """Match the ci-docs path filter so T1 does not duplicate its checks."""
    return any(
        raw_path.startswith(("docs/", "evidence/protocols/"))
        or PurePosixPath(raw_path).suffix.lower() == ".md"
        for raw_path in paths
    )


def classify_paths(paths: list[str]) -> tuple[bool, str]:
    """Return (docs_only, suite); unknown or mixed implementation paths fail closed."""
    if not paths:
        return False, "full"
    if is_documentation_only(paths):
        return True, "docs"

    families: set[str] = set()
    for raw_path in paths:
        path = PurePosixPath(raw_path)
        if raw_path.startswith("docs/plan/tasks/") or raw_path == "profiles/catalog.yaml":
            families.add("python")
        elif raw_path.startswith("crates/"):
            families.add("rust")
        elif (raw_path.startswith("tools/") or raw_path.startswith("tests/")) and path.suffix == ".py":
            families.add("python")
        else:
            families.add("full")
    if families == {"rust"}:
        return False, "rust"
    if families == {"python"}:
        return False, "python"
    return False, "full"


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
    docs_only, suite = classify_paths(paths)
    output = (
        f"docs_only={'true' if docs_only else 'false'}\n"
        f"docs_changed={'true' if has_documentation_changes(paths) else 'false'}\n"
        f"suite={suite}\n"
        f"changed_count={len(paths)}\n"
    )
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as stream:
            stream.write(output)
    else:
        sys.stdout.write(output)
    print(f"CI path classification: {len(paths)} changed paths; suite={suite}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
