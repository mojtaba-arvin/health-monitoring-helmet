#!/usr/bin/env python3
"""Verify and close only pathless milestone gate tasks whose dependencies are closed."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = re.compile(r"<!-- helmet-plan:task:([A-Z0-9-]+) -->")


class GateError(RuntimeError):
    pass


def gh(args: list[str]) -> None:
    result = subprocess.run(["gh", *args], text=True, capture_output=True, check=False)
    if result.returncode:
        raise GateError(result.stderr.strip() or result.stdout.strip() or "gh command failed")


def gh_json(args: list[str]):
    result = subprocess.run(["gh", *args], text=True, capture_output=True, check=False)
    if result.returncode:
        raise GateError(result.stderr.strip() or result.stdout.strip() or "gh command failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise GateError(f"invalid JSON from gh: {exc}") from exc


def validate_gate_task(plan: dict, task_id: str) -> dict:
    task = next((item for item in plan["tasks"] if item["id"] == task_id), None)
    if task is None:
        raise GateError(f"unknown gate task: {task_id}")
    if task["paths"]:
        raise GateError(f"{task_id} owns repository paths and cannot be auto-closed as a gate")
    if not task["acceptance"]:
        raise GateError(f"{task_id} has no acceptance checks")
    return task


def index_task_issues(issues: list[dict]) -> dict[str, dict]:
    indexed = {}
    for issue in issues:
        match = MARKER.search(issue.get("body") or "")
        if not match:
            continue
        task_id = match.group(1)
        if task_id in indexed:
            raise GateError(f"duplicate task marker: {task_id}")
        indexed[task_id] = issue
    return indexed


def open_blockers(task: dict, indexed: dict[str, dict]) -> list[str]:
    blockers = []
    for dependency in task["depends_on"]:
        issue = indexed.get(dependency)
        if issue is None:
            blockers.append(f"{dependency}: issue not seeded")
        elif str(issue.get("state", "")).lower() != "closed":
            blockers.append(f"{dependency}: issue is still open")
    return blockers


def run_acceptance(task: dict) -> None:
    test_file = ROOT / "tests" / "test_milestone_gates.py"
    source = test_file.read_text(encoding="utf-8")
    missing = [name for name in task["acceptance"] if f"def {name}(" not in source]
    if missing:
        raise GateError(f"{task['id']} acceptance tests are missing: {', '.join(missing)}")
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests"),
         "-p", "test_milestone_gates.py", "-v"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise GateError("milestone gate acceptance tests failed:\n" + result.stdout + result.stderr)


def close_issue_if_open(issue: dict, repo: str) -> bool:
    """Close an open issue; leave an already-closed issue untouched."""
    state = str(issue.get("state", "")).lower()
    if state == "closed":
        return False
    if state != "open":
        raise GateError(f"gate Issue has unsupported state: {state or 'missing'}")
    gh(["issue", "close", str(issue["number"]), "--repo", repo, "--reason", "completed"])
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="mojtaba-arvin/health-monitoring-helmet")
    parser.add_argument("--task", required=True)
    parser.add_argument("--close", action="store_true", help="close the gate Issue after acceptance passes")
    args = parser.parse_args()
    try:
        plan = json.loads((ROOT / "docs" / "plan" / "plan.yaml").read_text(encoding="utf-8"))
        task = validate_gate_task(plan, args.task)
        issues = gh_json(["issue", "list", "--repo", args.repo, "--state", "all",
                          "--limit", "500", "--json", "number,body,state"])
        indexed = index_task_issues(issues)
        issue = indexed.get(task["id"])
        if issue is None:
            raise GateError(f"{task['id']} Issue has not been seeded")
        state = str(issue.get("state", "")).lower()
        if state not in {"open", "closed"}:
            raise GateError(f"{task['id']} Issue has unsupported state: {state or 'missing'}")
        blockers = open_blockers(task, indexed)
        if blockers:
            raise GateError("gate dependencies are not closed: " + "; ".join(blockers))
        run_acceptance(task)
        closed_now = close_issue_if_open(issue, args.repo) if args.close else False
        already_closed = args.close and state == "closed"
        suffix = " and closed" if closed_now else " (already closed)" if already_closed else ""
        print(f"gate passed{suffix}: {task['id']}; closed dependencies: {', '.join(task['depends_on'])}")
        return 0
    except (OSError, json.JSONDecodeError, GateError, KeyError, TypeError, ValueError) as exc:
        print(f"milestone-gate: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
