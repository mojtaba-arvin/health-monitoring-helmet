#!/usr/bin/env python3
"""Issue-driven task selection, CI admission, status, sweep, and worker orchestration."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs/plan/plan.yaml"
STATE = ROOT / ".orchestrator/ci_slots.json"
REPO_DEFAULT = "mojtaba-arvin/health-monitoring-helmet"
ACTIVE_RUN_STATES = {"queued", "in_progress", "waiting", "requested"}


class OrchestratorError(RuntimeError):
    pass


def command(args: list[str], *, check: bool = True) -> str:
    result = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, check=False)
    if check and result.returncode:
        raise OrchestratorError(result.stderr.strip() or result.stdout.strip() or "command failed")
    return result.stdout.strip()


def gh(args: list[str], *, check: bool = True) -> str:
    return command(["gh", *args], check=check)


def gh_json(args: list[str]) -> Any:
    try:
        return json.loads(gh(args))
    except json.JSONDecodeError as exc:
        raise OrchestratorError(f"invalid JSON from gh: {exc}") from exc


def load_plan() -> dict[str, Any]:
    try:
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OrchestratorError(f"cannot read plan: {exc}") from exc
    from tools.task_graph import validate_plan
    validate_plan(plan)
    return plan


def issue_snapshot(repo: str) -> list[dict[str, Any]]:
    return gh_json(["issue", "list", "--repo", repo, "--state", "all", "--limit", "500",
                    "--json", "number,title,body,state,labels,url,blockedBy"])


def pr_snapshot(repo: str) -> list[dict[str, Any]]:
    return gh_json(["pr", "list", "--repo", repo, "--state", "open", "--limit", "100",
                    "--json", "number,title,isDraft,headRefName,headRefOid,baseRefName,url,labels,closingIssuesReferences"])


def marker_index(issues: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    import re
    marker = re.compile(r"<!-- helmet-plan:(epic|task):([A-Z0-9-]+) -->")
    result = {}
    for issue in issues:
        match = marker.search(issue.get("body") or "")
        if match:
            result[(match.group(1), match.group(2))] = issue
    return result


def label_names(issue: dict[str, Any]) -> set[str]:
    return {label["name"] if isinstance(label, dict) else str(label)
            for label in issue.get("labels", [])}


def paths_overlap(left: list[str], right: list[str]) -> bool:
    for a in left:
        for b in right:
            aa, bb = a.rstrip("/"), b.rstrip("/")
            if aa == bb or aa.startswith(bb + "/") or bb.startswith(aa + "/"):
                return True
    return False


def issue_has_open_pr(issue_number: int, prs: list[dict[str, Any]]) -> bool:
    for pr in prs:
        refs = pr.get("closingIssuesReferences") or []
        if any(ref.get("number") == issue_number for ref in refs):
            return True
    return False


def ready_tasks(plan: dict[str, Any], issues: list[dict[str, Any]],
                prs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    indexed = marker_index(issues)
    issues_by_number = {issue["number"]: issue for issue in issues}
    task_issues = {task["id"]: indexed.get(("task", task["id"])) for task in plan["tasks"]}
    running = []
    for task in plan["tasks"]:
        issue = task_issues[task["id"]]
        if not issue or issue.get("state", "").lower() != "open":
            continue
        labels = label_names(issue)
        if "status:in-progress" in labels or issue_has_open_pr(issue["number"], prs):
            running.append(task)

    ready = []
    for task in plan["tasks"]:
        issue = task_issues[task["id"]]
        if not issue or issue.get("state", "").lower() != "open":
            continue
        labels = label_names(issue)
        proposal_only = bool(task["human_gate"] and task["research"])
        if (task["human_gate"] and not proposal_only) or task["area"] == "blocked-human":
            continue
        if "blocked-human" in labels and not proposal_only:
            continue
        if "status:in-progress" in labels or issue_has_open_pr(issue["number"], prs):
            continue
        dependencies_closed = True
        for dependency in task["depends_on"]:
            dependency_issue = task_issues.get(dependency)
            if not dependency_issue or dependency_issue.get("state", "").lower() != "closed":
                dependencies_closed = False
                break
        native_blockers = issue.get("blockedBy", [])
        if native_blockers is None:
            native_blockers = []
        if not isinstance(native_blockers, list):
            raise OrchestratorError(f"Issue #{issue['number']} has an invalid blockedBy field")
        for blocker in native_blockers:
            if not isinstance(blocker, dict) or not isinstance(blocker.get("number"), int):
                raise OrchestratorError(f"Issue #{issue['number']} has an invalid native blocker")
            blocker_issue = issues_by_number.get(blocker["number"])
            if not blocker_issue or blocker_issue.get("state", "").lower() != "closed":
                dependencies_closed = False
                break
        if not dependencies_closed:
            continue
        if any(paths_overlap(task["paths"], running_task["paths"]) for running_task in running):
            continue
        ready.append({**task, "issue": issue["number"], "issue_url": issue.get("url")})
    return ready, running


def read_state() -> dict[str, Any]:
    if not STATE.exists():
        STATE.parent.mkdir(parents=True, exist_ok=True)
        state = {"schema_version": 1, "max_slots": 2, "slot_labels": ["ci-slot-1", "ci-slot-2"]}
        STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        return state
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OrchestratorError(f"invalid CI slot state: {exc}") from exc
    if (state.get("schema_version") != 1 or not isinstance(state.get("slot_labels"), list)
            or len(state["slot_labels"]) < 2
            or any(not isinstance(label, str) or not label for label in state["slot_labels"])
            or len(set(state["slot_labels"])) != len(state["slot_labels"])):
        raise OrchestratorError("CI slot state schema is invalid")
    return state


def workflow_runs(repo: str) -> list[dict[str, Any]]:
    pages = gh_json(["api", "--paginate", "--slurp", f"repos/{repo}/actions/runs?per_page=100"])
    runs = [run for page in pages for run in page.get("workflow_runs", [])]
    return [run for run in runs if run.get("name") == "ci-pr"]


def ci_mode(repo: str) -> str:
    value = gh(["variable", "get", "CI_MODE", "--repo", repo], check=False)
    return value.strip().lower() if value.strip() else "unverified"


def slot_report(repo: str, prs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    state = read_state()
    mode = ci_mode(repo)
    prs = prs if prs is not None else pr_snapshot(repo)
    runs = workflow_runs(repo)
    active = [run for run in runs if run.get("status") in ACTIVE_RUN_STATES]
    configured = state.get("slot_labels", ["ci-slot-1", "ci-slot-2"])
    if mode == "normal":
        maximum = min(len(configured), max(0, int(state.get("max_slots", 2))))
    elif mode == "lean":
        maximum = min(1, len(configured), max(0, int(state.get("max_slots", 2))))
    elif mode == "frozen":
        maximum = 1 if any("ci-allow" in label_names(pr) for pr in prs) else 0
    else:
        maximum = 0

    occupied_prs = [pr for pr in prs if label_names(pr) & set(configured)]
    occupied_labels = {label for pr in occupied_prs for label in label_names(pr) if label in configured}
    reserved_branches = {pr.get("headRefName") for pr in occupied_prs if pr.get("headRefName")}
    active_branches = {run.get("head_branch") for run in active if run.get("head_branch")}
    orphan_runs = [run for run in active if run.get("head_branch") not in {pr.get("headRefName") for pr in prs}]
    # Count active jobs even when they predate slot labels or have lost their PR.
    # Otherwise an unlabelled run could be invisible and a second T1 job admitted.
    unassigned_active = active_branches - reserved_branches
    used_branches = reserved_branches | active_branches
    used = len(used_branches)
    allowed_labels = configured[:maximum]
    free_labels = [label for label in allowed_labels if label not in occupied_labels]
    # Conservatively reserve anonymous labels for active runs that have no label.
    free_labels = free_labels[len(unassigned_active):]
    free = min(max(0, maximum - used), len(free_labels))
    return {"ci_mode": mode, "max_slots": maximum, "active_runs": len(active),
            "occupied_prs": len(occupied_prs), "orphan_active_runs": len(orphan_runs),
            "unassigned_active_runs": len(unassigned_active),
            "used_slots": used, "free_slots": free, "free_slot_labels": free_labels[:free],
            "active_run_ids": [run.get("id") for run in active]}


def reconcile_slot_mode(repo: str, prs: list[dict[str, Any]] | None = None) -> int:
    """Demote stale reservations that are not admissible under the current CI_MODE."""
    mode = ci_mode(repo)
    prs = prs if prs is not None else pr_snapshot(repo)
    active_branches = {run.get("head_branch") for run in workflow_runs(repo)
                       if run.get("status") in ACTIVE_RUN_STATES and run.get("head_branch")}
    configured = set(read_state().get("slot_labels", ["ci-slot-1", "ci-slot-2"]))
    changed = 0
    for pr in prs:
        labels = label_names(pr)
        assigned = labels & configured
        if not assigned:
            continue
        if mode == "normal":
            allowed = configured
        elif mode == "lean":
            allowed = {"ci-slot-1"}
        elif mode == "frozen" and "ci-allow" in labels:
            allowed = {"ci-slot-1"}
        else:
            allowed = set()
        disallowed = assigned - allowed
        if not disallowed:
            continue
        branch = pr.get("headRefName")
        if branch in active_branches:
            continue
        if not pr.get("isDraft"):
            gh(["pr", "ready", str(pr["number"]), "--repo", repo, "--undo"])
        gh(["pr", "edit", str(pr["number"]), "--repo", repo,
            "--remove-label", ",".join(sorted(disallowed))])
        changed += 1
    return changed


def reserve_slot(repo: str, pr_number: int, head_sha: str) -> str:
    report = slot_report(repo)
    if report["free_slots"] < 1 or not report["free_slot_labels"]:
        raise OrchestratorError("no free T1 slot; leave the PR as draft")
    label = report["free_slot_labels"][0]
    gh(["label", "create", label, "--repo", repo, "--color", "0e8a16",
        "--description", "Global T1 CI slot reservation", "--force"])
    gh(["pr", "edit", str(pr_number), "--repo", repo, "--add-label", label])
    live = gh_json(["pr", "view", str(pr_number), "--repo", repo, "--json", "headRefOid,labels,isDraft"])
    if live.get("headRefOid") != head_sha or live.get("isDraft") is not True:
        raise OrchestratorError("PR changed while reserving a CI slot")
    if label not in label_names(live):
        raise OrchestratorError("GitHub did not persist the CI slot label")
    return label


def budget_snapshot(repo: str) -> dict[str, Any]:
    script = ROOT / "tools/budget.py"
    if not script.exists():
        return {"status": "UNVERIFIED", "reason": "tools/budget.py is not implemented"}
    raw = command([sys.executable, str(script), "--repo", repo, "--json"], check=False)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"status": "UNVERIFIED", "reason": raw or "budget command failed"}


def do_status(repo: str) -> dict[str, Any]:
    plan = load_plan()
    issues, prs = issue_snapshot(repo), pr_snapshot(repo)
    indexed = marker_index(issues)
    ready, running = ready_tasks(plan, issues, prs)
    epics = [{"id": epic["id"], "issue": indexed.get(("epic", epic["id"]), {}).get("number"),
              "state": indexed.get(("epic", epic["id"]), {}).get("state", "not-seeded")}
             for epic in plan["epics"]]
    budget = budget_snapshot(repo)
    return {"epics": epics, "ready_tasks": ready, "running_tasks": [t["id"] for t in running],
            "pending_prs": [{"number": p["number"], "title": p["title"], "draft": p["isDraft"],
                             "head_sha": p["headRefOid"]} for p in prs],
            "ci": slot_report(repo, prs), "budget": budget}


def do_sweep(repo: str) -> int:
    plan = load_plan()
    indexed = marker_index(issue_snapshot(repo))
    task_issue_numbers = {
        indexed[("task", task["id"])]["number"]
        for task in plan["tasks"] if ("task", task["id"]) in indexed
    }
    prs = pr_snapshot(repo)
    merged = 0
    for pr in sorted(prs, key=lambda item: item["number"]):
        linked_numbers = {ref.get("number") for ref in (pr.get("closingIssuesReferences") or [])}
        if not (linked_numbers & task_issue_numbers):
            continue
        if pr.get("isDraft") or pr.get("baseRefName") != "main":
            continue
        number, head = pr["number"], pr["headRefOid"]
        checks = gh(["pr", "checks", str(number), "--repo", repo], check=False)
        if not checks or "fail" in checks.lower() or "pending" in checks.lower() or "queued" in checks.lower():
            continue
        current = gh_json(["pr", "view", str(number), "--repo", repo,
                           "--json", "headRefOid,isDraft,state,labels"])
        if current.get("headRefOid") != head or current.get("isDraft") or current.get("state") != "OPEN":
            continue
        if any(name in label_names(current) for name in ("human-gate", "blocked-human")):
            continue
        review_script = ROOT / "tools/review_runtime.py"
        if not review_script.exists():
            raise OrchestratorError("tools/review_runtime.py is missing; sweep refuses to bypass independent safety review")
        try:
            command(["python3", str(review_script), "--repo", repo, "--pr", str(number)])
        except OrchestratorError:
            continue
        merge_script = ROOT / "tools/merge.sh"
        if not merge_script.exists():
            raise OrchestratorError("tools/merge.sh is missing; sweep refuses to bypass the merge gate")
        command(["bash", str(merge_script), str(number)])
        for reference in pr.get("closingIssuesReferences") or []:
            issue_number = str(reference["number"])
            state = gh_json(["issue", "view", issue_number, "--repo", repo, "--json", "state"])
            if state.get("state") == "OPEN":
                gh(["issue", "close", issue_number, "--repo", repo])
        merged += 1
    return merged


def append_sweep_status(repo: str, merged: int) -> None:
    path = ROOT / "docs/STATUS.md"
    if not path.exists():
        return
    budget = budget_snapshot(repo)
    mode = ci_mode(repo)
    minutes = budget.get("minutes_used", "UNVERIFIED")
    timestamp = datetime.now(timezone.utc).isoformat()
    line = (f"- {timestamp}: orchestrator sweep merged={merged}; "
            f"CI_MODE={mode}; Actions minutes used={minutes}.")
    # Persist the audit event in the canonical M0 ledger; a local STATUS.md
    # write alone disappears when the ephemeral runner/worktree is discarded.
    gh(["issue", "comment", "4", "--repo", repo, "--body",
        "<!-- helmet-orchestrator-sweep -->\\n" + line])
    content = path.read_text(encoding="utf-8")
    heading = "## Orchestration activity"
    if heading not in content:
        content = content.rstrip() + "\\n\\n" + heading + "\\n\\n"
    path.write_text(content.rstrip() + "\\n" + line + "\\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=REPO_DEFAULT)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("next").add_argument("--json", action="store_true")
    sub.add_parser("slots")
    sub.add_parser("status")
    sub.add_parser("sweep")
    work = sub.add_parser("work")
    work.add_argument("--max-parallel", type=int, default=3)
    work.add_argument("--loop", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "next":
            plan = load_plan()
            ready, running = ready_tasks(plan, issue_snapshot(args.repo), pr_snapshot(args.repo))
            output = {"ready": ready, "running": [task["id"] for task in running]}
            print(json.dumps(output, indent=2))
        elif args.action == "slots":
            print(json.dumps(slot_report(args.repo), indent=2))
        elif args.action == "status":
            print(json.dumps(do_status(args.repo), indent=2))
        elif args.action == "sweep":
            merged = do_sweep(args.repo)
            append_sweep_status(args.repo, merged)
            plan = load_plan()
            ready, running = ready_tasks(plan, issue_snapshot(args.repo), pr_snapshot(args.repo))
            print(json.dumps({"merged": merged, "ready": ready,
                              "running": [task["id"] for task in running]}, indent=2))
        elif args.action == "work":
            if args.max_parallel < 1:
                raise OrchestratorError("--max-parallel must be positive")
            from tools.worker_runtime import do_work, do_work_loop
            result = do_work_loop(args.repo, args.max_parallel) if args.loop else do_work(args.repo, args.max_parallel)
            print(json.dumps(result, indent=2))
        return 0
    except (OrchestratorError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"orchestrate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
