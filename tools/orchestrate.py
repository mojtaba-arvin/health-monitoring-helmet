#!/usr/bin/env python3
"""Issue-driven task selection, CI admission, status, sweep, and worker orchestration."""
from __future__ import annotations

import argparse
import concurrent.futures
import fcntl
import json
import os
import shlex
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
                    "--json", "number,title,body,state,labels,url"])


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
        if task["human_gate"] or "blocked-human" in labels or task["area"] == "blocked-human":
            continue
        if "status:in-progress" in labels or issue_has_open_pr(issue["number"], prs):
            continue
        dependencies_closed = True
        for dependency in task["depends_on"]:
            dependency_issue = task_issues.get(dependency)
            if not dependency_issue or dependency_issue.get("state", "").lower() != "closed":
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
        state = {"schema_version": 1, "max_slots": 2, "reservations": []}
        STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        return state
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OrchestratorError(f"invalid CI slot state: {exc}") from exc
    if state.get("schema_version") != 1 or not isinstance(state.get("reservations"), list):
        raise OrchestratorError("CI slot state schema is invalid")
    return state


def workflow_runs(repo: str) -> list[dict[str, Any]]:
    payload = gh_json(["api", f"repos/{repo}/actions/runs?per_page=100"])
    return [run for run in payload.get("workflow_runs", []) if run.get("name") == "ci-pr"]


def ci_mode(repo: str) -> str:
    value = gh(["variable", "get", "CI_MODE", "--repo", repo], check=False)
    return value.strip().lower() if value.strip() else "unverified"


def slot_report(repo: str, prs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    state = read_state()
    mode = ci_mode(repo)
    runs = workflow_runs(repo)
    active = [run for run in runs if run.get("status") in ACTIVE_RUN_STATES]
    if mode == "normal":
        maximum = max(0, int(state.get("max_slots", 2)))
    elif mode == "lean":
        maximum = min(1, max(0, int(state.get("max_slots", 2))))
    elif mode == "frozen":
        prs = prs if prs is not None else pr_snapshot(repo)
        maximum = 1 if any("ci-allow" in label_names(pr) for pr in prs) else 0
    else:
        maximum = 0
    reservations = state.get("reservations", [])
    prs = prs if prs is not None else pr_snapshot(repo)
    pr_by_number = {item["number"]: item for item in prs}
    active_shas = {run.get("head_sha") for run in active}
    valid_reservations = []
    for item in reservations:
        pr = pr_by_number.get(item.get("pr"))
        if pr and not pr.get("isDraft") and pr.get("headRefOid") == item.get("head_sha"):
            valid_reservations.append(item)
    if valid_reservations != reservations:
        state["reservations"] = valid_reservations
        STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    reserved_only = [item for item in valid_reservations if item.get("head_sha") not in active_shas]
    used = len(active) + len(reserved_only)
    return {"ci_mode": mode, "max_slots": maximum, "active_runs": len(active),
            "reservations_not_yet_observed": len(reserved_only),
            "used_slots": used, "free_slots": max(0, maximum - used),
            "active_run_ids": [run.get("id") for run in active]}


def reserve_slot(repo: str, pr_number: int, head_sha: str) -> None:
    lock_path = STATE.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        report = slot_report(repo)
        if report["free_slots"] < 1:
            raise OrchestratorError("no free T1 slot; leave the PR as draft")
        state = read_state()
        reservations = [r for r in state["reservations"] if r.get("pr") != pr_number]
        reservations.append({"pr": pr_number, "head_sha": head_sha,
                             "reserved_at": datetime.now(timezone.utc).isoformat()})
        state["reservations"] = reservations
        STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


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


def worker_command() -> list[str]:
    configured = os.environ.get("HELMET_AGENT_COMMAND", "").strip()
    if not configured:
        raise OrchestratorError("HELMET_AGENT_COMMAND is not configured; no subagent runtime is available")
    return shlex.split(configured)


def run_worker(repo: str, task: dict[str, Any], base_command: list[str]) -> dict[str, Any]:
    issue = int(task["issue"])
    slug = task["id"].lower()
    branch = f"agent/{issue}-{slug}"
    worktree = ROOT / ".worktrees" / task["id"]
    report_path = ROOT / ".orchestrator" / f"worker-{task['id']}.json"
    worktree.parent.mkdir(parents=True, exist_ok=True)
    if worktree.exists():
        raise OrchestratorError(f"worktree already exists for {task['id']}")
    command(["git", "fetch", "origin", "main"])
    command(["git", "worktree", "add", "-b", branch, str(worktree), "origin/main"])
    env = os.environ.copy()
    env.update({"HELMET_TASK_ID": task["id"], "HELMET_ISSUE": str(issue),
                "HELMET_BRANCH": branch, "HELMET_WORKTREE": str(worktree),
                "HELMET_REPORT_FILE": str(report_path), "HELMET_REPOSITORY": repo})
    result = subprocess.run(base_command, cwd=worktree, env=env, text=True, capture_output=True, check=False)
    if result.returncode:
        return {"task": task["id"], "success": False, "error": result.stderr[-2000:]}
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"task": task["id"], "success": False, "error": f"worker report missing or invalid: {exc}"}
    if report.get("branch") != branch or report.get("t0_passed") is not True:
        return {"task": task["id"], "success": False, "error": "worker did not prove expected branch and T0 pass"}
    return {"task": task["id"], "issue": issue, "success": True, **report}


def do_work(repo: str, max_parallel: int) -> list[dict[str, Any]]:
    plan = load_plan()
    issues, prs = issue_snapshot(repo), pr_snapshot(repo)
    ready, _ = ready_tasks(plan, issues, prs)
    report = slot_report(repo, prs)
    if not ready:
        print("No ready tasks. Human-gated tasks remain parked; see just status.", file=sys.stderr)
        return []
    command_template = worker_command()
    selected = []
    groups = set()
    for task in ready:
        if task["parallel_group"] in groups:
            continue
        if len(selected) >= max_parallel:
            break
        selected.append(task)
        groups.add(task["parallel_group"])
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_parallel) as pool:
        futures = [pool.submit(run_worker, repo, task, command_template) for task in selected]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            results.append(result)
            if result.get("success") and report["free_slots"] > 0:
                pr_number = int(result["pr_number"])
                head_sha = str(result["head_sha"])
                live_pr = gh_json(["pr", "view", str(pr_number), "--repo", repo,
                                   "--json", "isDraft,headRefOid,closingIssuesReferences,labels"])
                linked = any(ref.get("number") == int(result["issue"])
                             for ref in live_pr.get("closingIssuesReferences", []))
                if not live_pr.get("isDraft") or live_pr.get("headRefOid") != head_sha or not linked:
                    result["success"] = False
                    result["error"] = "PR must be a draft, match the reported head SHA, and close its task Issue"
                elif report["ci_mode"] == "frozen" and "ci-allow" not in label_names(live_pr):
                    result["success"] = False
                    result["error"] = "frozen CI requires the ci-allow label"
                elif report["free_slots"] > 0:
                    reserve_slot(repo, pr_number, head_sha)
                    gh(["pr", "ready", str(pr_number), "--repo", repo])
                    report["free_slots"] -= 1
    return results


def append_sweep_status(repo: str, merged: int) -> None:
    path = ROOT / "docs/STATUS.md"
    if not path.exists():
        return
    budget = budget_snapshot(repo)
    mode = ci_mode(repo)
    minutes = budget.get("minutes_used", "UNVERIFIED")
    line = (f"- {datetime.now(timezone.utc).isoformat()}: orchestrator sweep merged={merged}; "
            f"CI_MODE={mode}; Actions minutes used={minutes}.\n")
    content = path.read_text(encoding="utf-8")
    heading = "## Orchestration activity"
    if heading not in content:
        content = content.rstrip() + "\n\n" + heading + "\n\n"
    path.write_text(content.rstrip() + "\n" + line, encoding="utf-8")


def all_tasks_closed(plan: dict[str, Any], issues: list[dict[str, Any]]) -> bool:
    indexed = marker_index(issues)
    return all(
        indexed.get(("task", task["id"]), {}).get("state", "").lower() == "closed"
        for task in plan["tasks"]
    )


def human_blockers(plan: dict[str, Any], issues: list[dict[str, Any]]) -> list[str]:
    indexed = marker_index(issues)
    blockers = []
    for task in plan["tasks"]:
        issue = indexed.get(("task", task["id"]))
        if issue and issue.get("state", "").lower() == "open":
            if task["human_gate"] or "blocked-human" in label_names(issue):
                blockers.append(task["id"])
    return blockers


def do_work_loop(repo: str, max_parallel: int) -> list[dict[str, Any]]:
    worker_command()
    history: list[dict[str, Any]] = []
    while True:
        plan = load_plan()
        issues, prs = issue_snapshot(repo), pr_snapshot(repo)
        ready, running = ready_tasks(plan, issues, prs)
        if ready:
            batch = do_work(repo, max_parallel)
            history.extend(batch)
            merged = do_sweep(repo)
            append_sweep_status(repo, merged)
            continue
        indexed = marker_index(issues)
        task_numbers = {indexed[("task", task["id"])]["number"]
                        for task in plan["tasks"] if ("task", task["id"]) in indexed}
        pending = [pr for pr in prs if any(
            ref.get("number") in task_numbers for ref in (pr.get("closingIssuesReferences") or [])
        )]
        if pending:
            merged = do_sweep(repo)
            append_sweep_status(repo, merged)
            if merged:
                continue
            ci = slot_report(repo, prs)
            if ci["ci_mode"] == "unverified" or (ci["free_slots"] == 0 and ci["active_runs"] == 0):
                raise OrchestratorError("draft PRs are queued but CI admission is closed; budget or CI_MODE must be verified")
            import time
            time.sleep(30)
            continue
        if all_tasks_closed(plan, issues):
            append_sweep_status(repo, 0)
            return history
        blockers = human_blockers(plan, issues)
        if blockers and not running:
            status_path = ROOT / "docs/STATUS.md"
            if status_path.exists():
                content = status_path.read_text(encoding="utf-8")
                marker = "STATE: AWAITING-HUMAN"
                if marker not in content:
                    status_path.write_text(marker + "\n\n" + content, encoding="utf-8")
            print("STATE: AWAITING-HUMAN")
            print("Human-gated tasks: " + ", ".join(blockers))
            return history
        raise OrchestratorError("no ready task or pending PR; unresolved non-human blockers remain")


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
            print(f"merged={merged}")
        elif args.action == "work":
            if args.max_parallel < 1:
                raise OrchestratorError("--max-parallel must be positive")
            result = do_work_loop(args.repo, args.max_parallel) if args.loop else do_work(args.repo, args.max_parallel)
            print(json.dumps(result, indent=2))
        return 0
    except (OrchestratorError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"orchestrate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
