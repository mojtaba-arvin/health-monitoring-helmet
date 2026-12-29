#!/usr/bin/env python3
"""Detect policy violations across a main-branch commit range; this is not preventive protection."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Keep this allowlist and the required scoped header aligned with
# docs/commit-message-policy.md and scripts/check_commit_message.py.
CONVENTIONAL_COMMIT = re.compile(
    r"^(?:feat|fix|test|docs|refactor|perf|ci|build|chore|audit|quality|style)"
    r"\([a-z0-9]+(?:-[a-z0-9]+)*\)!?: [a-z].+"
)
ISSUE_REFERENCE = re.compile(
    r"\b(?:Issues?\s*:?\s*(?:[\w.-]+/[\w.-]+)?#\d+|"
    r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+(?:[\w.-]+/[\w.-]+)?#\d+)\b",
    re.IGNORECASE,
)


def command(args: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(
        args,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def fail(errors: list[str], message: str) -> None:
    errors.append(message)
    print(f"::error::{message}", file=sys.stderr)


def associated_pull_requests(repository: str, commit_sha: str) -> list[dict[str, object]]:
    raw = command(["gh", "api", f"repos/{repository}/commits/{commit_sha}/pulls"])
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise RuntimeError("GitHub associated-pull-requests response was not a JSON array")
    return [item for item in parsed if isinstance(item, dict)]


def is_dependabot_dependency_pr(pr: dict[str, object]) -> bool:
    """Allow only authenticated Dependabot dependency PRs to omit an Issue link."""
    user = pr.get("user")
    if not isinstance(user, dict) or user.get("login") != "dependabot[bot]":
        return False
    labels = pr.get("labels")
    if not isinstance(labels, list):
        return False
    return any(
        isinstance(label, dict) and label.get("name") == "dependencies"
        for label in labels
    )


def validate_main_range(
    root: Path,
    *,
    before_sha: str,
    after_sha: str,
    event_created: str,
    repository: str,
) -> int:
    errors: list[str] = []
    zero_sha = "0" * 40

    if event_created.lower() == "true" or before_sha == zero_sha:
        fail(errors, "main was created or recreated unexpectedly")
        return 1
    if not before_sha or not after_sha:
        fail(errors, "main-guard event is missing before/after SHA")
        return 1

    try:
        command(["git", "merge-base", "--is-ancestor", before_sha, after_sha], cwd=root)
    except RuntimeError:
        fail(errors, "main history was rewritten or force-pushed")
        return 1

    try:
        commits = command(
            ["git", "rev-list", "--reverse", f"{before_sha}..{after_sha}"], cwd=root
        ).splitlines()
    except RuntimeError as exc:
        fail(errors, str(exc))
        return 1

    if not commits:
        print("main-guard: no new commits in audited range")
        return 0

    for commit_sha in commits:
        try:
            parent_line = command(
                ["git", "rev-list", "--parents", "-n", "1", commit_sha], cwd=root
            ).split()
            if len(parent_line) != 2:
                fail(
                    errors,
                    f"{commit_sha}: expected one parent (squash/linear history), "
                    f"found {max(0, len(parent_line) - 1)}",
                )
                continue

            subject = command(["git", "show", "-s", "--format=%s", commit_sha], cwd=root)
            # GitHub's merge API may append " (#123)" to the supplied
            # conventional title. Validate the title, not this generated suffix.
            normalized_subject = re.sub(r" \(#\d+\)$", "", subject)
            if not CONVENTIONAL_COMMIT.fullmatch(normalized_subject):
                fail(errors, f"{commit_sha}: non-conventional commit subject: {subject!r}")
                continue

            prs = associated_pull_requests(repository, commit_sha)
            merged_main_prs = [
                pr for pr in prs
                if isinstance(pr.get("base"), dict)
                and pr["base"].get("ref") == "main"
                and pr.get("merged_at")
            ]
            if not merged_main_prs:
                fail(
                    errors,
                    f"{commit_sha}: no merged pull request into main is associated "
                    "with this commit; likely direct push or unlinked merge",
                )
                continue

            pr = merged_main_prs[0]
            title = str(pr.get("title", ""))
            body = str(pr.get("body", ""))
            number = pr.get("number", "?")
            if not CONVENTIONAL_COMMIT.fullmatch(title):
                fail(errors, f"{commit_sha}: associated PR #{number} title is not Conventional Commit")
            if not ISSUE_REFERENCE.search(body) and not is_dependabot_dependency_pr(pr):
                fail(errors, f"{commit_sha}: associated PR #{number} body has no Issue reference")

        except (RuntimeError, json.JSONDecodeError) as exc:
            fail(errors, f"{commit_sha}: could not verify associated PR metadata: {exc}")

    if errors:
        print(f"main-guard: {len(errors)} violation(s) detected in audited main range", file=sys.stderr)
        return 1

    print(
        f"main-guard: verified {len(commits)} linear Conventional Commit(s) in audited main range; "
        "each is linked to a merged PR, with Issue references required except for validated "
        "Dependabot dependency updates"
    )
    print("::warning::This workflow detects violations after a main-branch change; it cannot prevent them.")
    return 0


def main() -> int:
    root = Path(os.environ.get("MAIN_GUARD_ROOT", str(ROOT))).resolve()
    return validate_main_range(
        root,
        before_sha=os.environ.get("BEFORE_SHA", ""),
        after_sha=os.environ.get("AFTER_SHA", ""),
        event_created=os.environ.get("EVENT_CREATED", "false"),
        repository=os.environ.get("GITHUB_REPOSITORY", ""),
    )


if __name__ == "__main__":
    raise SystemExit(main())
