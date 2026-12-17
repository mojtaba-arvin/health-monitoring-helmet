"""Resolve the detective main-guard range from Authorized merge workflow metadata."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def command(args: list[str], *, cwd: Path) -> str:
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


def is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode not in (0, 1):
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"git merge-base failed: {detail}")
    return result.returncode == 0


def first_parent(root: Path, commit_sha: str) -> str:
    line = command(
        ["git", "rev-list", "--parents", "-n", "1", commit_sha],
        cwd=root,
    ).split()
    if len(line) != 2 or line[0] != commit_sha or not FULL_SHA.fullmatch(line[1]):
        raise RuntimeError(
            f"{commit_sha} must have exactly one parent (squash/linear history)"
        )
    return line[1]


def resolve_main_guard_range(
    root: Path,
    *,
    head_sha: str,
    associated_prs: list[dict[str, Any]],
    successful_runs: list[dict[str, Any]],
) -> dict[str, str]:
    if not FULL_SHA.fullmatch(head_sha):
        raise RuntimeError("Authorized merge workflow run head SHA must be a full lowercase SHA")

    after_sha = command(["git", "rev-parse", "origin/main"], cwd=root)
    if not FULL_SHA.fullmatch(after_sha):
        raise RuntimeError("current origin/main does not resolve to a full commit SHA")
    if not is_ancestor(root, head_sha, after_sha):
        raise RuntimeError(
            "Authorized merge workflow run head SHA is not an ancestor of current main; "
            "main history may have been rewritten"
        )

    exact_merged_prs = [
        item for item in associated_prs
        if isinstance(item, dict)
        and item.get("merge_commit_sha") == head_sha
        and item.get("merged_at")
        and isinstance(item.get("base"), dict)
        and item["base"].get("ref") == "main"
    ]
    if len(exact_merged_prs) > 1:
        raise RuntimeError("more than one merged main PR claims the same merge commit SHA")

    if exact_merged_prs:
        event_before = first_parent(root, head_sha)
        pr_number = str(exact_merged_prs[0].get("number", ""))
        print(f"main-guard resolver: workflow head is merged PR #{pr_number} at {head_sha}")
    elif head_sha == after_sha:
        # A current-main head with no PR association must itself be audited, not skipped.
        event_before = first_parent(root, head_sha)
        pr_number = ""
        print(
            "::warning::Current main head has no exact merged-PR association; "
            "the detector will audit it from its first parent."
        )
    else:
        # workflow_run metadata may be the main baseline captured before the merge.
        event_before = head_sha
        pr_number = ""
        print(
            f"main-guard resolver: workflow head {head_sha} is a pre-merge main baseline"
        )

    valid_runs = [
        item for item in successful_runs
        if isinstance(item, dict) and isinstance(item.get("run_number"), int)
    ]
    latest_run = max(valid_runs, key=lambda item: item["run_number"], default=None)
    if latest_run is not None:
        baseline = latest_run["head_sha"]
        if not FULL_SHA.fullmatch(baseline):
            raise RuntimeError("latest successful main-guard run has an invalid head SHA")
        if not is_ancestor(root, baseline, after_sha):
            raise RuntimeError(
                "latest successful main-guard baseline is not an ancestor of current main"
            )
        before_sha = baseline
        print(f"main-guard resolver: reusing successful baseline {before_sha}")
    else:
        before_sha = event_before
        print(
            "::warning::No prior successful main-guard run; "
            f"audit starts at event baseline {before_sha}."
        )

    if not is_ancestor(root, before_sha, after_sha):
        raise RuntimeError("resolved main-guard before SHA is not an ancestor of current main")
    return {
        "before_sha": before_sha,
        "after_sha": after_sha,
        "pr_number": pr_number,
    }


def gh_json(root: Path, repository: str, endpoint: str) -> Any:
    raw = command(["gh", "api", f"repos/{repository}/{endpoint}"], cwd=root)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GitHub API returned invalid JSON for {endpoint}: {exc}") from exc


def main() -> int:
    root = Path(os.environ.get("MAIN_GUARD_ROOT", Path(__file__).resolve().parents[1])).resolve()
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    head_sha = os.environ.get("HEAD_SHA", "")
    if not FULL_SHA.fullmatch(head_sha):
        raise RuntimeError("HEAD_SHA must be a full lowercase commit SHA")
    if not REPOSITORY.fullmatch(repository):
        raise RuntimeError("GITHUB_REPOSITORY must be owner/repository")
    associated_prs = gh_json(root, repository, f"commits/{head_sha}/pulls")
    if not isinstance(associated_prs, list):
        raise RuntimeError("associated-pull-requests response must be a JSON array")
    runs_response = gh_json(
        root,
        repository,
        "actions/workflows/main-guard.yml/runs?branch=main&status=success&per_page=100",
    )
    if not isinstance(runs_response, dict) or not isinstance(runs_response.get("workflow_runs"), list):
        raise RuntimeError("main-guard workflow-run response is invalid")
    result = resolve_main_guard_range(
        root,
        head_sha=head_sha,
        associated_prs=associated_prs,
        successful_runs=runs_response["workflow_runs"],
    )
    output_path = os.environ.get("GITHUB_OUTPUT")
    lines = [
        f"before_sha={result['before_sha']}",
        f"after_sha={result['after_sha']}",
        f"pr_number={result['pr_number']}",
    ]
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as output:
            output.write("\n".join(lines) + "\n")
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        raise SystemExit(1)
