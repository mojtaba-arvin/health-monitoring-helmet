#!/usr/bin/env python3
"""Classify changed paths into conservative, complete T1 validation suites."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import PurePosixPath


def classify_paths(paths: list[str]) -> tuple[bool, str]:
    """Return (docs_only, suite); unknown or mixed implementation paths fail closed."""
    if not paths:
        return False, "full"
    if all(
        path.startswith(("docs/", "evidence/protocols/"))
        or PurePosixPath(path).suffix.lower() == ".md"
        for path in paths
    ):
        return True, "docs"

    families: set[str] = set()
    for raw_path in paths:
        path = PurePosixPath(raw_path)
        if raw_path.startswith("crates/"):
            families.add("rust")
        elif raw_path.startswith("tools/") and path.suffix == ".py":
            families.add("python")
        else:
            families.add("full")
    if families == {"rust"}:
        return False, "rust"
    if families == {"python"}:
        return False, "python"
    return False, "full"


def is_documentation_only(paths: list[str]) -> bool:
    """Compatibility helper used by existing callers and regression tests."""
    return classify_paths(paths)[0]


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
