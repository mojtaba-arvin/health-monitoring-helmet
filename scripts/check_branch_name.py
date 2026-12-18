#!/usr/bin/env python3
"""Validate repository branch names against docs/branch-naming-policy.md."""
from __future__ import annotations
import argparse
import re
import sys
BRANCH_RE = re.compile(r"^(?:(?:feat|fix|test|docs|refactor|perf|ci|build|chore|audit|quality)/issue-[1-9][0-9]*-[a-z0-9]+(?:-[a-z0-9]+)*|work/issue-[1-9][0-9]*-execution)$")
def validate(name: str) -> list[str]:
    errors = []
    if not name:
        errors.append("branch name must not be empty")
    elif name in {"main", "HEAD"}:
        errors.append("protected/default refs are not task branches")
    elif not BRANCH_RE.fullmatch(name):
        errors.append("expected <type>/issue-<number>-<lowercase-kebab-slug>")
    if name.startswith("agent/"):
        errors.append("agent/* branches are prohibited")
    return errors
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch")
    args = parser.parse_args()
    errors = validate(args.branch)
    if errors:
        for error in errors: print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"OK: {args.branch}")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
