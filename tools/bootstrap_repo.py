#!/usr/bin/env python3
"""Idempotently provision repository labels, milestones, and merge settings.

Default is a read-only dry run. Pass --apply only from an authenticated GitHub CLI
session with repository Administration write permission.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

@dataclass(frozen=True)
class Label:
    name: str
    color: str
    description: str

LABELS = (
    Label("area:core", "1d76db", "Shared Rust processing core"),
    Label("area:hal", "1d76db", "Sensor and channel abstraction"),
    Label("area:proto", "1d76db", "Telemetry protocol"),
    Label("area:firmware", "1d76db", "MCU firmware"),
    Label("area:sim", "1d76db", "Simulation"),
    Label("area:eval", "1d76db", "Scientific evaluation"),
    Label("area:gateway", "1d76db", "Gateway service"),
    Label("area:dashboard", "1d76db", "Dashboard"),
    Label("area:hil", "1d76db", "Hardware-in-the-loop"),
    Label("area:docs", "1d76db", "Documentation and specifications"),
    Label("area:tools", "1d76db", "Repository engineering tools"),
    Label("area:evidence", "1d76db", "Scientific evidence and archives"),
    Label("area:security", "1d76db", "Security and supply chain"),
    Label("tier:T0", "c5def5", "Local pre-push checks"),
    Label("tier:T1", "c5def5", "Pull-request verification"),
    Label("tier:T2", "c5def5", "Opt-in simulation and focused system tests"),
    Label("tier:T3", "c5def5", "Weekly or milestone verification"),
    Label("tier:T4", "c5def5", "Reproducible evidence run"),
    Label("evidence", "0e8a16", "Requires scientific evidence"),
    Label("human-gate", "b60205", "Requires explicit human approval"),
    Label("human-approved", "0e8a16", "Human approval recorded"),
    Label("agent-independent-review", "0e8a16", "Separate agent review completed; not human approval"),
    Label("ci-slot-1", "0e8a16", "Global T1 CI slot 1 reservation"),
    Label("ci-slot-2", "0e8a16", "Global T1 CI slot 2 reservation"),
    Label("t0-passed", "0e8a16", "T0 passed in isolated worker sandbox"),
    Label("guard-violation", "b60205", "Repository policy violation detected"),
    Label("ci-allow", "fbca04", "Explicit owner exception for frozen CI"),
    Label("run-sim", "5319e7", "Request opt-in simulation CI"),
)

MILESTONES = ("M0", "M1", "M2", "M3", "M4", "M5")
REPOSITORY_SETTINGS: dict[str, bool] = {
    "allow_squash_merge": True,
    "allow_merge_commit": False,
    "allow_rebase_merge": False,
    "allow_auto_merge": False,
    "delete_branch_on_merge": True,
    "has_wiki": False,
    "has_projects": False,
}


class BootstrapError(RuntimeError):
    """Raised when GitHub state cannot be read or updated safely."""


def gh(args: list[str]) -> str:
    result = subprocess.run(
        ["gh", *args],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise BootstrapError(f"gh {' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def list_names(repository: str, resource: str, field: str, query: str = "per_page=100") -> set[str]:
    response = gh([
        "api", "--paginate",
        f"repos/{repository}/{resource}?{query}",
        "--jq", f".[].{field}",
    ])
    return {line for line in response.splitlines() if line}


def create_label(repository: str, label: Label, apply: bool) -> None:
    message = f"label {label.name}"
    if not apply:
        print(f"DRY RUN: would create {message}")
        return
    gh([
        "api", "--method", "POST", f"repos/{repository}/labels",
        "-f", f"name={label.name}",
        "-f", f"color={label.color}",
        "-f", f"description={label.description}",
    ])
    print(f"created {message}")


def create_milestone(repository: str, title: str, apply: bool) -> None:
    message = f"milestone {title}"
    if not apply:
        print(f"DRY RUN: would create {message}")
        return
    gh([
        "api", "--method", "POST", f"repos/{repository}/milestones",
        "-f", f"title={title}",
        "-f", "state=open",
        "-f", f"description=Project milestone {title}",
    ])
    print(f"created {message}")


def update_repository_settings(
    repository: str,
    current: dict[str, Any],
    apply: bool,
) -> None:
    changes = {
        key: value
        for key, value in REPOSITORY_SETTINGS.items()
        if current.get(key) is not value
    }
    if not changes:
        print("repository merge/settings already match the bootstrap policy")
        return
    summary = ", ".join(f"{key}={str(value).lower()}" for key, value in changes.items())
    if not apply:
        print(f"DRY RUN: would update repository settings: {summary}")
        return
    args = ["api", "--method", "PATCH", f"repos/{repository}"]
    for key, value in changes.items():
        args.extend(["-F", f"{key}={str(value).lower()}"])
    gh(args)
    print(f"updated repository settings: {summary}")


def run(repository: str, apply: bool) -> int:
    if not REPOSITORY_RE.fullmatch(repository):
        raise BootstrapError("repository must be in owner/name form")

    if apply:
        gh(["auth", "status"])

    existing_labels = list_names(repository, "labels", "name")
    existing_milestones = list_names(repository, "milestones", "title", "state=all&per_page=100")
    current_settings_raw = gh(["api", f"repos/{repository}"])
    current_settings = json.loads(current_settings_raw)
    if not isinstance(current_settings, dict):
        raise BootstrapError("repository settings response was not a JSON object")

    missing_labels = [label for label in LABELS if label.name not in existing_labels]
    missing_milestones = [title for title in MILESTONES if title not in existing_milestones]

    for label in missing_labels:
        create_label(repository, label, apply)
    for title in missing_milestones:
        create_milestone(repository, title, apply)
    update_repository_settings(repository, current_settings, apply)

    if apply:
        verified_labels = list_names(repository, "labels", "name")
        verified_milestones = list_names(repository, "milestones", "title", "state=all&per_page=100")
        verified_settings = json.loads(gh(["api", f"repos/{repository}"]))
        missing_after = [label.name for label in LABELS if label.name not in verified_labels]
        milestones_after = [title for title in MILESTONES if title not in verified_milestones]
        settings_after = [
            key for key, value in REPOSITORY_SETTINGS.items()
            if verified_settings.get(key) is not value
        ]
        if missing_after or milestones_after or settings_after:
            raise BootstrapError(
                "post-apply verification failed: "
                f"labels={missing_after}, milestones={milestones_after}, settings={settings_after}"
            )
        print("bootstrap applied and verified")
    else:
        print(
            f"DRY RUN complete: {len(missing_labels)} labels, "
            f"{len(missing_milestones)} milestones, repository settings reviewed"
        )
        print("No GitHub mutations were made. Re-run with --apply to apply changes.")

    print(
        "Branch protection/rulesets, Actions secrets, billing, evidence repositories, "
        "and collaborator permissions are deliberately not changed by this tool."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITHUB_REPOSITORY", ""),
        help="GitHub repository in owner/name form (defaults to GITHUB_REPOSITORY)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes; default mode is read-only dry run",
    )
    args = parser.parse_args()
    if not args.repo:
        parser.error("--repo or GITHUB_REPOSITORY is required")
    try:
        return run(args.repo, args.apply)
    except (BootstrapError, json.JSONDecodeError) as exc:
        print(f"bootstrap error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
