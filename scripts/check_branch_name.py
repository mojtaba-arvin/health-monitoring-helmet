#!/usr/bin/env python3
"""Validate repository branch names against docs/branch-naming-policy.md."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TYPES = r"(?:feat|fix|test|docs|refactor|perf|ci|build|chore|audit|quality)"
CANONICAL_BRANCH_RE = re.compile(
    rf"^(?:{TYPES}/issue-[1-9][0-9]*|work/issue-[1-9][0-9]*-execution)$"
)
LEGACY_BRANCH_RE = re.compile(
    rf"^{TYPES}/issue-[1-9][0-9]*-[a-z0-9]+(?:-[a-z0-9]+)*$"
)
# Dependabot refs are bot-generated automation branches, not task branches.
# Keep the namespace limited to ecosystems configured in .github/dependabot.yml.
DEPENDABOT_ECOSYSTEMS = frozenset({"cargo", "docker", "pip", "github-actions", "github_actions"})
DEPENDABOT_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
LEGACY_BRANCH_FILE = (
    Path(__file__).resolve().parents[1]
    / ".orchestrator"
    / "legacy-branch-refs.json"
)


def _legacy_branch_refs() -> set[str]:
    """Load exact, temporary legacy refs; malformed/missing data fails closed."""
    try:
        data = json.loads(LEGACY_BRANCH_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        return set()
    refs = data.get("legacy_branch_refs")
    if not isinstance(refs, list):
        return set()
    return {
        ref
        for ref in refs
        if isinstance(ref, str) and LEGACY_BRANCH_RE.fullmatch(ref)
    }


def _valid_dependabot_branch(name: str) -> bool:
    parts = name.split("/")
    return (
        len(parts) >= 3
        and parts[0] == "dependabot"
        and parts[1] in DEPENDABOT_ECOSYSTEMS
        and all(DEPENDABOT_SEGMENT_RE.fullmatch(part) for part in parts[2:])
    )


def validate(name: str) -> list[str]:
    errors = []
    if not name:
        errors.append("branch name must not be empty")
    elif name in {"main", "HEAD"}:
        errors.append("protected/default refs are not task branches")
    elif name.startswith("dependabot/"):
        if not _valid_dependabot_branch(name):
            errors.append(
                "Dependabot refs must use a configured ecosystem and safe, "
                "non-empty lowercase path segments"
            )
    elif not CANONICAL_BRANCH_RE.fullmatch(name) and name not in _legacy_branch_refs():
        errors.append(
            "expected <type>/issue-<number> without a slug; "
            "legacy slug refs must be exact entries in "
            ".orchestrator/legacy-branch-refs.json"
        )
    if name.startswith("agent/"):
        errors.append("agent/* branches are prohibited")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch")
    args = parser.parse_args()
    errors = validate(args.branch)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"OK: {args.branch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
