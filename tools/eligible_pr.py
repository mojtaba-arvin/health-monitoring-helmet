#!/usr/bin/env python3
"""Resolve one eligible PR from the live open-PR collection.

The authorized merge workflow deliberately resolves by exact head SHA after
fetching open PRs. This avoids relying on the commit-to-PR association endpoint
inside workflow_run token contexts. Admission policy remains fail-closed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any


_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_MAINTAINER = "mojtaba-arvin"
_DEPENDABOT = "dependabot[bot]"
_DEPENDABOT_LABELS = frozenset({"dependencies", "allow-automation-commits"})


def eligible_pull_requests(pulls: list[dict[str, Any]], repo: str, head_sha: str) -> list[dict[str, Any]]:
    """Return only exact-head maintainer or narrowly eligible Dependabot PRs."""
    matches: list[dict[str, Any]] = []
    for pull in pulls:
        if not isinstance(pull, dict):
            continue
        if pull.get("state") != "open" or pull.get("draft") is not False:
            continue

        head = pull.get("head") or {}
        base = pull.get("base") or {}
        head_repo = head.get("repo") or {}
        if head.get("sha") != head_sha:
            continue
        if head_repo.get("full_name") != repo or base.get("ref") != "main":
            continue

        login = (pull.get("user") or {}).get("login")
        if login == _MAINTAINER:
            matches.append(pull)
            continue

        if login != _DEPENDABOT:
            continue
        labels = {
            label.get("name")
            for label in pull.get("labels", [])
            if isinstance(label, dict) and isinstance(label.get("name"), str)
        }
        if not str(head.get("ref", "")).startswith("dependabot/"):
            continue
        if not _DEPENDABOT_LABELS.issubset(labels):
            continue
        matches.append(pull)

    return matches


def resolve_eligible_pr(pulls: list[dict[str, Any]], repo: str, head_sha: str) -> dict[str, Any]:
    """Return a structured unique/no-match/ambiguous result."""
    if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("repo must be an owner/name locator")
    if not isinstance(head_sha, str) or not _SHA_RE.fullmatch(head_sha):
        raise ValueError("head_sha must be a full lowercase 40-character commit SHA")
    if not isinstance(pulls, list):
        raise ValueError("open PR input must be a JSON array")

    matches = eligible_pull_requests(pulls, repo, head_sha)
    if not matches:
        return {"status": "no_match", "match_count": 0}
    if len(matches) != 1:
        return {"status": "ambiguous", "match_count": len(matches)}
    number = matches[0].get("number")
    if not isinstance(number, int) or number <= 0:
        raise ValueError("eligible PR has no valid numeric issue number")
    return {"status": "unique", "match_count": 1, "pr_number": number}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    try:
        pulls = json.load(sys.stdin)
        result = resolve_eligible_pr(pulls, args.repo, args.head)
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        print(f"eligible-pr: invalid input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
